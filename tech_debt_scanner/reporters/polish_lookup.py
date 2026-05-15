"""Shared helpers for substituting LLM-polished prose in human reporters.

The orchestrator populates ``ScanResult.llm_polished`` with
``{fingerprint: {"title": ..., "remediation": ...}}``. Reporters call into
these helpers at render points instead of touching the map directly, so the
substitution rules stay consistent (fall back to raw on missing key, empty
string, or any unexpected shape).
"""

from __future__ import annotations

from typing import Any


def _polished(result: Any, fingerprint: str | None) -> dict[str, str] | None:
    fp = (fingerprint or "").strip()
    if not fp:
        return None
    polished_map = getattr(result, "llm_polished", None) or {}
    entry = polished_map.get(fp)
    if not isinstance(entry, dict):
        return None
    return entry


def polished_title(result: Any, fingerprint: str | None, fallback: str) -> str:
    entry = _polished(result, fingerprint)
    if entry is None:
        return fallback
    candidate = str(entry.get("title") or "").strip()
    return candidate or fallback


def polished_remediation(
    result: Any, fingerprint: str | None, fallback: str
) -> str:
    entry = _polished(result, fingerprint)
    if entry is None:
        return fallback
    candidate = str(entry.get("remediation") or "").strip()
    return candidate or fallback
