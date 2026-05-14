"""NDJSON deterministic finding order (td-0c98a9)."""

from __future__ import annotations

from tech_debt_scanner.models import (
    DebtCategory,
    DebtFinding,
    DebtSubcategory,
    DebtScore,
    ScanResult,
    Severity,
)
from tech_debt_scanner.reporters.ndjson_reporter import NDJSONReporter


def test_ndjson_stream_sorts_findings_by_fingerprint() -> None:
    result = ScanResult(project_name="p")
    result.score = DebtScore()
    low = DebtFinding(
        id="low",
        category=DebtCategory.CODE,
        subcategory=DebtSubcategory.DUPLICATION,
        severity=Severity.LOW,
        title="zzz",
        description="",
        rule="dup",
        fingerprint="v1:z",
    )
    high = DebtFinding(
        id="high",
        category=DebtCategory.CODE,
        subcategory=DebtSubcategory.DUPLICATION,
        severity=Severity.HIGH,
        title="aaa",
        description="",
        rule="dup",
        fingerprint="v1:a",
    )
    result.findings = [low, high]

    body = NDJSONReporter().report(result)

    ix_a = body.find("v1:a")
    ix_z = body.find("v1:z")
    assert ix_a != -1 and ix_z != -1
    assert ix_a < ix_z


def test_ndjson_summary_null_score_when_not_applicable() -> None:
    import json

    result = ScanResult(project_name="proj")
    result.score_status = "not_applicable"
    result.scan_scope_banner = "Debt score not assessed."
    body = NDJSONReporter().report(result)

    summary = json.loads(body.strip().split("\n", 1)[0])
    assert summary["score_status"] == "not_applicable"
    assert summary["score"] is None
    assert summary["grade"] == "NA"
    assert summary["scan_scope_banner"] == "Debt score not assessed."
