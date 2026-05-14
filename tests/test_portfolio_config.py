"""Tests for portfolio normalization configuration parsing."""

from __future__ import annotations

from pathlib import Path

import pytest

from tech_debt_scanner.config import ScannerConfig
from tech_debt_scanner.core import TechDebtScanner
from tech_debt_scanner.utils.file_utils import FileCollector


def test_portfolio_config_parses_from_yaml(tmp_path: Path) -> None:
    config_file = tmp_path / "config.yaml"
    config_file.write_text(
        """
portfolio:
  enabled: true
  strategy: hybrid_v1
  min_repos: 5
  advisory_only: false
scan_quality:
  coverage_medium_pct: 70
  coverage_low_pct: 35
  min_candidate_files_for_coverage: 5
""".strip()
        + "\n",
        encoding="utf-8",
    )

    cfg = ScannerConfig.from_yaml(config_file)

    assert cfg.portfolio.enabled is True
    assert cfg.portfolio.strategy == "hybrid_v1"
    assert cfg.portfolio.min_repos == 5
    assert cfg.portfolio.advisory_only is False
    assert cfg.scan_quality.coverage_medium_pct == 70
    assert cfg.scan_quality.coverage_low_pct == 35
    assert cfg.scan_quality.min_candidate_files_for_coverage == 5


def test_portfolio_config_defaults_are_safe() -> None:
    cfg = ScannerConfig.default()

    assert cfg.portfolio.enabled is False
    assert cfg.portfolio.strategy == "hybrid_v1"
    assert cfg.portfolio.min_repos == 3
    assert cfg.portfolio.advisory_only is True


def test_portfolio_enabled_adds_single_repo_note(tmp_path: Path) -> None:
    cfg = ScannerConfig(project_root=tmp_path)
    cfg.portfolio.enabled = True
    scanner = TechDebtScanner(cfg)

    result = scanner.run()

    assert any(
        "portfolio normalization config is reserved" in note.lower()
        for note in result.scan_notes
    )


def test_zero_file_scan_adds_scope_warning_note(tmp_path: Path) -> None:
    cfg = ScannerConfig(
        project_root=tmp_path,
        include_dirs=["src", "lib", "app"],
        include_extensions=[".py"],
    )
    scanner = TechDebtScanner(cfg)

    result = scanner.run()

    assert any("zero files were scanned" in note.lower() for note in result.scan_notes)
    assert result.scan_quality == "low"
    assert result.scan_quality_reasons


def test_inferred_scope_scan_quality_is_medium(tmp_path: Path) -> None:
    (tmp_path / "apps" / "web").mkdir(parents=True)
    (tmp_path / "apps" / "web" / "main.py").write_text("x = 1\n", encoding="utf-8")
    cfg = ScannerConfig(
        project_root=tmp_path,
        include_dirs=["src", "lib", "app"],
        include_extensions=[".py"],
    )
    scanner = TechDebtScanner(cfg)

    result = scanner.run()

    assert result.scan_quality == "medium"
    assert any("inferred workspace roots" in note.lower() for note in result.scan_notes)


def test_direct_include_dirs_scan_quality_high(tmp_path: Path) -> None:
    src = tmp_path / "src"
    src.mkdir()
    (src / "mod.py").write_text("x = 1\n", encoding="utf-8")
    cfg = ScannerConfig(
        project_root=tmp_path,
        include_dirs=["src"],
        include_extensions=[".py"],
    )
    scanner = TechDebtScanner(cfg)
    result = scanner.run()
    assert result.scan_quality == "high"
    assert any("matched" in r.lower() for r in result.scan_quality_reasons)


def test_low_coverage_with_inferred_appends_both_reasons(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """When coverage is low and collection used inferred roots, both rationales appear."""
    py = tmp_path / "pkg" / "a.py"
    py.parent.mkdir(parents=True)
    py.write_text("x = 1\n", encoding="utf-8")

    def fake_collect(self: FileCollector) -> list:
        self.collection_notes = [
            "No source files under configured include_dirs ['missing']; "
            "scanned inferred workspace roots ['pkg'] instead of the full project root."
        ]
        self.suggested_include_dirs = ["pkg"]
        self.candidate_source_files_count = 50
        return [py]

    monkeypatch.setattr(FileCollector, "collect", fake_collect)
    cfg = ScannerConfig(
        project_root=tmp_path,
        include_dirs=["missing"],
        include_extensions=[".py"],
    )
    cfg.scan_quality.coverage_low_pct = 10
    cfg.scan_quality.coverage_medium_pct = 90
    cfg.scan_quality.min_candidate_files_for_coverage = 1
    scanner = TechDebtScanner(cfg)
    result = scanner.run()
    assert result.scan_quality == "low"
    assert any("coverage" in r.lower() for r in result.scan_quality_reasons)
    assert any("inferred" in r.lower() for r in result.scan_quality_reasons)


def test_scan_quality_includes_coverage_reason_for_partial_scope(
    tmp_path: Path,
) -> None:
    (tmp_path / "apps" / "web").mkdir(parents=True)
    (tmp_path / "apps" / "web" / "main.py").write_text("x = 1\n", encoding="utf-8")
    (tmp_path / "scripts").mkdir(parents=True)
    (tmp_path / "scripts" / "tool.py").write_text("x = 1\n", encoding="utf-8")
    cfg = ScannerConfig(
        project_root=tmp_path,
        include_dirs=["src", "lib", "app"],
        include_extensions=[".py"],
    )
    cfg.scan_quality.coverage_medium_pct = 80
    cfg.scan_quality.coverage_low_pct = 40
    cfg.scan_quality.min_candidate_files_for_coverage = 1
    scanner = TechDebtScanner(cfg)

    result = scanner.run()

    assert result.scan_quality == "medium"
    assert result.total_files_scanned >= 1
    assert result.candidate_source_files >= result.total_files_scanned
    reasons_joined = " ".join(r.lower() for r in result.scan_quality_reasons)
    assert "coverage" in reasons_joined or "inferred" in reasons_joined
