"""Tests for td-eb37fa complexity scope skew footnote."""

from __future__ import annotations

from pathlib import Path

from tech_debt_scanner.models import (
    DebtCategory,
    DebtFinding,
    DebtSubcategory,
    ScanResult,
    Severity,
)
from tech_debt_scanner.reporters.console_display import (
    complexity_scope_tests_dir_skew_note,
)
from tech_debt_scanner.reporters.markdown import MarkdownReporter


def _complexity_finding(*, complexity_scope: str | None = "production") -> DebtFinding:
    return DebtFinding(
        id="x",
        category=DebtCategory.CODE,
        subcategory=DebtSubcategory.COMPLEXITY,
        severity=Severity.HIGH,
        title="complex",
        description="d",
        complexity_scope=complexity_scope,
    )


def test_skew_note_none_without_project_root() -> None:
    assert (
        complexity_scope_tests_dir_skew_note([_complexity_finding()], project_root=None)
        is None
    )


def test_skew_note_none_without_candidate_test_dir(tmp_path: Path) -> None:
    assert (
        complexity_scope_tests_dir_skew_note(
            [_complexity_finding()], project_root=tmp_path
        )
        is None
    )


def test_skew_note_none_when_test_bucket_nonempty(tmp_path: Path) -> None:
    (tmp_path / "tests").mkdir()
    fs = [_complexity_finding(complexity_scope="test")]
    assert complexity_scope_tests_dir_skew_note(fs, project_root=tmp_path) is None


def test_skew_note_none_when_only_non_complexity_findings(tmp_path: Path) -> None:
    (tmp_path / "tests").mkdir()
    f = DebtFinding(
        id="s",
        category=DebtCategory.CODE,
        subcategory=DebtSubcategory.CODE_SMELLS,
        severity=Severity.HIGH,
        title="smell",
        description="d",
    )
    assert complexity_scope_tests_dir_skew_note([f], project_root=tmp_path) is None


def test_skew_note_when_test_dir_but_zero_test_bucket_complexity(
    tmp_path: Path,
) -> None:
    (tmp_path / "test").mkdir()
    fs = [_complexity_finding(complexity_scope="production")]
    note = complexity_scope_tests_dir_skew_note(fs, project_root=tmp_path)
    assert note is not None
    assert "Test=0" in note
    assert "_is_test_related_file" in note


def test_skew_note_triggers_for___tests___dir(tmp_path: Path) -> None:
    (tmp_path / "__tests__").mkdir()
    fs = [_complexity_finding(complexity_scope=None)]
    note = complexity_scope_tests_dir_skew_note(fs, project_root=tmp_path)
    assert note is not None


def test_markdown_report_includes_blockquote_skew_footer(tmp_path: Path) -> None:
    (tmp_path / "tests").mkdir()
    r = ScanResult(
        project_name="p",
        findings=[_complexity_finding(complexity_scope="production")],
        project_root=tmp_path,
        total_lines_scanned=100,
        total_files_scanned=1,
        candidate_source_files=1,
    )
    md = MarkdownReporter().report(r)
    assert "> Repository has a conventional top-level test directory" in md
    assert "_is_test_related_file" in md
