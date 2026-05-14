"""Tests for impact.test_path_weighting (td-490976)."""

from __future__ import annotations

import math
from pathlib import Path

from tech_debt_scanner.analyzers.impact import (
    ImpactAnalyzer,
    effective_severity_gate_counts,
    normalize_test_path_weighting_mode,
    scope_score_multiplier,
)
from tech_debt_scanner.config import ScannerConfig, PathScopeWeightingConfig
from tech_debt_scanner.core import TechDebtScanner
from tech_debt_scanner.models import (
    DebtCategory,
    DebtFinding,
    DebtSubcategory,
    ScanResult,
    Severity,
)


def _finding(
    fid: str,
    severity: Severity,
    scope: str | None,
    confidence: float = 1.0,
) -> DebtFinding:
    return DebtFinding(
        id=fid,
        category=DebtCategory.CODE,
        subcategory=DebtSubcategory.COMPLEXITY,
        severity=severity,
        title="t",
        description="d",
        confidence=confidence,
        complexity_scope=scope,
    )


def _result(findings: list[DebtFinding], lines: int = 1024) -> ScanResult:
    r = ScanResult(project_name="p", findings=findings, total_lines_scanned=lines)
    r.total_files_scanned = 1 if findings else 0
    return r


def test_normalize_unknown_mode_falls_back_to_default() -> None:
    assert normalize_test_path_weighting_mode("nosuch") == "default"
    assert normalize_test_path_weighting_mode(None) == "default"
    assert normalize_test_path_weighting_mode(" Lenient ") == "lenient"


def test_score_multiplier_only_applies_to_test_scope() -> None:
    assert scope_score_multiplier("test", "lenient") == 0.5
    assert scope_score_multiplier("test", "strict") == 1.25
    assert scope_score_multiplier("test", "default") == 1.0
    assert scope_score_multiplier("production", "lenient") == 1.0
    assert scope_score_multiplier(None, "lenient") == 1.0


def test_lenient_reduces_score_vs_default_for_test_only() -> None:
    lines = 1024
    size_factor = max(math.log(lines, 2), 1.0)
    cfg_default = ScannerConfig.default()
    cfg_lenient = ScannerConfig.default()
    cfg_lenient.impact.test_path_weighting = PathScopeWeightingConfig(mode="lenient")

    r_def = _result([_finding("1", Severity.CRITICAL, "test")], lines)
    ImpactAnalyzer(cfg_default).analyze(r_def)

    r_len = _result([_finding("1", Severity.CRITICAL, "test")], lines)
    ImpactAnalyzer(cfg_lenient).analyze(r_len)

    assert r_def.score.total == 1000 - int(100 / size_factor)
    assert r_len.score.total == 1000 - int(50 / size_factor)
    assert r_len.score.total > r_def.score.total


def test_strict_increases_deduction_for_test_scope() -> None:
    lines = 1024
    size_factor = max(math.log(lines, 2), 1.0)
    cfg = ScannerConfig.default()
    cfg.impact.test_path_weighting = PathScopeWeightingConfig(mode="strict")
    r = _result([_finding("1", Severity.HIGH, "test")], lines)
    ImpactAnalyzer(cfg).analyze(r)
    # HIGH weight 50 * 1.25 = 62 (rounded)
    assert r.score.total == 1000 - int(round(50 * 1.25) / size_factor)


def test_effective_gate_counts_lenient_excludes_test_critical() -> None:
    findings = [
        _finding("a", Severity.CRITICAL, "test"),
        _finding("b", Severity.CRITICAL, "production"),
        _finding("c", Severity.HIGH, "test"),
        _finding("d", Severity.HIGH, "production"),
    ]
    crit, high = effective_severity_gate_counts(findings, "lenient")
    assert crit == 1
    assert high == 1


def test_effective_gate_counts_default_includes_all() -> None:
    findings = [
        _finding("a", Severity.CRITICAL, "test"),
        _finding("b", Severity.CRITICAL, "production"),
    ]
    crit, _ = effective_severity_gate_counts(findings, "default")
    assert crit == 2


def test_check_gates_uses_effective_counts(tmp_path: Path) -> None:
    cfg = ScannerConfig.default()
    cfg.project_root = tmp_path
    cfg.gates.max_critical_items = 1
    cfg.impact.test_path_weighting = PathScopeWeightingConfig(mode="lenient")
    scanner = TechDebtScanner(cfg)
    result = _result(
        [
            _finding("a", Severity.CRITICAL, "test"),
            _finding("b", Severity.CRITICAL, "production"),
        ]
    )
    # Raw critical_count is 2; effective for gates is 1 → pass max_critical 1
    assert result.critical_count == 2
    passed, failures = scanner.check_gates(result)
    assert passed
    assert failures == []


def test_debt_score_critical_items_lenient_excludes_test() -> None:
    cfg = ScannerConfig.default()
    cfg.impact.test_path_weighting = PathScopeWeightingConfig(mode="lenient")
    findings = [_finding(str(i), Severity.CRITICAL, "test") for i in range(6)]
    r = _result(findings)
    ImpactAnalyzer(cfg).analyze(r)
    assert r.score.critical_items == 0


def test_yaml_merges_test_path_weighting(tmp_path: Path) -> None:
    y = tmp_path / "c.yaml"
    y.write_text(
        "impact:\n  test_path_weighting:\n    mode: strict\n",
        encoding="utf-8",
    )
    cfg = ScannerConfig.from_yaml(y)
    assert cfg.impact.test_path_weighting.mode == "strict"
