"""Forecast analyzer — projects debt trends and computes remediation budgets.

Design record: td-0b0992

Uses historical scan data and git churn to forecast:
  - Future debt scores (linear extrapolation from trend)
  - Threshold crossing dates (when grade drops below A/B/C/D)
  - Required remediation capacity (hours per week/month to reverse trend)

Assumptions are surfaced explicitly so users understand the forecast's basis.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from tech_debt_scanner.config import ScannerConfig
    from tech_debt_scanner.models import ScanResult


@dataclass
class ForecastResult:
    """Complete debt forecast with projections, thresholds, and budget."""

    # Core projection
    average_delta: float = 0.0
    trend: str = "stable"  # improving, worsening, stable
    projected_scores: dict[str, int] = field(default_factory=dict)
    data_points: int = 0

    # Threshold crossings
    threshold_crossings: dict[str, Any] = field(default_factory=dict)

    # Remediation capacity
    weekly_hours_needed: float = 0.0
    monthly_hours_needed: float = 0.0
    quarterly_hours_needed: float = 0.0

    # Churn context
    churn_rate: float = 0.0  # commits per month
    files_touched_per_month: float = 0.0

    # Assumptions
    assumptions: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "average_delta": self.average_delta,
            "trend": self.trend,
            "projected_scores": self.projected_scores,
            "data_points": self.data_points,
            "threshold_crossings": self.threshold_crossings,
            "remediation_capacity": {
                "weekly_hours": round(self.weekly_hours_needed, 1),
                "monthly_hours": round(self.monthly_hours_needed, 1),
                "quarterly_hours": round(self.quarterly_hours_needed, 1),
            },
            "churn": {
                "commits_per_month": round(self.churn_rate, 1),
                "files_touched_per_month": round(self.files_touched_per_month, 1),
            },
            "assumptions": self.assumptions,
        }


class ForecastAnalyzer:
    """Analyzes history and churn to forecast debt trajectory and budgets."""

    # Score thresholds for letter grades
    THRESHOLDS = {
        "A": 900,
        "B": 800,
        "C": 700,
        "D": 600,
    }

    def __init__(self, config: "ScannerConfig"):
        self.config = config

    def analyze(self, result: "ScanResult") -> ForecastResult:
        """Build a forecast from historical data and current findings."""
        forecast = ForecastResult()

        # ── Historical trend ──────────────────────────────────────────────
        history = result.history
        if len(history) < 2:
            forecast.assumptions.append(
                "Insufficient historical data (need ≥2 scans). "
                "Forecast uses current snapshot only."
            )
            return forecast

        scores = [h["score"]["total"] for h in history[-6:]]
        forecast.data_points = len(scores)

        if len(scores) < 2:
            forecast.assumptions.append(
                "Need at least 2 historical data points for trend projection."
            )
            return forecast

        deltas = [scores[i] - scores[i - 1] for i in range(1, len(scores))]
        avg_delta = sum(deltas) / len(deltas)
        forecast.average_delta = round(avg_delta, 1)
        forecast.trend = (
            "improving"
            if avg_delta > 0.5
            else "worsening"
            if avg_delta < -0.5
            else "stable"
        )
        forecast.assumptions.append(
            f"Trend based on {len(scores)} historical scans "
            f"(avg delta: {forecast.average_delta:.1f} points per scan)."
        )

        # ── Score projection (4 quarters) ─────────────────────────────────
        current = result.score.total
        projections: dict[str, int] = {}
        for q in range(1, 5):
            current += avg_delta * 3  # ~3 scans per quarter assumption
            projections[f"Q{q}"] = max(0, min(1000, int(current)))
        forecast.projected_scores = projections

        # ── Threshold crossings ───────────────────────────────────────────
        crossings = self._compute_threshold_crossings(
            result.score.total, avg_delta, projections
        )
        forecast.threshold_crossings = crossings
        if crossings:
            forecast.assumptions.append(
                "Threshold crossing estimates assume linear continuation of trend."
            )

        # ── Git churn context ─────────────────────────────────────────────
        churn = self._compute_churn()
        forecast.churn_rate = churn.get("commits_per_month", 0.0)
        forecast.files_touched_per_month = churn.get("files_touched_per_month", 0.0)
        if forecast.churn_rate > 0:
            forecast.assumptions.append(
                f"Churn rate: {forecast.churn_rate:.1f} commits/month, "
                f"{forecast.files_touched_per_month:.1f} files/month."
            )
        else:
            forecast.assumptions.append(
                "Git churn data unavailable; capacity estimates use finding counts only."
            )

        # ── Remediation capacity ──────────────────────────────────────────
        capacity = self._compute_capacity(result, avg_delta, churn)
        forecast.weekly_hours_needed = capacity["weekly"]
        forecast.monthly_hours_needed = capacity["monthly"]
        forecast.quarterly_hours_needed = capacity["quarterly"]
        forecast.assumptions.append(
            "Capacity estimates assume average remediation effort per finding "
            f"({capacity['avg_effort']:.1f}h) and churn-adjusted velocity."
        )

        return forecast

    def _compute_threshold_crossings(
        self,
        current_score: int,
        avg_delta: float,
        projections: dict[str, int],
    ) -> dict[str, Any]:
        """Predict when the debt score will cross grade thresholds."""
        crossings: dict[str, Any] = {}
        if avg_delta >= 0:
            # Improving or stable — no downward crossings expected
            return crossings

        for grade, threshold in self.THRESHOLDS.items():
            if current_score <= threshold:
                # Already below this threshold
                continue

            # Estimate quarters until crossing
            quarters_to_cross = (current_score - threshold) / abs(avg_delta * 3)
            if quarters_to_cross <= 4:
                projected_q = None
                for q, score in projections.items():
                    if score <= threshold:
                        projected_q = q
                        break

                crossings[grade] = {
                    "threshold": threshold,
                    "projected_quarter": projected_q
                    or f"~Q{int(quarters_to_cross) + 1}",
                    "quarters_away": round(quarters_to_cross, 1),
                    "risk": (
                        "high"
                        if quarters_to_cross <= 1
                        else "medium"
                        if quarters_to_cross <= 2
                        else "low"
                    ),
                }

        return crossings

    def _compute_churn(self) -> dict[str, float]:
        """Compute git churn metrics for velocity context."""
        from tech_debt_scanner.utils.git_utils import GitAnalyzer

        git = GitAnalyzer(self.config.project_root)
        if not git.available:
            return {}

        try:
            trends = git.get_historical_debt_trends()
            if not trends:
                return {}

            total_commits = sum(t["commits"] for t in trends)
            total_files = sum(t["files_touched"] for t in trends)
            months = len(trends) * 3  # each trend entry is ~3 months

            return {
                "commits_per_month": total_commits / max(months, 1),
                "files_touched_per_month": total_files / max(months, 1),
            }
        except Exception:
            return {}

    def _compute_capacity(
        self,
        result: "ScanResult",
        avg_delta: float,
        churn: dict[str, float],
    ) -> dict[str, float]:
        """Compute remediation hours needed to reverse or stabilize trend."""
        findings = result.findings
        if not findings:
            return {"weekly": 0.0, "monthly": 0.0, "quarterly": 0.0, "avg_effort": 0.0}

        total_effort = sum(f.effort_hours for f in findings)
        avg_effort = total_effort / len(findings)

        # Base capacity: fix enough findings per period to offset the delta
        # Each finding fixed removes its severity weight from the score
        # Simplified model: fixing N findings ≈ N * avg_effort hours
        # and improves score by N * avg_severity_weight

        avg_weight = sum(f.severity.weight for f in findings) / len(findings)
        if avg_weight <= 0:
            avg_weight = 20  # default to medium

        # If worsening, calculate how many findings to fix per period to reverse
        if avg_delta < 0:
            # avg_delta is per scan; ~3 scans/quarter → quarterly delta
            delta_per_quarter = abs(avg_delta) * 3
            findings_to_fix_per_quarter = delta_per_quarter / avg_weight
            quarterly_hours = findings_to_fix_per_quarter * avg_effort

            # Add churn buffer: more churn = more capacity needed
            churn_multiplier = 1.0 + (churn.get("commits_per_month", 0) / 100)
            quarterly_hours *= churn_multiplier
        else:
            # Stable or improving — maintenance capacity only
            quarterly_hours = len(findings) * avg_effort * 0.15  # 5% per month

        return {
            "weekly": quarterly_hours / 12,
            "monthly": quarterly_hours / 3,
            "quarterly": quarterly_hours,
            "avg_effort": avg_effort,
        }
