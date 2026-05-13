"""Tests for the --explain command — lookup and detailed output."""

from __future__ import annotations

import pytest
from unittest.mock import MagicMock, patch

from tech_debt_scanner.cli import _print_explanation
from tech_debt_scanner.models import (
    DebtCategory,
    DebtFinding,
    DebtSubcategory,
    Severity,
)


def _fake_finding() -> DebtFinding:
    return DebtFinding(
        id="f-42",
        category=DebtCategory.CODE,
        subcategory=DebtSubcategory.COMPLEXITY,
        severity=Severity.HIGH,
        title="High complexity: process() has CC=25",
        description="Cyclomatic complexity exceeds threshold.",
        file_path="src/main.py",
        line_start=42,
        rule="high-complexity",
        fingerprint="v1:code_debt:high-complexity:complexity:a1b2c3d4:e5f6a7b8",
        remediation="Extract helper functions.",
        effort_hours=4.0,
        annual_cost=5000.0,
        roi_months=2.0,
        impact_score=8.5,
        confidence=0.92,
        evidence=["CC=25 detected by radon", "Nested depth=4"],
        metrics={"complexity": 25, "nested_depth": 4},
    )


def test_explain_finding_by_id(capsys):
    """--explain looks up a finding by its ID."""
    from tech_debt_scanner.cli import main

    finding = _fake_finding()
    result = MagicMock()
    result.findings = [finding]
    result.suppressed_findings = []

    with patch("tech_debt_scanner.cli.TechDebtScanner") as MockScanner:
        MockScanner.return_value.run.return_value = result
        with patch("sys.argv", ["tds", "--explain", "f-42"]):
            with pytest.raises(SystemExit) as exc_info:
                main()
            assert exc_info.value.code == 0

    captured = capsys.readouterr()
    assert "High complexity: process() has CC=25" in captured.out
    assert "f-42" in captured.out


def test_explain_finding_by_fingerprint(capsys):
    """--explain looks up a finding by its fingerprint."""
    from tech_debt_scanner.cli import main

    finding = _fake_finding()
    result = MagicMock()
    result.findings = [finding]
    result.suppressed_findings = []

    with patch("tech_debt_scanner.cli.TechDebtScanner") as MockScanner:
        MockScanner.return_value.run.return_value = result
        with patch("sys.argv", ["tds", "--explain", finding.fingerprint]):
            with pytest.raises(SystemExit) as exc_info:
                main()
            assert exc_info.value.code == 0

    captured = capsys.readouterr()
    assert "High complexity" in captured.out
    assert finding.fingerprint in captured.out


def test_explain_unknown_finding(capsys):
    """--explain for an unknown ID exits with error."""
    from tech_debt_scanner.cli import main

    result = MagicMock()
    result.findings = []
    result.suppressed_findings = []

    with patch("tech_debt_scanner.cli.TechDebtScanner") as MockScanner:
        MockScanner.return_value.run.return_value = result
        with patch("sys.argv", ["tds", "--explain", "unknown-id"]):
            with pytest.raises(SystemExit) as exc_info:
                main()
            assert exc_info.value.code == 1

    captured = capsys.readouterr()
    assert "Finding not found: unknown-id" in captured.out


def test_print_explanation_includes_all_fields(capsys):
    """_print_explanation renders evidence, metrics, impact, remediation."""
    finding = _fake_finding()
    result = MagicMock()

    _print_explanation(finding, result)
    captured = capsys.readouterr()

    assert finding.title in captured.out
    assert finding.fingerprint in captured.out
    assert "CC=25 detected by radon" in captured.out
    assert "nested_depth" in captured.out
    assert "$5,000" in captured.out or "5000" in captured.out
    assert "Cost basis:" in captured.out
    assert "severity_heuristic" in captured.out or "churn_evidence" in captured.out
    assert "Extract helper functions" in captured.out
    assert "--suppress" in captured.out
