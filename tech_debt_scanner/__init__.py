"""Tech Debt Scanner - Comprehensive technical debt analysis and remediation planning."""

__version__ = "1.0.0"
__author__ = "Tech Debt Scanner Team"

from tech_debt_scanner.models import DebtFinding, ScanResult, DebtScore, compute_fingerprint
from tech_debt_scanner.config import ScannerConfig
from tech_debt_scanner.core import TechDebtScanner

__all__ = [
    "TechDebtScanner",
    "ScannerConfig",
    "DebtFinding",
    "ScanResult",
    "DebtScore",
    "compute_fingerprint",
    "__version__",
]
