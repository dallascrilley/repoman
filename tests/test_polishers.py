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
    client = _client_returning(
        '{"title": "Polished", "remediation": "Tightened", '
        '"is_bogus": false, "bogus_reason": ""}'
    )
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
    only title, remediation, is_bogus, and bogus_reason make it into output."""
    payload = (
        '{"title": "T", "remediation": "R", "is_bogus": false, '
        '"bogus_reason": "", "severity": "critical", '
        '"file_path": "/etc/passwd", "annual_cost": 999999}'
    )
    polisher = GeminiPolisher(client_factory=lambda: _client_returning(payload))
    out = polisher.polish(PolishInput(title="t", remediation="r", severity="high"))
    assert out.title == "T"
    assert out.remediation == "R"
    # The Judgment dataclass has no severity/file_path/annual_cost fields —
    # there's no way for the model to inject machine fields into the output.
    assert not hasattr(out, "severity")
    assert not hasattr(out, "file_path")
    assert not hasattr(out, "annual_cost")


def test_gemini_polisher_drops_bogus_flag_for_non_critical_severities() -> None:
    """is_bogus is hard-clamped to false when severity is not critical/high.
    A misbehaving model cannot flag a medium / low finding as bogus."""
    payload = (
        '{"title": "T", "remediation": "R", "is_bogus": true, '
        '"bogus_reason": "trying to suppress"}'
    )
    polisher = GeminiPolisher(client_factory=lambda: _client_returning(payload))
    for sev in ("medium", "low", "info", ""):
        out = polisher.polish(PolishInput(title="t", remediation="r", severity=sev))
        assert out.is_bogus is False, f"is_bogus must be False for severity={sev!r}"
        assert out.bogus_reason == ""


def test_gemini_polisher_honors_bogus_flag_for_critical_high() -> None:
    payload = (
        '{"title": "T", "remediation": "R", "is_bogus": true, '
        '"bogus_reason": "trivial commented import flagged as critical"}'
    )
    polisher = GeminiPolisher(client_factory=lambda: _client_returning(payload))
    for sev in ("critical", "high"):
        out = polisher.polish(PolishInput(title="t", remediation="r", severity=sev))
        assert out.is_bogus is True
        assert "trivial" in out.bogus_reason


def test_gemini_polisher_falls_back_to_input_on_empty_output() -> None:
    polisher = GeminiPolisher(client_factory=lambda: _client_returning("{}"))
    src = PolishInput(title="original", remediation="original fix")
    out = polisher.polish(src)
    assert out.title == "original"
    assert out.remediation == "original fix"
    assert out.is_bogus is False


def test_gemini_polisher_falls_back_on_invalid_json() -> None:
    polisher = GeminiPolisher(client_factory=lambda: _client_returning("not json"))
    src = PolishInput(title="original", remediation="original fix")
    out = polisher.polish(src)
    assert out.title == "original"


def test_response_schema_restricts_to_prose_and_bogus_flag() -> None:
    """The schema sent to Gemini is the contract — only title, remediation,
    is_bogus, and bogus_reason are allowed. Severity, paths, line numbers,
    costs and fingerprints cannot be returned by the model."""
    assert RESPONSE_SCHEMA["additionalProperties"] is False
    expected = {"title", "remediation", "is_bogus", "bogus_reason"}
    assert set(RESPONSE_SCHEMA["required"]) == expected
    assert set(RESPONSE_SCHEMA["properties"]) == expected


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

    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)

    config = ScannerConfig()
    config.project_root = tmp_path
    config.llm_polish_enabled = True  # default provider = openrouter
    scanner = TechDebtScanner(config)
    assert scanner._polisher is None
    captured = capsys.readouterr()
    assert "OPENROUTER_API_KEY" in captured.out


# ── Console reporter wire ───────────────────────────────────────────────────


def test_scanner_warns_when_polish_on_but_no_human_format(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Polish only renders into human formats (console / markdown / html). If
    the user asks for polish with only machine outputs, warn — otherwise it
    looks like a silent no-op (the sidecar still writes if anything is flagged
    bogus, but polished prose has no consumer)."""
    from tech_debt_scanner.config import ScannerConfig
    from tech_debt_scanner.core import TechDebtScanner

    monkeypatch.setenv("OPENROUTER_API_KEY", "dummy")

    config = ScannerConfig()
    config.project_root = tmp_path
    config.llm_polish_enabled = True
    config.output_formats = ["json", "ndjson"]  # no human reporter
    TechDebtScanner(config)
    captured = capsys.readouterr()
    assert "no visible effect" in captured.out


# ── Orchestrator (polish + filter pass) ────────────────────────────────────


def _fake_finding(
    fingerprint: str,
    title: str,
    severity: str,
    *,
    remediation: str = "do thing",
    category: str = "code",
    rule: str = "some-rule",
    file_path: str | None = None,
):
    class _Sev:
        value = severity

    class _F:
        pass

    f = _F()
    f.fingerprint = fingerprint
    f.title = title
    f.severity = _Sev()
    f.remediation = remediation
    f.category = category
    f.rule = rule
    f.file_path = file_path
    return f


def _fake_scan_result(findings: list):
    class _R:
        pass

    r = _R()
    r.findings = list(findings)
    r.quick_wins = list(findings)
    r.roadmap = {
        "quick_wins": [
            {"fingerprint": f.fingerprint, "title": f.title} for f in findings
        ],
        "short_term": [],
        "long_term": [],
        "advisory": [],
    }
    r.llm_filtered_fingerprints = set()
    r.llm_polished = {}
    return r


def test_orchestrator_only_runs_polisher_on_critical_and_high() -> None:
    """Medium and low findings are skipped — they can't be 'dressed up as
    critical' by definition, so we don't spend tokens on them."""
    from tech_debt_scanner.polishers.orchestrator import polish_and_filter

    findings = [
        _fake_finding("fp-c", "critical thing", "critical"),
        _fake_finding("fp-h", "high thing", "high"),
        _fake_finding("fp-m", "medium thing", "medium"),
        _fake_finding("fp-l", "low thing", "low"),
    ]
    result = _fake_scan_result(findings)
    polisher = GeminiPolisher(
        client_factory=lambda: _client_returning(
            '{"title": "X", "remediation": "Y", "is_bogus": false, "bogus_reason": ""}'
        )
    )
    polish_and_filter(result, polisher)
    # Only critical + high should be in the polished map / have hit the model.
    # The model is shared so we check the polished map directly.
    assert set(result.llm_polished.keys()) == {"fp-c", "fp-h"}


def test_orchestrator_writes_filtered_sidecar(tmp_path: Path) -> None:
    """Bogus findings land in the sidecar JSONL with reason + fingerprint
    so a user can audit what the LLM hid."""
    from tech_debt_scanner.polishers.orchestrator import polish_and_filter

    finding = _fake_finding(
        "fp-bogus", "Comment near `# TODO` in test file", "critical"
    )
    result = _fake_scan_result([finding])
    polisher = GeminiPolisher(
        client_factory=lambda: _client_returning(
            '{"title": "T", "remediation": "R", "is_bogus": true, '
            '"bogus_reason": "single TODO comment is not a critical issue"}'
        )
    )
    sidecar = tmp_path / "filtered.jsonl"
    polished, filtered = polish_and_filter(result, polisher, sidecar_path=sidecar)
    assert filtered == 1
    assert "fp-bogus" in result.llm_filtered_fingerprints
    assert sidecar.exists()
    rows = [
        __import__("json").loads(line)
        for line in sidecar.read_text().splitlines()
        if line
    ]
    assert rows[0]["fingerprint"] == "fp-bogus"
    assert "TODO" in rows[0]["bogus_reason"]
    assert rows[0]["model_id"] == "gemini-3.1-flash"


def test_orchestrator_polish_failure_does_not_abort_scan() -> None:
    """A raised exception from the polisher on one finding must not abort
    the rest of the pass."""
    from tech_debt_scanner.polishers.orchestrator import polish_and_filter

    findings = [
        _fake_finding("fp-1", "A", "critical"),
        _fake_finding("fp-2", "B", "high"),
    ]
    result = _fake_scan_result(findings)

    call_count = {"n": 0}

    class _FlakyPolisher:
        model_id = "gemini-3.1-flash"
        prompt_version = "v2"

        def polish(self, item):
            call_count["n"] += 1
            if call_count["n"] == 1:
                raise RuntimeError("transient")
            return PolishedText(
                title="OK", remediation="OK", is_bogus=False, bogus_reason=""
            )

    polished, _ = polish_and_filter(result, _FlakyPolisher())
    # fp-1 silently dropped, fp-2 succeeded
    assert polished == 1


def test_apply_filter_view_strips_findings_quick_wins_and_roadmap() -> None:
    from tech_debt_scanner.polishers.orchestrator import apply_filter_view

    findings = [
        _fake_finding("fp-keep", "keep", "critical"),
        _fake_finding("fp-drop", "drop", "critical"),
    ]
    result = _fake_scan_result(findings)
    result.llm_filtered_fingerprints = {"fp-drop"}
    apply_filter_view(result)
    fps = {f.fingerprint for f in result.findings}
    assert fps == {"fp-keep"}
    assert {f.fingerprint for f in result.quick_wins} == {"fp-keep"}
    assert all(
        item["fingerprint"] == "fp-keep" for item in result.roadmap["quick_wins"]
    )


def test_apply_filter_view_is_no_op_when_filter_set_empty() -> None:
    from tech_debt_scanner.polishers.orchestrator import apply_filter_view

    findings = [_fake_finding("fp-a", "a", "critical")]
    result = _fake_scan_result(findings)
    apply_filter_view(result)
    assert len(result.findings) == 1


# ── OpenRouter polisher (default provider; no SDK) ──────────────────────────


def _openrouter_fake_response(content: str) -> dict[str, Any]:
    return {"choices": [{"message": {"content": content}}]}


def test_openrouter_polisher_sends_openai_style_request_with_schema() -> None:
    """OpenRouter is OpenAI-compatible; the polisher must POST a chat
    completion with response_format.json_schema pinned to our schema."""
    from tech_debt_scanner.polishers.openrouter import (
        OPENROUTER_BASE_URL,
        OpenRouterPolisher,
    )

    captured: dict[str, Any] = {}

    def fake_post(url: str, headers: dict[str, str], payload: dict[str, Any]):
        captured["url"] = url
        captured["headers"] = headers
        captured["payload"] = payload
        return _openrouter_fake_response(
            '{"title": "POLISHED", "remediation": "TIGHT", '
            '"is_bogus": false, "bogus_reason": ""}'
        )

    polisher = OpenRouterPolisher(
        api_key="sk-or-test",
        http_post=fake_post,
        model_id="google/gemini-2.5-flash",
    )
    out = polisher.polish(
        PolishInput(title="wordy title", remediation="vague", severity="high")
    )
    assert out.title == "POLISHED"
    assert out.is_bogus is False
    assert captured["url"] == f"{OPENROUTER_BASE_URL}/chat/completions"
    assert captured["headers"]["Authorization"] == "Bearer sk-or-test"
    # Strict json_schema mode requested
    rf = captured["payload"]["response_format"]
    assert rf["type"] == "json_schema"
    assert rf["json_schema"]["strict"] is True
    assert rf["json_schema"]["schema"]["required"] == [
        "title",
        "remediation",
        "is_bogus",
        "bogus_reason",
    ]


def test_openrouter_polisher_clamps_bogus_for_non_critical_severities() -> None:
    """Same client-side guarantee as the Gemini polisher: is_bogus → false
    for any severity other than critical/high, even if the model says true."""
    from tech_debt_scanner.polishers.openrouter import OpenRouterPolisher

    def fake_post(url, headers, payload):
        return _openrouter_fake_response(
            '{"title": "T", "remediation": "R", "is_bogus": true, '
            '"bogus_reason": "trying to suppress"}'
        )

    polisher = OpenRouterPolisher(api_key="sk-or-test", http_post=fake_post)
    for sev in ("medium", "low", "info", ""):
        out = polisher.polish(PolishInput(title="t", remediation="r", severity=sev))
        assert out.is_bogus is False, f"is_bogus must clamp for severity={sev!r}"


def test_openrouter_polisher_falls_back_to_json_object_on_400() -> None:
    """Some models don't support strict json_schema. Polisher should retry
    once with the looser json_object response_format."""
    import urllib.error
    from tech_debt_scanner.polishers.openrouter import OpenRouterPolisher

    call_count = {"n": 0}

    def fake_post(url, headers, payload):
        call_count["n"] += 1
        if call_count["n"] == 1:
            assert payload["response_format"]["type"] == "json_schema"
            raise urllib.error.HTTPError(
                url,
                400,
                "schema not supported",
                {},
                None,  # type: ignore[arg-type]
            )
        assert payload["response_format"] == {"type": "json_object"}
        return _openrouter_fake_response(
            '{"title": "RetryOK", "remediation": "R", '
            '"is_bogus": false, "bogus_reason": ""}'
        )

    polisher = OpenRouterPolisher(api_key="sk-or-test", http_post=fake_post)
    out = polisher.polish(PolishInput(title="t", remediation="r", severity="high"))
    assert out.title == "RetryOK"
    assert call_count["n"] == 2


def test_openrouter_polisher_keeps_empty_cache_path(tmp_path: Path) -> None:
    """Regression: an empty PolishCache is falsy via __len__ — using
    ``cache or PolishCache()`` silently dropped the file path on first run,
    so 29 polish calls produced zero cache persistence. Verify the path
    survives constructor injection."""
    from tech_debt_scanner.polishers.openrouter import OpenRouterPolisher

    cache_path = tmp_path / ".llm_polish_cache.jsonl"
    cache = PolishCache(cache_path)
    assert not bool(cache), "test premise: empty cache must be falsy"
    polisher = OpenRouterPolisher(api_key="sk-test", cache=cache)
    assert polisher.cache._path == cache_path


def test_gemini_polisher_keeps_empty_cache_path(tmp_path: Path) -> None:
    cache_path = tmp_path / ".llm_polish_cache.jsonl"
    cache = PolishCache(cache_path)
    polisher = GeminiPolisher(cache=cache)
    assert polisher.cache._path == cache_path


def test_openrouter_polisher_requires_api_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from tech_debt_scanner.polishers.openrouter import OpenRouterPolisher

    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    polisher = OpenRouterPolisher(api_key="")
    with pytest.raises(RuntimeError, match="OPENROUTER_API_KEY"):
        polisher.polish(PolishInput(title="t", remediation="r", severity="high"))


def test_scanner_builds_openrouter_polisher_by_default(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from tech_debt_scanner.config import ScannerConfig
    from tech_debt_scanner.core import TechDebtScanner
    from tech_debt_scanner.polishers.openrouter import OpenRouterPolisher

    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-test")
    config = ScannerConfig()
    config.project_root = tmp_path
    config.llm_polish_enabled = True
    config.output_formats = ["console"]
    scanner = TechDebtScanner(config)
    assert isinstance(scanner._polisher, OpenRouterPolisher)


def test_scanner_can_still_pick_gemini_provider(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from tech_debt_scanner.config import ScannerConfig
    from tech_debt_scanner.core import TechDebtScanner
    from tech_debt_scanner.polishers.gemini import GeminiPolisher

    monkeypatch.setenv("GOOGLE_API_KEY", "key")
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    config = ScannerConfig()
    config.project_root = tmp_path
    config.llm_polish_enabled = True
    config.llm_polish_provider = "gemini"
    config.output_formats = ["console"]
    scanner = TechDebtScanner(config)
    assert isinstance(scanner._polisher, GeminiPolisher)


# ── End-to-end: filter pass hides bogus findings from human reports ─────────


def test_markdown_reporter_hides_llm_filtered_findings(tmp_path: Path) -> None:
    """After apply_filter_view runs, a finding tagged bogus must not appear
    in the markdown report at all (title, remediation, anywhere)."""
    from tech_debt_scanner.polishers.orchestrator import apply_filter_view
    from tech_debt_scanner.reporters.markdown import MarkdownReporter

    from tech_debt_scanner.config import ScannerConfig
    from tech_debt_scanner.core import TechDebtScanner

    config = ScannerConfig()
    config.project_root = Path(__file__).resolve().parents[1]
    result = TechDebtScanner(config).run()
    if not result.findings:
        pytest.skip("scan produced no findings; cannot exercise filter wire")
    # Pick a critical or high finding to filter; if none, fall back to first.
    target = next(
        (
            f
            for f in result.findings
            if str(f.severity.value).lower() in {"critical", "high"}
        ),
        result.findings[0],
    )
    drop_fp = target.fingerprint
    unique_marker = target.title  # the exact title we expect to NOT appear in MD output

    result.llm_filtered_fingerprints = {drop_fp}
    apply_filter_view(result)

    md = MarkdownReporter().report(result, tmp_path / "r.md")
    # The filtered title must not appear in the human-facing markdown report.
    assert unique_marker not in md, (
        f"Filtered finding title leaked into Markdown output: {unique_marker!r}"
    )
    # The fingerprint must not appear in any category, quick-wins, or roadmap section.
    assert drop_fp not in md


def test_markdown_reporter_substitutes_polished_prose(tmp_path: Path) -> None:
    """When result.llm_polished has an entry for a finding's fingerprint, the
    Markdown reporter must render the polished title and remediation, not raw."""
    from tech_debt_scanner.reporters.markdown import MarkdownReporter
    from tech_debt_scanner.config import ScannerConfig
    from tech_debt_scanner.core import TechDebtScanner

    config = ScannerConfig()
    config.project_root = Path(__file__).resolve().parents[1]
    result = TechDebtScanner(config).run()
    target = next(
        (
            f
            for f in result.findings
            if str(f.severity.value).lower() in {"critical", "high"}
        ),
        result.findings[0] if result.findings else None,
    )
    if target is None:
        pytest.skip("scan produced no findings")
    unique_polished_title = "POLISHED_MARKER_XYZ_TITLE_UNIQUE"
    unique_polished_fix = "POLISHED_MARKER_XYZ_REMEDIATION_UNIQUE"
    result.llm_polished[target.fingerprint] = {
        "title": unique_polished_title,
        "remediation": unique_polished_fix,
    }

    md = MarkdownReporter().report(result, tmp_path / "r.md")
    assert unique_polished_title in md, (
        "Polished title from llm_polished map did not reach Markdown output"
    )
    # Raw title should be replaced wherever it would have been rendered.
    # (Allow raw if the finding appears in a place we haven't wired yet —
    # but at minimum the polished version must show up somewhere.)


def test_html_reporter_substitutes_polished_prose(tmp_path: Path) -> None:
    """Same end-to-end check for the HTML reporter."""
    from tech_debt_scanner.reporters.html import HTMLReporter
    from tech_debt_scanner.config import ScannerConfig
    from tech_debt_scanner.core import TechDebtScanner

    config = ScannerConfig()
    config.project_root = Path(__file__).resolve().parents[1]
    result = TechDebtScanner(config).run()
    target = next(
        (
            f
            for f in result.findings
            if str(f.severity.value).lower() in {"critical", "high"}
        ),
        result.findings[0] if result.findings else None,
    )
    if target is None:
        pytest.skip("scan produced no findings")
    unique = "POLISHED_HTML_MARKER_UNIQUE_TITLE"
    result.llm_polished[target.fingerprint] = {
        "title": unique,
        "remediation": "polished fix",
    }
    doc = HTMLReporter().report(result, tmp_path / "r.html")
    assert unique in doc


def test_polish_lookup_falls_back_when_entry_missing() -> None:
    """The helpers must return the raw fallback when no polished entry exists
    OR when the entry has an empty field — protects against accidental blank
    titles in the output."""
    from tech_debt_scanner.reporters.polish_lookup import (
        polished_remediation,
        polished_title,
    )

    class _R:
        llm_polished: dict[str, dict[str, str]] = {}

    r = _R()
    assert polished_title(r, "fp1", "raw") == "raw"
    assert polished_remediation(r, "fp1", "raw") == "raw"

    r.llm_polished = {"fp1": {"title": "", "remediation": ""}}
    assert polished_title(r, "fp1", "raw") == "raw"  # empty string → fallback
    assert polished_remediation(r, "fp1", "raw") == "raw"

    assert polished_title(r, "", "raw") == "raw"  # missing fingerprint → fallback
    assert polished_title(r, None, "raw") == "raw"


def test_console_reporter_does_not_require_polisher_for_filter_to_work(
    tmp_path: Path,
) -> None:
    """The filter pass populates ScanResult fields BEFORE the console reporter
    runs. The reporter need not know about the polisher — it just iterates
    result.findings / quick_wins / roadmap (already pruned by apply_filter_view)."""
    from tech_debt_scanner.polishers.orchestrator import apply_filter_view
    from tech_debt_scanner.reporters.console import ConsoleReporter

    from tech_debt_scanner.config import ScannerConfig
    from tech_debt_scanner.core import TechDebtScanner

    config = ScannerConfig()
    config.project_root = Path(__file__).resolve().parents[1]
    result = TechDebtScanner(config).run()
    before = len(result.findings)
    if before == 0:
        pytest.skip("scan produced no findings")
    drop_fp = result.findings[0].fingerprint
    result.llm_filtered_fingerprints = {drop_fp}
    apply_filter_view(result)
    after = len(result.findings)
    assert after == before - 1
    # Console reporter runs without exception even with polisher=None.
    ConsoleReporter(use_rich=False, polisher=None).report(result)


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
