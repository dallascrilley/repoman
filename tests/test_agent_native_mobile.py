"""Tests for optional mobile agent-native checks."""

from __future__ import annotations

from pathlib import Path

from tech_debt_scanner.config import ScannerConfig
from tech_debt_scanner.scanners.agent_native_debt import AgentNativeDebtScanner


def test_mobile_checks_do_not_run_without_mobile_rule_pack(tmp_path: Path) -> None:
    ios_dir = tmp_path / "ios"
    ios_dir.mkdir()
    swift_file = ios_dir / "AppDelegate.swift"
    swift_file.write_text(
        "import UIKit\nfunc startSync() { let value = 1 }\n",
        encoding="utf-8",
    )
    cfg = ScannerConfig(project_root=tmp_path)

    findings = AgentNativeDebtScanner(cfg).scan([swift_file])

    assert all(not f.rule.startswith("mobile-") for f in findings)


def test_mobile_checks_do_not_run_for_non_mobile_repo_even_if_pack_enabled(
    tmp_path: Path,
) -> None:
    src = tmp_path / "src"
    src.mkdir()
    py_file = src / "main.py"
    py_file.write_text("def main():\n    return 1\n", encoding="utf-8")
    cfg = ScannerConfig(project_root=tmp_path)
    cfg.rule_packs.enabled = ["mobile"]

    findings = AgentNativeDebtScanner(cfg).scan([py_file])

    assert all(not f.rule.startswith("mobile-") for f in findings)


def test_mobile_checks_emit_advisory_findings_when_enabled_for_mobile_repo(
    tmp_path: Path,
) -> None:
    ios_dir = tmp_path / "ios"
    ios_dir.mkdir()
    swift_file = ios_dir / "SyncManager.swift"
    swift_file.write_text(
        "\n".join(
            [
                "import Foundation",
                "func requestPermission() {",
                "  let permission = true",
                "}",
                "func startSync() {",
                "  let client = URLSession.shared",
                "  _ = client",
                "}",
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    cfg = ScannerConfig(project_root=tmp_path)
    cfg.rule_packs.enabled = ["mobile"]

    findings = AgentNativeDebtScanner(cfg).scan([swift_file])
    mobile_findings = [f for f in findings if f.rule.startswith("mobile-")]

    assert len(mobile_findings) >= 2
    assert all(f.is_advisory for f in mobile_findings)
