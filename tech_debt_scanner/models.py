"""Data models for tech debt findings, scan results, and debt scoring."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any


class Severity(str, Enum):
    """Severity levels for debt findings."""

    CRITICAL = "critical"
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"

    @property
    def weight(self) -> int:
        weights = {"critical": 100, "high": 50, "medium": 20, "low": 5}
        return weights[self.value]

    @property
    def emoji(self) -> str:
        emojis = {"critical": "🔴", "high": "🟠", "medium": "🟡", "low": "🟢"}
        return emojis[self.value]


class DebtCategory(str, Enum):
    """Top-level categories of technical debt."""

    CODE = "code"
    ARCHITECTURE = "architecture"
    TESTING = "testing"
    DOCUMENTATION = "documentation"
    INFRASTRUCTURE = "infrastructure"


class DebtSubcategory(str, Enum):
    """Subcategories within each debt category."""

    # Code debt
    DUPLICATION = "duplication"
    COMPLEXITY = "complexity"
    STRUCTURE = "structure"
    CODE_SMELLS = "code_smells"

    # Architecture debt
    DESIGN_FLAWS = "design_flaws"
    TECHNOLOGY_DEBT = "technology_debt"
    DEPENDENCY_ISSUES = "dependency_issues"

    # Testing debt
    COVERAGE_GAPS = "coverage_gaps"
    TEST_QUALITY = "test_quality"
    MISSING_TESTS = "missing_tests"

    # Documentation debt
    MISSING_DOCS = "missing_docs"
    OUTDATED_DOCS = "outdated_docs"
    POOR_DOCS = "poor_docs"

    # Infrastructure debt
    DEPLOYMENT = "deployment"
    MONITORING = "monitoring"
    CI_CD = "ci_cd"


@dataclass
class DebtFinding:
    """A single technical debt finding."""

    id: str
    category: DebtCategory
    subcategory: DebtSubcategory
    severity: Severity
    title: str
    description: str

    # Location (optional — some debt is project-wide)
    file_path: str | None = None
    line_start: int | None = None
    line_end: int | None = None

    # Quantifiable metrics
    metrics: dict[str, Any] = field(default_factory=dict)

    # Remediation guidance
    remediation: str = ""
    effort_hours: float = 0.0

    # Calculated during impact analysis
    impact_score: float = 0.0
    annual_cost: float = 0.0
    roi_months: float = 0.0

    # Metadata
    scanner: str = ""
    detected_at: str = field(default_factory=lambda: datetime.now().isoformat())

    def __hash__(self) -> int:
        return hash(self.id)


@dataclass
class DebtScore:
    """Overall debt score with component breakdowns."""

    total: int = 1000  # 1000 = clean, 0 = maximum debt
    categories: dict[str, int] = field(default_factory=dict)

    # Trend data
    previous_score: int | None = None
    delta: int = 0

    @property
    def grade(self) -> str:
        """Letter grade for the debt score."""
        if self.total >= 900:
            return "A"
        elif self.total >= 800:
            return "B"
        elif self.total >= 700:
            return "C"
        elif self.total >= 600:
            return "D"
        else:
            return "F"

    @property
    def level(self) -> str:
        """Human-readable debt level."""
        if self.total >= 900:
            return "Excellent"
        elif self.total >= 800:
            return "Good"
        elif self.total >= 700:
            return "Moderate"
        elif self.total >= 600:
            return "High"
        elif self.total >= 400:
            return "Critical"
        else:
            return "Severe"


@dataclass
class ScanResult:
    """Aggregated result of a full tech debt scan."""

    project_name: str
    scan_timestamp: str = field(default_factory=lambda: datetime.now().isoformat())
    scan_duration_seconds: float = 0.0

    findings: list[DebtFinding] = field(default_factory=list)
    score: DebtScore = field(default_factory=DebtScore)

    # Summary counts
    total_files_scanned: int = 0
    total_lines_scanned: int = 0

    # Quick wins (high impact, low effort)
    quick_wins: list[DebtFinding] = field(default_factory=list)

    # Remediation roadmap
    roadmap: dict[str, list[dict[str, Any]]] = field(
        default_factory=lambda: {
            "quick_wins": [],       # Week 1-2
            "short_term": [],       # Month 1-3
            "long_term": [],        # Quarter 2-4
        }
    )

    # Trend data
    history: list[dict[str, Any]] = field(default_factory=list)
    trend_projection: dict[str, Any] = field(default_factory=dict)

    @property
    def critical_count(self) -> int:
        return sum(1 for f in self.findings if f.severity == Severity.CRITICAL)

    @property
    def high_count(self) -> int:
        return sum(1 for f in self.findings if f.severity == Severity.HIGH)

    @property
    def medium_count(self) -> int:
        return sum(1 for f in self.findings if f.severity == Severity.MEDIUM)

    @property
    def low_count(self) -> int:
        return sum(1 for f in self.findings if f.severity == Severity.LOW)

    @property
    def total_findings(self) -> int:
        return len(self.findings)

    def findings_by_category(self, category: DebtCategory) -> list[DebtFinding]:
        return [f for f in self.findings if f.category == category]

    def findings_by_severity(self, severity: Severity) -> list[DebtFinding]:
        return [f for f in self.findings if f.severity == severity]

    def summary_dict(self) -> dict[str, Any]:
        """Return a dictionary suitable for JSON serialization."""
        return {
            "project_name": self.project_name,
            "scan_timestamp": self.scan_timestamp,
            "scan_duration_seconds": self.scan_duration_seconds,
            "debt_score": {
                "total": self.score.total,
                "grade": self.score.grade,
                "level": self.score.level,
                "categories": self.score.categories,
                "previous_score": self.score.previous_score,
                "delta": self.score.delta,
            },
            "counts": {
                "total": self.total_findings,
                "critical": self.critical_count,
                "high": self.high_count,
                "medium": self.medium_count,
                "low": self.low_count,
            },
            "categories": {
                cat.value: {
                    "count": len(self.findings_by_category(cat)),
                    "critical": sum(
                        1
                        for f in self.findings_by_category(cat)
                        if f.severity == Severity.CRITICAL
                    ),
                }
                for cat in DebtCategory
            },
            "files_scanned": self.total_files_scanned,
            "lines_scanned": self.total_lines_scanned,
            "quick_wins": len(self.quick_wins),
            "findings": [self._finding_dict(f) for f in self.findings],
            "roadmap": self.roadmap,
            "trend_projection": self.trend_projection,
        }

    @staticmethod
    def _finding_dict(finding: DebtFinding) -> dict[str, Any]:
        return {
            "id": finding.id,
            "category": finding.category.value,
            "subcategory": finding.subcategory.value,
            "severity": finding.severity.value,
            "title": finding.title,
            "description": finding.description,
            "file_path": finding.file_path,
            "line_start": finding.line_start,
            "line_end": finding.line_end,
            "metrics": finding.metrics,
            "remediation": finding.remediation,
            "effort_hours": finding.effort_hours,
            "impact_score": finding.impact_score,
            "annual_cost": finding.annual_cost,
            "roi_months": finding.roi_months,
        }
