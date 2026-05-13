"""Tests for portfolio normalization configuration parsing."""

from __future__ import annotations

from pathlib import Path

from tech_debt_scanner.config import ScannerConfig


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
