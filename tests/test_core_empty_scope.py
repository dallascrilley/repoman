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
    assert result.score_status == "not_applicable"
    assert result.scan_scope_banner  # wired at end of run()
    summary = result.summary_dict()
    assert summary["score_status"] == "not_applicable"
    assert summary["debt_score"]["total"] is None
    assert summary["debt_score"]["grade"] == "NA"
    assert summary["scan_scope_banner"]
    assert result.findings == []
    assert any(
        "skipped all file-based scanners" in n.lower().replace("*", "")
        for n in result.scan_notes
    )
