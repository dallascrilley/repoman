"""Tests for baseline comparison behavior — create, diff, empty baseline, prune."""

from __future__ import annotations

import json
from pathlib import Path
from datetime import datetime

import pytest

from tech_debt_scanner.baseline import BaselineManager
from tech_debt_scanner.models import (
    DebtCategory,
    DebtFinding,
    DebtSubcategory,
    Severity,
    compute_fingerprint,
)


# ── Test Helpers ───────────────────────────────────────────────────────

_counter = 0

def _make_finding(
    rule: str = "high-complexity",
    category: DebtCategory = DebtCategory.CODE,
    subcategory: DebtSubcategory = DebtSubcategory.COMPLEXITY,
    severity: Severity = Severity.HIGH,
    title: str = "Test finding",
    file_path: str | None = None,
    symbol: str | None = None,
    **kwargs,
) -> DebtFinding:
    """Create a test DebtFinding with a unique stable fingerprint."""
    global _counter
    _counter += 1

    # Ensure unique fingerprints by using unique file_path/symbol
    fp = file_path or f"src/test_{_counter}.py"
    sym = symbol or f"func_{_counter}"

    f = DebtFinding(
        id=f"test-{_counter:04d}",
        category=category,
        subcategory=subcategory,
        severity=severity,
        title=title,
        description="Test description",
        file_path=fp,
        rule=rule,
        **kwargs,
    )
    f.fingerprint = compute_fingerprint(
        scanner="test_scanner",
        rule=rule,
        subcategory=subcategory.value,
        file_path=fp,
        symbol=sym,
    )
    return f


# ── Create ─────────────────────────────────────────────────────────────

def test_create_baseline(tmp_path: Path):
    """Creating a baseline writes a valid JSON file with findings."""
    mgr = BaselineManager(tmp_path)
    findings = [
        _make_finding(title="Finding A", file_path="src/a.py", symbol="func_a"),
        _make_finding(title="Finding B", file_path="src/b.py", symbol="func_b"),
    ]

    baseline = mgr.create(findings, "test-project")

    assert mgr.exists
    assert baseline.total_accepted == 2

    # Verify JSON structure
    data = json.loads((tmp_path / ".tds-baseline.json").read_text())
    assert data["format"] == "tds-baseline"
    assert data["project_name"] == "test-project"
    assert data["stats"]["total_accepted"] == 2
    assert len(data["findings"]) == 2


def test_create_baseline_empty(tmp_path: Path):
    """Creating a baseline with no findings is valid."""
    mgr = BaselineManager(tmp_path)
    baseline = mgr.create([], "empty-project")
    assert baseline.total_accepted == 0
    assert mgr.exists


# ── Load ───────────────────────────────────────────────────────────────

def test_load_nonexistent(tmp_path: Path):
    """Loading a non-existent baseline returns None."""
    mgr = BaselineManager(tmp_path)
    assert mgr.load() is None


def test_load_preserves_entries(tmp_path: Path):
    """Loading a baseline preserves all entry data."""
    mgr = BaselineManager(tmp_path)
    findings = [_make_finding(title="Test", file_path="src/x.py", symbol="func_x")]
    mgr.create(findings, "test")

    loaded = mgr.load()
    assert loaded is not None
    assert loaded.total_accepted == 1
    entry = list(loaded.findings.values())[0]
    assert entry.rule == "high-complexity"
    assert entry.severity == "high"


# ── Diff ───────────────────────────────────────────────────────────────

def test_diff_no_baseline(tmp_path: Path):
    """Diff with no baseline returns all findings as new."""
    mgr = BaselineManager(tmp_path)
    findings = [_make_finding(title="A"), _make_finding(title="B")]

    diff = mgr.diff(findings)

    assert diff.new_count == 2
    assert len(diff.resolved_findings) == 0
    assert len(diff.matched_findings) == 0


def test_diff_all_matched(tmp_path: Path):
    """Diff with identical findings returns zero new."""
    mgr = BaselineManager(tmp_path)
    # Use explicit identity to ensure same fingerprints
    findings = [
        _make_finding(title="A", file_path="src/a.py", symbol="func_a"),
        _make_finding(title="B", file_path="src/b.py", symbol="func_b"),
    ]
    mgr.create(findings, "test")

    # Recreate with same identity params
    same = [
        _make_finding(title="A", file_path="src/a.py", symbol="func_a"),
        _make_finding(title="B", file_path="src/b.py", symbol="func_b"),
    ]

    diff = mgr.diff(same)

    assert diff.new_count == 0
    assert len(diff.resolved_findings) == 0
    assert len(diff.matched_findings) == 2


def test_diff_some_new(tmp_path: Path):
    """Diff detects new findings not in baseline."""
    mgr = BaselineManager(tmp_path)
    original = [_make_finding(title="A", file_path="src/a.py", symbol="func_a")]
    mgr.create(original, "test")

    scan = [
        _make_finding(title="A", file_path="src/a.py", symbol="func_a"),  # matched
        _make_finding(title="B", file_path="src/b.py", symbol="func_b"),  # new
        _make_finding(title="C", file_path="src/c.py", symbol="func_c"),  # new
    ]

    diff = mgr.diff(scan)

    assert diff.new_count == 2
    assert len(diff.resolved_findings) == 0
    assert len(diff.matched_findings) == 1


def test_diff_resolved_findings(tmp_path: Path):
    """Diff detects findings that were in baseline but absent from scan."""
    mgr = BaselineManager(tmp_path)
    findings = [
        _make_finding(title="A", file_path="src/a.py", symbol="func_a"),
        _make_finding(title="B", file_path="src/b.py", symbol="func_b"),
        _make_finding(title="C", file_path="src/c.py", symbol="func_c"),
    ]
    mgr.create(findings, "test")

    # Scan only has A — B and C are resolved
    scan = [_make_finding(title="A", file_path="src/a.py", symbol="func_a")]

    diff = mgr.diff(scan)

    assert diff.new_count == 0
    assert len(diff.resolved_findings) == 2
    assert len(diff.matched_findings) == 1


def test_diff_mixed_scenario(tmp_path: Path):
    """Complex scenario: new + matched + resolved."""
    mgr = BaselineManager(tmp_path)
    original = [
        _make_finding(title="A", file_path="src/a.py", symbol="func_a"),
        _make_finding(title="B", file_path="src/b.py", symbol="func_b"),
        _make_finding(title="C", file_path="src/c.py", symbol="func_c"),
    ]
    mgr.create(original, "test")

    # Scan: B (matched), D (new), E (new). A and C resolved.
    scan = [
        _make_finding(title="B", file_path="src/b.py", symbol="func_b"),
        _make_finding(title="D", file_path="src/d.py", symbol="func_d"),
        _make_finding(title="E", file_path="src/e.py", symbol="func_e"),
    ]

    diff = mgr.diff(scan)

    assert diff.new_count == 2
    assert len(diff.resolved_findings) == 2
    assert len(diff.matched_findings) == 1


def test_diff_version_changed(tmp_path: Path):
    """When scanner version changes, matched entries are flagged."""
    mgr = BaselineManager(tmp_path)
    findings = [_make_finding(title="A")]
    mgr.create(findings, "test", scanner_version="1.0.0")

    # Same scan, newer scanner version
    diff = mgr.diff(findings, scanner_version="2.0.0")

    assert diff.new_count == 0
    assert len(diff.version_changed_entries) == 1


# ── Update ─────────────────────────────────────────────────────────────

def test_update_adds_new_findings(tmp_path: Path):
    """Update preserves existing entries and adds new ones."""
    mgr = BaselineManager(tmp_path)
    mgr.create([_make_finding(title="A", file_path="src/a.py", symbol="func_a")], "test")

    scan = [
        _make_finding(title="A", file_path="src/a.py", symbol="func_a"),  # existing
        _make_finding(title="B", file_path="src/b.py", symbol="func_b"),  # new
    ]
    baseline = mgr.update(scan)

    assert baseline.total_accepted == 2


def test_update_creates_if_missing(tmp_path: Path):
    """Update creates a baseline if one doesn't exist."""
    mgr = BaselineManager(tmp_path)
    findings = [_make_finding(title="A")]

    baseline = mgr.update(findings)

    assert baseline.total_accepted == 1
    assert mgr.exists


# ── Prune ──────────────────────────────────────────────────────────────

def test_prune_removes_stale(tmp_path: Path):
    """Prune removes entries no longer in scanned findings."""
    mgr = BaselineManager(tmp_path)
    findings = [
        _make_finding(title="A", file_path="src/a.py", symbol="func_a"),
        _make_finding(title="B", file_path="src/b.py", symbol="func_b"),
        _make_finding(title="C", file_path="src/c.py", symbol="func_c"),
    ]
    mgr.create(findings, "test")

    # Only A and B remain
    kept_fps = {
        _make_finding(title="A", file_path="src/a.py", symbol="func_a").fingerprint,
        _make_finding(title="B", file_path="src/b.py", symbol="func_b").fingerprint,
    }
    pruned = mgr.prune(kept_fps)

    assert pruned == 1
    baseline = mgr.load()
    assert baseline is not None
    assert baseline.total_accepted == 2


def test_prune_nothing_if_all_present(tmp_path: Path):
    """Prune removes nothing when all findings are still present."""
    mgr = BaselineManager(tmp_path)
    findings = [
        _make_finding(title="A", file_path="src/a.py", symbol="func_a"),
        _make_finding(title="B", file_path="src/b.py", symbol="func_b"),
    ]
    mgr.create(findings, "test")

    scanned_fps = {f.fingerprint for f in findings}
    pruned = mgr.prune(scanned_fps)

    assert pruned == 0
    assert mgr.load().total_accepted == 2  # type: ignore[union-attr]


# ── Edge Cases ─────────────────────────────────────────────────────────

def test_different_fingerprints_for_different_symbols():
    """Findings with different symbols produce different fingerprints."""
    a = _make_finding(title="A", symbol="func_a")
    b = _make_finding(title="A", symbol="func_b")

    assert a.fingerprint != b.fingerprint


def test_same_fingerprints_for_same_identity():
    """Identical finding parameters produce the same fingerprint."""
    # Reset counter for deterministic test
    global _counter
    _counter = 100
    a = _make_finding(title="A", file_path="src/a.py", symbol="func_a")
    _counter = 100
    b = _make_finding(title="A", file_path="src/a.py", symbol="func_a")

    # Fingerprints should differ due to counter but the computed fingerprint
    # from the path/symbol should match (since counter affects auto path, not explicit)
    assert a.fingerprint == b.fingerprint


def test_prune_no_baseline(tmp_path: Path):
    """Pruning when no baseline exists returns 0."""
    mgr = BaselineManager(tmp_path)
    pruned = mgr.prune({"v1:test:rule:cat:abcdef01:12345678"})
    assert pruned == 0
