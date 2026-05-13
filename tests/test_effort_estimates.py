"""Unit tests for capped / log-style per-finding effort helpers."""

from __future__ import annotations

from tech_debt_scanner.utils.metrics import (
    cap_effort_hours,
    effort_hours_from_cyclomatic_complexity,
    effort_hours_from_duplicated_lines,
)


def test_cc_examples_from_spec() -> None:
    assert effort_hours_from_cyclomatic_complexity(56.0) == 13.6
    assert effort_hours_from_cyclomatic_complexity(80.0) == 16.0


def test_cc_small_linear_segment() -> None:
    assert effort_hours_from_cyclomatic_complexity(10.0) == 5.0


def test_duplication_caps_at_default() -> None:
    huge = effort_hours_from_duplicated_lines(10_000.0)
    assert huge == 20.0


def test_duplication_formula() -> None:
    # (100/10)*0.5 = 5.0
    assert effort_hours_from_duplicated_lines(100.0) == 5.0


def test_cap_effort_hours_clamps() -> None:
    assert cap_effort_hours(-5.0) == 0.0
    assert cap_effort_hours(50.0) == 20.0
    assert cap_effort_hours(3.33) == 3.3


def test_custom_cap() -> None:
    assert cap_effort_hours(15.0, cap_total=10.0) == 10.0
    assert effort_hours_from_cyclomatic_complexity(100.0, cap_total=10.0) == 10.0
