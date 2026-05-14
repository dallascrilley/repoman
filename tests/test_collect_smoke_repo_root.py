"""Smoke-test default collectors against actual checkout."""

from __future__ import annotations

from pathlib import Path

from tech_debt_scanner.config import ScannerConfig
from tech_debt_scanner.utils.file_utils import FileCollector

REPO_ROOT = Path(__file__).resolve().parents[1]


def test_default_include_dirs_collects_some_files_in_this_repo() -> None:
    """td-fade4b: packaged layout reachable without local config.yaml quirks."""
    cfg = ScannerConfig.default()
    cfg.project_root = REPO_ROOT
    files = FileCollector(cfg).collect()

    assert len(files) > 0
    rels = [str(p.relative_to(REPO_ROOT)) for p in files]
    assert any(r.startswith("tech_debt_scanner") for r in rels)
