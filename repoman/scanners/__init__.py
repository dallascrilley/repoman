"""Scanner modules for detecting different categories of technical debt."""

from repoman.scanners.base import BaseScanner
from repoman.scanners.code_debt import CodeDebtScanner
from repoman.scanners.architecture_debt import ArchitectureDebtScanner
from repoman.scanners.testing_debt import TestingDebtScanner
from repoman.scanners.documentation_debt import DocumentationDebtScanner
from repoman.scanners.infrastructure_debt import InfrastructureDebtScanner

__all__ = [
    "BaseScanner",
    "CodeDebtScanner",
    "ArchitectureDebtScanner",
    "TestingDebtScanner",
    "DocumentationDebtScanner",
    "InfrastructureDebtScanner",
]
