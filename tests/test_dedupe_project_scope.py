"""Project-wide heuristic dedupe (td-900cce)."""

from __future__ import annotations

from tech_debt_scanner.dedupe import (
    deduplicate_findings_by_fingerprint,
    deduplicate_project_scope_by_rule_title,
)
from tech_debt_scanner.models import (
    DebtCategory,
    DebtFinding,
    DebtSubcategory,
    Severity,
)


def test_project_scope_duplicates_collapsed_by_rule_and_title() -> None:
    a = DebtFinding(
        id="a",
        category=DebtCategory.DOCUMENTATION,
        subcategory=DebtSubcategory.MISSING_DOCS,
        severity=Severity.HIGH,
        title="Add CONTRIBUTING.md",
        description="d1",
        rule="missing-contributing",
        fingerprint="v1:documentation_debt:x:missing_docs::sym1",
    )
    b = DebtFinding(
        id="b",
        category=DebtCategory.DOCUMENTATION,
        subcategory=DebtSubcategory.MISSING_DOCS,
        severity=Severity.MEDIUM,
        title=" Add CONTRIBUTING.md ",  # whitespace variants normalize
        description="d2",
        rule="missing-contributing",
        fingerprint="v1:documentation_debt:x:missing_docs::sym2",
    )

    merged, dup = deduplicate_project_scope_by_rule_title([a, b])
    assert dup == 1
    assert len(merged) == 1
    assert merged[0].severity == Severity.HIGH
    assert set(merged[0].merged_from_finding_ids) == {"b"}


def test_file_bound_findings_not_merged_even_if_rule_title_match() -> None:
    repo = DebtFinding(
        id="r",
        category=DebtCategory.DOCUMENTATION,
        subcategory=DebtSubcategory.MISSING_DOCS,
        severity=Severity.HIGH,
        title="Same title",
        description="",
        rule="minimal-readme",
        fingerprint="v1:d:minimal-readme:missing_docs::",
    )
    file_level = DebtFinding(
        id="f",
        category=DebtCategory.DOCUMENTATION,
        subcategory=DebtSubcategory.MISSING_DOCS,
        severity=Severity.MEDIUM,
        title="Same title",
        description="",
        rule="minimal-readme",
        file_path="README.md",
        line_start=1,
        fingerprint="v1:d:minimal-readme:missing_docs:a1b2c3d4:",
    )
    merged, dup = deduplicate_project_scope_by_rule_title([repo, file_level])
    assert dup == 0
    assert len(merged) == 2


def test_fingerprint_then_project_dedupe_chained() -> None:
    findings = [
        DebtFinding(
            id="x",
            category=DebtCategory.DOCUMENTATION,
            subcategory=DebtSubcategory.MISSING_DOCS,
            severity=Severity.HIGH,
            title="Need README",
            description="",
            rule="missing-readme",
            fingerprint="fp1",
        ),
        DebtFinding(
            id="y",
            category=DebtCategory.DOCUMENTATION,
            subcategory=DebtSubcategory.MISSING_DOCS,
            severity=Severity.MEDIUM,
            title=" need readme ",
            description="also",
            rule="missing-readme",
            fingerprint="fp2",
        ),
    ]
    d1, n1 = deduplicate_findings_by_fingerprint(findings)
    d2, n2 = deduplicate_project_scope_by_rule_title(d1)
    assert n1 == 0
    assert n2 == 1
    assert len(d2) == 1
    assert d2[0].severity == Severity.HIGH
