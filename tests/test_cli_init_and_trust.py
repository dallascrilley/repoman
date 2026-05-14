"""CLI: --init-config and --trust-low-signal-findings."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

import pytest


def test_cli_init_config_prints_target_snippet(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    from tech_debt_scanner.cli import main

    (tmp_path / "go.mod").write_text("module example.com/x\n", encoding="utf-8")
    (tmp_path / "cmd").mkdir()
    (tmp_path / "internal").mkdir()

    with patch("sys.argv", ["tds", "--project-root", str(tmp_path), "--init-config"]):
        with pytest.raises(SystemExit) as ei:
            main()
        assert ei.value.code == 0

    out = capsys.readouterr().out
    assert "target:" in out
    assert "include_dirs:" in out
    assert "cmd" in out


def test_cli_init_config_write_file(tmp_path: Path) -> None:
    from tech_debt_scanner.cli import main

    (tmp_path / "go.mod").write_text("module x\n", encoding="utf-8")
    (tmp_path / "cmd").mkdir()
    out_path = tmp_path / "hint.yml"

    argv = [
        "tds",
        "--project-root",
        str(tmp_path),
        "--init-config",
        "--write-init-config",
        str(out_path),
    ]

    with patch("sys.argv", argv):
        with pytest.raises(SystemExit) as ei:
            main()
        assert ei.value.code == 0

    text = out_path.read_text(encoding="utf-8")
    assert "target:" in text
    assert "cmd" in text


def test_cli_trust_low_signal_propagates_to_scanner_config(
    tmp_path: Path,
) -> None:
    from tech_debt_scanner.cli import main
    from tech_debt_scanner.core import TechDebtScanner

    captured: dict[str, bool] = {}

    orig_init = TechDebtScanner.__init__

    def _wrap(self, cfg):  # type: ignore[no-untyped-def]
        captured["trust"] = bool(cfg.trust_low_signal_findings)
        orig_init(self, cfg)

    pkg = tmp_path / "svc"
    pkg.mkdir()
    (pkg / "__init__.py").write_text("x=1\n", encoding="utf-8")
    (pkg / "main.py").write_text("print(1)\n", encoding="utf-8")

    argv = [
        "tds",
        "--project-root",
        str(tmp_path),
        "--include-dirs",
        "svc",
        "--format",
        "json",
        "--output-dir",
        str(tmp_path / "reports"),
        "--no-history",
        "--trust-low-signal-findings",
    ]

    with patch("tech_debt_scanner.core.TechDebtScanner.__init__", _wrap):
        with patch("sys.argv", argv):
            with pytest.raises(SystemExit) as exc_info:
                main()

    assert exc_info.value.code == 0
    assert captured["trust"] is True
