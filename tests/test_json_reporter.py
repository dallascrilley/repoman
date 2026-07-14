"""JSON reporter uses summary_dict (parity with machine consumers)."""

from __future__ import annotations

import json

from tech_debt_scanner.models import (
    DebtCategory,
    DebtFinding,
    DebtSubcategory,
    ScanResult,
    Severity,
)
from tech_debt_scanner.reporters.json_reporter import JSONReporter


def test_json_report_includes_complexity_scope_breakdown() -> None:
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
    ]
    payload = json.loads(JSONReporter(indent=None).report(result))
    summary = result.summary_dict()
    assert (
        payload["complexity_scope_breakdown"] == summary["complexity_scope_breakdown"]
    )
    assert payload["complexity_scope_breakdown"]["production"]["total"] == 1
    assert payload["findings"][0]["confidence_tier"] == "strong"
