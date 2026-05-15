"""Tests for precommit scan mode — changed-file filtering and compact output."""

from __future__ import annotations

import json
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
from tech_debt_scanner.reporters.ndjson_reporter import NDJSONReporter
from tech_debt_scanner.utils.file_utils import FileCollector

# ── Helpers ────────────────────────────────────────────────────────────


def _cfg(**kwargs) -> ScannerConfig:
    cfg = ScannerConfig.default()
    cfg.project_root = Path.cwd()
    cfg.include_dirs = ["tests", "tech_debt_scanner"]
    for k, v in kwargs.items():
        setattr(cfg, k, v)
    return cfg


def _fake_finding(file_path: str | None = "src/main.py") -> DebtFinding:
    return DebtFinding(
        id="f-1",
        category=DebtCategory.CODE,
        subcategory=DebtSubcategory.COMPLEXITY,
        severity=Severity.HIGH,
        title="High complexity",
        description="Test",
        file_path=file_path,
        rule="high-complexity",
        fingerprint="v1:code_debt:high-complexity:complexity:a1b2c3d4:e5f6a7b8",
    )


# ── NDJSON Reporter ────────────────────────────────────────────────────


def test_ndjson_outputs_summary_and_findings():
    """NDJSON produces one summary line and one finding line per finding."""
    reporter = NDJSONReporter()
    result = MagicMock()
    result.project_name = "test-proj"
    result.scan_timestamp = "2026-01-01T00:00:00"
    result.scan_duration_seconds = 0.12
    result.total_findings = 2
    result.critical_count = 1
    result.high_count = 1
    result.medium_count = 0
    result.low_count = 0
    result.duplicates_consolidated = 0
    result.score.total = 850
    result.score.grade = "B"
    result.score_status = "applicable"
    result.scan_scope_banner = ""
    result.total_files_scanned = 3
    result.candidate_source_files = 3
    result.source_coverage_pct = 100.0
    result.scan_quality = "high"
    result.scan_quality_reasons = [
        "Configured include_dirs matched source files directly."
    ]

    f1 = _fake_finding("src/a.py")
    f2 = _fake_finding("src/b.py")
    f1.complexity_scope = "production"
    f2.complexity_scope = "test"
    result.findings = [f1, f2]

    out = reporter.report(result)
    lines = [ln for ln in out.strip().split("\n") if ln]
    assert len(lines) == 3  # summary + 2 findings

    summary = json.loads(lines[0])
    assert summary["type"] == "summary"
    assert summary["score_status"] == "applicable"
    assert summary["scan_scope_banner"] is None or summary["scan_scope_banner"] == ""
    assert summary["findings"] == 2
    assert summary["scan_quality"] == "high"
    assert summary["candidate_source_files"] == 3
    assert summary["source_coverage_pct"] == 100.0

    finding = json.loads(lines[1])
    assert finding["type"] == "finding"
    assert finding["fingerprint"]
    assert finding["rule"] == "high-complexity"
    assert finding["complexity_scope"] == "production"
    assert finding["confidence_tier"] == "strong"


def test_ndjson_writes_file(tmp_path: Path):
    """NDJSON reporter writes to disk when given a path."""
    reporter = NDJSONReporter()
    result = MagicMock()
    result.project_name = "p"
    result.scan_timestamp = "2026-01-01T00:00:00"
    result.scan_duration_seconds = 0.1
    result.total_findings = 0
    result.critical_count = 0
    result.high_count = 0
    result.medium_count = 0
    result.low_count = 0
    result.duplicates_consolidated = 0
    result.score.total = 1000
    result.score.grade = "A"
    result.score_status = "applicable"
    result.scan_scope_banner = ""
    result.total_files_scanned = 0
    result.candidate_source_files = 0
    result.source_coverage_pct = 0.0
    result.scan_quality = "low"
    result.scan_quality_reasons = ["No files were scanned."]
    result.findings = []

    path = tmp_path / "out.ndjson"
    reporter.report(result, path)
    assert path.exists()
    assert "summary" in path.read_text()


# ── FileCollector changed-file filtering ───────────────────────────────


def test_collect_changed_filters_to_git_changed_files():
    """collect_changed returns only files reported by GitAnalyzer."""
    cfg = _cfg()
    collector = FileCollector(cfg)

    with patch("tech_debt_scanner.utils.git_utils.GitAnalyzer") as MockGit:
        mock_git = MagicMock()
        mock_git.get_changed_files.return_value = [
            "tech_debt_scanner/cli.py",
            "tech_debt_scanner/README.md",  # excluded by extension
            "tech_debt_scanner/core.py",
        ]
        MockGit.return_value = mock_git

        files = collector.collect_changed(scope="staged")
        names = {f.name for f in files}
        assert "cli.py" in names
        assert "core.py" in names
        assert "README.md" not in names
        mock_git.get_changed_files.assert_called_once_with(scope="staged")


# ── Core precommit fast-path ───────────────────────────────────────────


def test_precommit_skips_history_and_work_packets():
    """Precommit mode skips history I/O and work-packet generation."""
    cfg = _cfg(precommit_mode=True, precommit_scope="staged")
    scanner = TechDebtScanner(cfg)

    with patch.object(FileCollector, "collect_changed", return_value=[]):
        with patch.object(scanner, "_load_history") as mock_load:
            with patch.object(scanner, "_save_history") as mock_save:
                with patch.object(scanner.analyzer, "analyze") as mock_analyze:
                    result = scanner.run()
                    mock_load.assert_not_called()
                    mock_save.assert_not_called()
                    mock_analyze.assert_called_once()
                    assert result.work_packets.packets == []


def test_precommit_uses_changed_file_collection():
    """Precommit mode calls collect_changed instead of collect."""
    cfg = _cfg(precommit_mode=True, precommit_scope="all")
    scanner = TechDebtScanner(cfg)

    with patch.object(
        FileCollector, "collect_changed", return_value=[]
    ) as mock_changed:
        with patch.object(FileCollector, "collect") as mock_collect:
            with patch.object(scanner.analyzer, "analyze"):
                scanner.run()
                mock_changed.assert_called_once_with(scope="all")
                mock_collect.assert_not_called()


# ── CLI integration (smoke test via argparse) ──────────────────────────


def test_cli_precommit_flag_sets_config():
    """--precommit sets precommit_mode and disables history."""
    from tech_debt_scanner.cli import main

    with patch("tech_debt_scanner.cli.TechDebtScanner") as MockScanner:
        with patch("sys.argv", ["tds", "--precommit", "--precommit-scope", "unstaged"]):
            with patch.object(MockScanner.return_value, "run"):
                with patch.object(MockScanner.return_value, "report"):
                    try:
                        main()
                    except SystemExit as e:
                        assert e.code == 0

        # Verify the scanner was instantiated with a config that has precommit set
        config_arg = MockScanner.call_args[0][0]
        assert config_arg.precommit_mode is True
        assert config_arg.precommit_scope == "unstaged"
        assert config_arg.history_enabled is False
