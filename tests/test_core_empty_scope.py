"""Scanners gated when collected file list empty (td-7f231a)."""

from __future__ import annotations

from pathlib import Path

from tech_debt_scanner.config import ScannerConfig
from tech_debt_scanner.core import TechDebtScanner


def test_scan_with_zero_files_skips_heuristic_scanners(tmp_path: Path) -> None:
    cfg = ScannerConfig(
        project_root=tmp_path,
        include_dirs=["src", "lib", "app"],
        include_extensions=[".py"],
        history_enabled=False,
    )
    (tmp_path / "README.md").write_text("# hi\n", encoding="utf-8")

    scanner = TechDebtScanner(cfg)

    result = scanner.run()

    assert result.scan_quality == "low"
    assert result.findings == []
    assert any(
        "skipped all file-based scanners" in n.lower().replace("*", "") for n in result.scan_notes
    )
