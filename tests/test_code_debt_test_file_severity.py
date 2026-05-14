"""Regression tests for complexity severity handling in test files."""

from __future__ import annotations

from pathlib import Path

from tech_debt_scanner.config import ScannerConfig
from tech_debt_scanner.models import Severity
from tech_debt_scanner.scanners.code_debt import CodeDebtScanner


def _complex_function_source() -> str:
    return """
def complex(x):
    if x == 0:
        return 0
    if x == 1:
        return 1
    if x == 2:
        return 2
    if x == 3:
        return 3
    if x == 4:
        return 4
    if x == 5:
        return 5
    if x == 6:
        return 6
    if x == 7:
        return 7
    if x == 8:
        return 8
    if x == 9:
        return 9
    if x == 10:
        return 10
    if x == 11:
        return 11
    if x == 12:
        return 12
    if x == 13:
        return 13
    if x == 14:
        return 14
    if x == 15:
        return 15
    if x == 16:
        return 16
    if x == 17:
        return 17
    if x == 18:
        return 18
    if x == 19:
        return 19
    if x == 20:
        return 20
    if x == 21:
        return 21
    if x == 22:
        return 22
    if x == 23:
        return 23
    if x == 24:
        return 24
    if x == 25:
        return 25
    if x == 26:
        return 26
    if x == 27:
        return 27
    if x == 28:
        return 28
    if x == 29:
        return 29
    if x == 30:
        return 30
    if x == 31:
        return 31
    return -1
"""


def test_complexity_in_test_file_is_downgraded(tmp_path: Path) -> None:
    file_path = tmp_path / "tests" / "test_logic.py"
    file_path.parent.mkdir(parents=True)
    file_path.write_text(_complex_function_source().strip() + "\n", encoding="utf-8")
    cfg = ScannerConfig(
        project_root=tmp_path,
        include_dirs=["tests"],
        include_extensions=[".py"],
    )

    findings = CodeDebtScanner(cfg).scan([file_path])
    high_complexity = [f for f in findings if f.rule == "high-complexity"]

    assert high_complexity
    assert high_complexity[0].severity == Severity.HIGH
    assert high_complexity[0].complexity_scope == "test"


def test_complexity_in_non_test_file_keeps_original_severity(tmp_path: Path) -> None:
    file_path = tmp_path / "src" / "logic.py"
    file_path.parent.mkdir(parents=True)
    file_path.write_text(_complex_function_source().strip() + "\n", encoding="utf-8")
    cfg = ScannerConfig(
        project_root=tmp_path,
        include_dirs=["src"],
        include_extensions=[".py"],
    )

    findings = CodeDebtScanner(cfg).scan([file_path])
    high_complexity = [f for f in findings if f.rule == "high-complexity"]

    assert high_complexity
    assert high_complexity[0].severity == Severity.CRITICAL
    assert high_complexity[0].complexity_scope == "production"
