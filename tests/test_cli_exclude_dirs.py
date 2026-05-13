"""CLI exclude dir merge helper."""

from __future__ import annotations

from tech_debt_scanner.cli import merge_exclude_dirs


def test_merge_exclude_dirs_appends_and_dedupes() -> None:
    base = ["node_modules", "dist"]
    assert merge_exclude_dirs(base, ["artifacts", "node_modules"]) == [
        "node_modules",
        "dist",
        "artifacts",
    ]


def test_merge_exclude_dirs_none_returns_copy() -> None:
    base = ["a", "b"]
    out = merge_exclude_dirs(base, None)
    assert out == ["a", "b"]
    out.append("c")
    assert base == ["a", "b"]
