"""Base scanner class that all debt scanners inherit from."""

from __future__ import annotations

from abc import ABC, abstractmethod
from pathlib import Path
from typing import TYPE_CHECKING, Any

from tech_debt_scanner.models import DebtFinding, compute_fingerprint

if TYPE_CHECKING:
    from tech_debt_scanner.config import ScannerConfig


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

    def _make_finding(
        self,
        *,
        rule: str,
        subcategory: Any,  # DebtSubcategory
        category: Any,  # DebtCategory
        severity: Any,  # Severity
        title: str,
        description: str,
        file_path: str | None = None,
        line_start: int | None = None,
        line_end: int | None = None,
        code_snippet: str | None = None,
        suggested_changes: list[dict[str, Any]] | None = None,
        metrics: dict[str, Any] | None = None,
        remediation: str = "",
        effort_hours: float = 0.0,
        symbol: str | None = None,
        complexity_scope: str | None = None,
        confidence: float = 1.0,
        evidence: list[str] | None = None,
    ) -> DebtFinding:
        """Create a DebtFinding with a stable fingerprint.

        This is the canonical factory for all findings. Scanners MUST use this
        method (or call compute_fingerprint themselves) to ensure every finding
        gets a deterministic cross-scan identity.

        Args:
            rule: Detection rule id (e.g. "high-complexity").
            symbol: Function/class/module name for symbol-level findings.
            confidence: 0.0-1.0 confidence level (default 1.0 = certain).
            evidence: List of evidence strings supporting the finding.
            All other args: passed through to DebtFinding constructor.
        """
        finding = DebtFinding(
            id=self._next_id(),
            category=category,
            subcategory=subcategory,
            severity=severity,
            title=title,
            description=description,
            file_path=file_path,
            line_start=line_start,
            line_end=line_end,
            code_snippet=code_snippet,
            suggested_changes=suggested_changes or [],
            metrics=metrics or {},
            remediation=remediation,
            effort_hours=effort_hours,
            scanner=self.name,
            rule=rule,
            complexity_scope=complexity_scope,
            confidence=confidence,
            evidence=evidence or [],
        )
        finding.fingerprint = compute_fingerprint(
            scanner=self.name,
            rule=rule,
            subcategory=subcategory.value,
            file_path=file_path,
            symbol=symbol,
        )
        return finding

    @abstractmethod
    def scan(self, files: list[Path]) -> list["DebtFinding"]:
        """Scan the given files and return a list of findings.

        Args:
            files: List of file paths to scan.

        Returns:
            A list of DebtFinding objects.
        """
        ...
