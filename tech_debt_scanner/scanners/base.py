"""Base scanner class that all debt scanners inherit from."""

from __future__ import annotations

from abc import ABC, abstractmethod
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from tech_debt_scanner.config import ScannerConfig
    from tech_debt_scanner.models import DebtFinding


class BaseScanner(ABC):
    """Abstract base class for all tech debt scanners."""

    name: str = "base"
    category: str = "unknown"

    def __init__(self, config: "ScannerConfig"):
        self.config = config
        self._findings: list["DebtFinding"] = []
        self._counter = 0

    def _next_id(self) -> str:
        """Generate a unique finding ID scoped to this scanner."""
        self._counter += 1
        return f"{self.name}-{self._counter:04d}"

    @abstractmethod
    def scan(self, files: list[Path]) -> list["DebtFinding"]:
        """Scan the given files and return a list of findings.

        Args:
            files: List of file paths to scan.

        Returns:
            A list of DebtFinding objects.
        """
        ...
