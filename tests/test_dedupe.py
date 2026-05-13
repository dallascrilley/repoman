"""Tests for fingerprint deduplication (td-814a9f)."""

from __future__ import annotations

from tech_debt_scanner.dedupe import deduplicate_findings_by_fingerprint
from tech_debt_scanner.models import (
    DebtCategory,
    DebtFinding,
    DebtSubcategory,
    Severity,
)


def _finding(
    fid: str,
    fp: str,
    severity: Severity,
    *,
    evidence: list[str] | None = None,
    title: str = "t",
) -> DebtFinding:
    return DebtFinding(
        id=fid,
        category=DebtCategory.CODE,
        subcategory=DebtSubcategory.DUPLICATION,
        severity=severity,
        title=title,
        description="",
        fingerprint=fp,
        rule="dup-rule",
        evidence=list(evidence or []),
    )


def test_dedupe_same_fingerprint_keeps_highest_severity() -> None:
    fp = "v1:code_debt:dup:duplication:aaaaaaaa:bbbbbbbb"
    high = _finding("f-1", fp, Severity.HIGH, evidence=["a"])
    medium = _finding("f-2", fp, Severity.MEDIUM, evidence=["b"])
    out, removed = deduplicate_findings_by_fingerprint([high, medium])
    assert removed == 1
    assert len(out) == 1
    assert out[0].severity == Severity.HIGH
    assert out[0].evidence == ["a", "b"]
    assert out[0].merged_from_finding_ids == ["f-2"]


def test_dedupe_same_severity_prefers_richer_evidence() -> None:
    fp = "v1:code_debt:dup:duplication:cccccccc:dddddddd"
    sparse = _finding("f-1", fp, Severity.HIGH, evidence=["x"])
    rich = _finding(
        "f-2",
        fp,
        Severity.HIGH,
        evidence=["y", "z", "w"],
    )
    out, removed = deduplicate_findings_by_fingerprint([sparse, rich])
    assert removed == 1
    assert len(out) == 1
    # Same severity → max by (_richness, confidence, len(title), id)
    assert out[0].id == "f-2"
    assert set(out[0].evidence) == {"x", "y", "z", "w"}


def test_dedupe_empty_fingerprint_never_merges() -> None:
    a = _finding("f-a", "", Severity.LOW)
    b = _finding("f-b", "", Severity.HIGH)
    out, removed = deduplicate_findings_by_fingerprint([a, b])
    assert removed == 0
    assert len(out) == 2


def test_dedupe_distinct_fingerprints_unchanged() -> None:
    x = _finding("f-1", "v1:a:1:duplication:11111111:22222222", Severity.LOW)
    y = _finding("f-2", "v1:a:2:duplication:33333333:44444444", Severity.HIGH)
    out, removed = deduplicate_findings_by_fingerprint([x, y])
    assert removed == 0
    assert len(out) == 2


def test_dedupe_three_collapses_to_one() -> None:
    fp = "v1:test:x:duplication:eeeeeeee:ffffffff"
    findings = [
        _finding("a", fp, Severity.LOW),
        _finding("b", fp, Severity.MEDIUM),
        _finding("c", fp, Severity.HIGH),
    ]
    out, removed = deduplicate_findings_by_fingerprint(findings)
    assert removed == 2
    assert len(out) == 1
    assert out[0].severity == Severity.HIGH
    assert out[0].merged_from_finding_ids == ["a", "b"]
