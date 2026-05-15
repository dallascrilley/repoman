"""Impact analyzer — calculates severity, cost, and ROI for each finding."""

from __future__ import annotations

import math
from pathlib import Path
from typing import TYPE_CHECKING, Any

from tech_debt_scanner.models import (
    DebtCategory,
    DebtFinding,
    DebtScore,
    ScanResult,
    Severity,
)

if TYPE_CHECKING:
    from tech_debt_scanner.config import ScannerConfig

_TEST_PATH_WEIGHTING_MODES = frozenset({"default", "lenient", "strict"})


def normalize_test_path_weighting_mode(mode: str | None) -> str:
    """Return a supported test-path weighting mode; unknown values → ``default``."""
    raw = (mode or "default").strip().lower()
    return raw if raw in _TEST_PATH_WEIGHTING_MODES else "default"


def scope_score_multiplier(complexity_scope: str | None, mode: str) -> float:
    """Multiplier applied to severity *weight* when accumulating score deductions."""
    m = normalize_test_path_weighting_mode(mode)
    if complexity_scope != "test":
        return 1.0
    if m == "lenient":
        return 0.5
    if m == "strict":
        return 1.25
    return 1.0


def finding_counts_toward_severity_gates(finding: DebtFinding, mode: str) -> bool:
    """Whether a finding increments CI critical/high gate counters."""
    m = normalize_test_path_weighting_mode(mode)
    if m == "lenient" and finding.complexity_scope == "test":
        return False
    return True


def weighted_severity_deduction_points(
    severity_weight: int, finding: DebtFinding, mode: str
) -> int:
    """Severity weight after test-path multiplier (rounded to int)."""
    mult = scope_score_multiplier(finding.complexity_scope, mode)
    return int(round(severity_weight * mult))


def effective_severity_gate_counts(
    findings: list[DebtFinding], mode: str
) -> tuple[int, int]:
    """Critical and high counts for gates, respecting ``lenient`` test-path exclusion."""
    m = normalize_test_path_weighting_mode(mode)
    crit = sum(
        1
        for f in findings
        if f.severity == Severity.CRITICAL
        and finding_counts_toward_severity_gates(f, m)
    )
    high = sum(
        1
        for f in findings
        if f.severity == Severity.HIGH and finding_counts_toward_severity_gates(f, m)
    )
    return crit, high


def churn_commits_for_action_rank(finding: DebtFinding) -> int:
    """Commits-in-window from impact metrics (after analyze), for ranking."""
    churn = finding.metrics.get("churn")
    if not isinstance(churn, dict):
        return 0
    raw = churn.get("commits_in_window", 0)
    try:
        return max(0, int(raw))
    except (TypeError, ValueError):
        return 0


def action_priority_tuple(
    impact_score: float,
    effort_hours: float,
    confidence: float,
    churn_commits: int,
    fingerprint: str,
    stable_id: str,
) -> tuple[float | int | str, ...]:
    """Lexicographic tuple for descending sort (larger = higher operator priority).

    Composite favors impact × confidence × churn signal / effort; tie-breakers are
    deterministic (commits, confidence, lower effort, impact, fingerprint, id).
    """
    effort = max(float(effort_hours), 0.1)
    conf = max(0.0, min(1.0, float(confidence)))
    c = max(0, int(churn_commits))
    churn_factor = 1.0 + math.log1p(c)
    composite = (float(impact_score) * conf * churn_factor) / effort
    return (
        round(composite, 6),
        c,
        round(conf, 6),
        round(-effort, 4),
        round(float(impact_score), 4),
        fingerprint,
        stable_id,
    )


def action_priority_sort_key(finding: DebtFinding) -> tuple[float | int | str, ...]:
    """Sort key for findings — use ``sorted(..., key=action_priority_sort_key, reverse=True)``."""
    return action_priority_tuple(
        finding.impact_score,
        finding.effort_hours,
        finding.confidence,
        churn_commits_for_action_rank(finding),
        finding.fingerprint or "",
        finding.id,
    )


def roadmap_item_action_priority_key(
    item: dict[str, Any],
) -> tuple[float | int | str, ...]:
    """Same ranking as :func:`action_priority_sort_key` for roadmap JSON dict rows."""
    return action_priority_tuple(
        float(item.get("impact_score") or 0.0),
        float(item.get("effort_hours") or 0.1),
        float(item.get("confidence") or 1.0),
        int(item.get("churn_commits") or 0),
        str(item.get("fingerprint") or ""),
        str(item.get("id") or ""),
    )


def _relative_file_path(project_root: Path, file_path: str | None) -> str | None:
    """Normalize finding path to repo-relative POSIX path for git lookups."""
    if not file_path:
        return None
    root = project_root.resolve()
    p = Path(file_path)
    if p.is_absolute():
        try:
            rel = p.resolve().relative_to(root)
        except ValueError:
            rel = p
    else:
        rel = p
    return str(rel).replace("\\", "/").lstrip("./")


def _severity_hours_per_month(severity_value: str) -> float:
    """Conservative monthly waste hours when git churn is unavailable."""
    severity_hours_map = {
        "critical": 20,
        "high": 10,
        "medium": 4,
        "low": 0.2,
    }
    return float(severity_hours_map.get(severity_value, 2))


def _monthly_hours_from_churn(churn: dict[str, Any], severity_value: str) -> float:
    """Map commit churn to estimated monthly rework/review hours (bounded)."""
    cpm = float(churn.get("commits_per_month") or 0.0)
    # Touch frequency → time sink; cap so single noisy file does not dominate.
    base = min(35.0, cpm * 0.4)
    mult = {"critical": 1.25, "high": 1.12, "medium": 1.0, "low": 0.85}.get(
        severity_value, 1.0
    )
    avg_gap = churn.get("avg_days_between_commits")
    if isinstance(avg_gap, (int, float)) and avg_gap < 5.0:
        base *= 1.15
    return base * mult


class ImpactAnalyzer:
    """Calculates the real cost and impact of each debt finding.

    Produces:
    - Impact scores (severity × frequency)
    - Annual cost estimates (in developer hours and currency)
    - ROI calculations for remediation
    - Priority-ordered remediation roadmap
    """

    _CHURN_EVIDENCE_PREFIX = "Git churn (cost evidence):"
    _COST_NOTE_PREFIX = "Cost estimate:"

    def __init__(self, config: "ScannerConfig"):
        self.config = config
        self.hourly_rate = config.impact.developer_hourly_rate

    def analyze(self, result: ScanResult) -> None:
        """Enrich all findings in a ScanResult with impact data.

        Modifies the ScanResult in place:
        - Sets impact_score, annual_cost, estimated_annual_cost, cost_basis, roi_months
        - Populates quick_wins (advisory findings excluded)
        - Builds the remediation roadmap (with advisory section)
        - Calculates the overall debt score (advisory findings excluded)
        """
        if result.total_files_scanned == 0:
            result.score_status = "not_applicable"
            result.score = DebtScore(
                total=0,
                categories={cat.value: 0 for cat in DebtCategory},
                critical_items=0,
                high_items=0,
                previous_score=result.score.previous_score,
                delta=0,
            )
            result.quick_wins = []
            result.roadmap = {
                "quick_wins": [],
                "short_term": [],
                "long_term": [],
                "advisory": [],
            }
            return

        self._apply_micro_repo_severity_caps(result)

        churn_by_file = self._build_churn_index(result.findings)

        for finding in result.findings:
            rel = _relative_file_path(self.config.project_root, finding.file_path)
            churn = churn_by_file.get(rel) if rel else None
            self._calculate_impact(finding, churn)

        # Rank by composite action priority (impact × confidence × churn signal / effort)
        result.findings.sort(key=action_priority_sort_key, reverse=True)

        # Split scored vs advisory findings (td-f7e4a9)
        scored = [f for f in result.findings if not f.is_advisory]
        advisory = [f for f in result.findings if f.is_advisory]

        # Identify quick wins from scored findings only
        qw = self.config.impact.quick_win
        result.quick_wins = self._find_quick_wins(scored, qw)

        # Build remediation roadmap (advisory findings in their own section)
        result.roadmap = self._build_roadmap(
            scored,
            advisory,
            self.config.impact.quick_win,
            self.config.impact.roadmap,
        )

        # Calculate debt score from scored findings only
        result.score = self._calculate_score(result, scored)

    def _build_churn_index(
        self, findings: list[DebtFinding]
    ) -> dict[str, dict[str, Any]]:
        """Collect per-file churn once per scan (skipped in precommit for speed)."""
        if self.config.precommit_mode:
            return {}

        from tech_debt_scanner.utils.git_utils import GitAnalyzer

        git = GitAnalyzer(self.config.project_root)
        if not git.available:
            return {}

        months = self.config.impact.churn_window_months
        paths: set[str] = set()
        for f in findings:
            rel = _relative_file_path(self.config.project_root, f.file_path)
            if rel:
                paths.add(rel)

        return {rel: git.get_file_churn(rel, months=months) for rel in paths}

    def _apply_micro_repo_severity_caps(self, result: ScanResult) -> None:
        """Downgrade capped rules when corpus is beneath configured ceilings (td-191b4a)."""
        cfg = self.config.impact.micro_repo_severity_caps
        if not cfg.enabled:
            return
        if result.total_files_scanned > cfg.max_files_inclusive:
            return
        lines_cap = cfg.max_lines_inclusive
        if lines_cap is not None and result.total_lines_scanned > lines_cap:
            return

        ceiling_map = {
            "low": Severity.LOW,
            "medium": Severity.MEDIUM,
            "high": Severity.HIGH,
            "critical": Severity.CRITICAL,
        }
        ceiling = ceiling_map.get(
            cfg.ceiling_severity.strip().lower(),
            Severity.MEDIUM,
        )
        capped_set = frozenset((r or "").strip() for r in cfg.capped_rules if r.strip())
        n = 0
        for f in result.findings:
            rid = (f.rule or "").strip()
            if rid not in capped_set:
                continue
            if f.severity.weight <= ceiling.weight:
                continue
            prev = f.severity.value.upper()
            f.severity = ceiling
            n += 1
            msg = (
                f"Micro-repo severity cap ({result.total_files_scanned} scanned files "
                f"≤ {cfg.max_files_inclusive} ceiling): `{rid}` lowered from "
                f"{prev} → {ceiling.value}."
            )
            if msg not in f.evidence:
                f.evidence.append(msg)

        if n > 0:
            result.micro_repo_cap_findings_adjusted = n
            trigger_parts = [f"scanned_files≤{cfg.max_files_inclusive}"]
            if lines_cap is not None:
                trigger_parts.append(f"scanned_lines≤{lines_cap}")
            trigger = ", ".join(trigger_parts)
            result.scan_notes.append(
                f"Micro-repo scale cap (td-191b4a): lowered severity on {n} finding(s) "
                f"matching rules listed in impact.micro_repo_severity_caps.capped_rules "
                f"(trigger: {trigger})."
            )

    def _strip_computed_cost_annotations(self, finding: DebtFinding) -> None:
        """Remove prior run's churn/cost lines so re-analysis (e.g. baseline) does not duplicate."""
        finding.evidence = [
            e
            for e in finding.evidence
            if not e.startswith(self._CHURN_EVIDENCE_PREFIX)
            and not e.startswith(self._COST_NOTE_PREFIX)
        ]
        finding.metrics.pop("churn", None)

    def _find_quick_wins(self, findings: list[DebtFinding], qw) -> list[DebtFinding]:
        """Identify quick wins: low effort AND (high impact OR high cost OR fast ROI).

        A finding qualifies when all of:
          - effort_hours <= max_effort_hours
          AND at least one of:
          - impact_score >= min_impact_score
          - annual_cost >= min_annual_cost
          - roi_months <= max_roi_months (and roi_months > 0)

        Returns qualifying findings sorted by :func:`action_priority_sort_key`
        (impact × confidence × churn signal / effort, with deterministic ties).
        """
        quick_wins = []
        for f in findings:
            if f.effort_hours > qw.max_effort_hours:
                continue
            if f.impact_score >= qw.min_impact_score:
                quick_wins.append(f)
            elif f.annual_cost >= qw.min_annual_cost:
                quick_wins.append(f)
            elif f.roi_months > 0 and f.roi_months <= qw.max_roi_months:
                quick_wins.append(f)

        return sorted(quick_wins, key=action_priority_sort_key, reverse=True)

    def _calculate_impact(
        self, finding: DebtFinding, churn: dict[str, Any] | None
    ) -> None:
        """Calculate impact metrics for a single finding."""
        self._strip_computed_cost_annotations(finding)

        sev_weight = self.config.impact.severity_weights.get(finding.severity.value, 20)

        # Frequency factor: how many places/sites are affected
        freq = finding.metrics.get("affected_files", 1)
        if isinstance(freq, int):
            freq = max(freq, 1)

        # Impact score = severity × frequency × multiplier
        finding.impact_score = round(
            sev_weight * freq * self.config.impact.frequency_multiplier / 10, 1
        )

        sev_val = finding.severity.value
        manual_hours = finding.metrics.get("estimated_waste_hours_per_month", 0)
        if isinstance(manual_hours, (int, float)) and manual_hours > 0:
            monthly_hours_wasted = float(manual_hours)
            finding.cost_basis = "manual_estimate"
        else:
            churn = churn or {}
            commits = int(churn.get("commits_in_window", 0) or 0)
            sufficient = bool(churn.get("history_sufficient"))
            if commits > 0 and sufficient:
                monthly_hours_wasted = _monthly_hours_from_churn(churn, sev_val)
                finding.cost_basis = "churn_evidence"
            else:
                monthly_hours_wasted = _severity_hours_per_month(sev_val)
                finding.cost_basis = "severity_heuristic"

            if commits > 0:
                window_m = churn.get(
                    "window_months", self.config.impact.churn_window_months
                )
                avg_gap = churn.get("avg_days_between_commits")
                gap_txt = (
                    f"{avg_gap} days between touches"
                    if isinstance(avg_gap, (int, float))
                    else "n/a (single touch)"
                )
                finding.evidence.append(
                    f"{self._CHURN_EVIDENCE_PREFIX} file appeared in {commits} commit(s) "
                    f"over last {window_m} month(s); avg {gap_txt}."
                )
                if not sufficient:
                    finding.evidence.append(
                        f"{self._COST_NOTE_PREFIX} low_confidence — git window or touch "
                        "count too small for churn-only costing; using severity heuristic."
                    )

        finding.metrics["churn"] = churn or {}

        finding.annual_cost = round(monthly_hours_wasted * 12 * self.hourly_rate, 2)
        finding.estimated_annual_cost = finding.annual_cost

        # ROI: months to break even on remediation investment
        if finding.effort_hours > 0 and monthly_hours_wasted > 0:
            remediation_cost = finding.effort_hours * self.hourly_rate
            monthly_savings = monthly_hours_wasted * self.hourly_rate
            if monthly_savings > 0:
                finding.roi_months = round(remediation_cost / monthly_savings, 1)
            else:
                finding.roi_months = 999
        else:
            finding.roi_months = 0

    def _build_roadmap(
        self, scored: list[DebtFinding], advisory: list[DebtFinding], qw, road
    ) -> dict[str, list[dict]]:
        """Build a prioritized remediation roadmap.

        Uses configurable thresholds:
        - quick_wins:  multi-criteria quick-win filter (effort, impact, cost, ROI)
        - short_term:  effort ≤ short_term_max_effort, but NOT a quick win
        - long_term:   everything above
        - advisory:    low-confidence findings (for review, not scoring)
        """
        roadmap: dict[str, list[dict]] = {
            "quick_wins": [],
            "short_term": [],
            "long_term": [],
            "advisory": [],
        }

        def _is_quick_win(f: DebtFinding) -> bool:
            if f.effort_hours > qw.max_effort_hours:
                return False
            if f.impact_score >= qw.min_impact_score:
                return True
            if f.annual_cost >= qw.min_annual_cost:
                return True
            if f.roi_months > 0 and f.roi_months <= qw.max_roi_months:
                return True
            return False

        def _item(f: DebtFinding) -> dict:
            return {
                "id": f.id,
                "fingerprint": f.fingerprint,
                "title": f.title,
                "severity": f.severity.value,
                "impact_score": f.impact_score,
                "effort_hours": f.effort_hours,
                "annual_cost": f.annual_cost,
                "cost_basis": f.cost_basis,
                "roi_months": f.roi_months,
                "remediation": f.remediation,
                "file_path": f.file_path,
                "confidence": f.confidence,
                "confidence_label": f.confidence_label,
                "confidence_tier": f.confidence_tier,
                "churn_commits": churn_commits_for_action_rank(f),
            }

        # First pass: peel off per-finding quick wins (ROI-driven, not file-bucketed)
        deferred: list[DebtFinding] = []
        for f in scored:
            if _is_quick_win(f):
                roadmap["quick_wins"].append(_item(f))
            else:
                deferred.append(f)

        # Second pass: bucket remaining findings by per-file aggregate effort.
        # Multiple findings on one file share a single refactor pass — using the
        # stacked file total (not per-finding hours) keeps long_term reachable
        # and routes deep-refactor work where it belongs.
        file_effort: dict[str, float] = {}
        for f in deferred:
            key = f.file_path or f"__nofile__:{f.fingerprint}"
            file_effort[key] = file_effort.get(key, 0.0) + float(f.effort_hours or 0.0)

        for f in deferred:
            key = f.file_path or f"__nofile__:{f.fingerprint}"
            if file_effort[key] > road.short_term_max_effort:
                roadmap["long_term"].append(_item(f))
            else:
                roadmap["short_term"].append(_item(f))

        # Advisory findings — low-confidence, for manual review only
        for f in advisory:
            roadmap["advisory"].append(
                {
                    "id": f.id,
                    "fingerprint": f.fingerprint,
                    "title": f.title,
                    "severity": f.severity.value,
                    "impact_score": f.impact_score,
                    "effort_hours": f.effort_hours,
                    "annual_cost": f.annual_cost,
                    "cost_basis": f.cost_basis,
                    "roi_months": f.roi_months,
                    "remediation": f.remediation,
                    "file_path": f.file_path,
                    "confidence": f.confidence,
                    "confidence_label": f.confidence_label,
                    "confidence_tier": f.confidence_tier,
                    "evidence": f.evidence,
                    "churn_commits": churn_commits_for_action_rank(f),
                }
            )

        # Sort each category by action-priority ranking (same as quick-wins / findings)
        for category in roadmap:
            roadmap[category].sort(
                key=roadmap_item_action_priority_key,
                reverse=True,
            )

        return roadmap

    def _calculate_score(
        self, result: ScanResult, scored: list[DebtFinding]
    ) -> DebtScore:
        """Calculate the overall debt score from scored (non-advisory) findings.

        Scoring model (1000 = pristine):
        - Start at 1000
        - Deduct points for each scored finding based on severity
        - Normalize by project size
        - Floor at 0
        - Advisory (low-confidence) findings do NOT deduct points
        """
        import math

        tw_mode = normalize_test_path_weighting_mode(
            self.config.impact.test_path_weighting.mode
        )

        total_deduction = 0
        category_deductions: dict[str, int] = {}

        for f in scored:
            sev_weight = f.severity.weight
            w = weighted_severity_deduction_points(sev_weight, f, tw_mode)
            total_deduction += w

            cat = f.category.value
            if cat not in category_deductions:
                category_deductions[cat] = 0
            category_deductions[cat] += w

        # Normalize by project size — use a graduated scale
        # Size factor: larger projects get more deduction budget
        lines = max(result.total_lines_scanned, 100)
        # log2 scaling: 1K lines → ~10x, 10K lines → ~13x, 100K lines → ~17x
        size_factor = max(math.log(lines, 2), 1.0)

        # Weighted deduction: severity × 1.0, then divide by size_factor
        normalized = total_deduction / size_factor

        score = max(0, 1000 - int(normalized))

        # Category scores (each out of 200, since 5 categories × 200 = 1000)
        category_scores: dict[str, int] = {}
        for cat in DebtCategory:
            cat_deduction = category_deductions.get(cat.value, 0)
            cat_norm = cat_deduction / size_factor
            category_scores[cat.value] = max(0, 200 - int(cat_norm))

        return DebtScore(
            total=score,
            categories=category_scores,
            critical_items=sum(
                1
                for f in scored
                if f.severity == Severity.CRITICAL
                and finding_counts_toward_severity_gates(f, tw_mode)
            ),
            high_items=sum(
                1
                for f in scored
                if f.severity == Severity.HIGH
                and finding_counts_toward_severity_gates(f, tw_mode)
            ),
        )
