"""Markdown reporter surfaces cost_basis (td-85fc6e)."""

from __future__ import annotations

from tech_debt_scanner.models import (
    DebtCategory,
    DebtFinding,
    DebtSubcategory,
    ScanResult,
    Severity,
)
from tech_debt_scanner.reporters.markdown import MarkdownReporter


def _finding(
    fid: str,
    *,
    cost_basis: str,
    annual_cost: float = 1000.0,
    impact: float = 5.0,
    roi: float = 3.0,
    effort: float = 2.0,
) -> DebtFinding:
    return DebtFinding(
        id=fid,
        category=DebtCategory.CODE,
        subcategory=DebtSubcategory.COMPLEXITY,
        severity=Severity.HIGH,
        title=f"Finding {fid}",
        description="Desc",
        file_path="src/x.py",
        rule="r1",
        fingerprint="v1:code_debt:r1:complexity:abcd1234:",
        impact_score=impact,
        annual_cost=annual_cost,
        estimated_annual_cost=annual_cost,
        cost_basis=cost_basis,
        roi_months=roi,
        effort_hours=effort,
    )


def test_markdown_executive_summary_cost_basis_mix() -> None:
    f_churn = _finding("a", cost_basis="churn_evidence", annual_cost=5000.0)
    f_heur = _finding("b", cost_basis="severity_heuristic", annual_cost=500.0)
    result = ScanResult(
        project_name="p",
        findings=[f_churn, f_heur],
    )
    md = MarkdownReporter().report(result)
    assert "| **Cost basis mix** |" in md
    assert "Git churn (evidence): 1" in md
    assert "Severity heuristic: 1" in md


def test_markdown_quick_wins_table_includes_cost_basis_column() -> None:
    qw = _finding(
        "q1",
        cost_basis="manual_estimate",
        annual_cost=2000.0,
        impact=9.0,
        roi=1.0,
        effort=1.0,
    )
    result = ScanResult(project_name="p", findings=[qw], quick_wins=[qw])
    md = MarkdownReporter().report(result)
    assert "| Cost basis |" in md
    assert "`manual_estimate`" in md


def test_markdown_roadmap_shows_cost_basis_per_item() -> None:
    result = ScanResult(
        project_name="p",
        findings=[],
        roadmap={
            "quick_wins": [
                {
                    "title": "T1",
                    "severity": "high",
                    "effort_hours": 4.0,
                    "roi_months": 2.0,
                    "annual_cost": 3000.0,
                    "remediation": "Do thing",
                    "cost_basis": "churn_evidence",
                }
            ],
            "short_term": [],
            "long_term": [],
        },
    )
    md = MarkdownReporter().report(result)
    assert "Basis: `churn_evidence`" in md


def test_markdown_finding_detail_inlines_cost_basis() -> None:
    f = _finding("d1", cost_basis="severity_heuristic", annual_cost=750.0)
    result = ScanResult(project_name="p", findings=[f])
    md = MarkdownReporter().report(result)
    assert "- **Annual cost:** $750" in md
    assert "basis: `severity_heuristic`" in md
