"""RepoMan - Comprehensive technical debt analysis and remediation planning."""

__version__ = "1.2.0"
__author__ = "Dallas Crilley"

from repoman.models import (
    DebtFinding,
    ScanResult,
    DebtScore,
    compute_fingerprint,
    BaselineEntry,
    BaselineFile,
    BaselineDiff,
    ReportDiffResult,
)
from repoman.config import ScannerConfig
from repoman.core import RepoManScanner
from repoman.report_differ import ReportDiffer

__all__ = [
    "RepoManScanner",
    "ScannerConfig",
    "DebtFinding",
    "ScanResult",
    "DebtScore",
    "compute_fingerprint",
    "BaselineEntry",
    "BaselineFile",
    "BaselineDiff",
    "ReportDiffResult",
    "ReportDiffer",
    "__version__",
]
