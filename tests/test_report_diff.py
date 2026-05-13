"""Tests for report diff command — new, resolved, worsened, improved, unchanged."""

from __future__ import annotations

import json
from pathlib import Path


from tech_debt_scanner.report_differ import ReportDiffer


# ── Test Helpers ───────────────────────────────────────────────────────


def _report(findings: list[dict]) -> dict:
    """Create a minimal report dict with given findings."""
    return {
        "scan_timestamp": "2026-05-07T12:00:00",
        "project_name": "test-project",
        "findings": findings,
    }


def _f(
    fingerprint: str,
    severity: str = "high",
    title: str = "Test finding",
    impact_score: float = 15.0,
) -> dict:
    """Create a minimal finding dict."""
    return {
        "fingerprint": fingerprint,
        "severity": severity,
        "title": title,
        "impact_score": impact_score,
        "category": "code",
        "subcategory": "complexity",
        "rule": "high-complexity",
    }


# ── New / Resolved ─────────────────────────────────────────────────────


def test_new_findings():
    """Fingerprints only in report B are classified as new."""
    differ = ReportDiffer()
    a = _report([_f("fp-1"), _f("fp-2")])
    b = _report([_f("fp-1"), _f("fp-2"), _f("fp-3"), _f("fp-4")])

    result = differ.diff(a, b)

    assert len(result.new_findings) == 2
    assert len(result.resolved_findings) == 0
    assert result.new_findings[0]["fingerprint"] in ("fp-3", "fp-4")


def test_resolved_findings():
    """Fingerprints only in report A are classified as resolved."""
    differ = ReportDiffer()
    a = _report([_f("fp-1"), _f("fp-2"), _f("fp-3")])
    b = _report([_f("fp-1")])

    result = differ.diff(a, b)

    assert len(result.new_findings) == 0
    assert len(result.resolved_findings) == 2
    assert result.resolved_findings[0]["fingerprint"] in ("fp-2", "fp-3")


# ── Worsened ───────────────────────────────────────────────────────────


def test_worsened_by_severity():
    """Higher severity in report B is classified as worsened."""
    differ = ReportDiffer()
    a = _report([_f("fp-1", severity="medium")])
    b = _report([_f("fp-1", severity="high")])

    result = differ.diff(a, b)

    assert len(result.worsened_findings) == 1
    assert len(result.improved_findings) == 0
    assert len(result.unchanged_findings) == 0


def test_worsened_by_impact():
    """Impact score increase >20% is classified as worsened."""
    differ = ReportDiffer()
    a = _report([_f("fp-1", severity="high", impact_score=10.0)])
    b = _report([_f("fp-1", severity="high", impact_score=15.0)])  # 50% increase

    result = differ.diff(a, b)

    assert len(result.worsened_findings) == 1


def test_not_worsened_by_small_impact():
    """Impact score increase <=20% is NOT classified as worsened."""
    differ = ReportDiffer()
    a = _report([_f("fp-1", severity="high", impact_score=10.0)])
    b = _report([_f("fp-1", severity="high", impact_score=11.5)])  # 15% increase

    result = differ.diff(a, b)

    assert len(result.worsened_findings) == 0
    assert len(result.unchanged_findings) == 1


# ── Improved ───────────────────────────────────────────────────────────


def test_improved_by_severity():
    """Lower severity in report B is classified as improved."""
    differ = ReportDiffer()
    a = _report([_f("fp-1", severity="critical")])
    b = _report([_f("fp-1", severity="high")])

    result = differ.diff(a, b)

    assert len(result.improved_findings) == 1
    assert len(result.worsened_findings) == 0


def test_improved_by_impact():
    """Impact score decrease >20% is classified as improved."""
    differ = ReportDiffer()
    a = _report([_f("fp-1", severity="high", impact_score=20.0)])
    b = _report([_f("fp-1", severity="high", impact_score=12.0)])  # 40% decrease

    result = differ.diff(a, b)

    assert len(result.improved_findings) == 1


# ── Unchanged ──────────────────────────────────────────────────────────


def test_unchanged():
    """Same severity and similar impact score is classified as unchanged."""
    differ = ReportDiffer()
    a = _report([_f("fp-1", severity="high", impact_score=10.0)])
    b = _report([_f("fp-1", severity="high", impact_score=10.0)])

    result = differ.diff(a, b)

    assert len(result.unchanged_findings) == 1
    assert len(result.worsened_findings) == 0
    assert len(result.improved_findings) == 0


# ── Mixed Scenario ─────────────────────────────────────────────────────


def test_mixed_scenario():
    """All categories in one diff."""
    differ = ReportDiffer()
    a = _report(
        [
            _f("fp-1", severity="medium"),  # → improved (now low)
            _f("fp-2", severity="high"),  # → unchanged
            _f("fp-3", severity="low"),  # → resolved (gone)
            _f("fp-4", severity="high", impact_score=10.0),  # → worsened (impact up)
        ]
    )
    b = _report(
        [
            _f("fp-1", severity="low"),  # improved
            _f("fp-2", severity="high"),  # unchanged
            _f("fp-5", severity="critical"),  # new
            _f("fp-4", severity="high", impact_score=15.0),  # worsened
        ]
    )

    result = differ.diff(a, b)

    assert len(result.new_findings) == 1  # fp-5
    assert len(result.resolved_findings) == 1  # fp-3
    assert len(result.worsened_findings) == 1  # fp-4
    assert len(result.improved_findings) == 1  # fp-1
    assert len(result.unchanged_findings) == 1  # fp-2
    assert result.total_changes == 4  # new + resolved + worsened + improved


# ── Edge Cases ─────────────────────────────────────────────────────────


def test_empty_reports():
    """Diffing two empty reports produces no changes."""
    differ = ReportDiffer()
    result = differ.diff(_report([]), _report([]))
    assert result.total_changes == 0


def test_findings_without_fingerprints():
    """Findings without fingerprints are ignored."""
    differ = ReportDiffer()
    a = _report(
        [
            {"severity": "high", "title": "No fingerprint"},
            _f("fp-1"),
        ]
    )
    b = _report(
        [
            {"severity": "high", "title": "No fingerprint"},
            _f("fp-2"),
        ]
    )

    result = differ.diff(a, b)

    # Only fingerprint-bearing findings are compared
    assert len(result.new_findings) == 1  # fp-2
    assert len(result.resolved_findings) == 1  # fp-1


def test_file_diff(tmp_path: Path):
    """End-to-end: create two JSON files and diff them."""
    differ = ReportDiffer()

    report_a = tmp_path / "report_a.json"
    report_b = tmp_path / "report_b.json"

    a = _report([_f("fp-1", severity="high")])
    b = _report([_f("fp-1", severity="critical"), _f("fp-2", severity="medium")])

    report_a.write_text(json.dumps(a))
    report_b.write_text(json.dumps(b))

    result = differ.diff_files(str(report_a), str(report_b))

    assert len(result.worsened_findings) == 1  # fp-1 worsened
    assert len(result.new_findings) == 1  # fp-2 new
    assert result.report_a_project == "test-project"
