"""Data models for tech debt findings, scan results, and debt scoring."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from pathlib import Path
from typing import Any

from tech_debt_scanner.utils.file_utils import collection_notes_indicate_inferred_scope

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
    ACTION_PARITY = "action_parity"  # Agents can't perform all human actions
    CONTEXT_PARITY = "context_parity"  # Agents lack context humans get
    SHARED_WORKSPACE = "shared_workspace"  # Agents can't work in the same environment
    TOOL_DESIGN = "tool_design"  # Poor tool primitives for agent use
    CAPABILITY_DISCOVERY = (
        "capability_discovery"  # Agents can't discover available actions
    )
    AGENT_EXECUTION = (
        "agent_execution"  # No resumability, idempotency, or error recovery
    )
    PROMPT_NATIVE = "prompt_native"  # Missing AGENTS.md, poor context docs
    AGENT_TESTING = "agent_testing"  # No tests for agent workflows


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

    # Code context for actionable findings
    code_snippet: str | None = None

    # Concrete remediation suggestions (td-b116ee)
    suggested_changes: list[dict[str, Any]] = field(default_factory=list)

    # Quantifiable metrics
    metrics: dict[str, Any] = field(default_factory=dict)

    # Remediation guidance
    remediation: str = ""
    effort_hours: float = 0.0

    # Calculated during impact analysis
    impact_score: float = 0.0
    annual_cost: float = 0.0
    # Same currency as annual_cost; explicit alias for reports (td-85fc6e)
    estimated_annual_cost: float = 0.0
    # churn_evidence | severity_heuristic | manual_estimate
    cost_basis: str = "severity_heuristic"
    roi_months: float = 0.0

    # Metadata
    scanner: str = ""

    # Stable identity (td-66902d)
    rule: str = ""  # Detection rule id (e.g. "high-complexity")
    fingerprint: str = ""  # Cross-scan stable fingerprint (v1:...)
    complexity_scope: str | None = None  # production | test (complexity-only)

    # Fingerprint dedupe (td-814a9f) — other finding ids merged into this row
    merged_from_finding_ids: list[str] = field(default_factory=list)

    # Confidence and evidence (td-f7e4a9)
    confidence: float = 1.0  # 0.0–1.0; 1.0 = certain, 0.0 = heuristic guess
    evidence: list[str] = field(default_factory=list)  # Supporting evidence strings

    detected_at: str = field(default_factory=lambda: datetime.now().isoformat())

    def __hash__(self) -> int:
        return hash(self.id)

    @property
    def confidence_label(self) -> str:
        """Human-readable confidence level."""
        if self.confidence >= 0.9:
            return "high"
        elif self.confidence >= 0.6:
            return "medium"
        else:
            return "low"

    @property
    def confidence_tier(self) -> str:
        """Stable tier for JSON/agents vs :meth:`confidence_label` (high/medium/low).

        Breakpoints intentionally match ``confidence_label`` bands:
        strong (≥0.9), moderate (≥0.6), heuristic (<0.6).
        """
        if self.confidence >= 0.9:
            return "strong"
        if self.confidence >= 0.6:
            return "moderate"
        return "heuristic"

    @property
    def is_advisory(self) -> bool:
        """True if this finding is low-confidence and should be treated as advisory-only."""
        return self.confidence < 0.6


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
    critical_items: int = 0
    high_items: int = 0

    # Trend data
    previous_score: int | None = None
    delta: int = 0

    @property
    def grade(self) -> str:
        """Letter grade for the debt score."""
        if self.total >= 900:
            raw = "A"
        elif self.total >= 800:
            raw = "B"
        elif self.total >= 700:
            raw = "C"
        elif self.total >= 600:
            raw = "D"
        else:
            raw = "F"

        order = ["A", "B", "C", "D", "F"]
        raw_idx = order.index(raw)

        if self.critical_items >= 5:
            raw_idx = max(raw_idx, order.index("D"))
        elif self.critical_items >= 1:
            raw_idx = max(raw_idx, order.index("C"))
        elif self.high_items >= 10:
            raw_idx = max(raw_idx, order.index("B"))

        return order[raw_idx]

    @property
    def level(self) -> str:
        """Human-readable debt level."""
        grade = self.grade
        if grade == "A":
            return "Excellent"
        elif grade == "B":
            return "Good"
        elif grade == "C":
            return "Moderate"
        elif grade == "D":
            return "High"
        else:
            return "Severe"


# ── Suppressions ────────────────────────────────────────────────────────
# Design record: td-f7eb39 — Suppression Lifecycle with Owners and Expiry
#
# Suppressions provide accountable, time-bounded exceptions for individual
# findings. They are keyed by fingerprint and carry metadata (reason, owner,
# expiry) so teams cannot silently ignore debt.
#
# Format (JSON file, default .tds-suppressions.json):
#   {
#     "format": "tds-suppressions",
#     "version": 1,
#     "suppressions": {
#       "<fingerprint>": {
#         "reason": "Legacy code, will be replaced in Q3",
#         "owner": "team-platform",
#         "expiry": "2026-09-01T00:00:00Z",
#         "created_at": "2026-05-01T00:00:00Z",
#         "last_seen": "2026-05-13T00:00:00Z",
#         "review_status": "accepted"
#       }
#     }
#   }
#
# Behavior modes:
#   omit      — suppressed findings are removed from results entirely
#   downgrade — suppressed findings become advisory (low confidence)
#
# Inline suppressions:
#   # tds-suppress: reason   (Python, Shell, YAML)
#   // tds-suppress: reason  (JS, TS, Java, Go, etc.)
#   <!-- tds-suppress: reason --> (HTML, XML)


@dataclass
class SuppressionEntry:
    """A single suppression record for a finding."""

    fingerprint: str
    reason: str = ""
    owner: str = ""
    expiry: str | None = None  # ISO8601 datetime or None for no expiry
    created_at: str = field(default_factory=lambda: datetime.now().isoformat())
    last_seen: str = field(default_factory=lambda: datetime.now().isoformat())
    review_status: str = "accepted"  # accepted, pending, rejected

    @property
    def is_expired(self) -> bool:
        """True if the suppression has passed its expiry date."""
        if not self.expiry:
            return False
        try:
            from datetime import datetime as _dt

            return _dt.now() > _dt.fromisoformat(self.expiry)
        except Exception:
            return False

    def to_dict(self) -> dict[str, Any]:
        return {
            "reason": self.reason,
            "owner": self.owner,
            "expiry": self.expiry,
            "created_at": self.created_at,
            "last_seen": self.last_seen,
            "review_status": self.review_status,
        }

    @classmethod
    def from_dict(cls, fingerprint: str, data: dict[str, Any]) -> "SuppressionEntry":
        return cls(
            fingerprint=fingerprint,
            reason=data.get("reason", ""),
            owner=data.get("owner", ""),
            expiry=data.get("expiry"),
            created_at=data.get("created_at", datetime.now().isoformat()),
            last_seen=data.get("last_seen", datetime.now().isoformat()),
            review_status=data.get("review_status", "accepted"),
        )


@dataclass
class SuppressionResult:
    """Result of applying suppressions to a scan."""

    active: list[SuppressionEntry] = field(default_factory=list)
    expired: list[SuppressionEntry] = field(default_factory=list)
    inline_matches: list[str] = field(default_factory=list)  # fingerprints

    @property
    def total_suppressed(self) -> int:
        return len(self.active)

    @property
    def stale_count(self) -> int:
        """Suppressions whose last_seen is older than 90 days."""
        from datetime import datetime as _dt, timedelta

        cutoff = _dt.now() - timedelta(days=90)
        return sum(
            1
            for s in self.active
            if not s.is_expired and _dt.fromisoformat(s.last_seen) < cutoff
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "total_suppressed": self.total_suppressed,
            "expired": len(self.expired),
            "stale": self.stale_count,
            "inline_matches": len(self.inline_matches),
            "active": [
                {"fingerprint": s.fingerprint, **s.to_dict()} for s in self.active
            ],
            "expired_entries": [
                {"fingerprint": s.fingerprint, **s.to_dict()} for s in self.expired
            ],
        }


# ── Remediation Work Packets ────────────────────────────────────────────
# Design record: td-c3dc78 — Generate Ordered Remediation Work Packets
#
# Work packets are agent-ready remediation units that bundle related
# findings, specify exact files, blast radius, behavior-lock advice,
# suggested tests, and dependency ordering so agents (or engineers)
# can pick them up and execute safely.


@dataclass
class WorkPacket:
    """A single remediation work packet — related findings to fix together."""

    id: str
    title: str
    description: str
    phase: str = "short_term"  # quick_win, short_term, long_term
    priority: int = 1

    # Files to modify (exact paths)
    files: list[str] = field(default_factory=list)

    # Linked findings
    finding_ids: list[str] = field(default_factory=list)
    finding_fingerprints: list[str] = field(default_factory=list)

    # Combined cost/benefit
    total_effort_hours: float = 0.0
    total_annual_cost: float = 0.0
    combined_roi_months: float = 0.0

    # Agent-ready fields
    blast_radius: list[str] = field(default_factory=list)
    behavior_lock: str = ""
    suggested_tests: list[str] = field(default_factory=list)
    acceptance_criteria: list[str] = field(default_factory=list)
    dependency_notes: list[str] = field(default_factory=list)

    # Evidence
    confidence: float = 1.0
    evidence_summary: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "title": self.title,
            "description": self.description,
            "phase": self.phase,
            "priority": self.priority,
            "files": self.files,
            "finding_ids": self.finding_ids,
            "finding_fingerprints": self.finding_fingerprints,
            "total_effort_hours": self.total_effort_hours,
            "total_annual_cost": self.total_annual_cost,
            "combined_roi_months": self.combined_roi_months,
            "blast_radius": self.blast_radius,
            "behavior_lock": self.behavior_lock,
            "suggested_tests": self.suggested_tests,
            "acceptance_criteria": self.acceptance_criteria,
            "dependency_notes": self.dependency_notes,
            "confidence": self.confidence,
            "evidence_summary": self.evidence_summary,
        }


@dataclass
class WorkPacketResult:
    """Collection of ordered work packets across all phases."""

    packets: list[WorkPacket] = field(default_factory=list)

    @property
    def quick_wins(self) -> list[WorkPacket]:
        return [p for p in self.packets if p.phase == "quick_win"]

    @property
    def short_term(self) -> list[WorkPacket]:
        return [p for p in self.packets if p.phase == "short_term"]

    @property
    def long_term(self) -> list[WorkPacket]:
        return [p for p in self.packets if p.phase == "long_term"]

    @property
    def total_effort(self) -> float:
        return sum(p.total_effort_hours for p in self.packets)

    @property
    def total_annual_cost(self) -> float:
        return sum(p.total_annual_cost for p in self.packets)

    def to_dict(self) -> dict[str, Any]:
        return {
            "total_packets": len(self.packets),
            "total_effort_hours": self.total_effort,
            "total_annual_cost": self.total_annual_cost,
            "quick_wins": [p.to_dict() for p in self.quick_wins],
            "short_term": [p.to_dict() for p in self.short_term],
            "long_term": [p.to_dict() for p in self.long_term],
        }


def complexity_scope_breakdown_counts(
    findings: list[DebtFinding],
) -> dict[str, dict[str, int]]:
    """Aggregate complexity-subcategory findings by production vs test path and severity.

    Findings with ``subcategory == COMPLEXITY`` but missing or non-standard
    ``complexity_scope`` are counted under ``unknown`` so totals stay aligned
    with category-level complexity counts.
    """
    empty = {"critical": 0, "high": 0, "medium": 0, "low": 0, "total": 0}
    counts: dict[str, dict[str, int]] = {
        "production": empty.copy(),
        "test": empty.copy(),
        "unknown": empty.copy(),
    }
    for finding in findings:
        if finding.subcategory != DebtSubcategory.COMPLEXITY:
            continue
        scope = finding.complexity_scope
        key = scope if scope in ("production", "test") else "unknown"
        sev = finding.severity.value
        bucket = counts[key]
        if sev in bucket:
            bucket[sev] += 1
        bucket["total"] += 1
    return counts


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
    # Coverage denominator: inferred candidates on fallback paths; when configured
    # include_dirs matched sources directly, equals total_files_scanned (100%).
    candidate_source_files: int = 0
    source_coverage_pct: float = 0.0

    # Quick wins (high impact, low effort)
    quick_wins: list[DebtFinding] = field(default_factory=list)

    # Remediation roadmap
    roadmap: dict[str, list[dict[str, Any]]] = field(
        default_factory=lambda: {
            "quick_wins": [],  # Week 1-2
            "short_term": [],  # Month 1-3
            "long_term": [],  # Quarter 2-4
        }
    )

    # Trend data
    history: list[dict[str, Any]] = field(default_factory=list)
    trend_projection: dict[str, Any] = field(default_factory=dict)

    # Baseline diff (td-c6a111) — populated when running in baseline mode
    baseline_diff: BaselineDiff | None = None

    # Work packets (td-c3dc78) — agent-ready remediation packets
    work_packets: WorkPacketResult = field(default_factory=WorkPacketResult)

    # Suppressions (td-f7eb39) — accountability-driven exception tracking
    suppressions: SuppressionResult = field(default_factory=SuppressionResult)
    suppressed_count: int = 0
    expired_suppressions: list[SuppressionEntry] = field(default_factory=list)
    suppressed_findings: list[DebtFinding] = field(default_factory=list)

    # Fingerprint dedupe (td-814a9f)
    duplicates_consolidated: int = 0

    # Collection diagnostics (e.g. include_dirs vs project-root fallback)
    scan_notes: list[str] = field(default_factory=list)
    scan_quality: str = "high"  # high | medium | low
    scan_quality_reasons: list[str] = field(default_factory=list)
    #: When ``not_applicable``, debt_score JSON omits totals and emits grade NA (zero files scanned).
    score_status: str = "applicable"  # applicable | not_applicable
    #: Single-line banner: scan scope vs grading (wired by reporters).
    scan_scope_banner: str = ""
    #: Findings whose severity was lowered by micro-repo caps (td-191b4a / td-d12523).
    micro_repo_cap_findings_adjusted: int = 0

    #: Project root for stripping absolute paths from human-facing console output only.
    project_root: Path | None = None

    #: Fingerprints the optional LLM polish pass judged "bogus" (severity/impact
    #: mismatch). Human reporters skip these; machine outputs (JSON / NDJSON)
    #: render everything as before. Populated only when --llm-polish is on.
    llm_filtered_fingerprints: set[str] = field(default_factory=set)
    #: Per-fingerprint polished prose from the LLM pass. Empty when polish is
    #: off. Reporters look up by fingerprint; missing keys mean render raw.
    llm_polished: dict[str, dict[str, str]] = field(default_factory=dict)

    @property
    def used_inferred_workspace_roots(self) -> bool:
        """True when collection used inferred workspace roots or Python layout discovery."""
        return collection_notes_indicate_inferred_scope(self.scan_notes)

    @property
    def grade_display(self) -> str:
        """Letter grade when applicable; ``NA`` when score is not assessed."""
        if self.score_status == "not_applicable":
            return "NA"
        return self.score.grade

    @property
    def level_display(self) -> str:
        """Debt level label when ``grade_display`` is applicable."""
        if self.score_status == "not_applicable":
            return "Not assessed"
        return self.score.level

    @property
    def debt_total_display(self) -> str:
        """Total points for consoles, or a clear NA marker."""
        if self.score_status == "not_applicable":
            return "—"
        return str(self.score.total)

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

    @property
    def advisory_count(self) -> int:
        """Count of low-confidence, advisory-only findings."""
        return sum(1 for f in self.findings if f.is_advisory)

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
            "score_status": self.score_status,
            "scan_scope_banner": self.scan_scope_banner or None,
            "debt_score": (
                {
                    "total": None,
                    "grade": "NA",
                    "level": "Not assessed",
                    "categories": {},
                    "previous_score": None,
                    "delta": None,
                }
                if self.score_status == "not_applicable"
                else {
                    "total": self.score.total,
                    "grade": self.score.grade,
                    "level": self.score.level,
                    "categories": self.score.categories,
                    "previous_score": self.score.previous_score,
                    "delta": self.score.delta,
                }
            ),
            "counts": {
                "total": self.total_findings,
                "critical": self.critical_count,
                "high": self.high_count,
                "medium": self.medium_count,
                "low": self.low_count,
                "duplicates_consolidated": self.duplicates_consolidated,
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
            "candidate_source_files": self.candidate_source_files,
            "source_coverage_pct": round(self.source_coverage_pct, 1),
            "lines_scanned": self.total_lines_scanned,
            "scan_notes": list(self.scan_notes),
            "micro_repo_cap_findings_adjusted": self.micro_repo_cap_findings_adjusted,
            "scan_quality": self.scan_quality,
            "scan_quality_reasons": list(self.scan_quality_reasons),
            "complexity_scope_breakdown": complexity_scope_breakdown_counts(
                self.findings
            ),
            "quick_wins": len(self.quick_wins),
            "findings": [self._finding_dict(f) for f in self.findings],
            "roadmap": self.roadmap,
            "trend_projection": self.trend_projection,
            "baseline_diff": self._baseline_diff_dict() if self.baseline_diff else None,
            "work_packets": (
                self.work_packets.to_dict() if self.work_packets.packets else None
            ),
            "suppressions": (
                self.suppressions.to_dict()
                if self.suppressions.total_suppressed
                else None
            ),
            "suppressed_count": self.suppressed_count,
        }

    def _baseline_diff_dict(self) -> dict[str, Any] | None:
        """Serialize the baseline diff for JSON output."""
        if not self.baseline_diff:
            return None
        d = self.baseline_diff
        return {
            "new_count": d.new_count,
            "new_critical": d.total_new_critical,
            "new_high": d.total_new_high,
            "resolved_count": len(d.resolved_findings),
            "matched_count": len(d.matched_findings),
            "version_changed_count": len(d.version_changed_entries),
            "resolved_fingerprints": d.resolved_findings[:50],
            "version_changed_fingerprints": d.version_changed_entries[:20],
            "new_findings": [self._finding_dict(f) for f in d.new_findings[:20]],
        }

    @staticmethod
    def _finding_dict(finding: DebtFinding) -> dict[str, Any]:
        return {
            "id": finding.id,
            "fingerprint": finding.fingerprint,
            "category": finding.category.value,
            "subcategory": finding.subcategory.value,
            "rule": finding.rule,
            "complexity_scope": finding.complexity_scope,
            "severity": finding.severity.value,
            "title": finding.title,
            "description": finding.description,
            "file_path": finding.file_path,
            "line_start": finding.line_start,
            "line_end": finding.line_end,
            "code_snippet": finding.code_snippet,
            "suggested_changes": finding.suggested_changes,
            "metrics": finding.metrics,
            "remediation": finding.remediation,
            "effort_hours": finding.effort_hours,
            "impact_score": finding.impact_score,
            "annual_cost": finding.annual_cost,
            "estimated_annual_cost": finding.estimated_annual_cost,
            "cost_basis": finding.cost_basis,
            "roi_months": finding.roi_months,
            "confidence": finding.confidence,
            "confidence_tier": finding.confidence_tier,
            "evidence": finding.evidence,
            **(
                {"merged_from_finding_ids": finding.merged_from_finding_ids}
                if finding.merged_from_finding_ids
                else {}
            ),
        }


# ── Baseline File Format ───────────────────────────────────────────────
# Design record: td-c6a111 — Baseline File Format and Lifecycle
#
# The baseline records accepted (known) debt so CI can block only new or
# worsened findings. It is a JSON file (default: .tds-baseline.json) keyed
# by stable finding fingerprints.
#
# Format:
#   {
#     "format": "tds-baseline",
#     "version": 1,
#     "created_at": "<iso8601>",
#     "updated_at": "<iso8601>",
#     "project_name": "my-project",
#     "scanner_version": "1.0.0",
#     "fingerprint_schema_version": 1,
#     "findings": {
#       "<fingerprint>": {
#         "rule", "category", "subcategory", "severity",
#         "title", "file_path", "symbol",
#         "accepted_at", "scanner_version"
#       }
#     },
#     "stats": {
#       "total_accepted": 45,
#       "by_category": {"code": 20, ...},
#       "by_severity": {"critical": 2, ...}
#     }
#   }
#
# Lifecycle:
#   create   — `--baseline-create` captures current findings as accepted
#   update   — `--baseline-update` adds newly reviewed findings
#   compare  — CI mode compares scan against baseline; new → violation
#   prune    — `--baseline-prune` removes findings no longer present
#   stale    — auto-detected: fingerprint in baseline but absent from scan
#   migrate  — scanner-version change flags entries for re-review


@dataclass
class BaselineEntry:
    """A single accepted finding in the baseline."""

    fingerprint: str
    rule: str
    category: str
    subcategory: str
    severity: str
    title: str
    file_path: str | None = None
    symbol: str | None = None
    accepted_at: str = field(default_factory=lambda: datetime.now().isoformat())
    scanner_version: str = "1.0.0"

    def to_dict(self) -> dict[str, Any]:
        return {
            "rule": self.rule,
            "category": self.category,
            "subcategory": self.subcategory,
            "severity": self.severity,
            "title": self.title,
            "file_path": self.file_path,
            "symbol": self.symbol,
            "accepted_at": self.accepted_at,
            "scanner_version": self.scanner_version,
        }

    @classmethod
    def from_finding(
        cls, finding: "DebtFinding", scanner_version: str = "1.0.0"
    ) -> "BaselineEntry":
        """Create a baseline entry from a DebtFinding."""
        return cls(
            fingerprint=finding.fingerprint,
            rule=finding.rule,
            category=finding.category.value,
            subcategory=finding.subcategory.value,
            severity=finding.severity.value,
            title=finding.title,
            file_path=finding.file_path,
            symbol=finding.metrics.get("function_name")
            or finding.metrics.get("symbol"),
            scanner_version=scanner_version,
        )


@dataclass
class BaselineFile:
    """A complete baseline file recording accepted debt."""

    project_name: str
    scanner_version: str = "1.0.0"
    format: str = "tds-baseline"
    version: int = 1
    fingerprint_schema_version: int = 1
    created_at: str = field(default_factory=lambda: datetime.now().isoformat())
    updated_at: str = field(default_factory=lambda: datetime.now().isoformat())
    findings: dict[str, BaselineEntry] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        by_category: dict[str, int] = {}
        by_severity: dict[str, int] = {}
        for entry in self.findings.values():
            by_category[entry.category] = by_category.get(entry.category, 0) + 1
            by_severity[entry.severity] = by_severity.get(entry.severity, 0) + 1

        return {
            "format": self.format,
            "version": self.version,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "project_name": self.project_name,
            "scanner_version": self.scanner_version,
            "fingerprint_schema_version": self.fingerprint_schema_version,
            "findings": {fp: entry.to_dict() for fp, entry in self.findings.items()},
            "stats": {
                "total_accepted": len(self.findings),
                "by_category": by_category,
                "by_severity": by_severity,
            },
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "BaselineFile":
        baseline = cls(
            project_name=data.get("project_name", ""),
            scanner_version=data.get("scanner_version", "1.0.0"),
            version=data.get("version", 1),
            fingerprint_schema_version=data.get("fingerprint_schema_version", 1),
            created_at=data.get("created_at", datetime.now().isoformat()),
            updated_at=data.get("updated_at", datetime.now().isoformat()),
        )
        for fp, entry_data in data.get("findings", {}).items():
            baseline.findings[fp] = BaselineEntry(
                fingerprint=fp,
                rule=entry_data.get("rule", ""),
                category=entry_data.get("category", ""),
                subcategory=entry_data.get("subcategory", ""),
                severity=entry_data.get("severity", ""),
                title=entry_data.get("title", ""),
                file_path=entry_data.get("file_path"),
                symbol=entry_data.get("symbol"),
                accepted_at=entry_data.get("accepted_at", ""),
                scanner_version=entry_data.get("scanner_version", "1.0.0"),
            )
        return baseline

    def add(self, finding: "DebtFinding") -> None:
        """Add a finding to the baseline."""
        entry = BaselineEntry.from_finding(finding, self.scanner_version)
        self.findings[finding.fingerprint] = entry
        self.updated_at = datetime.now().isoformat()

    def remove(self, fingerprint: str) -> bool:
        """Remove a finding from the baseline by fingerprint."""
        if fingerprint in self.findings:
            del self.findings[fingerprint]
            self.updated_at = datetime.now().isoformat()
            return True
        return False

    def contains(self, fingerprint: str) -> bool:
        """Check if a fingerprint is in the baseline."""
        return fingerprint in self.findings

    @property
    def total_accepted(self) -> int:
        return len(self.findings)


# Baseline comparison results
@dataclass
class BaselineDiff:
    """Result of comparing a scan against the baseline."""

    new_findings: list[DebtFinding] = field(default_factory=list)
    resolved_findings: list[str] = field(default_factory=list)  # fingerprints
    matched_findings: list[str] = field(default_factory=list)  # fingerprints
    stale_entries: list[str] = field(
        default_factory=list
    )  # fingerprints in baseline but not scanned
    version_changed_entries: list[str] = field(
        default_factory=list
    )  # fingerprints with old scanner_version

    @property
    def new_count(self) -> int:
        return len(self.new_findings)

    @property
    def total_new_critical(self) -> int:
        return sum(1 for f in self.new_findings if f.severity == Severity.CRITICAL)

    @property
    def total_new_high(self) -> int:
        return sum(1 for f in self.new_findings if f.severity == Severity.HIGH)


# ── Report Diff ─────────────────────────────────────────────────────────
# Design record: td-fe0a00 — Report Diff Command
#
# Compares two JSON scan reports by fingerprint and classifies each
# finding as new, resolved, worsened, improved, or unchanged.


@dataclass
class ReportDiffResult:
    """Result of comparing two scan reports."""

    report_a_timestamp: str = ""
    report_b_timestamp: str = ""
    report_a_project: str = ""
    report_b_project: str = ""

    new_findings: list[dict[str, Any]] = field(default_factory=list)
    resolved_findings: list[dict[str, Any]] = field(default_factory=list)
    worsened_findings: list[dict[str, Any]] = field(default_factory=list)
    improved_findings: list[dict[str, Any]] = field(default_factory=list)
    unchanged_findings: list[dict[str, Any]] = field(default_factory=list)

    @property
    def total_changes(self) -> int:
        return (
            len(self.new_findings)
            + len(self.resolved_findings)
            + len(self.worsened_findings)
            + len(self.improved_findings)
        )

    @property
    def has_changes(self) -> bool:
        return self.total_changes > 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "report_a": {
                "timestamp": self.report_a_timestamp,
                "project": self.report_a_project,
            },
            "report_b": {
                "timestamp": self.report_b_timestamp,
                "project": self.report_b_project,
            },
            "summary": {
                "new": len(self.new_findings),
                "resolved": len(self.resolved_findings),
                "worsened": len(self.worsened_findings),
                "improved": len(self.improved_findings),
                "unchanged": len(self.unchanged_findings),
                "total_changes": self.total_changes,
            },
            "new": self.new_findings,
            "resolved": self.resolved_findings,
            "worsened": self.worsened_findings,
            "improved": self.improved_findings,
        }
