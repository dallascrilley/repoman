"""Gemini-backed polisher for tightening finding prose.

The Google GenAI SDK (`google-genai`) is an optional dependency — import is
deferred so the base install stays clean. Construct with an explicit
``client_factory`` in tests to bypass the SDK entirely.
"""

from __future__ import annotations

import json
from typing import Any, Callable

from tech_debt_scanner.polishers.base import Judgment, PolishInput
from tech_debt_scanner.polishers.cache import PolishCache


# Default model — gemini-3.1-flash (2026 release, ~$0.25/1M in, $1.50/1M out).
DEFAULT_MODEL_ID = "gemini-3.1-flash"
PROMPT_VERSION = "v2"

SYSTEM_INSTRUCTION = (
    "You tighten technical-debt finding prose AND judge whether the "
    "finding's severity claim is plausible. "
    "RULES (non-negotiable):\n"
    "1. Return ONLY a JSON object with EXACTLY these keys: 'title', "
    "'remediation', 'is_bogus', 'bogus_reason'. No extra keys, no prose "
    "outside the JSON.\n"
    "2. Do NOT invent or modify severities, file paths, line numbers, costs, "
    "fingerprints, or any specific code identifier not present in the input. "
    "You only rewrite human-facing PROSE.\n"
    "3. Preserve original technical meaning. Tighten phrasing, fix awkward "
    "grammar, normalize tone. 'title' ≤120 chars. 'remediation' ≤600 chars "
    "and remains actionable (concrete steps, not vague guidance).\n"
    "4. BOGUS FLAG — set 'is_bogus' to true ONLY when the input severity is "
    "'critical' or 'high' AND the prose describes something trivial (e.g. a "
    "single commented-out line, a stylistic nit, a low-impact rename). "
    "Otherwise 'is_bogus' MUST be false. 'bogus_reason' is a ≤160-char "
    "explanation when is_bogus=true, empty string otherwise.\n"
    "5. NEVER set is_bogus=true for severity 'medium', 'low', or 'info'. "
    "Those are already not critical — there's nothing to dress up.\n"
    "6. If the input is already tight and clear, return prose unchanged."
)

RESPONSE_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "title": {"type": "string", "maxLength": 200},
        "remediation": {"type": "string", "maxLength": 800},
        "is_bogus": {"type": "boolean"},
        "bogus_reason": {"type": "string", "maxLength": 200},
    },
    "required": ["title", "remediation", "is_bogus", "bogus_reason"],
    "additionalProperties": False,
}


def _build_user_prompt(item: PolishInput) -> str:
    return (
        f"Severity: {item.severity or 'unknown'}\n"
        f"Category: {item.category or 'n/a'}\n"
        f"Rule: {item.rule or 'n/a'}\n"
        f"---\n"
        f"TITLE: {item.title}\n"
        f"---\n"
        f"REMEDIATION: {item.remediation}"
    )


class GeminiPolisher:
    """Polisher backed by Gemini via the google-genai SDK.

    Live API calls require ``GOOGLE_API_KEY`` (or ``GEMINI_API_KEY``) and the
    ``google-genai`` package. When either is missing, callers should construct
    a ``NullPolisher`` or skip polish entirely. The constructor itself is
    side-effect-free.
    """

    def __init__(
        self,
        *,
        model_id: str = DEFAULT_MODEL_ID,
        prompt_version: str = PROMPT_VERSION,
        cache: PolishCache | None = None,
        client_factory: Callable[[], Any] | None = None,
    ):
        self.model_id = model_id
        self.prompt_version = prompt_version
        # Empty PolishCache is falsy via __len__; use explicit None check so
        # a first-run cache (zero entries) still keeps its file path.
        self.cache = cache if cache is not None else PolishCache()
        self._client_factory = client_factory
        self._client: Any | None = None

    def _client_or_init(self) -> Any:
        if self._client is None:
            if self._client_factory is None:
                # Deferred import — google-genai is optional
                try:
                    from google import genai  # type: ignore[import-not-found]
                except ImportError as exc:  # pragma: no cover - exercised at runtime
                    raise RuntimeError(
                        "LLM polish requested but `google-genai` is not "
                        "installed. Install with `pip install google-genai` "
                        "or `pip install tech-debt-scanner[llm]`."
                    ) from exc
                self._client = genai.Client()
            else:
                self._client = self._client_factory()
        return self._client

    def polish(self, item: PolishInput) -> Judgment:
        cached = self.cache.get(self.model_id, self.prompt_version, item)
        if cached is not None:
            return cached

        raw = self._call_model(item)
        judgment = self._coerce(raw, item)
        self.cache.put(self.model_id, self.prompt_version, item, judgment)
        return judgment

    def _call_model(self, item: PolishInput) -> dict[str, Any]:
        client = self._client_or_init()
        # The SDK surface: client.models.generate_content(model=..., contents=...,
        # config={ response_mime_type: 'application/json',
        #          response_schema: ..., system_instruction: ... }).
        response = client.models.generate_content(
            model=self.model_id,
            contents=_build_user_prompt(item),
            config={
                "system_instruction": SYSTEM_INSTRUCTION,
                "response_mime_type": "application/json",
                "response_schema": RESPONSE_SCHEMA,
                "temperature": 0.2,
            },
        )
        text = getattr(response, "text", None) or ""
        try:
            data = json.loads(text)
        except json.JSONDecodeError:
            return {}
        if not isinstance(data, dict):
            return {}
        return data

    @staticmethod
    def _coerce(raw: dict[str, Any], item: PolishInput) -> Judgment:
        """Defend against schema escapes: only title, remediation, is_bogus,
        and bogus_reason are extracted; any other model output is ignored.

        Enforce the prompt's invariant client-side: is_bogus is ALWAYS false
        unless severity is critical or high. This means a misbehaving model
        cannot mark medium/low findings as bogus even if it tries — the
        rendering pipeline can trust the flag.
        """
        title = str(raw.get("title") or "").strip() or item.title
        remediation = str(raw.get("remediation") or "").strip() or item.remediation
        sev = (item.severity or "").strip().lower()
        if sev in ("critical", "high"):
            is_bogus = bool(raw.get("is_bogus", False))
            bogus_reason = str(raw.get("bogus_reason") or "").strip()
        else:
            is_bogus = False
            bogus_reason = ""
        return Judgment(
            title=title,
            remediation=remediation,
            is_bogus=is_bogus,
            bogus_reason=bogus_reason,
        )
