"""Tests for FileCollector full-scan fallback when include_dirs match nothing."""

from __future__ import annotations

from pathlib import Path

import pytest

from tech_debt_scanner.config import ScannerConfig
from tech_debt_scanner.scanners.code_debt import CodeDebtScanner
from tech_debt_scanner.utils.file_utils import (
    FileCollector,
    collection_notes_indicate_inferred_scope,
)


def test_collect_falls_back_to_project_root_when_include_dirs_missing(
    tmp_path: Path,
) -> None:
    (tmp_path / "module.py").write_text("x = 1\n", encoding="utf-8")
    cfg = ScannerConfig(
        project_root=tmp_path,
        include_dirs=["src", "lib", "app"],
        include_extensions=[".py"],
    )
    collector = FileCollector(cfg)
    files = collector.collect()

    assert len(files) == 1
    assert files[0].name == "module.py"
    assert len(collector.collection_notes) == 1
    assert "project root" in collector.collection_notes[0].lower()


def test_collect_no_fallback_when_project_root_already_in_include_dirs(
    tmp_path: Path,
) -> None:
    (tmp_path / "root.py").write_text("a = 1\n", encoding="utf-8")
    cfg = ScannerConfig(
        project_root=tmp_path,
        include_dirs=["."],
        include_extensions=[".py"],
    )
    collector = FileCollector(cfg)
    files = collector.collect()

    assert len(files) == 1
    assert not collector.collection_notes


def test_collect_note_when_root_covered_but_no_matching_extensions(
    tmp_path: Path,
) -> None:
    (tmp_path / "readme.txt").write_text("hello\n", encoding="utf-8")
    cfg = ScannerConfig(
        project_root=tmp_path,
        include_dirs=["."],
        include_extensions=[".py"],
    )
    collector = FileCollector(cfg)
    files = collector.collect()

    assert files == []
    assert len(collector.collection_notes) == 1
    assert "include_extensions" in collector.collection_notes[0]


def test_collect_note_after_fallback_still_empty(tmp_path: Path) -> None:
    (tmp_path / "notes.txt").write_text("nope\n", encoding="utf-8")
    cfg = ScannerConfig(
        project_root=tmp_path,
        include_dirs=["src"],
        include_extensions=[".py"],
    )
    collector = FileCollector(cfg)
    files = collector.collect()

    assert files == []
    assert len(collector.collection_notes) == 1
    assert "project root" in collector.collection_notes[0].lower()


def test_exclude_dir_skips_subtree(tmp_path: Path) -> None:
    """exclude_dirs matches any path segment (e.g. hub-style artifacts/)."""
    (tmp_path / "artifacts" / "nested").mkdir(parents=True)
    (tmp_path / "artifacts" / "nested" / "noise.py").write_text(
        "x = 1\n", encoding="utf-8"
    )
    (tmp_path / "lib").mkdir()
    (tmp_path / "lib" / "real.py").write_text("y = 1\n", encoding="utf-8")
    cfg = ScannerConfig(
        project_root=tmp_path,
        include_dirs=["lib", "artifacts"],
        include_extensions=[".py"],
        exclude_dirs=["artifacts"],
    )
    collector = FileCollector(cfg)
    files = collector.collect()
    assert [p.name for p in files] == ["real.py"]


def test_generated_artifacts_are_skipped_by_default(tmp_path: Path) -> None:
    """Common generated frontend/ORM artifacts should not be scored as source debt."""
    (tmp_path / "src" / "generated" / "prisma").mkdir(parents=True)
    (tmp_path / "src" / "generated" / "prisma" / "client.ts").write_text(
        "export const prisma = {};\n",
        encoding="utf-8",
    )
    (tmp_path / "src" / "routes").mkdir(parents=True)
    (tmp_path / "src" / "routes" / "routeTree.gen.ts").write_text(
        "export const routeTree = {};\n",
        encoding="utf-8",
    )
    (tmp_path / "src" / "real.ts").write_text(
        "export const real = 1;\n",
        encoding="utf-8",
    )
    cfg = ScannerConfig(
        project_root=tmp_path,
        include_dirs=["src"],
        include_extensions=[".ts"],
    )
    collector = FileCollector(cfg)

    files = collector.collect()

    assert [str(p.relative_to(tmp_path)) for p in files] == ["src/real.ts"]


def test_generated_prisma_artifacts_do_not_produce_code_debt_findings(
    tmp_path: Path,
) -> None:
    """Generated ORM output should not create actionable complexity/size debt."""
    generated = tmp_path / "src" / "generated" / "prisma" / "client.ts"
    generated.parent.mkdir(parents=True)
    generated.write_text("export const line = 1;\n" * 6001, encoding="utf-8")
    cfg = ScannerConfig(
        project_root=tmp_path,
        include_dirs=["src"],
        include_extensions=[".ts"],
    )
    collector = FileCollector(cfg)

    files = collector.collect()
    findings = CodeDebtScanner(cfg).scan(files)

    assert files == []
    assert findings == []


def test_generated_suffix_alone_does_not_exclude_real_source_files(
    tmp_path: Path,
) -> None:
    """A handwritten file named *.generated.* should still be scanned."""
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "auth.generated.py").write_text(
        "def authenticate():\n    return True\n",
        encoding="utf-8",
    )
    cfg = ScannerConfig(
        project_root=tmp_path,
        include_dirs=["src"],
        include_extensions=[".py"],
    )
    collector = FileCollector(cfg)

    files = collector.collect()

    assert [str(p.relative_to(tmp_path)) for p in files] == ["src/auth.generated.py"]


def test_generated_directory_without_signature_does_not_exclude_real_source(
    tmp_path: Path,
) -> None:
    (tmp_path / "src" / "generated").mkdir(parents=True)
    file_path = tmp_path / "src" / "generated" / "auth.py"
    file_path.write_text("def authenticate():\n    return True\n", encoding="utf-8")
    cfg = ScannerConfig(
        project_root=tmp_path,
        include_dirs=["src"],
        include_extensions=[".py"],
    )
    collector = FileCollector(cfg)

    files = collector.collect()

    assert [str(p.relative_to(tmp_path)) for p in files] == ["src/generated/auth.py"]


def test_generated_directory_with_signature_is_excluded(tmp_path: Path) -> None:
    (tmp_path / "src" / "generated").mkdir(parents=True)
    file_path = tmp_path / "src" / "generated" / "client.py"
    file_path.write_text(
        "# Generated by codegen. Do not edit.\nvalue = 1\n",
        encoding="utf-8",
    )
    cfg = ScannerConfig(
        project_root=tmp_path,
        include_dirs=["src"],
        include_extensions=[".py"],
    )
    collector = FileCollector(cfg)

    files = collector.collect()

    assert files == []


def test_collect_prefers_inferred_workspace_roots_over_full_root_fallback(
    tmp_path: Path,
) -> None:
    (tmp_path / "apps" / "web").mkdir(parents=True)
    (tmp_path / "apps" / "web" / "page.ts").write_text(
        "export const page = 1;\n",
        encoding="utf-8",
    )
    (tmp_path / "packages" / "ui").mkdir(parents=True)
    (tmp_path / "packages" / "ui" / "button.ts").write_text(
        "export const button = 1;\n",
        encoding="utf-8",
    )
    cfg = ScannerConfig(
        project_root=tmp_path,
        include_dirs=["src", "lib", "app"],
        include_extensions=[".ts"],
    )
    collector = FileCollector(cfg)

    files = collector.collect()

    assert [str(p.relative_to(tmp_path)) for p in files] == [
        "apps/web/page.ts",
        "packages/ui/button.ts",
    ]
    assert len(collector.collection_notes) == 1
    assert "inferred workspace roots" in collector.collection_notes[0]
    assert "--include-dirs apps packages" in collector.collection_notes[0]


def test_collect_infers_cmd_and_internal_roots(tmp_path: Path) -> None:
    (tmp_path / "cmd" / "svc").mkdir(parents=True)
    (tmp_path / "cmd" / "svc" / "main.go").write_text(
        "package main\nfunc main() {}\n",
        encoding="utf-8",
    )
    (tmp_path / "internal" / "api").mkdir(parents=True)
    (tmp_path / "internal" / "api" / "handler.go").write_text(
        "package api\nfunc Handle() {}\n",
        encoding="utf-8",
    )
    cfg = ScannerConfig(
        project_root=tmp_path,
        include_dirs=["src", "lib", "app"],
        include_extensions=[".go"],
    )
    collector = FileCollector(cfg)

    files = collector.collect()

    assert [str(p.relative_to(tmp_path)) for p in files] == [
        "cmd/svc/main.go",
        "internal/api/handler.go",
    ]
    assert any(
        "inferred workspace roots" in note for note in collector.collection_notes
    )


def test_workspace_root_strategy_registry_has_expected_strategies(
    tmp_path: Path,
) -> None:
    cfg = ScannerConfig(
        project_root=tmp_path,
        include_dirs=["src"],
        include_extensions=[".py"],
    )
    collector = FileCollector(cfg)

    strategies = collector._workspace_root_strategies()  # noqa: SLF001

    assert len(strategies) == 6
    assert [s.name for s in strategies] == [
        "hinted-roots",
        "workspace-manifest-roots",
        "language-layout-roots",
        "xcode-swift-roots",
        "python-src-layout-roots",
        "package-marker-roots",
    ]


def test_collect_infers_flat_python_pkg_matching_pyproject_name(tmp_path: Path) -> None:
    """Flat layout: root pyproject + package dir aligned with distribution name."""
    (tmp_path / "pyproject.toml").write_text(
        '[project]\nname = "tech-debt-scanner"\nversion = "0.1.0"\n',
        encoding="utf-8",
    )
    pkg = tmp_path / "tech_debt_scanner"
    pkg.mkdir()
    (pkg / "core.py").write_text('VERSION = "0.1.0"\n', encoding="utf-8")

    cfg = ScannerConfig(
        project_root=tmp_path,
        include_dirs=["src", "lib", "app"],
        include_extensions=[".py"],
    )
    collector = FileCollector(cfg)
    files = collector.collect()

    assert len(files) == 1
    assert files[0].name == "core.py"


def test_collect_flat_python_layout_unions_sibling_tests_dir(tmp_path: Path) -> None:
    """Sibling tests/ beside inferred package roots is in scope (coverage parity, td-1453d2)."""
    (tmp_path / "pyproject.toml").write_text(
        '[project]\nname = "demo-app"\nversion = "0.1.0"\n',
        encoding="utf-8",
    )
    pkg = tmp_path / "demo_app"
    pkg.mkdir()
    (pkg / "__init__.py").write_text('"""app"""\n', encoding="utf-8")
    (pkg / "main.py").write_text("def run() -> None: ...\n", encoding="utf-8")

    tests = tmp_path / "tests"
    tests.mkdir()
    (tests / "test_main.py").write_text(
        "def test_run() -> None: ...\n", encoding="utf-8"
    )

    cfg = ScannerConfig(
        project_root=tmp_path,
        include_dirs=["src", "lib", "app"],
        include_extensions=[".py"],
    )
    collector = FileCollector(cfg)
    files = collector.collect()

    rels = {str(p.relative_to(tmp_path)).replace("\\", "/") for p in files}
    assert "demo_app/main.py" in rels
    assert "tests/test_main.py" in rels
    assert "demo_app/__init__.py" in rels


def test_collect_infers_flat_python_pkg_with_top_level_init(tmp_path: Path) -> None:
    """Package dir carries __init__.py (no nested pyproject.toml required)."""
    (tmp_path / "pyproject.toml").write_text(
        '[project]\nname = "something-else"\nversion = "0.1.0"\n',
        encoding="utf-8",
    )
    pkg = tmp_path / "mypkg"
    pkg.mkdir()
    (pkg / "__init__.py").write_text('"""pkg"""\n', encoding="utf-8")
    (pkg / "util.py").write_text("X = 1\n", encoding="utf-8")

    cfg = ScannerConfig(
        project_root=tmp_path,
        include_dirs=["src"],
        include_extensions=[".py"],
    )
    collector = FileCollector(cfg)
    files = collector.collect()

    assert {p.name for p in files} == {"__init__.py", "util.py"}


def test_python_src_layout_roots_runs_before_package_marker_strategy(
    tmp_path: Path,
) -> None:
    cfg = ScannerConfig(
        project_root=tmp_path,
        include_dirs=["src"],
        include_extensions=[".py"],
    )
    names = [
        s.name for s in FileCollector(cfg)._workspace_root_strategies()
    ]  # noqa: SLF001
    assert names.index("python-src-layout-roots") < names.index("package-marker-roots")


def test_workspace_root_discovery_is_deterministic_and_bounded(tmp_path: Path) -> None:
    # More than 8 hinted dirs; discovery should be deterministic and capped.
    hinted = [
        "apps",
        "packages",
        "services",
        "libs",
        "modules",
        "desktop",
        "mobile",
        "web",
        "api",
        "frontend",
    ]
    for name in hinted:
        (tmp_path / name).mkdir(parents=True)
        (tmp_path / name / "main.py").write_text("x = 1\n", encoding="utf-8")

    cfg = ScannerConfig(
        project_root=tmp_path,
        include_dirs=["src", "lib", "app"],
        include_extensions=[".py"],
    )
    collector = FileCollector(cfg)

    first = [
        str(p.relative_to(tmp_path))
        for p in collector._discover_workspace_roots(tmp_path)
    ]  # noqa: SLF001
    second = [
        str(p.relative_to(tmp_path))
        for p in collector._discover_workspace_roots(tmp_path)
    ]  # noqa: SLF001

    assert first == second
    assert len(first) <= 8
    assert first == sorted(first)


def test_discover_xcode_swift_roots_finds_nested_swift_product_dirs(
    tmp_path: Path,
) -> None:
    (tmp_path / "App.xcodeproj").mkdir()
    chops = tmp_path / "Chops"
    chops.mkdir()
    (chops / "Main.swift").write_text(
        "// root\nfinal class Foo {}\n",
        encoding="utf-8",
    )
    cfg = ScannerConfig(
        project_root=tmp_path,
        include_dirs=["src"],
        include_extensions=[".swift"],
    )
    collector = FileCollector(cfg)

    roots = collector._discover_xcode_swift_roots(tmp_path)  # noqa: SLF001
    resolved = {p.resolve() for p in roots}
    assert chops.resolve() in resolved


def test_collect_skips_full_root_fallback_for_large_workspace_without_inferred_roots(
    tmp_path: Path,
) -> None:
    for idx in range(9):
        workspace_dir = tmp_path / f"workspace_{idx}"
        workspace_dir.mkdir()
        (workspace_dir / f"module_{idx}.py").write_text("x = 1\n", encoding="utf-8")
    cfg = ScannerConfig(
        project_root=tmp_path,
        include_dirs=["src", "lib", "app"],
        include_extensions=[".py"],
    )
    collector = FileCollector(cfg)

    files = collector.collect()

    assert files == []
    assert collector.candidate_source_files_count == 0
    assert len(collector.collection_notes) == 1
    assert "skipped full project-root fallback" in collector.collection_notes[0]
    assert "include_dirs" in collector.collection_notes[0]


@pytest.mark.parametrize(
    "inc",
    [".", "./"],
)
def test_dot_include_paths_cover_root(tmp_path: Path, inc: str) -> None:
    """Both '.' and './' should count as scanning the project root."""
    (tmp_path / "a.py").write_text("1\n", encoding="utf-8")
    cfg = ScannerConfig(
        project_root=tmp_path,
        include_dirs=[inc],
        include_extensions=[".py"],
    )
    collector = FileCollector(cfg)
    files = collector.collect()
    assert len(files) == 1
    assert not collector.collection_notes


def test_allow_full_project_root_unlocks_deep_tree_fallback(tmp_path: Path) -> None:
    for idx in range(9):
        workspace_dir = tmp_path / f"workspace_{idx}"
        workspace_dir.mkdir()
        (workspace_dir / f"module_{idx}.py").write_text("x = 1\n", encoding="utf-8")
    cfg = ScannerConfig(
        project_root=tmp_path,
        include_dirs=["src", "lib", "app"],
        include_extensions=[".py"],
        allow_full_project_root=True,
    )
    collector = FileCollector(cfg)

    files = collector.collect()

    assert len(files) == 9
    assert "project root" in collector.collection_notes[0].lower()


def test_collect_merges_python_package_roots_with_workspace_hints(
    tmp_path: Path,
) -> None:
    (tmp_path / "pyproject.toml").write_text(
        '[project]\nname = "demo"\nversion = "0.1.0"\n',
        encoding="utf-8",
    )
    pkg = tmp_path / "demo"
    pkg.mkdir()
    (pkg / "__init__.py").write_text('"""demo"""\n', encoding="utf-8")
    (pkg / "api.py").write_text("API = True\n", encoding="utf-8")

    (tmp_path / "apps" / "web").mkdir(parents=True)
    (tmp_path / "apps" / "web" / "page.ts").write_text(
        "export default () => {}\n",
        encoding="utf-8",
    )

    cfg = ScannerConfig(
        project_root=tmp_path,
        include_dirs=["src", "lib", "app"],
        include_extensions=[".py", ".ts"],
    )
    collector = FileCollector(cfg)
    files = collector.collect()

    rels = sorted(str(p.relative_to(tmp_path)).replace("\\", "/") for p in files)

    assert "apps/web/page.ts" in rels
    assert any(rel.startswith("demo/") for rel in rels)

    merged_note = collector.collection_notes[0].lower()
    assert "merged discovered python package" in merged_note
    assert "inferred workspace roots" in merged_note


def test_collect_python_package_inference_triggers_inferred_scope_detection(
    tmp_path: Path,
) -> None:
    """Flat Python layout without workspace-manifest hints still counts as inferred scope."""
    (tmp_path / "pyproject.toml").write_text(
        '[project]\nname = "demo"\nversion = "0.1.0"\n',
        encoding="utf-8",
    )
    pkg = tmp_path / "demo"
    pkg.mkdir()
    (pkg / "__init__.py").write_text('"""demo"""\n', encoding="utf-8")

    cfg = ScannerConfig(
        project_root=tmp_path,
        include_dirs=["src", "lib", "app"],
        include_extensions=[".py"],
    )
    collector = FileCollector(cfg)
    files = collector.collect()

    assert len(files) >= 1
    note_lower = collector.collection_notes[0].lower()
    assert "discovered python package directories" in note_lower
    assert collection_notes_indicate_inferred_scope(collector.collection_notes)
