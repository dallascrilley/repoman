"""NDJSON deterministic finding order (td-0c98a9)."""

from __future__ import annotations

from pathlib import Path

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


def test_ndjson_primary_location_flag_adds_composite_field(tmp_path: Path) -> None:
    import json

    root = tmp_path.resolve()
    src = root / "agents.md"
    src.write_text("x\n")
    result = ScanResult(project_name="proj")
    result.score = DebtScore()
    result.project_root = root
    result.findings = [
        DebtFinding(
            id="a",
            category=DebtCategory.CODE,
            subcategory=DebtSubcategory.COMPLEXITY,
            severity=Severity.LOW,
            title="t",
            description="",
            rule="r",
            fingerprint="v1:x",
            file_path=str(src),
            line_start=9,
        ),
    ]

    plain = NDJSONReporter().report(result, primary_location=False)
    row_plain = json.loads(plain.strip().split("\n")[1])
    assert "primary_location" not in row_plain

    rich = NDJSONReporter().report(result, primary_location=True)
    row_rich = json.loads(rich.strip().split("\n")[1])
    assert row_rich["primary_location"] == "agents.md:9"
