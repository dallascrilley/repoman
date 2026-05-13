"""Tech Debt Scanner - Comprehensive technical debt analysis and remediation planning."""

__version__ = "1.0.0"
__author__ = "Tech Debt Scanner Team"

from tech_debt_scanner.models import (
    DebtFinding,
    ScanResult,
    DebtScore,
    compute_fingerprint,
    BaselineEntry,
    BaselineFile,
    BaselineDiff,
    ReportDiffResult,
)
from tech_debt_scanner.config import ScannerConfig
from tech_debt_scanner.core import TechDebtScanner
from tech_debt_scanner.report_differ import ReportDiffer

__all__ = [
    "TechDebtScanner",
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
