"""Data models for tech debt findings, scan results, and debt scoring."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any

# ── Fingerprint Schema ──────────────────────────────────────────────────
# Design record: td-66902d — Stable Finding Fingerprint Schema
#
# Fingerprints give every finding a deterministic, cross-scan identity so
# baselines, diffs, and trend tracking survive line-number churn.
#
# Format:  v1:{scanner}:{rule}:{subcategory}:{path_hash}:{symbol_hash}
#
# Components:
#   v1            Schema version (prefix enables future evolution)
#   scanner       Scanner name (e.g. "code_debt")
#   rule          Detection rule id (e.g. "high-complexity", "missing-readme")
#   subcategory   DebtSubcategory value (e.g. "complexity", "missing_docs")
#   path_hash     Truncated SHA-256 of normalized relative path (8 hex chars)
#                 Empty ("") for project-wide findings with no file location.
#   symbol_hash   Truncated SHA-256 of the symbol name (function/class/module)
#                 Empty ("") when the finding is file-scoped or project-wide.
#
# Collision budget: ~64 bits of hash per component (birthday bound ~10⁻¹¹
# for 10⁵ findings).  Path-rename behaviour: by default findings track by
# path; a renamed file produces a new fingerprint.  Diff/rebase tools MAY
# apply git rename detection as an optional fuzzy-match pass (separate task).
#
# Reporters MUST emit the fingerprint in JSON and Markdown output.
# Console output SHOULD show the fingerprint on request (--verbose mode).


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
    AGENT_NATIVE = "agent_native"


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

    # Agent-native debt — software hostile to AI agents
    ACTION_PARITY = "action_parity"           # Agents can't perform all human actions
    CONTEXT_PARITY = "context_parity"         # Agents lack context humans get
    SHARED_WORKSPACE = "shared_workspace"     # Agents can't work in the same environment
    TOOL_DESIGN = "tool_design"               # Poor tool primitives for agent use
    CAPABILITY_DISCOVERY = "capability_discovery"  # Agents can't discover available actions
    AGENT_EXECUTION = "agent_execution"       # No resumability, idempotency, or error recovery
    PROMPT_NATIVE = "prompt_native"           # Missing AGENTS.md, poor context docs
    AGENT_TESTING = "agent_testing"           # No tests for agent workflows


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

    # Stable identity (td-66902d)
    rule: str = ""               # Detection rule id (e.g. "high-complexity")
    fingerprint: str = ""        # Cross-scan stable fingerprint (v1:...)
    detected_at: str = field(default_factory=lambda: datetime.now().isoformat())

    def __hash__(self) -> int:
        return hash(self.id)


def compute_fingerprint(
    scanner: str,
    rule: str,
    subcategory: str,
    file_path: str | None = None,
    symbol: str | None = None,
    version: int = 1,
) -> str:
    """Compute a stable, deterministic fingerprint for a debt finding.

    The fingerprint survives line-number churn and re-scan ordering because
    it is derived from semantic identity fields rather than sequential counters.

    Args:
        scanner: Scanner name (e.g. "code_debt").
        rule: Detection rule identifier (e.g. "high-complexity").
        subcategory: DebtSubcategory value (e.g. "complexity").
        file_path: Relative file path, normalized; None or "" for project-wide.
        symbol: Function/class/module name; None or "" for file-level findings.
        version: Schema version (default 1).

    Returns:
        A fingerprint string like "v1:code_debt:high-complexity:complexity:a1b2c3d4:e5f6a7b8".
    """
    def _hash8(value: str) -> str:
        if not value:
            return ""
        return hashlib.sha256(value.encode()).hexdigest()[:8]

    # Normalize path: forward slashes, no leading ./
    norm_path = (file_path or "").replace("\\", "/").lstrip("./")

    return (
        f"v{version}:{scanner}:{rule}:{subcategory}"
        f":{_hash8(norm_path)}:{_hash8(symbol or '')}"
    )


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
            "fingerprint": finding.fingerprint,
            "category": finding.category.value,
            "subcategory": finding.subcategory.value,
            "rule": finding.rule,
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
