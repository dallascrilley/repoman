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
    result.scan_quality = "high"
    result.scan_quality_reasons = [
        "Configured include_dirs matched source files directly."
    ]

    out = reporter.report(result)
    assert "No new technical debt detected" in out
    assert "✅" in out
    assert "### Scan signal:" in out
    assert "HIGH" in out


def test_pr_review_shows_new_findings():
    """New findings are listed with severity breakdown."""
    reporter = PRReviewReporter()
    result = MagicMock()
    result.baseline_diff = MagicMock()
    result.baseline_diff.new_findings = [
        _fake_finding(Severity.CRITICAL),
        _fake_finding(Severity.HIGH),
    ]
    result.scan_quality = "high"
    result.scan_quality_reasons = [
        "Configured include_dirs matched source files directly."
    ]

    out = reporter.report(result)
    assert "2 new finding(s)" in out
    assert "CRITICAL" in out
    assert "HIGH" in out
    assert "Extract helpers" in out
    assert "### Scan signal:" in out


def test_pr_review_omits_medium_low_from_actionable():
    """Medium and low findings are in advisory section, not actionable."""
    reporter = PRReviewReporter()
    result = MagicMock()
    result.baseline_diff = MagicMock()
    result.baseline_diff.new_findings = [
        _fake_finding(Severity.MEDIUM),
        _fake_finding(Severity.LOW),
    ]
    result.scan_quality = "medium"
    result.scan_quality_reasons = [
        "Configured include_dirs had no matches; scan used inferred "
        "or discovered source directories."
    ]

    out = reporter.report(result)
    assert "Actionable Findings" not in out
    assert "Advisory Findings" in out
    assert "MEDIUM" in out


def test_pr_review_includes_suppression_help():
    """Output includes instructions on how to suppress findings."""
    reporter = PRReviewReporter()
    result = MagicMock()
    result.baseline_diff = MagicMock()
    result.baseline_diff.new_findings = [_fake_finding()]
    result.scan_quality = "high"
    result.scan_quality_reasons = []

    out = reporter.report(result)
    assert "tds-suppress" in out
    assert "--suppress" in out


def test_pr_review_snapshot_scan_signal_high_clean_pr() -> None:
    reporter = PRReviewReporter()
    result = MagicMock()
    result.baseline_diff = None
    result.findings = []
    result.scan_quality = "high"
    result.scan_quality_reasons = [
        "Configured include_dirs matched source files directly."
    ]

    out = reporter.report(result)
    expected = (
        "## 🔍 Tech Debt Scan — PR Review\n\n"
        "### Scan signal: 🟢 **HIGH**\n\n"
        "- Configured include_dirs matched source files directly.\n\n"
        "✅ **No new technical debt detected in this PR.**\n\n"
        "All findings are either accepted baseline debt or have been "
        "suppressed. Great work keeping the codebase clean!"
    )
    assert out == expected


def test_pr_review_snapshot_scan_signal_medium_with_finding() -> None:
    reporter = PRReviewReporter()
    result = MagicMock()
    result.baseline_diff = MagicMock()
    result.baseline_diff.new_findings = [_fake_finding()]
    result.scan_quality = "medium"
    result.scan_quality_reasons = [
        "Configured include_dirs had no matches; scan used inferred "
        "or discovered source directories.",
        "Partial source coverage: scanned 2/10 files (20.0%).",
    ]

    out = reporter.report(result)
    expected = (
        "## 🔍 Tech Debt Scan — PR Review\n\n"
        "### Scan signal: 🟡 **MEDIUM**\n\n"
        "- Configured include_dirs had no matches; scan used inferred or "
        "discovered source directories.\n"
        "- Partial source coverage: scanned 2/10 files (20.0%).\n\n"
        "⚠️ **1 new finding(s)** detected in changed files.\n\n"
        "- 🟠 **1** high\n\n"
        "### Actionable Findings\n\n"
        "**[HIGH]** High complexity\n"
        "- **Location:** `src/main.py:10`\n"
        "- **Rule:** `high-complexity`\n"
        "- **Remediation:** Extract helpers\n"
        "- **Confidence tier:** strong\n"
        "- **Fingerprint:** `v1:code_debt:high-complexity:complexity:a1b2c3d4:e5f6a7b8`\n\n"
        "---\n\n"
        "*If a finding is a false positive or intentionally accepted, suppress it with:*\n"
        "```bash\n"
        "tech-debt-scan --suppress <fingerprint> --reason 'Why this is OK'\n"
        "```\n"
        "*Or add an inline comment on the finding's line:* `# tds-suppress: reason`"
    )
    assert out == expected


def test_pr_review_snapshot_scan_signal_low_include_dir_hint() -> None:
    reporter = PRReviewReporter()
    result = MagicMock()
    result.baseline_diff = None
    result.findings = []
    result.scan_quality = "low"
    result.scan_quality_reasons = [
        "No files were scanned under current include_dirs/include_extensions."
    ]
    result.scan_notes = [
        "Suggested scope fix: Try: `tech-debt-scan --include-dirs pkg` "
        "or set `target.include_dirs: ['pkg']` in config.yaml."
    ]

    out = reporter.report(result)
    expected = (
        "## 🔍 Tech Debt Scan — PR Review\n\n"
        "### Scan signal: 🔴 **LOW**\n\n"
        "- No files were scanned under current include_dirs/include_extensions.\n\n"
        "**Include-dir hint**\n\n"
        "Try: `tech-debt-scan --include-dirs pkg` or set "
        "`target.include_dirs: ['pkg']` in config.yaml.\n\n"
        "✅ **No new technical debt detected in this PR.**\n\n"
        "All findings are either accepted baseline debt or have been "
        "suppressed. Great work keeping the codebase clean!"
    )
    assert out == expected


def test_pr_review_low_signal_generic_hint_when_no_scan_note() -> None:
    reporter = PRReviewReporter()
    result = MagicMock()
    result.baseline_diff = None
    result.findings = []
    result.scan_quality = "low"
    result.scan_quality_reasons = ["Low source coverage."]
    result.scan_notes = []

    out = reporter.report(result)
    assert "**Include-dir hint**" in out
    assert "--include-dirs src tests" in out


def test_pr_review_defaults_unknown_scan_quality_to_high() -> None:
    reporter = PRReviewReporter()
    result = MagicMock()
    result.baseline_diff = None
    result.findings = []
    result.scan_quality = "mystery"
    result.scan_quality_reasons = []

    out = reporter.report(result)

    assert "### Scan signal: 🟢 **HIGH**" in out
    assert "**Include-dir hint**" not in out


def test_pr_review_omits_extra_actionable_and_advisory_rows() -> None:
    reporter = PRReviewReporter()
    result = MagicMock()
    result.baseline_diff = MagicMock()
    actionable = [
        _fake_finding(
            Severity.CRITICAL if idx % 2 == 0 else Severity.HIGH,
            fingerprint=f"fp-action-{idx}",
        )
        for idx in range(11)
    ]
    advisory = [
        _fake_finding(
            Severity.MEDIUM if idx % 2 == 0 else Severity.LOW,
            file_path=f"src/advisory_{idx}.py",
            line_start=idx + 1,
            fingerprint=f"fp-advisory-{idx}",
        )
        for idx in range(6)
    ]
    result.baseline_diff.new_findings = actionable + advisory
    result.scan_quality = "high"
    result.scan_quality_reasons = []

    out = reporter.report(result)

    assert out.count("**[CRITICAL]**") == 6
    assert out.count("**[HIGH]**") == 4
    assert "*(1 more actionable findings omitted)*" in out
    assert out.count("— `src/advisory_") == 5
    assert "- *(1 more advisory findings omitted)*" in out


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
