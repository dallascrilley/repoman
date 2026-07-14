"""OpenRouter-backed polisher (default provider).

OpenRouter is OpenAI-API-compatible and exposes every major frontier model
(Gemini Flash, Claude Haiku, GPT-4o-mini, Llama, etc.) behind one key. We
use stdlib HTTPS so the base install stays dependency-free.

Schema and prompt are shared with the Gemini-direct polisher — only the
transport differs.
"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from typing import Any, Callable

from tech_debt_scanner.polishers.base import Judgment, PolishInput
from tech_debt_scanner.polishers.cache import PolishCache
from tech_debt_scanner.polishers.gemini import (
    PROMPT_VERSION,
    RESPONSE_SCHEMA,
    SYSTEM_INSTRUCTION,
    _build_user_prompt,
)

# OpenRouter routes `google/<model>` to Google AI Studio / Vertex. Default is
# the cheapest current flash; user can override via --llm-model.
DEFAULT_MODEL_ID = "google/gemini-2.5-flash"

OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"
OPENROUTER_REFERRER = "https://github.com/dallascrilley/tech-debt-scanner"
OPENROUTER_TITLE = "tech-debt-scanner"


def _post_json(
    url: str, headers: dict[str, str], payload: dict[str, Any]
) -> dict[str, Any]:
    body = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, data=body, headers=headers, method="POST")
    with urllib.request.urlopen(req, timeout=60) as resp:
        return json.loads(resp.read().decode("utf-8"))


class OpenRouterPolisher:
    """Polisher backed by OpenRouter's OpenAI-compatible chat completions API.

    Requires ``OPENROUTER_API_KEY`` (or the explicit ``api_key`` kwarg). The
    constructor is side-effect-free; the HTTP call only happens on ``polish``.
    """

    def __init__(
        self,
        *,
        model_id: str = DEFAULT_MODEL_ID,
        prompt_version: str = PROMPT_VERSION,
        api_key: str | None = None,
        base_url: str = OPENROUTER_BASE_URL,
        cache: PolishCache | None = None,
        http_post: Callable[
            [str, dict[str, str], dict[str, Any]], dict[str, Any]
        ] = _post_json,
    ):
        self.model_id = model_id
        self.prompt_version = prompt_version
        self._api_key = api_key or os.environ.get("OPENROUTER_API_KEY") or ""
        self._base_url = base_url.rstrip("/")
        # `cache or PolishCache()` is wrong: an empty PolishCache is falsy
        # (its __len__ is 0 on first run) and would silently drop the path.
        self.cache = cache if cache is not None else PolishCache()
        self._http_post = http_post

    def polish(self, item: PolishInput) -> Judgment:
        cached = self.cache.get(self.model_id, self.prompt_version, item)
        if cached is not None:
            return cached

        raw = self._call_model(item)
        judgment = self._coerce(raw, item)
        self.cache.put(self.model_id, self.prompt_version, item, judgment)
        return judgment

    def _call_model(self, item: PolishInput) -> dict[str, Any]:
        if not self._api_key:
            raise RuntimeError(
                "OpenRouterPolisher needs OPENROUTER_API_KEY (or api_key kwarg)."
            )
        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
            # OpenRouter uses these for attribution / better rate limits.
            "HTTP-Referer": OPENROUTER_REFERRER,
            "X-Title": OPENROUTER_TITLE,
        }
        payload: dict[str, Any] = {
            "model": self.model_id,
            "messages": [
                {"role": "system", "content": SYSTEM_INSTRUCTION},
                {"role": "user", "content": _build_user_prompt(item)},
            ],
            "temperature": 0.2,
            "response_format": {
                "type": "json_schema",
                "json_schema": {
                    "name": "judgment",
                    "strict": True,
                    "schema": RESPONSE_SCHEMA,
                },
            },
        }
        try:
            resp = self._http_post(
                f"{self._base_url}/chat/completions", headers, payload
            )
        except urllib.error.HTTPError as exc:
            # Models that don't support strict json_schema may 400 — retry with
            # the looser json_object mode (still JSON, no schema enforcement).
            if exc.code == 400:
                payload["response_format"] = {"type": "json_object"}
                resp = self._http_post(
                    f"{self._base_url}/chat/completions", headers, payload
                )
            else:
                raise
        text = ""
        choices = resp.get("choices") or []
        if choices:
            text = (choices[0].get("message") or {}).get("content") or ""
        try:
            data = json.loads(text)
        except json.JSONDecodeError:
            return {}
        return data if isinstance(data, dict) else {}

    @staticmethod
    def _coerce(raw: dict[str, Any], item: PolishInput) -> Judgment:
        """Same client-side guarantees as the Gemini polisher: only prose
        fields are extracted, and is_bogus is hard-clamped to false unless
        severity is critical or high."""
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
