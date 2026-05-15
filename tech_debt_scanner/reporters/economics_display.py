"""Human-facing annual cost calibration for stacked severity-heuristic estimates."""

from __future__ import annotations

from typing import Any

# Stacked heuristic sums inflate trust before churn/manual signals exist (td-d15523).
PHASE_DISPLAY_CAP_USD = 125_000
PHASE_HEURISTIC_SHARE_TRIGGER = 0.55
PHASE_ABSURD_STACKED_TOTAL_USD = 350_000

ROW_HEURISTIC_CAP_USD = 35_000
ROW_CHURN_SOFT_CAP_USD = 500_000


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
            f"≤${PHASE_DISPLAY_CAP_USD:,.0f}*",
            f"*Nominal stacked sum ${total:,.0f}; display caps heuristic-heavy aggregates. "
            f"Machine-readable outputs keep exact `annual_cost` per finding.*",
        )
    return f"${total:,.0f}", None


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
