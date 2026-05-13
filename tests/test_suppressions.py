"""Tests for suppression lifecycle — file-based, inline, expiry, and re-emergence."""

from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path

from tech_debt_scanner.config import ScannerConfig
from tech_debt_scanner.models import (
    DebtCategory,
    DebtFinding,
    DebtSubcategory,
    Severity,
)
from tech_debt_scanner.suppressions import SuppressionManager


# ── Helpers ────────────────────────────────────────────────────────────


def _cfg(**kwargs) -> ScannerConfig:
    cfg = ScannerConfig.default()
    cfg.project_root = Path.cwd()
    for k, v in kwargs.items():
        setattr(cfg, k, v)
    return cfg


def _fake_finding(
    file_path: str | None = "src/main.py",
    line_start: int = 10,
    fingerprint: str = "v1:code_debt:high-complexity:complexity:a1b2c3d4:e5f6a7b8",
) -> DebtFinding:
    return DebtFinding(
        id="f-1",
        category=DebtCategory.CODE,
        subcategory=DebtSubcategory.COMPLEXITY,
        severity=Severity.HIGH,
        title="High complexity",
        description="Test",
        file_path=file_path,
        line_start=line_start,
        rule="high-complexity",
        fingerprint=fingerprint,
    )


# ── File I/O ───────────────────────────────────────────────────────────


def test_load_empty_file(tmp_path: Path):
    """Loading a non-existent file returns empty dict."""
    cfg = _cfg()
    mgr = SuppressionManager(tmp_path, cfg)
    assert mgr.load() == {}


def test_save_and_load_roundtrip(tmp_path: Path):
    """Saved suppressions can be loaded back."""
    cfg = _cfg()
    mgr = SuppressionManager(tmp_path, cfg)
    mgr.add("fp-1", reason="legacy", owner="alice")
    loaded = mgr.load()
    assert "fp-1" in loaded
    assert loaded["fp-1"].reason == "legacy"
    assert loaded["fp-1"].owner == "alice"


def test_remove_existing(tmp_path: Path):
    """Removing an existing suppression returns True."""
    cfg = _cfg()
    mgr = SuppressionManager(tmp_path, cfg)
    mgr.add("fp-1")
    assert mgr.remove("fp-1") is True
    assert mgr.load() == {}


def test_remove_missing(tmp_path: Path):
    """Removing a missing suppression returns False."""
    cfg = _cfg()
    mgr = SuppressionManager(tmp_path, cfg)
    assert mgr.remove("fp-1") is False


# ── Expiry logic ───────────────────────────────────────────────────────


def test_expired_suppression_reemerges():
    """An expired suppression does NOT suppress the finding."""
    yesterday = (datetime.now() - timedelta(days=1)).isoformat()
    # Create entry directly
    from tech_debt_scanner.models import SuppressionEntry

    sup = SuppressionEntry(
        fingerprint="fp-1",
        reason="old",
        expiry=yesterday,
    )
    assert sup.is_expired is True


def test_active_suppression_blocks():
    """A non-expired suppression DOES suppress the finding."""
    tomorrow = (datetime.now() + timedelta(days=1)).isoformat()
    from tech_debt_scanner.models import SuppressionEntry

    sup = SuppressionEntry(
        fingerprint="fp-1",
        reason="valid",
        expiry=tomorrow,
    )
    assert sup.is_expired is False


# ── Apply to findings ──────────────────────────────────────────────────


def test_omits_suppressed_findings(tmp_path: Path):
    """Omit mode removes suppressed findings from results."""
    cfg = _cfg(suppressions_behavior="omit")
    mgr = SuppressionManager(tmp_path, cfg)
    mgr.add("fp-1", reason="known issue")

    finding = _fake_finding(fingerprint="fp-1")
    active, result = mgr.apply([finding], [])

    assert len(active) == 0
    assert result.total_suppressed == 1


def test_downgrade_suppressed_findings(tmp_path: Path):
    """Downgrade mode keeps findings but lowers confidence."""
    cfg = _cfg(suppressions_behavior="downgrade")
    mgr = SuppressionManager(tmp_path, cfg)
    mgr.add("fp-1", reason="known issue")

    finding = _fake_finding(fingerprint="fp-1")
    assert finding.confidence == 1.0
    active, result = mgr.apply([finding], [])

    assert len(active) == 1
    assert active[0].confidence == 0.3
    assert result.total_suppressed == 1


def test_expired_suppression_reappears(tmp_path: Path):
    """Expired suppressions let findings through."""
    cfg = _cfg(suppressions_behavior="omit")
    mgr = SuppressionManager(tmp_path, cfg)
    yesterday = (datetime.now() - timedelta(days=1)).isoformat()
    mgr.add("fp-1", reason="old", expiry=yesterday)

    finding = _fake_finding(fingerprint="fp-1")
    active, result = mgr.apply([finding], [])

    assert len(active) == 1
    assert len(result.expired) == 1


def test_non_suppressed_findings_passthrough(tmp_path: Path):
    """Findings without suppressions are untouched."""
    cfg = _cfg()
    mgr = SuppressionManager(tmp_path, cfg)

    finding = _fake_finding(fingerprint="fp-unsuppressed")
    active, result = mgr.apply([finding], [])

    assert len(active) == 1
    assert result.total_suppressed == 0


# ── Inline parsing ─────────────────────────────────────────────────────


def test_parse_inline_python_comment(tmp_path: Path):
    """Detects # tds-suppress: reason in Python files."""
    py_file = tmp_path / "src" / "main.py"
    py_file.parent.mkdir(parents=True)
    py_file.write_text("def foo():  # tds-suppress: legacy code\n    pass\n")

    cfg = _cfg(project_root=tmp_path)
    mgr = SuppressionManager(tmp_path, cfg)
    inline = mgr.parse_inline_suppressions([py_file])

    assert "src/main.py:1" in inline
    assert inline["src/main.py:1"] == "legacy code"


def test_parse_inline_js_comment(tmp_path: Path):
    """Detects // tds-suppress: reason in JS files."""
    js_file = tmp_path / "app.js"
    js_file.write_text("const x = 1; // tds-suppress: known issue\n")

    cfg = _cfg(project_root=tmp_path)
    mgr = SuppressionManager(tmp_path, cfg)
    inline = mgr.parse_inline_suppressions([js_file])

    assert "app.js:1" in inline
    assert inline["app.js:1"] == "known issue"


def test_inline_suppression_matches_finding(tmp_path: Path):
    """An inline comment on a finding's line suppresses it."""
    py_file = tmp_path / "src" / "main.py"
    py_file.parent.mkdir(parents=True)
    py_file.write_text("def foo():  # tds-suppress: legacy\n    pass\n")

    cfg = _cfg(project_root=tmp_path, suppressions_behavior="omit")
    mgr = SuppressionManager(tmp_path, cfg)

    finding = _fake_finding(file_path="src/main.py", line_start=1, fingerprint="fp-1")
    active, result = mgr.apply([finding], [py_file])

    assert len(active) == 0
    assert result.total_suppressed == 1
    assert "fp-1" in result.inline_matches


# ── Stats ──────────────────────────────────────────────────────────────


def test_stats_reflect_contents(tmp_path: Path):
    """Stats return correct counts."""
    cfg = _cfg()
    mgr = SuppressionManager(tmp_path, cfg)
    mgr.add("fp-1")
    mgr.add("fp-2")

    stats = mgr.stats()
    assert stats["total"] == 2
    assert stats["expired"] == 0
    assert stats["stale"] == 0


def test_stats_detects_stale(tmp_path: Path):
    """Stats detect suppressions not seen in >90 days."""
    cfg = _cfg()
    mgr = SuppressionManager(tmp_path, cfg)
    old = (datetime.now() - timedelta(days=100)).isoformat()
    mgr.add("fp-1")
    # Manually backdate last_seen
    entries = mgr.load()
    entries["fp-1"].last_seen = old
    mgr.save(entries)

    stats = mgr.stats()
    assert stats["stale"] == 1
