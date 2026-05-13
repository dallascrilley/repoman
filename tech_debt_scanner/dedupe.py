"""Merge duplicate findings that share the same fingerprint (td-814a9f)."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from tech_debt_scanner.models import DebtFinding


def _richness(f: DebtFinding) -> int:
    return (
        len(f.evidence)
        + len(f.metrics)
        + len(f.suggested_changes)
        + (len(f.description) if f.description else 0)
        + (len(f.code_snippet) if f.code_snippet else 0)
        + len(f.remediation)
    )


def _merge_into(target: DebtFinding, other: DebtFinding) -> None:
    """Merge *other* into *target* in place (target is the kept finding)."""
    seen_ev = set(target.evidence)
    for item in other.evidence:
        if item not in seen_ev:
            target.evidence.append(item)
            seen_ev.add(item)

    for key, val in other.metrics.items():
        if key not in target.metrics:
            target.metrics[key] = val

    keys = {
        json.dumps(c, sort_keys=True, default=str) for c in target.suggested_changes
    }
    for change in other.suggested_changes:
        key = json.dumps(change, sort_keys=True, default=str)
        if key not in keys:
            keys.add(key)
            target.suggested_changes.append(change)

    target.effort_hours = max(target.effort_hours, other.effort_hours)
    target.confidence = max(target.confidence, other.confidence)

    if other.description and other.description not in (target.description or ""):
        sep = "\n\n---\n(merged duplicate hit)\n\n" if target.description else ""
        target.description = (target.description or "") + sep + other.description

    if other.remediation and other.remediation not in (target.remediation or ""):
        sep = "\n\n" if target.remediation else ""
        target.remediation = (target.remediation or "") + sep + other.remediation

    if other.code_snippet and len(other.code_snippet) > len(target.code_snippet or ""):
        target.code_snippet = other.code_snippet

    if other.title and len(other.title) > len(target.title):
        target.title = other.title


def deduplicate_findings_by_fingerprint(
    findings: list[DebtFinding],
) -> tuple[list[DebtFinding], int]:
    """Collapse findings that share identical fingerprints.

    For each fingerprint group:
    - Keep the instance with highest severity, then highest evidence/metrics richness.
    - Merge evidence, metrics, suggested_changes, and narrative fields into the keeper.
    - Record dropped finding ids on ``merged_from_finding_ids``.

    Findings with no fingerprint are keyed by ``id`` so they are never merged together.

    Returns:
        (deduplicated list, number of duplicate rows removed).
    """
    order: list[str] = []
    groups: dict[str, list[DebtFinding]] = {}
    for f in findings:
        key = f.fingerprint.strip() if f.fingerprint else f"__id__:{f.id}"
        if key not in groups:
            order.append(key)
            groups[key] = []
        groups[key].append(f)

    out: list[DebtFinding] = []
    removed = 0
    for key in order:
        bucket = groups[key]
        if len(bucket) == 1:
            out.append(bucket[0])
            continue

        removed += len(bucket) - 1
        keeper = max(
            bucket,
            key=lambda x: (
                x.severity.weight,
                _richness(x),
                x.confidence,
                len(x.title or ""),
                x.id,
            ),
        )
        merged_ids = [x.id for x in bucket if x.id != keeper.id]
        for x in bucket:
            if x is keeper:
                continue
            _merge_into(keeper, x)
        keeper.merged_from_finding_ids = merged_ids
        out.append(keeper)

    return out, removed
