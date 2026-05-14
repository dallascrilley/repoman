"""Regression: stdlib-named local modules should not imply circular imports."""

from __future__ import annotations

from pathlib import Path

from tech_debt_scanner.config import ScannerConfig
from tech_debt_scanner.scanners.architecture_debt import ArchitectureDebtScanner


def test_import_scan_skips_logging_stdlib_shadow_false_positive(tmp_path: Path) -> None:
    client = tmp_path / "client.py"
    shadow = tmp_path / "logging.py"
    client.write_text("import logging\n", encoding="utf-8")
    shadow.write_text("import client\n", encoding="utf-8")
    cfg = ScannerConfig(project_root=tmp_path)

    scanner = ArchitectureDebtScanner(cfg)
    findings = scanner._scan_imports([client, shadow])

    assert not any(f.rule == "circular-deps" for f in findings)


def test_import_scan_keeps_plain_local_two_file_cycle(tmp_path: Path) -> None:
    a = tmp_path / "alpha.py"
    b = tmp_path / "beta.py"
    a.write_text("import beta\n", encoding="utf-8")
    b.write_text("import alpha\n", encoding="utf-8")
    cfg = ScannerConfig(project_root=tmp_path)

    scanner = ArchitectureDebtScanner(cfg)
    findings = scanner._scan_imports([a, b])

    assert any(f.rule == "circular-deps" for f in findings)
