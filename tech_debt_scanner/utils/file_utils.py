"""File collection and language detection utilities."""

from __future__ import annotations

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


class FileCollector:
    """Collects source files from a project directory for scanning."""

    def __init__(self, config: "ScannerConfig"):
        self.config = config

    def collect_changed(self, scope: str = "staged") -> list[Path]:
        """Collect only changed/staged source files for pre-commit scans.

        Args:
            scope: One of 'staged', 'unstaged', or 'all'.

        Returns:
            A sorted list of changed Path objects that match inclusion rules.
        """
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

        Returns:
            A sorted list of Path objects.
        """
        files: list[Path] = []
        root = self.config.project_root

        for inc_dir in self.config.include_dirs:
            dir_path = root / inc_dir
            if not dir_path.exists():
                continue

            for file_path in dir_path.rglob("*"):
                if file_path.is_file() and self._should_include(file_path):
                    files.append(file_path)

        # Sort for deterministic output
        files.sort()
        return files

    def _should_include(self, path: Path) -> bool:
        """Check if a file should be included in the scan."""
        # Check extension
        if path.suffix not in self.config.include_extensions:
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
