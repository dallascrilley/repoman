"""Plumbline - Comprehensive technical debt analysis and remediation planning."""

__version__ = "1.0.0"
__author__ = "Plumbline Team"

from plumbline.models import (
    DebtFinding,
    ScanResult,
    DebtScore,
    compute_fingerprint,
    BaselineEntry,
    BaselineFile,
    BaselineDiff,
    ReportDiffResult,
)
from plumbline.config import ScannerConfig
from plumbline.core import PlumblineScanner
from plumbline.report_differ import ReportDiffer

__all__ = [
    "PlumblineScanner",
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
