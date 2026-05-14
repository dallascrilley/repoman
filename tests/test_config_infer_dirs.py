"""infer_recommended_include_dirs / format_init_config_yaml."""

from __future__ import annotations

from pathlib import Path

import yaml

from tech_debt_scanner.config import (
    format_init_config_yaml,
    infer_recommended_include_dirs,
)


def test_infer_go_module_prefers_existing_layout_roots(tmp_path: Path) -> None:
    (tmp_path / "go.mod").write_text("module x\n", encoding="utf-8")
    for name in ("cmd", "internal", "other"):
        (tmp_path / name).mkdir()

    dirs = infer_recommended_include_dirs(tmp_path)
    assert "cmd" in dirs
    assert "internal" in dirs
    assert "other" not in dirs


def test_infer_swift_via_package_swift_and_swift_under_child(tmp_path: Path) -> None:
    (tmp_path / "Package.swift").write_text(
        "// swift-tools-version: 5.9\n", encoding="utf-8"
    )
    lib = tmp_path / "MyLib"
    lib.mkdir()
    (lib / "Lib.swift").write_text("struct S {}\n", encoding="utf-8")

    dirs = infer_recommended_include_dirs(tmp_path)
    assert "MyLib" in dirs


def test_format_init_config_yaml_parses_as_yaml(tmp_path: Path) -> None:
    (tmp_path / "go.mod").write_text("module x\n", encoding="utf-8")
    (tmp_path / "cmd").mkdir()

    snippet = format_init_config_yaml(tmp_path)
    # Strip comment-only lines so yaml.safe_load sees a document
    stripped = "\n".join(
        line for line in snippet.splitlines() if not line.strip().startswith("#")
    )
    merged = yaml.safe_load(stripped)
    target = merged.get("target") or {}
    ids = target.get("include_dirs")
    assert isinstance(ids, list)
    assert len(ids) >= 1
