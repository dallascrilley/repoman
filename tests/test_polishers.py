"""Polisher framework: gate, cache, schema-coercion, reporter wire."""

from __future__ import annotations

from pathlib import Path
from typing import Any
from unittest.mock import MagicMock

import pytest

from tech_debt_scanner.polishers.base import (
    NullPolisher,
    PolishedText,
    PolishInput,
)
from tech_debt_scanner.polishers.cache import PolishCache
from tech_debt_scanner.polishers.gemini import (
    DEFAULT_MODEL_ID,
    GeminiPolisher,
    RESPONSE_SCHEMA,
)


# ── Null polisher ──────────────────────────────────────────────────────────


def test_null_polisher_returns_input_verbatim() -> None:
    src = PolishInput(title="raw title", remediation="raw fix")
    out = NullPolisher().polish(src)
    assert out.title == "raw title"
    assert out.remediation == "raw fix"


# ── Cache ──────────────────────────────────────────────────────────────────


def test_cache_round_trip_in_memory() -> None:
    cache = PolishCache()
    src = PolishInput(title="t1", remediation="r1")
    assert cache.get("m", "v1", src) is None
    cache.put("m", "v1", src, PolishedText(title="T1", remediation="R1"))
    hit = cache.get("m", "v1", src)
    assert hit is not None
    assert hit.title == "T1" and hit.remediation == "R1"


def test_cache_persists_to_jsonl_and_reloads(tmp_path: Path) -> None:
    p = tmp_path / "cache.jsonl"
    cache = PolishCache(p)
    src = PolishInput(title="t", remediation="r")
    cache.put("m", "v1", src, PolishedText(title="T", remediation="R"))
    assert p.exists()
    reloaded = PolishCache(p)
    hit = reloaded.get("m", "v1", src)
    assert hit is not None and hit.title == "T"


def test_cache_key_includes_model_and_prompt_version() -> None:
    src = PolishInput(title="t", remediation="r")
    assert PolishCache.key("m1", "v1", src) != PolishCache.key("m2", "v1", src)
    assert PolishCache.key("m", "v1", src) != PolishCache.key("m", "v2", src)


def test_cache_key_changes_when_content_changes() -> None:
    a = PolishInput(title="t", remediation="r1")
    b = PolishInput(title="t", remediation="r2")
    assert PolishCache.key("m", "v1", a) != PolishCache.key("m", "v1", b)


# ── Gemini polisher: schema enforcement (no live API call) ──────────────────


def _client_returning(payload: str) -> Any:
    """Build a mock client whose generate_content returns a response with .text."""
    response = MagicMock()
    response.text = payload
    client = MagicMock()
    client.models.generate_content.return_value = response
    return client


def test_gemini_polisher_uses_cache_on_second_call() -> None:
    client = _client_returning('{"title": "Polished", "remediation": "Tightened"}')
    polisher = GeminiPolisher(client_factory=lambda: client)
    src = PolishInput(title="long winded title", remediation="vague fix")

    first = polisher.polish(src)
    second = polisher.polish(src)
    assert first.title == "Polished"
    assert second.title == "Polished"
    # second call must hit cache, not the model
    assert client.models.generate_content.call_count == 1


def test_gemini_polisher_ignores_extra_fields_from_model() -> None:
    """Defense in depth — even if the model emits keys outside the schema,
    only title and remediation should make it into the output."""
    payload = (
        '{"title": "T", "remediation": "R", "severity": "critical", '
        '"file_path": "/etc/passwd", "annual_cost": 999999}'
    )
    polisher = GeminiPolisher(client_factory=lambda: _client_returning(payload))
    out = polisher.polish(PolishInput(title="t", remediation="r"))
    assert out.title == "T"
    assert out.remediation == "R"
    # The dataclass only has title + remediation — there's no way for the model
    # to inject severity/file_path/cost into the output type.
    assert not hasattr(out, "severity")
    assert not hasattr(out, "file_path")
    assert not hasattr(out, "annual_cost")


def test_gemini_polisher_falls_back_to_input_on_empty_output() -> None:
    polisher = GeminiPolisher(client_factory=lambda: _client_returning("{}"))
    src = PolishInput(title="original", remediation="original fix")
    out = polisher.polish(src)
    assert out.title == "original"
    assert out.remediation == "original fix"


def test_gemini_polisher_falls_back_on_invalid_json() -> None:
    polisher = GeminiPolisher(client_factory=lambda: _client_returning("not json"))
    src = PolishInput(title="original", remediation="original fix")
    out = polisher.polish(src)
    assert out.title == "original"


def test_response_schema_restricts_to_prose_fields() -> None:
    """The schema sent to Gemini is itself a contract — it must only allow
    title + remediation, no other keys, so the model can't return machine
    fields even if asked."""
    assert RESPONSE_SCHEMA["additionalProperties"] is False
    assert set(RESPONSE_SCHEMA["required"]) == {"title", "remediation"}
    assert set(RESPONSE_SCHEMA["properties"]) == {"title", "remediation"}


def test_default_model_id_is_gemini_3_1_flash() -> None:
    assert DEFAULT_MODEL_ID == "gemini-3.1-flash"


# ── Gate: missing API key → polisher not constructed ────────────────────────


def test_scanner_skips_polisher_when_disabled(tmp_path: Path) -> None:
    from tech_debt_scanner.config import ScannerConfig
    from tech_debt_scanner.core import TechDebtScanner

    config = ScannerConfig()
    config.project_root = tmp_path
    config.llm_polish_enabled = False
    scanner = TechDebtScanner(config)
    assert scanner._polisher is None


def test_scanner_skips_polisher_when_enabled_but_no_api_key(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from tech_debt_scanner.config import ScannerConfig
    from tech_debt_scanner.core import TechDebtScanner

    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)

    config = ScannerConfig()
    config.project_root = tmp_path
    config.llm_polish_enabled = True
    scanner = TechDebtScanner(config)
    assert scanner._polisher is None
    captured = capsys.readouterr()
    assert "GOOGLE_API_KEY" in captured.out or "GEMINI_API_KEY" in captured.out


# ── Console reporter wire ───────────────────────────────────────────────────


def test_scanner_warns_when_polish_on_but_console_not_in_formats(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Without this warning, --llm-polish on a markdown-only run is a silent
    no-op (only console renders polished prose today)."""
    from tech_debt_scanner.config import ScannerConfig
    from tech_debt_scanner.core import TechDebtScanner

    monkeypatch.setenv("GOOGLE_API_KEY", "dummy")

    config = ScannerConfig()
    config.project_root = tmp_path
    config.llm_polish_enabled = True
    config.output_formats = ["markdown"]  # no console
    TechDebtScanner(config)
    captured = capsys.readouterr()
    assert "no visible effect" in captured.out
    assert "markdown" in captured.out


def test_console_reporter_polish_title_uses_polisher() -> None:
    from tech_debt_scanner.reporters.console import ConsoleReporter

    polisher = GeminiPolisher(
        client_factory=lambda: _client_returning(
            '{"title": "POLISHED", "remediation": "FIXED"}'
        )
    )
    reporter = ConsoleReporter(polisher=polisher)

    class _Finding:
        remediation = "do the thing"
        category = "code"
        rule = "high-complexity"

    polished = reporter._polish_title(_Finding(), "long-winded title")
    assert polished == "POLISHED"
    assert reporter._polished_count == 1


def test_console_reporter_polish_title_passes_through_when_polisher_none() -> None:
    from tech_debt_scanner.reporters.console import ConsoleReporter

    reporter = ConsoleReporter(polisher=None)
    assert reporter._polish_title(object(), "verbatim") == "verbatim"
    assert reporter._polished_count == 0


def test_console_reporter_polish_title_falls_back_on_polisher_error() -> None:
    """A polish failure must never break rendering — fall back to raw."""
    from tech_debt_scanner.reporters.console import ConsoleReporter

    broken = MagicMock()
    broken.polish.side_effect = RuntimeError("API down")
    broken.model_id = "gemini-3.1-flash"
    broken.prompt_version = "v1"

    reporter = ConsoleReporter(polisher=broken)

    class _Finding:
        remediation = "fix"
        category = "code"
        rule = "x"

    out = reporter._polish_title(_Finding(), "raw title")
    assert out == "raw title"


# ── NDJSON / JSON are untouched by polisher ────────────────────────────────


def test_ndjson_output_is_polisher_agnostic(tmp_path: Path) -> None:
    """Polish is a console/markdown-only concern. NDJSON serialization does
    not import or invoke any polisher, so the format stays deterministic for
    machine consumers regardless of the flag."""
    import inspect

    from tech_debt_scanner.reporters import ndjson_reporter

    src = inspect.getsource(ndjson_reporter)
    assert "polisher" not in src.lower()
    assert "polish" not in src.lower()
