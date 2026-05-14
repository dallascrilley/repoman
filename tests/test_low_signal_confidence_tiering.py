"""Tests for low-signal confidence tier downgrades."""

from __future__ import annotations

from pathlib import Path

from tech_debt_scanner.config import ScannerConfig
from tech_debt_scanner.core import TechDebtScanner


def test_low_signal_scan_downgrades_repo_wide_heuristics_to_advisory(
    tmp_path: Path,
) -> None:
    (tmp_path / ".env").write_text("SECRET=1\n", encoding="utf-8")
    cfg = ScannerConfig(
        project_root=tmp_path,
        include_dirs=["src", "lib", "app"],
        include_extensions=[".py"],
    )
    scanner = TechDebtScanner(cfg)

    result = scanner.run()

    assert result.scan_quality == "low"
    by_rule = {f.rule: f for f in result.findings}
    assert "no-monitoring" in by_rule
    assert "no-dep-updates" in by_rule
    assert "missing-contributing" in by_rule
    assert "missing-env-example" in by_rule
    assert by_rule["no-monitoring"].is_advisory is True
    assert by_rule["no-dep-updates"].is_advisory is True
    assert by_rule["missing-contributing"].is_advisory is True
    assert by_rule["missing-env-example"].is_advisory is True
    assert any(
        "low-signal confidence tiering" in note.lower() for note in result.scan_notes
    )
