"""File collection and language detection utilities."""

from __future__ import annotations

from fnmatch import fnmatch
from pathlib import Path
from typing import TYPE_CHECKING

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
GENERATED_FILE_GLOBS: tuple[str, ...] = (
    "routeTree.gen.*",
)
GENERATED_PATH_SEGMENTS: tuple[str, ...] = (
    "__generated__",
    ".generated",
)
GENERATED_PATH_MARKERS: tuple[tuple[str, ...], ...] = (
    ("src", "generated"),
    ("app", "generated"),
    ("lib", "generated"),
    ("generated", "prisma"),
)


class FileCollector:
    """Collects source files from a project directory for scanning."""

    def __init__(self, config: "ScannerConfig"):
        self.config = config
        #: Populated after :meth:`collect` — diagnostics (e.g. root fallback).
        self.collection_notes: list[str] = []

    def collect_changed(self, scope: str = "staged") -> list[Path]:
        """Collect only changed/staged source files for pre-commit scans.

        Args:
            scope: One of 'staged', 'unstaged', or 'all'.

        Returns:
            A sorted list of changed Path objects that match inclusion rules.
        """
        self.collection_notes = []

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
            return unique

        if not root_was_covered:
            inferred_roots = self._discover_workspace_roots(root)
            if inferred_roots:
                inferred = self._dedupe_sorted_paths(
                    [
                        file_path
                        for inferred_root in inferred_roots
                        for file_path in self._collect_tree(inferred_root)
                    ]
                )
                if inferred:
                    rel_roots = [str(path.relative_to(root)) for path in inferred_roots]
                    self.collection_notes.append(
                        f"No source files under configured include_dirs "
                        f"{self.config.include_dirs!r}; scanned inferred workspace roots "
                        f"{rel_roots!r} instead of the full project root. "
                        "Narrow scope with target.include_dirs in config.yaml or --include-dirs."
                    )
                    return inferred

            if not self._should_fallback_to_root(root):
                self.collection_notes.append(
                    f"No source files under configured include_dirs {self.config.include_dirs!r}; "
                    "skipped full project-root fallback because the target looks like a large "
                    "workspace/monorepo. Set target.include_dirs in config.yaml or pass "
                    "--include-dirs to choose scope explicitly."
                )
                return []

            fallback = self._dedupe_sorted_paths(self._collect_tree(root))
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
        roots: list[Path] = []
        for child in sorted(root.iterdir(), key=lambda p: p.name):
            if not child.is_dir() or self._is_excluded_dir(child):
                continue

            if child.name in WORKSPACE_ROOT_HINTS:
                roots.append(child)
                continue

            if any((child / marker).exists() for marker in PACKAGE_MARKER_FILES):
                roots.append(child)

        return roots

    def _should_fallback_to_root(self, root: Path) -> bool:
        """Return True only for small/simple layouts where full-root fallback is safe."""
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
        if any(segment in parts for segment in GENERATED_PATH_SEGMENTS):
            return True

        lowered_parts = tuple(part.lower() for part in parts)
        for marker in GENERATED_PATH_MARKERS:
            marker_len = len(marker)
            for idx in range(len(lowered_parts) - marker_len + 1):
                if lowered_parts[idx : idx + marker_len] == marker:
                    return True

        file_name = path.name
        return any(fnmatch(file_name, pattern) for pattern in GENERATED_FILE_GLOBS)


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


def strip_comments(lines: list[str], language: str) -> list[str]:
    """Strip comments from source lines (best-effort, not AST-aware).

    Returns a list of lines with comments removed (or the line itself if unclear).
    """
    line_comment, _block_start = COMMENT_SYNTAX.get(language, ("#", None))
    result = []
    for line in lines:
        # Find the comment marker and remove everything after it
        # This is a naive approach but works well enough for duplication detection
        stripped = line
        for marker in [line_comment, "//"]:
            if marker and marker in line:
                idx = line.index(marker)
                # Don't strip if it looks like a URL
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
