"""Scanner modules for detecting different categories of technical debt."""

from tech_debt_scanner.scanners.base import BaseScanner
from tech_debt_scanner.scanners.code_debt import CodeDebtScanner
from tech_debt_scanner.scanners.architecture_debt import ArchitectureDebtScanner
from tech_debt_scanner.scanners.testing_debt import TestingDebtScanner
from tech_debt_scanner.scanners.documentation_debt import DocumentationDebtScanner
from tech_debt_scanner.scanners.infrastructure_debt import InfrastructureDebtScanner

__all__ = [
    "BaseScanner",
    "CodeDebtScanner",
    "ArchitectureDebtScanner",
    "TestingDebtScanner",
    "DocumentationDebtScanner",
    "InfrastructureDebtScanner",
]
