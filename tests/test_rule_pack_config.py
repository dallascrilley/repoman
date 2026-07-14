"""Tests for opt-in rule pack configuration parsing."""

from __future__ import annotations

from pathlib import Path

from tech_debt_scanner.config import ScannerConfig


def test_rule_packs_parse_from_yaml(tmp_path: Path) -> None:
    config_file = tmp_path / "config.yaml"
    config_file.write_text(
        """
rule_packs:
  enabled:
    - typescript
    - react
  advisory_only:
    - github-actions
  fail_on_unknown: true
""".strip()
        + "\n",
        encoding="utf-8",
    )

    cfg = ScannerConfig.from_yaml(config_file)

    assert cfg.rule_packs.enabled == ["typescript", "react"]
    assert cfg.rule_packs.advisory_only == ["github-actions"]
    assert cfg.rule_packs.fail_on_unknown is True


def test_rule_packs_default_empty() -> None:
    cfg = ScannerConfig.default()

    assert cfg.rule_packs.enabled == []
    assert cfg.rule_packs.advisory_only == []
    assert cfg.rule_packs.fail_on_unknown is False
