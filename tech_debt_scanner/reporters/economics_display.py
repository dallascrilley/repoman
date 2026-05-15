"""Human-facing annual cost calibration for stacked severity-heuristic estimates."""

from __future__ import annotations

from typing import Any

# Stacked heuristic sums inflate trust before churn/manual signals exist (td-d15523).
PHASE_DISPLAY_CAP_USD = 125_000
PHASE_HEURISTIC_SHARE_TRIGGER = 0.55
PHASE_ABSURD_STACKED_TOTAL_USD = 350_000

ROW_HEURISTIC_CAP_USD = 35_000
ROW_CHURN_SOFT_CAP_USD = 500_000

# Multiple findings on one file are almost always resolved in one refactor pass —
# they share setup, context, review, and test costs. Cap a single file's
# contribution to phase-aggregate effort at one engineer-week so the roadmap
# reflects realistic remediation budgets, not stacked per-finding hour sums.
PHASE_PER_FILE_EFFORT_CAP_HOURS = 40.0


def phase_effort_hours_with_per_file_cap(
    items: list[dict[str, Any]],
    *,
    per_file_cap_hours: float = PHASE_PER_FILE_EFFORT_CAP_HOURS,
) -> tuple[float, float]:
    """Return (raw_sum, capped_sum) hours for a roadmap phase.

    ``capped_sum`` applies ``per_file_cap_hours`` per ``file_path`` so a single
    file with N stacked findings contributes at most one engineer-week, instead
    of the naive sum (which over-counts shared refactor context). Findings
    without a ``file_path`` (cross-cutting / repo-level) keep their full hours.
    """
    if not items:
        return 0.0, 0.0
    raw = 0.0
    standalone = 0.0
    by_file: dict[str, float] = {}
    for i in items:
        eff = float(i.get("effort_hours") or 0.0)
        raw += eff
        fp = i.get("file_path")
        if not fp:
            standalone += eff
        else:
            by_file[fp] = by_file.get(fp, 0.0) + eff
    capped = standalone + sum(min(v, per_file_cap_hours) for v in by_file.values())
    return round(raw, 1), round(capped, 1)


def _items_from_findings(findings: list[Any]) -> list[dict[str, Any]]:
    return [
        {
            "annual_cost": getattr(f, "annual_cost", 0) or 0,
            "cost_basis": getattr(f, "cost_basis", None) or "severity_heuristic",
        }
        for f in findings
    ]


def _stacked_totals(items: list[dict[str, Any]]) -> tuple[float, float]:
    total = 0.0
    heuristic = 0.0
    for raw in items:
        c = float(raw.get("annual_cost") or 0)
        total += c
        if (raw.get("cost_basis") or "severity_heuristic") == "severity_heuristic":
            heuristic += c
    return total, heuristic


def format_roadmap_phase_annual_display(
    items: list[dict[str, Any]],
) -> tuple[str, str | None]:
    """Return (display cell, optional Markdown/console footnote for nominal stacked sum)."""
    if not items:
        return "—", None
    total, heuristic = _stacked_totals(items)
    if total <= 0:
        return "—", None

    ratio = heuristic / total if total else 0.0

    if total <= PHASE_DISPLAY_CAP_USD:
        return f"${total:,.0f}", None

    if (
        ratio >= PHASE_HEURISTIC_SHARE_TRIGGER
        or total >= PHASE_ABSURD_STACKED_TOTAL_USD
    ):
        return (
            f"≤${PHASE_DISPLAY_CAP_USD:,.0f}* (raw ${_short_usd(total)})",
            f"*Cap fires when stacked sum exceeds ${PHASE_DISPLAY_CAP_USD:,.0f} "
            "AND the phase is heuristic-heavy (≥55% severity-heuristic basis) or "
            f"absurd (>${PHASE_ABSURD_STACKED_TOTAL_USD:,.0f}). The raw stacked "
            "sum over-counts because severity-heuristic costs lack churn / manual "
            "calibration. Machine-readable outputs keep exact `annual_cost` per "
            "finding.*",
        )
    return f"${total:,.0f}", None


def _short_usd(amount: float) -> str:
    """Compact USD format for inline display: 520380 → '520k', 1_250_000 → '1.3M'."""
    a = float(amount)
    if a >= 1_000_000:
        return f"{a / 1_000_000:.1f}M"
    if a >= 1_000:
        return f"{a / 1_000:.0f}k"
    return f"{a:.0f}"


def format_aggregate_scan_annual_display(
    findings: list[Any],
) -> tuple[str, str | None]:
    """Same rules as roadmap phase rows — Markdown executive totals."""
    return format_roadmap_phase_annual_display(_items_from_findings(findings))


def format_row_annual_cost_display(annual: float, basis: str | None) -> str:
    """Per-row quick wins / remediation table."""
    raw_basis = basis or "severity_heuristic"
    b = raw_basis.strip()
    a = float(annual)
    if a <= 0:
        return "$0"

    if b in ("churn_evidence", "manual_estimate"):
        if a >= ROW_CHURN_SOFT_CAP_USD:
            return f"≤${ROW_CHURN_SOFT_CAP_USD:,.0f}*"
        return f"${a:,.0f}"

    if a > ROW_HEURISTIC_CAP_USD:
        return f"≤${ROW_HEURISTIC_CAP_USD:,.0f}*"
    return f"${a:,.0f}"


def format_work_packets_total_display(
    packets: list[Any],
    findings: list[Any],
) -> tuple[str, str | None]:
    """Aggregate annual $ across packets via finding records (fingerprints deduped).

    If no fingerprints resolve, falls back to summing packet ``total_annual_cost``
    values (possible double-count across packets — cap still reins in display-only noise).
    """
    by_fp: dict[str, Any] = {}
    for f_obj in findings:
        fp = getattr(f_obj, "fingerprint", "") or ""
        if fp:
            by_fp[fp] = f_obj

    items: list[dict[str, Any]] = []
    seen_fp: set[str] = set()
    for pkt in packets:
        for fp in getattr(pkt, "finding_fingerprints", None) or []:
            if not fp or fp in seen_fp:
                continue
            seen_fp.add(fp)
            matched = by_fp.get(fp)
            if matched is not None:
                items.append(
                    {
                        "annual_cost": getattr(matched, "annual_cost", 0) or 0,
                        "cost_basis": getattr(matched, "cost_basis", None)
                        or "severity_heuristic",
                    }
                )

    if not items:
        stacked = sum(float(getattr(p, "total_annual_cost", 0) or 0) for p in packets)
        items = [{"annual_cost": stacked, "cost_basis": "severity_heuristic"}]

    return format_roadmap_phase_annual_display(items)
