"""Impact analyzer — calculates severity, cost, and ROI for each finding."""

from __future__ import annotations

from typing import TYPE_CHECKING

from tech_debt_scanner.models import (
    DebtCategory,
    DebtFinding,
    DebtScore,
    ScanResult,
)

if TYPE_CHECKING:
    from tech_debt_scanner.config import ScannerConfig


class ImpactAnalyzer:
    """Calculates the real cost and impact of each debt finding.

    Produces:
    - Impact scores (severity × frequency)
    - Annual cost estimates (in developer hours and currency)
    - ROI calculations for remediation
    - Priority-ordered remediation roadmap
    """

    def __init__(self, config: "ScannerConfig"):
        self.config = config
        self.hourly_rate = config.impact.developer_hourly_rate

    def analyze(self, result: ScanResult) -> None:
        """Enrich all findings in a ScanResult with impact data.

        Modifies the ScanResult in place:
        - Sets impact_score, annual_cost, roi_months on each finding
        - Populates quick_wins (advisory findings excluded)
        - Builds the remediation roadmap (with advisory section)
        - Calculates the overall debt score (advisory findings excluded)
        """
        for finding in result.findings:
            self._calculate_impact(finding)

        # Sort by impact score descending
        result.findings.sort(key=lambda f: f.impact_score, reverse=True)

        # Split scored vs advisory findings (td-f7e4a9)
        confidence_threshold = self.config.impact.confidence_threshold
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

    def _find_quick_wins(self, findings: list[DebtFinding], qw) -> list[DebtFinding]:
        """Identify quick wins: low effort AND (high impact OR high cost OR fast ROI).

        A finding qualifies when all of:
          - effort_hours <= max_effort_hours
          AND at least one of:
          - impact_score >= min_impact_score
          - annual_cost >= min_annual_cost
          - roi_months <= max_roi_months (and roi_months > 0)

        Returns findings sorted by impact/effort ratio descending.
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

        quick_wins.sort(
            key=lambda f: f.impact_score / max(f.effort_hours, 0.1),
            reverse=True,
        )
        return quick_wins

    def _calculate_impact(self, finding: DebtFinding) -> None:
        """Calculate impact metrics for a single finding."""
        sev_weight = self.config.impact.severity_weights.get(finding.severity.value, 20)

        # Frequency factor: how many places/sites are affected
        freq = finding.metrics.get("affected_files", 1)
        if isinstance(freq, int):
            freq = max(freq, 1)

        # Impact score = severity × frequency × multiplier
        finding.impact_score = round(
            sev_weight * freq * self.config.impact.frequency_multiplier / 10, 1
        )

        # Annual cost estimate
        # Assume: the finding causes wasted dev time proportional to its impact
        monthly_hours_wasted = finding.metrics.get("estimated_waste_hours_per_month", 0)
        if monthly_hours_wasted == 0:
            # Estimate from severity and effort
            severity_hours_map = {
                "critical": 20,
                "high": 10,
                "medium": 4,
                "low": 0.2,
            }
            monthly_hours_wasted = severity_hours_map.get(finding.severity.value, 2)

        finding.annual_cost = round(monthly_hours_wasted * 12 * self.hourly_rate, 2)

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

        for f in scored:
            item = {
                "id": f.id,
                "fingerprint": f.fingerprint,
                "title": f.title,
                "severity": f.severity.value,
                "impact_score": f.impact_score,
                "effort_hours": f.effort_hours,
                "annual_cost": f.annual_cost,
                "roi_months": f.roi_months,
                "remediation": f.remediation,
                "file_path": f.file_path,
                "confidence": f.confidence,
                "confidence_label": f.confidence_label,
            }

            if _is_quick_win(f):
                roadmap["quick_wins"].append(item)
            elif f.effort_hours <= road.short_term_max_effort:
                roadmap["short_term"].append(item)
            else:
                roadmap["long_term"].append(item)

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
                    "roi_months": f.roi_months,
                    "remediation": f.remediation,
                    "file_path": f.file_path,
                    "confidence": f.confidence,
                    "confidence_label": f.confidence_label,
                    "evidence": f.evidence,
                }
            )

        # Sort each category by impact/effort ratio
        for category in roadmap:
            roadmap[category].sort(
                key=lambda x: x["impact_score"] / max(x["effort_hours"], 0.1),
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

        total_deduction = 0
        category_deductions: dict[str, int] = {}

        for f in scored:
            sev_weight = f.severity.weight
            total_deduction += sev_weight

            cat = f.category.value
            if cat not in category_deductions:
                category_deductions[cat] = 0
            category_deductions[cat] += sev_weight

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
        )
