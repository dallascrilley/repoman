"""Root ``config.yaml`` is the repo's dogfooding profile (CI runs ``tech-debt-scan --ci``)."""

from __future__ import annotations

from pathlib import Path

from tech_debt_scanner.config import ScannerConfig


def test_bundled_root_config_yaml_matches_ci_scope_and_gates() -> None:
    root = Path(__file__).resolve().parents[1]
    cfg = ScannerConfig.from_yaml(root / "config.yaml")
    assert cfg.include_dirs == ["tech_debt_scanner"]
    assert cfg.gates.max_debt_score == 640
    assert cfg.gates.max_critical_items == 3
    assert cfg.gates.max_high_items == 10
