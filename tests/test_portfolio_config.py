"""Tests for portfolio normalization configuration parsing."""

from __future__ import annotations

from pathlib import Path

from tech_debt_scanner.config import ScannerConfig
from tech_debt_scanner.core import TechDebtScanner


def test_portfolio_config_parses_from_yaml(tmp_path: Path) -> None:
    config_file = tmp_path / "config.yaml"
    config_file.write_text(
        """
portfolio:
  enabled: true
  strategy: hybrid_v1
  min_repos: 5
  advisory_only: false
""".strip()
        + "\n",
        encoding="utf-8",
    )

    cfg = ScannerConfig.from_yaml(config_file)

    assert cfg.portfolio.enabled is True
    assert cfg.portfolio.strategy == "hybrid_v1"
    assert cfg.portfolio.min_repos == 5
    assert cfg.portfolio.advisory_only is False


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

    assert any("portfolio normalization config is reserved" in note.lower() for note in result.scan_notes)


def test_zero_file_scan_adds_scope_warning_note(tmp_path: Path) -> None:
    cfg = ScannerConfig(
        project_root=tmp_path,
        include_dirs=["src", "lib", "app"],
        include_extensions=[".py"],
    )
    scanner = TechDebtScanner(cfg)

    result = scanner.run()

    assert any(
        "zero files were scanned" in note.lower()
        for note in result.scan_notes
    )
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
