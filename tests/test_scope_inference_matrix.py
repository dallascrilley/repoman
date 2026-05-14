"""Regression matrix for ``infer_recommended_include_dirs`` / ``format_init_config_yaml``."""

from __future__ import annotations

from pathlib import Path

import pytest

from tech_debt_scanner.config import (
    format_init_config_yaml,
    infer_recommended_include_dirs,
)

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "scope_inference"

CASES: list[tuple[str, list[str]]] = [
    ("python_flat_pkg", ["acme_pkg", "tests"]),
    ("go_service", ["cmd", "internal"]),
    ("rust_workspace_crates", ["crates"]),
    ("rust_single_crate", ["src"]),
    ("pnpm_monorepo", ["apps", "packages"]),
    ("bare_fallback", ["src", "lib", "app"]),
    ("mixed_go_python", ["cmd", "internal", "widget_lib", "tests"]),
]


@pytest.mark.parametrize("name,expected", CASES)
def test_infer_recommended_include_dirs_fixture_matrix(
    name: str, expected: list[str]
) -> None:
    assert infer_recommended_include_dirs(FIXTURES / name) == expected


def test_format_init_config_yaml_embeds_fixture_inference() -> None:
    text = format_init_config_yaml(FIXTURES / "pnpm_monorepo")
    assert "apps" in text
    assert "packages" in text
    assert "include_dirs" in text

    text_py = format_init_config_yaml(FIXTURES / "python_flat_pkg")
    assert "acme_pkg" in text_py
    assert "tests" in text_py
