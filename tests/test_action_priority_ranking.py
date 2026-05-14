"""Deterministic action-priority ranking for findings and roadmap rows (td-e77303)."""

from __future__ import annotations

from tech_debt_scanner.analyzers.impact import (
    action_priority_sort_key,
    action_priority_tuple,
    roadmap_item_action_priority_key,
)
from tech_debt_scanner.models import (
    DebtCategory,
    DebtFinding,
    DebtSubcategory,
    Severity,
)


def _finding(
    fid: str,
    *,
    impact_score: float = 40.0,
    effort_hours: float = 4.0,
    confidence: float = 1.0,
    commits: int = 0,
    fingerprint: str = "fp",
) -> DebtFinding:
    metrics: dict = {"churn": {"commits_in_window": commits}}
    return DebtFinding(
        id=fid,
        category=DebtCategory.CODE,
        subcategory=DebtSubcategory.COMPLEXITY,
        severity=Severity.HIGH,
        title="t",
        description="d",
        impact_score=impact_score,
        effort_hours=effort_hours,
        confidence=confidence,
        fingerprint=fingerprint,
        metrics=metrics,
    )


def test_more_churn_ranks_above_equal_impact_effort() -> None:
    low = _finding("a", commits=0, fingerprint="fp-a")
    high = _finding("b", commits=40, fingerprint="fp-b")
    assert action_priority_sort_key(high) > action_priority_sort_key(low)


def test_sorting_is_stable_and_idempotent() -> None:
    findings = [
        _finding("m", commits=3, fingerprint="z"),
        _finding("n", commits=3, fingerprint="y"),
        _finding("o", commits=3, fingerprint="x"),
    ]
    order1 = [
        f.id for f in sorted(findings, key=action_priority_sort_key, reverse=True)
    ]
    order2 = [
        f.id for f in sorted(findings, key=action_priority_sort_key, reverse=True)
    ]
    assert order1 == order2
    assert set(order1) == {"m", "n", "o"}


def test_tie_breaker_uses_fingerprint_then_id() -> None:
    a = _finding(
        "id-a", commits=0, fingerprint="fp-b", impact_score=10.0, effort_hours=1.0
    )
    b = _finding(
        "id-b", commits=0, fingerprint="fp-a", impact_score=10.0, effort_hours=1.0
    )
    keys = sorted(
        [a, b],
        key=action_priority_sort_key,
        reverse=True,
    )
    # Same composite; lower fingerprint lexicographically ranks lower in reverse sort
    assert [f.fingerprint for f in keys] == ["fp-b", "fp-a"]


def test_action_priority_tuple_matches_roadmap_dict() -> None:
    t = action_priority_tuple(12.0, 3.0, 0.8, 5, "fp", "rid")
    d = {
        "impact_score": 12.0,
        "effort_hours": 3.0,
        "confidence": 0.8,
        "churn_commits": 5,
        "fingerprint": "fp",
        "id": "rid",
    }
    assert roadmap_item_action_priority_key(d) == t


def test_roadmap_item_missing_churn_commits_treated_as_zero() -> None:
    row = {
        "id": "x",
        "impact_score": 10.0,
        "effort_hours": 2.0,
        "confidence": 1.0,
        "fingerprint": "f",
    }
    key = roadmap_item_action_priority_key(row)
    z = action_priority_tuple(10.0, 2.0, 1.0, 0, "f", "x")
    assert key == z
