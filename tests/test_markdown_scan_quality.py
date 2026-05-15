"""Markdown reporter coverage for scan quality and complexity scope breakdown."""

from __future__ import annotations

from pathlib import Path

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


def test_markdown_scan_scope_callout_when_inferred() -> None:
    result = ScanResult(project_name="proj")
    result.scan_quality = "medium"
    result.scan_notes = [
        "No source files under configured include_dirs ['src']; "
        "scanned inferred workspace roots ['apps'] instead."
    ]
    result.score.total = 900
    md = MarkdownReporter().report(result)
    assert "## Scan scope" in md
    assert "Scope signal" in md


def test_markdown_includes_scan_scope_banner_quote_block() -> None:
    result = ScanResult(project_name="proj")
    result.scan_quality = "low"
    result.scan_scope_banner = "Debt score not assessed: scanned 0 file(s)."
    result.score.total = 0

    md = MarkdownReporter().report(result)

    assert "Scope / grading" in md
    assert "Debt score not assessed: scanned 0 file(s)." in md


def test_summary_dict_includes_complexity_scope_breakdown() -> None:
    result = ScanResult(project_name="proj")
    result.findings = [
        DebtFinding(
            id="f1",
            category=DebtCategory.CODE,
            subcategory=DebtSubcategory.COMPLEXITY,
            severity=Severity.HIGH,
            title="t",
            description="d",
            rule="high-complexity",
            fingerprint="fp1",
            complexity_scope="production",
        ),
        DebtFinding(
            id="f2",
            category=DebtCategory.CODE,
            subcategory=DebtSubcategory.COMPLEXITY,
            severity=Severity.MEDIUM,
            title="t2",
            description="d",
            rule="oversized-file",
            fingerprint="fp2",
            complexity_scope="test",
        ),
        DebtFinding(
            id="f3",
            category=DebtCategory.CODE,
            subcategory=DebtSubcategory.COMPLEXITY,
            severity=Severity.LOW,
            title="t3",
            description="d",
            rule="deep-nesting",
            fingerprint="fp3",
            complexity_scope=None,
        ),
    ]
    summary = result.summary_dict()
    br = summary["complexity_scope_breakdown"]
    assert br["production"]["total"] == 1 and br["production"]["high"] == 1
    assert br["test"]["total"] == 1 and br["test"]["medium"] == 1
    assert br["unknown"]["total"] == 1 and br["unknown"]["low"] == 1


def test_markdown_complexity_scope_shows_unknown_row() -> None:
    result = ScanResult(project_name="proj")
    result.findings = [
        DebtFinding(
            id="f1",
            category=DebtCategory.CODE,
            subcategory=DebtSubcategory.COMPLEXITY,
            severity=Severity.LOW,
            title="legacy",
            description="d",
            rule="deep-nesting",
            fingerprint="fp1",
            complexity_scope=None,
        ),
    ]
    result.score.total = 900
    md = MarkdownReporter().report(result)
    assert "| Unknown scope | 1 |" in md


def test_scan_result_used_inferred_workspace_roots() -> None:
    r = ScanResult(project_name="p")
    assert r.used_inferred_workspace_roots is False
    r.scan_notes.append("scanned inferred workspace roots ['apps'] instead.")
    assert r.used_inferred_workspace_roots is True
    r2 = ScanResult(project_name="p2")
    r2.scan_notes.append(
        "No source files under configured include_dirs ['src']; "
        "scanned discovered Python package directories (inferred scope) ['demo']."
    )
    assert r2.used_inferred_workspace_roots is True


def test_markdown_advisory_summary_includes_primary_location(tmp_path: Path) -> None:
    root = tmp_path.resolve()
    agents = root / "agents.md"
    agents.write_text("line\n")
    adv = DebtFinding(
        id="a1",
        category=DebtCategory.CODE,
        subcategory=DebtSubcategory.COMPLEXITY,
        severity=Severity.LOW,
        title="Heuristic static constraint",
        description="d",
        rule="r1",
        fingerprint="fp-adv",
        confidence=0.4,
        file_path=str(agents),
        line_start=2,
    )
    assert adv.is_advisory
    result = ScanResult(project_name="proj", findings=[adv])
    result.project_root = root
    result.score.total = 920
    md = MarkdownReporter().report(result)
    assert "### Advisory summary" in md
    assert "agents.md:2" in md
