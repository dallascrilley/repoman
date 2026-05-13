"""Tests for PR review mode — changed-file scanning, baseline diff, concise output."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock, patch

from tech_debt_scanner.config import ScannerConfig
from tech_debt_scanner.core import TechDebtScanner
from tech_debt_scanner.models import (
    DebtCategory,
    DebtFinding,
    DebtSubcategory,
    Severity,
)
from tech_debt_scanner.reporters.pr_review import PRReviewReporter


# ── Helpers ────────────────────────────────────────────────────────────


def _cfg(**kwargs) -> ScannerConfig:
    cfg = ScannerConfig.default()
    cfg.project_root = Path.cwd()
    for k, v in kwargs.items():
        setattr(cfg, k, v)
    return cfg


def _fake_finding(
    severity: Severity = Severity.HIGH,
    file_path: str = "src/main.py",
    line_start: int = 10,
    fingerprint: str = "v1:code_debt:high-complexity:complexity:a1b2c3d4:e5f6a7b8",
) -> DebtFinding:
    return DebtFinding(
        id="f-1",
        category=DebtCategory.CODE,
        subcategory=DebtSubcategory.COMPLEXITY,
        severity=severity,
        title="High complexity",
        description="Test",
        file_path=file_path,
        line_start=line_start,
        rule="high-complexity",
        fingerprint=fingerprint,
        remediation="Extract helpers",
    )


# ── PR Review Reporter ─────────────────────────────────────────────────


def test_pr_review_no_new_findings():
    """Clean PR produces a positive message."""
    reporter = PRReviewReporter()
    result = MagicMock()
    result.baseline_diff = None
    result.findings = []

    out = reporter.report(result)
    assert "No new technical debt detected" in out
    assert "✅" in out


def test_pr_review_shows_new_findings():
    """New findings are listed with severity breakdown."""
    reporter = PRReviewReporter()
    result = MagicMock()
    result.baseline_diff = MagicMock()
    result.baseline_diff.new_findings = [
        _fake_finding(Severity.CRITICAL),
        _fake_finding(Severity.HIGH),
    ]

    out = reporter.report(result)
    assert "2 new finding(s)" in out
    assert "CRITICAL" in out
    assert "HIGH" in out
    assert "Extract helpers" in out


def test_pr_review_omits_medium_low_from_actionable():
    """Medium and low findings are in advisory section, not actionable."""
    reporter = PRReviewReporter()
    result = MagicMock()
    result.baseline_diff = MagicMock()
    result.baseline_diff.new_findings = [
        _fake_finding(Severity.MEDIUM),
        _fake_finding(Severity.LOW),
    ]

    out = reporter.report(result)
    assert "Actionable Findings" not in out
    assert "Advisory Findings" in out


def test_pr_review_includes_suppression_help():
    """Output includes instructions on how to suppress findings."""
    reporter = PRReviewReporter()
    result = MagicMock()
    result.baseline_diff = MagicMock()
    result.baseline_diff.new_findings = [_fake_finding()]

    out = reporter.report(result)
    assert "tds-suppress" in out
    assert "--suppress" in out


# ── CLI integration ────────────────────────────────────────────────────


def test_cli_pr_review_flag_sets_config():
    """--pr-review sets precommit mode and pr-review output format."""
    from tech_debt_scanner.cli import main

    with patch("tech_debt_scanner.cli.TechDebtScanner") as MockScanner:
        with patch("sys.argv", ["tds", "--pr-review"]):
            with patch.object(MockScanner.return_value, "run"):
                with patch.object(MockScanner.return_value, "report"):
                    try:
                        main()
                    except SystemExit as e:
                        assert e.code == 0

        config_arg = MockScanner.call_args[0][0]
        assert config_arg.precommit_mode is True
        assert config_arg.precommit_scope == "all"
        assert config_arg.history_enabled is False
        assert "pr-review" in config_arg.output_formats


# ── Core integration ───────────────────────────────────────────────────


def test_pr_review_uses_changed_files_and_baseline():
    """PR review mode scans changed files and runs baseline diff."""
    cfg = _cfg(precommit_mode=True, precommit_scope="all")
    scanner = TechDebtScanner(cfg)

    with patch(
        "tech_debt_scanner.utils.file_utils.FileCollector.collect_changed",
        return_value=[],
    ) as mock_changed:
        with patch.object(scanner.analyzer, "analyze"):
            with patch.object(
                scanner, "_handle_baseline", side_effect=lambda r, m: r
            ) as mock_baseline:
                scanner.run(baseline_mode="diff")
                mock_changed.assert_called_once_with(scope="all")
                mock_baseline.assert_called_once()
