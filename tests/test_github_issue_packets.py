"""Tests for GitHub issue packet export."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock, patch

from tech_debt_scanner.models import (
    DebtCategory,
    DebtFinding,
    DebtSubcategory,
    Severity,
    WorkPacket,
    WorkPacketResult,
)
from tech_debt_scanner.reporters.github_issue_packets import GitHubIssuePacketsReporter


def _finding(
    *,
    finding_id: str = "f-1",
    fingerprint: str = "v1:code_debt:high-complexity:complexity:a1b2c3d4:e5f6a7b8",
    title: str = "High complexity: process() has CC=18",
    file_path: str = "src/main.py",
    severity: Severity = Severity.HIGH,
) -> DebtFinding:
    return DebtFinding(
        id=finding_id,
        category=DebtCategory.CODE,
        subcategory=DebtSubcategory.COMPLEXITY,
        severity=severity,
        title=title,
        description="Complexity exceeds threshold.",
        file_path=file_path,
        line_start=42,
        rule="high-complexity",
        fingerprint=fingerprint,
        remediation="Extract helper functions to reduce cyclomatic complexity.",
        effort_hours=4.0,
        annual_cost=5000.0,
        estimated_annual_cost=5000.0,
        roi_months=2.0,
        confidence=0.92,
        evidence=["CC=18 detected by radon", "Nested depth=4"],
    )


def _packet(*, finding: DebtFinding) -> WorkPacket:
    return WorkPacket(
        id="wp-0001",
        title="Reduce complexity in src/main.py",
        description="Break down the hot function into smaller helpers and lock behavior with tests.",
        phase="short_term",
        priority=1,
        files=[finding.file_path or "src/main.py"],
        finding_ids=[finding.id],
        finding_fingerprints=[finding.fingerprint],
        total_effort_hours=4.0,
        total_annual_cost=5000.0,
        combined_roi_months=2.0,
        blast_radius=["CLI parsing path", "report generation path"],
        behavior_lock="Scanner output for the existing input fixture stays semantically identical.",
        suggested_tests=[
            "Run pytest for the affected module",
            "Re-run tech-debt-scan on fixture repo",
        ],
        acceptance_criteria=[
            "No exported findings remain for the targeted fingerprint"
        ],
        dependency_notes=["Take this after scanner/model changes are stable."],
        confidence=0.92,
        evidence_summary=[
            "CC=18 on process()",
            "Repeated branching in report formatter",
        ],
    )


def _result(*, findings: list[DebtFinding], packets: list[WorkPacket]) -> MagicMock:
    result = MagicMock()
    result.project_name = "demo-repo"
    result.findings = findings
    result.suppressed_findings = []
    result.work_packets = WorkPacketResult(packets=packets)
    return result


def test_issue_packets_render_markdown():
    reporter = GitHubIssuePacketsReporter()
    finding = _finding()
    result = _result(findings=[finding], packets=[_packet(finding=finding)])

    out = reporter.report(result)

    assert "# GitHub Issue Packets" in out
    assert "Suggested title" in out
    assert "`tech-debt`" in out
    assert "Acceptance Criteria" in out
    assert "Verification Checklist" in out
    assert finding.fingerprint in out
    assert "CC=18 detected by radon" in out


def test_issue_packets_can_scope_to_target_id():
    reporter = GitHubIssuePacketsReporter()
    finding_a = _finding(finding_id="f-1", fingerprint="fp-1", title="A")
    finding_b = _finding(
        finding_id="f-2",
        fingerprint="fp-2",
        title="B",
        file_path="src/other.py",
        severity=Severity.MEDIUM,
    )
    result = _result(
        findings=[finding_a, finding_b],
        packets=[_packet(finding=finding_a), _packet(finding=finding_b)],
    )

    out = reporter.report(result, issue_targets=["f-2"])

    assert "#### 🟡 B" in out
    assert "#### 🟠 A" not in out


def test_issue_packets_write_file(tmp_path: Path):
    reporter = GitHubIssuePacketsReporter()
    finding = _finding()
    result = _result(findings=[finding], packets=[_packet(finding=finding)])

    path = tmp_path / "issue-packets.md"
    reporter.report(result, output_path=path)

    assert path.exists()
    assert "GitHub Issue Packets" in path.read_text()


def test_issue_packets_unknown_target_raises():
    reporter = GitHubIssuePacketsReporter()
    finding = _finding()
    result = _result(findings=[finding], packets=[_packet(finding=finding)])

    try:
        reporter.report(result, issue_targets=["missing-target"])
    except ValueError as exc:
        assert "missing-target" in str(exc)
    else:
        raise AssertionError("Expected ValueError for unknown issue target")


def test_issue_packets_fall_back_to_selected_finding_without_work_packet():
    reporter = GitHubIssuePacketsReporter()
    finding = _finding()
    result = _result(findings=[finding], packets=[])

    out = reporter.report(result, issue_targets=["f-1"])

    assert "No issue packets matched" not in out
    assert "## Issue Packet 1: High complexity: process() has CC=18" in out
    assert finding.fingerprint in out
    assert "Complexity exceeds threshold." in out


def test_issue_packets_mix_real_packets_with_finding_fallbacks():
    reporter = GitHubIssuePacketsReporter()
    finding_a = _finding(finding_id="f-1", fingerprint="fp-1", title="A")
    finding_b = _finding(
        finding_id="f-2",
        fingerprint="fp-2",
        title="B",
        file_path="src/other.py",
        severity=Severity.MEDIUM,
    )
    result = _result(
        findings=[finding_a, finding_b], packets=[_packet(finding=finding_a)]
    )

    out = reporter.report(result, issue_targets=["fp-1", "fp-2"])

    assert "## Issue Packet 1: Reduce complexity in src/main.py" in out
    assert "## Issue Packet 2: B" in out
    assert "#### 🟠 A" in out
    assert "#### 🟡 B" in out


def test_cli_issue_target_sets_output_format():
    from tech_debt_scanner.cli import main

    with patch("tech_debt_scanner.cli.TechDebtScanner") as MockScanner:
        with patch("sys.argv", ["tds", "--issue-target", "f-42"]):
            with patch.object(MockScanner.return_value, "run"):
                with patch.object(MockScanner.return_value, "report"):
                    try:
                        main()
                    except SystemExit as e:
                        assert e.code == 0

        config_arg = MockScanner.call_args[0][0]
        assert config_arg.issue_targets == ["f-42"]
        assert config_arg.output_formats == ["github-issues"]
