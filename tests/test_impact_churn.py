"""Impact analyzer — git churn vs heuristic cost basis (td-85fc6e)."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

from tech_debt_scanner.analyzers.impact import ImpactAnalyzer
from tech_debt_scanner.config import ScannerConfig
from tech_debt_scanner.models import (
    DebtCategory,
    DebtFinding,
    DebtSubcategory,
    ScanResult,
    Severity,
)


def _cfg(**overrides: object) -> ScannerConfig:
    cfg = ScannerConfig.default()
    for key, val in overrides.items():
        setattr(cfg, key, val)
    return cfg


def _finding(
    *,
    file_path: str | None = "src/a.py",
    metrics: dict | None = None,
) -> DebtFinding:
    return DebtFinding(
        id="f-churn-1",
        category=DebtCategory.CODE,
        subcategory=DebtSubcategory.COMPLEXITY,
        severity=Severity.HIGH,
        title="Test finding",
        description="D",
        file_path=file_path,
        effort_hours=4.0,
        annual_cost=0.0,
        rule="test-rule",
        metrics=dict(metrics or {}),
    )


def test_calculate_impact_churn_evidence_when_sufficient() -> None:
    ia = ImpactAnalyzer(_cfg())
    f = _finding()
    churn = {
        "commits_in_window": 8,
        "history_sufficient": True,
        "commits_per_month": 3.0,
        "avg_days_between_commits": 12.0,
        "window_months": 12,
    }
    ia._calculate_impact(f, churn)
    assert f.cost_basis == "churn_evidence"
    assert f.metrics.get("churn") == churn
    assert any("Git churn (cost evidence):" in e for e in f.evidence)
    assert f.annual_cost > 0
    assert f.estimated_annual_cost == f.annual_cost


def test_calculate_impact_heuristic_when_churn_not_sufficient() -> None:
    ia = ImpactAnalyzer(_cfg())
    f = _finding()
    churn = {
        "commits_in_window": 2,
        "history_sufficient": False,
        "commits_per_month": 0.5,
        "window_months": 12,
    }
    ia._calculate_impact(f, churn)
    assert f.cost_basis == "severity_heuristic"
    assert any("low_confidence" in e for e in f.evidence)
    assert f.metrics.get("churn") == churn


def test_calculate_impact_manual_hours_override() -> None:
    ia = ImpactAnalyzer(_cfg())
    f = _finding(metrics={"estimated_waste_hours_per_month": 6.0})
    churn = {
        "commits_in_window": 99,
        "history_sufficient": True,
    }
    ia._calculate_impact(f, churn)
    assert f.cost_basis == "manual_estimate"
    assert not any("Git churn (cost evidence):" in e for e in f.evidence)


def test_build_churn_index_empty_in_precommit() -> None:
    cfg = _cfg()
    cfg.precommit_mode = True
    ia = ImpactAnalyzer(cfg)
    findings = [_finding()]
    assert ia._build_churn_index(findings) == {}


def test_analyze_calls_git_churn_when_not_precommit(tmp_path: Path) -> None:
    cfg = _cfg()
    cfg.project_root = tmp_path
    cfg.precommit_mode = False
    ia = ImpactAnalyzer(cfg)
    f = _finding(file_path=str(tmp_path / "src" / "x.py"))
    (tmp_path / "src").mkdir(parents=True)
    (tmp_path / "src" / "x.py").write_text("# x\n", encoding="utf-8")

    fake_churn = {
        "commits_in_window": 3,
        "history_sufficient": True,
        "commits_per_month": 1.0,
        "avg_days_between_commits": 20.0,
        "window_months": 12,
    }
    with patch(
        "tech_debt_scanner.utils.git_utils.GitAnalyzer",
        autospec=True,
    ) as MockGA:
        inst = MockGA.return_value
        inst.available = True
        inst.get_file_churn.return_value = fake_churn
        result = ScanResult(project_name="p", findings=[f])
        result.total_files_scanned = 1
        ia.analyze(result)

    inst.get_file_churn.assert_called_once()
    assert result.findings[0].cost_basis == "churn_evidence"


def test_analyze_skips_git_when_unavailable(tmp_path: Path) -> None:
    cfg = _cfg()
    cfg.project_root = tmp_path
    cfg.precommit_mode = False
    ia = ImpactAnalyzer(cfg)
    f = _finding(file_path=str(tmp_path / "a.py"))
    (tmp_path / "a.py").write_text("x=1\n", encoding="utf-8")

    with patch(
        "tech_debt_scanner.utils.git_utils.GitAnalyzer",
        autospec=True,
    ) as MockGA:
        inst = MockGA.return_value
        inst.available = False
        result = ScanResult(project_name="p", findings=[f])
        result.total_files_scanned = 1
        ia.analyze(result)

    inst.get_file_churn.assert_not_called()
    assert result.findings[0].cost_basis == "severity_heuristic"
