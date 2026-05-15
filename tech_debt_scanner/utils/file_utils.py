"""File collection and language detection utilities."""

from __future__ import annotations

import re
import sys
from dataclasses import dataclass
from fnmatch import fnmatch
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from tech_debt_scanner.config import ScannerConfig


# Mapping from file extension to programming language
EXTENSION_LANG_MAP: dict[str, str] = {
    ".py": "python",
    ".js": "javascript",
    ".ts": "typescript",
    ".tsx": "typescript",
    ".jsx": "javascript",
    ".java": "java",
    ".rb": "ruby",
    ".go": "go",
    ".rs": "rust",
    ".swift": "swift",
    ".kt": "kotlin",
    ".cs": "csharp",
    ".php": "php",
    ".scala": "scala",
    ".cpp": "cpp",
    ".c": "c",
    ".h": "c",
    ".css": "css",
    ".scss": "scss",
    ".html": "html",
    ".vue": "vue",
    ".svelte": "svelte",
    ".sql": "sql",
    ".sh": "shell",
    ".bash": "shell",
    ".yaml": "yaml",
    ".yml": "yaml",
    ".json": "json",
    ".toml": "toml",
    ".xml": "xml",
    ".md": "markdown",
    ".rst": "restructuredtext",
    ".tf": "terraform",
    ".proto": "protobuf",
    ".graphql": "graphql",
    ".gql": "graphql",
}

# Comment syntax markers per language (for stripping comments)
COMMENT_SYNTAX: dict[str, tuple[str, str | None]] = {
    "python": ("#", '"""'),
    "javascript": ("//", "/*"),
    "typescript": ("//", "/*"),
    "java": ("//", "/*"),
    "ruby": ("#", "=begin"),
    "go": ("//", "/*"),
    "rust": ("//", "/*"),
    "swift": ("//", "/*"),
    "kotlin": ("//", "/*"),
    "csharp": ("//", "/*"),
    "php": ("//", "/*"),
    "scala": ("//", "/*"),
    "cpp": ("//", "/*"),
    "c": ("//", "/*"),
    "shell": ("#", None),
    "yaml": ("#", None),
    "sql": ("--", "/*"),
}

WORKSPACE_ROOT_HINTS: tuple[str, ...] = (
    "cmd",
    "internal",
    "apps",
    "packages",
    "services",
    "libs",
    "modules",
    "desktop",
    "mobile",
    "web",
    "api",
    "backend",
    "frontend",
    "server",
    "client",
    "sdk",
    "crates",
    "pkg",
    "src-tauri",
    "conductor",
    "cloud_modal",
)
WORKSPACE_MARKER_FILES: tuple[str, ...] = (
    "pnpm-workspace.yaml",
    "turbo.json",
    "nx.json",
    "lerna.json",
)
PACKAGE_MARKER_FILES: tuple[str, ...] = (
    "package.json",
    "pyproject.toml",
    "Cargo.toml",
    "go.mod",
    "Gemfile",
    "requirements.txt",
    "setup.py",
    "tsconfig.json",
)

# Common generated artifacts that create noisy, non-actionable debt findings.
GENERATED_FILE_GLOBS: tuple[str, ...] = ("routeTree.gen.*",)
SIGNATURE_GATED_PATH_SEGMENTS: tuple[str, ...] = (
    "__generated__",
    ".generated",
)
SIGNATURE_GATED_PATH_MARKERS: tuple[tuple[str, ...], ...] = (
    ("src", "generated"),
    ("app", "generated"),
    ("lib", "generated"),
)

# Top-level dirs to skip when inferring Python package roots (often non-product code).
SKIP_PYTHON_SRC_ROOT_NAMES: frozenset[str] = frozenset(
    {
        "tests",
        "test",
        "testing",
        "docs",
        "doc",
        "_docs",
        "examples",
        "example",
        "benchmarks",
        "bench",
        "stubs",
    }
)

_PYPROJECT_SECTION_HEAD = re.compile(r"^\s*\[(?P<section>[^\]]+)\]\s*$")


def _fallback_project_distribution_name(pyproject_body: str) -> str | None:
    """Parse [project].name without tomllib (Python < 3.11)."""
    in_project_block = False
    for raw_line in pyproject_body.splitlines():
        line = raw_line.strip()
        m = _PYPROJECT_SECTION_HEAD.match(raw_line)
        if m:
            in_project_block = m.group("section").strip().lower() == "project"
            continue
        if not in_project_block:
            continue
        if not line or line.startswith("#"):
            continue
        if line.startswith("["):
            break
        name_m = re.match(r'^name\s*=\s*["\'](?P<n>[^"\']+)["\']', line)
        if name_m:
            return name_m.group("n").strip()
    return None


def _distribution_dir_aliases(dist_name: str) -> tuple[str, ...]:
    """Plausible on-disk import-package folder names for a distribution name."""
    base = dist_name.strip().lower()
    if not base:
        return ()
    underscored = re.sub(r"[-_.\s]+", "_", base)
    underscored = re.sub(r"[^a-z0-9_]", "", underscored).strip("_")
    compact = re.sub(r"[^a-z0-9]", "", base)
    aliases = {underscored, compact} if underscored else {compact}
    return tuple(sorted(a for a in aliases if a))


def _read_pyproject_distribution_name(path: Path) -> str | None:
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return None
    if sys.version_info >= (3, 11):
        import tomllib

        try:
            data = tomllib.loads(text)
        except Exception:
            return _fallback_project_distribution_name(text)
        project = data.get("project")
        if isinstance(project, dict):
            raw = project.get("name")
            if isinstance(raw, str) and raw.strip():
                return raw.strip()
        tool = data.get("tool")
        if isinstance(tool, dict):
            poetry = tool.get("poetry")
            if isinstance(poetry, dict):
                pname = poetry.get("name")
                if isinstance(pname, str) and pname.strip():
                    return pname.strip()
        return None
    return _fallback_project_distribution_name(text)


KNOWN_GENERATED_PATH_MARKERS: tuple[tuple[str, ...], ...] = (("generated", "prisma"),)
GENERATED_SIGNATURE_MARKERS: tuple[str, ...] = (
    "generated by",
    "auto-generated",
    "autogenerated",
    "do not edit",
    "@generated",
    "codegen",
)


@dataclass(frozen=True)
class WorkspaceRootStrategy:
    """Strategy for discovering likely top-level source roots in a repo."""

    name: str
    max_candidates: int = 8


class FileCollector:
    """Collects source files from a project directory for scanning."""

    def __init__(self, config: "ScannerConfig"):
        self.config = config
        #: Populated after :meth:`collect` — diagnostics (e.g. root fallback).
        self.collection_notes: list[str] = []
        self.suggested_include_dirs: list[str] = []
        self.candidate_source_files_count: int = 0

    def collect_changed(self, scope: str = "staged") -> list[Path]:
        """Collect only changed/staged source files for pre-commit scans.

        Args:
            scope: One of 'staged', 'unstaged', or 'all'.

        Returns:
            A sorted list of changed Path objects that match inclusion rules.
        """
        self.collection_notes = []
        self.suggested_include_dirs = []
        self.candidate_source_files_count = 0

        from tech_debt_scanner.utils.git_utils import GitAnalyzer

        git = GitAnalyzer(self.config.project_root)
        changed_paths = git.get_changed_files(scope=scope)

        files: list[Path] = []
        root = self.config.project_root

        for rel_path in changed_paths:
            file_path = root / rel_path
            if file_path.is_file() and self._should_include(file_path):
                files.append(file_path)

        files.sort()
        return files

    def collect(self) -> list[Path]:
        """Collect all source files matching the configuration.

        If every configured ``include_dirs`` entry is missing or yields no
        matching files, and the project root was not already included, falls
        back to scanning ``project_root`` once (same extension / exclude
        rules). Notes are stored in :attr:`collection_notes`.

        Returns:
            A sorted list of Path objects.
        """
        self.collection_notes = []
        self.suggested_include_dirs = []
        self.candidate_source_files_count = 0
        root = self.config.project_root

        collected: list[Path] = []
        for inc_dir in self.config.include_dirs:
            collected.extend(self._collect_tree(root / inc_dir))

        unique = self._dedupe_sorted_paths(collected)

        root_resolved = root.resolve()
        root_was_covered = False
        for inc_dir in self.config.include_dirs:
            candidate = root / inc_dir
            if candidate.exists() and candidate.resolve() == root_resolved:
                root_was_covered = True
                break

        if unique:
            self.candidate_source_files_count = len(unique)
            return unique

        if not root_was_covered:
            project_candidates = self._dedupe_sorted_paths(self._collect_tree(root))
            self.candidate_source_files_count = len(project_candidates)

            py_roots = self._discover_python_src_layout_roots(root)
            inferred_roots = self._discover_workspace_roots(root)

            # Union Python flat-layout roots with broader workspace inference (td-fade4b).
            combined_roots: list[Path] = []
            seen_root: set[Path] = set()
            for candidate in py_roots + inferred_roots:
                try:
                    key = candidate.resolve()
                except OSError:
                    key = candidate
                if key in seen_root:
                    continue
                seen_root.add(key)
                combined_roots.append(candidate)

            self.suggested_include_dirs = [
                str(path.relative_to(root)) for path in combined_roots[:6]
            ]
            if combined_roots:
                inferred = self._dedupe_sorted_paths(
                    [
                        file_path
                        for inferred_root in combined_roots
                        for file_path in self._collect_tree(inferred_root)
                    ]
                )
                if inferred:
                    self.candidate_source_files_count = len(inferred)
                    rel_roots = [str(path.relative_to(root)) for path in combined_roots]
                    hint = self._scope_hint_from_dirs(rel_roots)
                    if py_roots and inferred_roots:
                        detail = (
                            "merged discovered Python package directories with "
                            "inferred workspace roots"
                        )
                    elif py_roots:
                        detail = "scanned discovered Python package directories (inferred scope)"
                    else:
                        detail = "scanned inferred workspace roots instead of the full project root"
                    self.collection_notes.append(
                        f"No source files under configured include_dirs "
                        f"{self.config.include_dirs!r}; {detail} {rel_roots!r}. {hint}"
                    )
                    return inferred

            if not self._should_fallback_to_root(root):
                self.candidate_source_files_count = 0
                hint = self._scope_hint_from_dirs(self.suggested_include_dirs)
                self.collection_notes.append(
                    f"No source files under configured include_dirs {self.config.include_dirs!r}; "
                    "skipped full project-root fallback because the target looks like a large "
                    f"workspace/monorepo (hypothetical candidate count cleared — widen "
                    "include_dirs or opt into full-root scan): {hint}"
                )
                return []

            fallback = self._dedupe_sorted_paths(self._collect_tree(root))
            if self.candidate_source_files_count == 0:
                self.candidate_source_files_count = len(fallback)
            if fallback:
                self.collection_notes.append(
                    f"No source files under configured include_dirs "
                    f"{self.config.include_dirs!r}; scanned the project root instead. "
                    "Narrow scope with target.include_dirs in config.yaml or --include-dirs."
                )
                return fallback
            self.collection_notes.append(
                f"No source files under include_dirs {self.config.include_dirs!r} or under "
                "the project root with current include_extensions and exclude_dirs."
            )
            return []

        self.collection_notes.append(
            "No source files matched include_extensions under configured paths."
        )
        self.candidate_source_files_count = 0
        return []

    def _collect_tree(self, dir_path: Path) -> list[Path]:
        """Collect matching files under a single directory tree."""
        out: list[Path] = []
        if not dir_path.exists() or not dir_path.is_dir():
            return out
        for file_path in dir_path.rglob("*"):
            if file_path.is_file() and self._should_include(file_path):
                out.append(file_path)
        return out

    def _discover_workspace_roots(self, root: Path) -> list[Path]:
        """Infer top-level workspace/package roots before scanning the full repo."""
        strategies = self._workspace_root_strategies()
        roots: list[Path] = []
        seen: set[Path] = set()

        for strategy in strategies:
            if strategy.name == "hinted-roots":
                candidates = self._discover_hinted_roots(root)
            elif strategy.name == "workspace-manifest-roots":
                candidates = self._discover_workspace_manifest_roots(root)
            elif strategy.name == "language-layout-roots":
                candidates = self._discover_language_layout_roots(root)
            elif strategy.name == "xcode-swift-roots":
                candidates = self._discover_xcode_swift_roots(root)
            elif strategy.name == "python-src-layout-roots":
                candidates = self._discover_python_src_layout_roots(root)
            elif strategy.name == "package-marker-roots":
                candidates = self._discover_package_marker_roots(root)
            else:
                candidates = []

            # Deterministic ordering and bounded candidate fan-out per strategy.
            for candidate in sorted(candidates, key=lambda p: p.name)[
                : strategy.max_candidates
            ]:
                resolved = candidate.resolve()
                if resolved in seen:
                    continue
                seen.add(resolved)
                roots.append(candidate)

        return roots

    @staticmethod
    def _workspace_root_strategies() -> tuple[WorkspaceRootStrategy, ...]:
        """Ordered strategy registry for workspace root discovery."""
        return (
            WorkspaceRootStrategy(name="hinted-roots", max_candidates=8),
            WorkspaceRootStrategy(name="workspace-manifest-roots", max_candidates=8),
            WorkspaceRootStrategy(name="language-layout-roots", max_candidates=6),
            WorkspaceRootStrategy(name="xcode-swift-roots", max_candidates=6),
            WorkspaceRootStrategy(name="python-src-layout-roots", max_candidates=8),
            WorkspaceRootStrategy(name="package-marker-roots", max_candidates=8),
        )

    def _iter_top_level_dirs(self, root: Path) -> list[Path]:
        """Return deterministic, non-excluded top-level directories."""
        return [
            child
            for child in sorted(root.iterdir(), key=lambda p: p.name)
            if child.is_dir() and not self._is_excluded_dir(child)
        ]

    def _discover_hinted_roots(self, root: Path) -> list[Path]:
        """Detect common monorepo/service roots from known directory names."""
        return [
            child
            for child in self._iter_top_level_dirs(root)
            if child.name in WORKSPACE_ROOT_HINTS
        ]

    def _discover_workspace_manifest_roots(self, root: Path) -> list[Path]:
        """Use workspace-level manifests to prioritize convention-based roots."""
        if not any((root / marker).exists() for marker in WORKSPACE_MARKER_FILES):
            return []

        preferred = ("apps", "packages", "services", "libs", "modules")
        top_level = {child.name: child for child in self._iter_top_level_dirs(root)}
        return [top_level[name] for name in preferred if name in top_level]

    def _discover_language_layout_roots(self, root: Path) -> list[Path]:
        """Detect language-specific top-level layouts (Go, Rust)."""
        top_level = {child.name: child for child in self._iter_top_level_dirs(root)}
        candidates: list[Path] = []

        # Go service layouts typically use cmd/ + internal/.
        if (root / "go.mod").exists():
            for name in ("cmd", "internal", "pkg"):
                if name in top_level:
                    candidates.append(top_level[name])

        # Rust workspaces often use crates/.
        if (root / "Cargo.toml").exists() and "crates" in top_level:
            candidates.append(top_level["crates"])

        return candidates

    def _discover_xcode_swift_roots(self, root: Path) -> list[Path]:
        """Pick top-level directories that contain Swift sources (Xcode / SPM at repo root).

        Helps iOS/Mac repos where default ``include_dirs`` miss product folders named
        after the app (e.g. ``Chops/``) instead of conventional ``Sources/``.
        """
        markers = (
            bool(list(root.glob("*.xcodeproj"))) or (root / "Package.swift").is_file()
        )
        if not markers:
            return []
        picks: list[Path] = []
        for child in self._iter_top_level_dirs(root):
            ln = child.name.lower()
            if ln in SKIP_PYTHON_SRC_ROOT_NAMES:
                continue
            # Skip Xcode bundle directories themselves
            if child.suffix == ".xcodeproj":
                continue
            if self._directory_contains_included_sources(child):
                picks.append(child)
        picks.sort(key=lambda p: p.name)
        return picks

    def _directory_contains_included_sources(
        self, dir_path: Path, walk_cap: int = 400
    ) -> bool:
        """True when subtree has at least one file passing :meth:`_should_include`."""
        seen = 0
        try:
            for fp in dir_path.rglob("*"):
                if not fp.is_file():
                    continue
                seen += 1
                if seen > walk_cap:
                    break
                if self._should_include(fp):
                    return True
        except OSError:
            return False
        return False

    def _discover_python_src_layout_roots(self, root: Path) -> list[Path]:
        """Infer top-level Python package dirs (flat layout beside pyproject / setup).

        Targets repos with ``pyproject.toml`` at repo root and a package directory
        (e.g. ``my_pkg/``) that does not carry its own manifest — unlike markers in
        :data:`PACKAGE_MARKER_FILES`, which previously required a nested marker file.
        """
        if not self._python_packaging_signals_at_root(root):
            return []

        alias_set: set[str] = set()
        pp = root / "pyproject.toml"
        if pp.is_file():
            dist = _read_pyproject_distribution_name(pp)
            if dist:
                alias_set.update(_distribution_dir_aliases(dist))

        picks: list[Path] = []
        for child in self._iter_top_level_dirs(root):
            ln = child.name.lower()
            if ln in SKIP_PYTHON_SRC_ROOT_NAMES:
                continue
            if (child / "__init__.py").is_file():
                picks.append(child)
                continue
            if ln in alias_set and self._shallow_python_sources_present(child):
                picks.append(child)

        picks.sort(key=lambda p: p.name)
        if picks:
            resolved_picks: set[Path] = set()
            for p in picks:
                try:
                    resolved_picks.add(p.resolve())
                except OSError:
                    resolved_picks.add(p)
            for extra_name in ("tests", "test"):
                cand = root / extra_name
                if not cand.is_dir() or self._is_excluded_dir(cand):
                    continue
                try:
                    cand_key = cand.resolve()
                except OSError:
                    cand_key = cand
                if cand_key in resolved_picks:
                    continue
                if not self._dir_has_matching_sources(cand):
                    continue
                picks.append(cand)
                resolved_picks.add(cand_key)

            picks.sort(key=lambda p: p.name)
        return picks

    def _dir_has_matching_sources(self, dir_path: Path) -> bool:
        """True when ``dir_path`` contains at least one file passing :meth:`_should_include`."""
        if not dir_path.is_dir():
            return False
        try:
            for file_path in dir_path.rglob("*"):
                if file_path.is_file() and self._should_include(file_path):
                    return True
        except OSError:
            return False
        return False

    @staticmethod
    def _python_packaging_signals_at_root(root: Path) -> bool:
        return (
            (root / "pyproject.toml").is_file()
            or (root / "setup.py").is_file()
            or (root / "setup.cfg").is_file()
        )

    @staticmethod
    def _shallow_python_sources_present(pkg: Path) -> bool:
        """True when ``pkg`` exposes ``.py`` at depth 1--2 without a full-tree walk."""
        try:
            for entry in pkg.iterdir():
                if entry.is_file() and entry.suffix == ".py":
                    return True
                if entry.is_dir():
                    for nested in entry.iterdir():
                        if nested.is_file() and nested.suffix == ".py":
                            return True
        except OSError:
            return False
        return False

    def _discover_package_marker_roots(self, root: Path) -> list[Path]:
        """Detect package/module roots by known language package manifests."""
        return [
            child
            for child in self._iter_top_level_dirs(root)
            if any((child / marker).exists() for marker in PACKAGE_MARKER_FILES)
        ]

    def _should_fallback_to_root(self, root: Path) -> bool:
        """Return True only for small/simple layouts where full-root fallback is safe."""
        if getattr(self.config, "allow_full_project_root", False):
            return True

        if any((root / marker).exists() for marker in WORKSPACE_MARKER_FILES):
            return False

        top_level_dirs = [
            child
            for child in root.iterdir()
            if child.is_dir() and not self._is_excluded_dir(child)
        ]
        if len(top_level_dirs) > 8:
            return False

        return True

    def _is_excluded_dir(self, path: Path) -> bool:
        """Return True when a directory path matches configured excludes."""
        return any(exclude in path.parts for exclude in self.config.exclude_dirs)

    @staticmethod
    def _dedupe_sorted_paths(paths: list[Path]) -> list[Path]:
        """Stable, deterministic ordering; one path per resolved file."""
        by_resolved: dict[Path, Path] = {}
        for p in paths:
            try:
                key = p.resolve()
            except OSError:
                key = p
            by_resolved.setdefault(key, p)
        return sorted(by_resolved.values(), key=lambda x: str(x))

    def _should_include(self, path: Path) -> bool:
        """Check if a file should be included in the scan."""
        # Check extension
        if path.suffix not in self.config.include_extensions:
            return False

        if self._is_generated_artifact(path):
            return False

        # Check exclusion patterns
        path_str = str(path)
        for exclude in self.config.exclude_dirs:
            if f"/{exclude}/" in path_str or path_str.startswith(f"{exclude}/"):
                return False
            # Also check if any parent directory matches
            if exclude in path.parts:
                return False

        return True

    def _is_generated_artifact(self, path: Path) -> bool:
        """Return True for common generated-code artifacts that should not be scored."""
        parts = path.parts
        lowered_parts = tuple(part.lower() for part in parts)
        for marker in KNOWN_GENERATED_PATH_MARKERS:
            marker_len = len(marker)
            for idx in range(len(lowered_parts) - marker_len + 1):
                if lowered_parts[idx : idx + marker_len] == marker:
                    return True

        if any(segment in parts for segment in SIGNATURE_GATED_PATH_SEGMENTS):
            return self._has_generated_signature(path)

        for marker in SIGNATURE_GATED_PATH_MARKERS:
            marker_len = len(marker)
            for idx in range(len(lowered_parts) - marker_len + 1):
                if lowered_parts[idx : idx + marker_len] == marker:
                    return self._has_generated_signature(path)

        file_name = path.name
        return any(fnmatch(file_name, pattern) for pattern in GENERATED_FILE_GLOBS)

    def _has_generated_signature(self, path: Path) -> bool:
        """Return True when a file contains a common generated-code marker."""
        try:
            with open(path, encoding="utf-8") as handle:
                head = handle.read(1024).lower()
        except Exception:
            return False
        return any(marker in head for marker in GENERATED_SIGNATURE_MARKERS)

    def _scope_hint_from_dirs(self, dirs: list[str]) -> str:
        """Return a concise, copy-paste include-dirs hint."""
        return format_include_dirs_hint(dirs)


def collection_notes_indicate_inferred_scope(collection_notes: list[str]) -> bool:
    """True when :class:`FileCollector` used inferred roots or Python layout discovery.

    Notes are matched conservatively so console/markdown scope styling and
    ``scan_quality`` reasons stay aligned when ``include_dirs`` missed and the
    collector substituted discovered directories.
    """
    for raw in collection_notes:
        note = raw.lower()
        if "inferred workspace roots" in note:
            return True
        if "discovered python package directories" in note:
            return True
        if "merged discovered python package" in note:
            return True
    return False


def format_include_dirs_hint(dirs: list[str]) -> str:
    """Concise copy-paste hint for CLI and YAML ``include_dirs`` (shared with collectors and core)."""
    cleaned = [d for d in dirs if d and d not in {".", "./"}][:6]
    if cleaned:
        joined = " ".join(cleaned)
        return (
            "Try: "
            f"`tech-debt-scan --include-dirs {joined}` or set "
            f"`target.include_dirs: [{', '.join(repr(d) for d in cleaned)}]` in config.yaml."
        )
    return (
        "Set target.include_dirs in config.yaml or pass --include-dirs "
        "to choose scope explicitly."
    )


def build_scan_scope_banner(result: Any) -> str:
    """Explain how grading maps to corpus (scanned vs candidate, inferred scope, NA score)."""
    inferred = bool(getattr(result, "used_inferred_workspace_roots"))
    cand = int(getattr(result, "candidate_source_files", 0) or 0)
    scanned = int(getattr(result, "total_files_scanned", 0) or 0)
    cov = float(getattr(result, "source_coverage_pct", 0.0) or 0.0)
    score_status = getattr(result, "score_status", "applicable")

    if score_status == "not_applicable":
        base = (
            f"Debt score not assessed: scanned {scanned} file(s). "
            f"Hypothetical extension-matched repo files seen during probe: {cand}. "
            f"Inferred/discovered roots during collection: {'yes' if inferred else 'no'}."
        )
    else:
        base = (
            f"Grade/debt computed from {scanned} scanned file(s) vs {cand} candidate-eligible files "
            f"({cov:.1f}% coverage); inferred/discovered roots: {'yes' if inferred else 'no'}."
        )

    cap_adj = int(getattr(result, "micro_repo_cap_findings_adjusted", 0) or 0)
    if cap_adj <= 0:
        return base
    return (
        f"{base} "
        f"This scan applied the micro-repo severity ceiling to {cap_adj} finding(s)—"
        f"broad corpus rules were capped because the codebase is small "
        f"(configure impact.micro_repo_severity_caps in config.yaml)."
    )


class LanguageDetector:
    """Detects the programming language of a source file."""

    @staticmethod
    def detect(file_path: Path) -> str:
        """Detect the language of a file from its extension.

        Returns 'unknown' if the language cannot be determined.
        """
        return EXTENSION_LANG_MAP.get(file_path.suffix, "unknown")

    @staticmethod
    def get_comment_syntax(language: str) -> tuple[str, str | None]:
        """Get the comment syntax (line_comment, block_comment_start) for a language."""
        return COMMENT_SYNTAX.get(language, ("#", None))

    @staticmethod
    def is_source_file(file_path: Path) -> bool:
        """Check if a file is a recognized source file."""
        return file_path.suffix in EXTENSION_LANG_MAP


def read_file_lines(file_path: Path) -> list[str]:
    """Read a file and return its lines, handling encoding issues gracefully."""
    try:
        with open(file_path, encoding="utf-8") as f:
            return f.readlines()
    except UnicodeDecodeError:
        try:
            with open(file_path, encoding="latin-1") as f:
                return f.readlines()
        except Exception:
            return []
    except Exception:
        return []


def extract_code_snippet(
    lines: list[str],
    start_line: int | None = None,
    end_line: int | None = None,
    max_lines: int = 20,
    context_lines: int = 3,
) -> str | None:
    """Extract a code snippet from source lines.

    Args:
        lines: Full list of source lines.
        start_line: 1-based start line of the finding (inclusive).
        end_line: 1-based end line of the finding (inclusive).
        max_lines: Maximum lines to include before truncating.
        context_lines: Extra lines of context before/after.

    Returns:
        Formatted snippet string with line numbers, or None if no valid range.
    """
    if not lines or start_line is None:
        return None

    total = len(lines)
    # Clamp to valid range
    s = max(1, start_line - context_lines)
    e = min(total, (end_line or start_line) + context_lines)

    if e < s:
        return None

    # Truncate if block is too long
    truncated = False
    if e - s + 1 > max_lines:
        e = s + max_lines - 1
        truncated = True

    snippet_lines = []
    for i in range(s - 1, e):
        line_num = i + 1
        line_text = lines[i].rstrip("\n").rstrip("\r")
        # Show a marker on the finding lines
        marker = ">>>" if start_line <= line_num <= (end_line or start_line) else "   "
        snippet_lines.append(f"{marker} {line_num:4d} | {line_text}")

    if truncated:
        snippet_lines.append(f"      ... ({total - e} more lines)")

    return "\n".join(snippet_lines)


def _marker_in_string(line: str, marker_idx: int) -> bool:
    """Return True if the character at marker_idx is inside a string literal."""
    in_string: str | None = None
    i = 0
    while i < marker_idx:
        ch = line[i]
        if in_string:
            if ch == "\\" and in_string != "'":
                i += 2
                continue
            if ch == in_string:
                in_string = None
        else:
            if ch in ('"', "'"):
                in_string = ch
        i += 1
    return in_string is not None


def strip_comments(lines: list[str], language: str) -> list[str]:
    """Strip comments from source lines (best-effort, not AST-aware).

    Returns a list of lines with comments removed (or the line itself if unclear).
    Skips markers that appear inside string literals.
    """
    line_comment, _block_start = COMMENT_SYNTAX.get(language, ("#", None))
    result = []
    for line in lines:
        stripped = line
        for marker in [line_comment, "//"]:
            if not marker or marker not in line:
                continue
            idx = line.index(marker)
            if _marker_in_string(line, idx):
                continue
            before = line[:idx].rstrip()
            if (
                before
                and not before.endswith("http:")
                and not before.endswith("https:")
            ):
                stripped = line[:idx] + "\n" if line.endswith("\n") else line[:idx]
                break
        result.append(stripped)
    return result
