"""CLI doctor-collect preview."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

import pytest


def test_doctor_collect_exits_early_without_instantiating_scanner(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    from plumbline.cli import main

    pkg = tmp_path / "svc"
    pkg.mkdir()
    (pkg / "__init__.py").write_text("x=1\n", encoding="utf-8")
    (pkg / "m.py").write_text("print(1)\n", encoding="utf-8")

    argv = [
        "plumbline",
        "--doctor-collect",
        "--project-root",
        str(tmp_path),
        "--include-dirs",
        "svc",
        "--format",
        "console",
        "--output-dir",
        str(tmp_path / "out"),
    ]

    constructed: list[bool] = []

    def ctor(*a, **k):
        constructed.append(True)
        raise AssertionError("full scanner should never start in doctor-collect mode")

    with patch("plumbline.cli.PlumblineScanner", side_effect=ctor):
        with patch("sys.argv", argv):
            with pytest.raises(SystemExit) as ei:
                main()
            assert ei.value.code == 0

    assert not constructed

    stdout = capsys.readouterr().out

    assert "doctor-collect: 2 file" in stdout
    assert "- svc/m.py" in stdout or "- svc/__init__.py" in stdout
