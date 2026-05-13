"""Shared cost-basis counts/labels for reporters (td-85fc6e)."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from tech_debt_scanner.models import DebtFinding


def cost_basis_counts(findings: list["DebtFinding"]) -> dict[str, int]:
    """Count findings by impact cost_basis."""
    counts: dict[str, int] = {}
    for finding in findings:
        basis = getattr(finding, "cost_basis", None) or "severity_heuristic"
        counts[basis] = counts.get(basis, 0) + 1
    return counts


def format_cost_basis_summary(counts: dict[str, int]) -> str:
    """Single-line human summary (console panels, markdown tables)."""
    labels = (
        ("churn_evidence", "Git churn (evidence)"),
        ("severity_heuristic", "Severity heuristic"),
        ("manual_estimate", "Manual estimate"),
    )
    known = {key for key, _ in labels}
    parts: list[str] = []
    for key, label in labels:
        n = counts.get(key, 0)
        if n:
            parts.append(f"{label}: {n}")
    for key in sorted(k for k in counts if k not in known):
        n = counts[key]
        if n:
            parts.append(f"{key}: {n}")
    return " · ".join(parts) if parts else "—"
