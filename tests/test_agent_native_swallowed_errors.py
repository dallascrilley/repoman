"""Regression tests for swallowed-error detection in agent-native scanner."""

from __future__ import annotations

from pathlib import Path

from tech_debt_scanner.config import ScannerConfig
from tech_debt_scanner.scanners.agent_native_debt import AgentNativeDebtScanner


def test_go_error_branches_with_real_handling_are_not_flagged(tmp_path: Path) -> None:
    src = tmp_path / "internal"
    src.mkdir(parents=True)
    go_file = src / "runtime.go"
    go_file.write_text(
        """
package runtime

import "fmt"

func publish() error {
    if err := stepOne(); err != nil {
        return err
    }
    if err := stepTwo(); err != nil {
        fmt.Printf("failed: %v", err)
        return err
    }
    return nil
}
""".strip()
        + "\n",
        encoding="utf-8",
    )
    cfg = ScannerConfig(project_root=tmp_path, include_dirs=["internal"])
    findings = AgentNativeDebtScanner(cfg).scan([go_file])

    swallowed = [f for f in findings if f.rule == "swallowed-errors"]
    assert swallowed == []


def test_go_empty_or_discarded_error_branches_are_flagged(tmp_path: Path) -> None:
    src = tmp_path / "internal"
    src.mkdir(parents=True)
    go_file = src / "runtime.go"
    go_file.write_text(
        """
package runtime

func publish() {
    if err := stepOne(); err != nil {
    }
    if err := stepTwo(); err != nil {
        _ = err
    }
}
""".strip()
        + "\n",
        encoding="utf-8",
    )
    cfg = ScannerConfig(project_root=tmp_path, include_dirs=["internal"])
    findings = AgentNativeDebtScanner(cfg).scan([go_file])

    swallowed = [f for f in findings if f.rule == "swallowed-errors"]
    assert len(swallowed) == 1
    assert swallowed[0].metrics["swallowed_count"] == 2
