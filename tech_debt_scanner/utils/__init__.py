"""Utility modules for git operations, file handling, and metrics."""

from tech_debt_scanner.utils.git_utils import GitAnalyzer
from tech_debt_scanner.utils.file_utils import FileCollector, LanguageDetector
from tech_debt_scanner.utils.metrics import (
    calculate_cyclomatic_complexity,
    count_lines,
    detect_duplicates,
    calculate_debt_score,
)

__all__ = [
    "GitAnalyzer",
    "FileCollector",
    "LanguageDetector",
    "calculate_cyclomatic_complexity",
    "count_lines",
    "detect_duplicates",
    "calculate_debt_score",
]
