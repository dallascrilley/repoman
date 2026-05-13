"""Tests for FileCollector full-scan fallback when include_dirs match nothing."""

from __future__ import annotations

from pathlib import Path

import pytest

from tech_debt_scanner.config import ScannerConfig
from tech_debt_scanner.utils.file_utils import FileCollector


def test_collect_falls_back_to_project_root_when_include_dirs_missing(
    tmp_path: Path,
) -> None:
    (tmp_path / "module.py").write_text("x = 1\n", encoding="utf-8")
    cfg = ScannerConfig(
        project_root=tmp_path,
        include_dirs=["src", "lib", "app"],
        include_extensions=[".py"],
    )
    collector = FileCollector(cfg)
    files = collector.collect()

    assert len(files) == 1
    assert files[0].name == "module.py"
    assert len(collector.collection_notes) == 1
    assert "project root" in collector.collection_notes[0].lower()


def test_collect_no_fallback_when_project_root_already_in_include_dirs(
    tmp_path: Path,
) -> None:
    (tmp_path / "root.py").write_text("a = 1\n", encoding="utf-8")
    cfg = ScannerConfig(
        project_root=tmp_path,
        include_dirs=["."],
        include_extensions=[".py"],
    )
    collector = FileCollector(cfg)
    files = collector.collect()

    assert len(files) == 1
    assert not collector.collection_notes


def test_collect_note_when_root_covered_but_no_matching_extensions(
    tmp_path: Path,
) -> None:
    (tmp_path / "readme.txt").write_text("hello\n", encoding="utf-8")
    cfg = ScannerConfig(
        project_root=tmp_path,
        include_dirs=["."],
        include_extensions=[".py"],
    )
    collector = FileCollector(cfg)
    files = collector.collect()

    assert files == []
    assert len(collector.collection_notes) == 1
    assert "include_extensions" in collector.collection_notes[0]


def test_collect_note_after_fallback_still_empty(tmp_path: Path) -> None:
    (tmp_path / "notes.txt").write_text("nope\n", encoding="utf-8")
    cfg = ScannerConfig(
        project_root=tmp_path,
        include_dirs=["src"],
        include_extensions=[".py"],
    )
    collector = FileCollector(cfg)
    files = collector.collect()

    assert files == []
    assert len(collector.collection_notes) == 1
    assert "project root" in collector.collection_notes[0].lower()


def test_exclude_dir_skips_subtree(tmp_path: Path) -> None:
    """exclude_dirs matches any path segment (e.g. hub-style artifacts/)."""
    (tmp_path / "artifacts" / "nested").mkdir(parents=True)
    (tmp_path / "artifacts" / "nested" / "noise.py").write_text("x = 1\n", encoding="utf-8")
    (tmp_path / "lib").mkdir()
    (tmp_path / "lib" / "real.py").write_text("y = 1\n", encoding="utf-8")
    cfg = ScannerConfig(
        project_root=tmp_path,
        include_dirs=["lib", "artifacts"],
        include_extensions=[".py"],
        exclude_dirs=["artifacts"],
    )
    collector = FileCollector(cfg)
    files = collector.collect()
    assert [p.name for p in files] == ["real.py"]


@pytest.mark.parametrize(
    "inc",
    [".", "./"],
)
def test_dot_include_paths_cover_root(tmp_path: Path, inc: str) -> None:
    """Both '.' and './' should count as scanning the project root."""
    (tmp_path / "a.py").write_text("1\n", encoding="utf-8")
    cfg = ScannerConfig(
        project_root=tmp_path,
        include_dirs=[inc],
        include_extensions=[".py"],
    )
    collector = FileCollector(cfg)
    files = collector.collect()
    assert len(files) == 1
    assert not collector.collection_notes
