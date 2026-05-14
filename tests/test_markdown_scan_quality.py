"""Markdown reporter coverage for scan quality and complexity scope breakdown."""

from __future__ import annotations

from tech_debt_scanner.models import (
    DebtCategory,
    DebtFinding,
    DebtSubcategory,
    ScanResult,
    Severity,
)
from tech_debt_scanner.reporters.markdown import MarkdownReporter


def test_markdown_includes_scan_quality_and_complexity_scope_breakdown() -> None:
    result = ScanResult(project_name="proj")
    result.scan_quality = "medium"
    result.scan_quality_reasons = ["Scan relied on inferred workspace roots."]
    result.score.total = 900
    result.score.categories = {"code": 180}

    f1 = DebtFinding(
        id="f1",
        category=DebtCategory.CODE,
        subcategory=DebtSubcategory.COMPLEXITY,
        severity=Severity.HIGH,
        title="High complexity: a() has CC=25",
        description="desc",
        rule="high-complexity",
        fingerprint="fp1",
        complexity_scope="production",
    )
    f2 = DebtFinding(
        id="f2",
        category=DebtCategory.CODE,
        subcategory=DebtSubcategory.COMPLEXITY,
        severity=Severity.MEDIUM,
        title="High complexity: b() has CC=21",
        description="desc",
        rule="high-complexity",
        fingerprint="fp2",
        complexity_scope="test",
    )
    result.findings = [f1, f2]

    md = MarkdownReporter().report(result)

    assert "**Scan Quality:** MEDIUM" in md
    assert "## Complexity Scope Breakdown" in md
    assert "| Production | 1 | 0 | 1 | 0 | 0 |" in md
    assert "| Test | 1 | 0 | 0 | 1 | 0 |" in md
