"""Utility modules for git operations, file handling, and metrics."""

from plumbline.utils.git_utils import GitAnalyzer
from plumbline.utils.file_utils import FileCollector, LanguageDetector
from plumbline.utils.metrics import (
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
