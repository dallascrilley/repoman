"""Tests for debt score grade calibration with severe findings."""

from __future__ import annotations

from tech_debt_scanner.models import DebtScore


def test_grade_is_capped_at_c_when_critical_findings_exist() -> None:
    score = DebtScore(total=907, categories={}, critical_items=1, high_items=0)

    assert score.grade == "C"
    assert score.level == "Moderate"


def test_grade_is_capped_at_d_when_many_critical_findings_exist() -> None:
    score = DebtScore(total=907, categories={}, critical_items=6, high_items=0)

    assert score.grade == "D"
    assert score.level == "High"


def test_grade_is_capped_at_b_when_high_findings_are_extreme_without_criticals() -> (
    None
):
    score = DebtScore(total=930, categories={}, critical_items=0, high_items=12)

    assert score.grade == "B"
    assert score.level == "Good"
