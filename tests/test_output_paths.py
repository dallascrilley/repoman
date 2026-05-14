"""Tests for default output/history path resolution."""

from __future__ import annotations

import json
from pathlib import Path

from tech_debt_scanner.config import ScannerConfig
from tech_debt_scanner.core import TechDebtScanner
from tech_debt_scanner.models import DebtScore, ScanResult


def _result(project_name: str = "demo") -> ScanResult:
    return ScanResult(
        project_name=project_name,
        scan_timestamp="2026-05-13T19:04:25",
        score=DebtScore(total=900, categories={}),
    )


def test_report_and_history_default_to_project_root(tmp_path: Path) -> None:
    project_root = tmp_path / "target-repo"
    project_root.mkdir()
    cfg = ScannerConfig(project_root=project_root, output_formats=["json"])
    scanner = TechDebtScanner(cfg)
    result = _result("target-repo")

    scanner.report(result, formats=["json"])
    scanner._save_history(result)

    report_path = (
        project_root / "tech_debt_reports" / "debt_report_2026-05-13_19-04-25.json"
    )
    history_path = project_root / "tech_debt_reports" / "debt_history.json"

    assert report_path.exists()
    assert history_path.exists()
    history = json.loads(history_path.read_text())
    assert history[-1]["project"] == "target-repo"


def test_absolute_output_dir_is_preserved(tmp_path: Path) -> None:
    project_root = tmp_path / "target-repo"
    project_root.mkdir()
    explicit_output = tmp_path / "shared-output"
    cfg = ScannerConfig(
        project_root=project_root,
        output_dir=str(explicit_output),
        output_formats=["json"],
    )
    scanner = TechDebtScanner(cfg)
    result = _result("target-repo")

    scanner.report(result, formats=["json"])
    scanner._save_history(result)

    assert (explicit_output / "debt_report_2026-05-13_19-04-25.json").exists()
    assert (explicit_output / "debt_history.json").exists()
