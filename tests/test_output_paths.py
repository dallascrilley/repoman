"""Tests for default output/history path resolution."""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

from repoman.config import ScannerConfig
from repoman.core import RepoManScanner
from repoman.models import DebtScore, ScanResult


# History drops entries older than the trend window, so a fixed date expires.
SCAN_TIME = datetime.now().replace(microsecond=0)
REPORT_NAME = f"debt_report_{SCAN_TIME:%Y-%m-%d_%H-%M-%S}.json"


def _result(project_name: str = "demo") -> ScanResult:
    return ScanResult(
        project_name=project_name,
        scan_timestamp=SCAN_TIME.isoformat(),
        score=DebtScore(total=900, categories={}),
    )


def test_report_and_history_default_to_project_root(tmp_path: Path) -> None:
    project_root = tmp_path / "target-repo"
    project_root.mkdir()
    cfg = ScannerConfig(project_root=project_root, output_formats=["json"])
    scanner = RepoManScanner(cfg)
    result = _result("target-repo")

    scanner.report(result, formats=["json"])
    scanner._save_history(result)

    report_path = project_root / "repoman-reports" / REPORT_NAME
    history_path = project_root / "repoman-reports" / "debt_history.json"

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
    scanner = RepoManScanner(cfg)
    result = _result("target-repo")

    scanner.report(result, formats=["json"])
    scanner._save_history(result)

    assert (explicit_output / REPORT_NAME).exists()
    assert (explicit_output / "debt_history.json").exists()
