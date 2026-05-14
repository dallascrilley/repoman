"""infer_recommended_include_dirs / format_init_config_yaml."""

from __future__ import annotations

from pathlib import Path

import yaml

from tech_debt_scanner.config import (
    format_init_config_yaml,
    infer_recommended_include_dirs,
    infer_suggested_exclude_dir_hints,
)


def test_infer_go_module_prefers_existing_layout_roots(tmp_path: Path) -> None:
    (tmp_path / "go.mod").write_text("module x\n", encoding="utf-8")
    for name in ("cmd", "internal", "other"):
        (tmp_path / name).mkdir()

    dirs = infer_recommended_include_dirs(tmp_path)
    assert "cmd" in dirs
    assert "internal" in dirs
    assert "other" not in dirs


def test_infer_suggested_exclude_dir_hints_reports_only_present_unknown_dirs(
    tmp_path: Path,
) -> None:
    assert infer_suggested_exclude_dir_hints(tmp_path) == []

    noisy = tmp_path / "Pods"
    noisy.mkdir()
    assert infer_suggested_exclude_dir_hints(tmp_path) == ["Pods"]

    (tmp_path / "node_modules").mkdir()
    assert "node_modules" not in infer_suggested_exclude_dir_hints(tmp_path)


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


def test_format_init_config_yaml_documents_exclude_hints(tmp_path: Path) -> None:
    (tmp_path / "Pods").mkdir()
    text = format_init_config_yaml(tmp_path)
    assert "Pods" in text
    assert "exclude_dirs" in text
