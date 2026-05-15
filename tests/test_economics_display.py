"""Calibration rules for roadmap / rollup annual $ display (td-d15523)."""

from __future__ import annotations

from dataclasses import dataclass

from tech_debt_scanner.reporters.economics_display import (
    PHASE_DISPLAY_CAP_USD,
    PHASE_PER_FILE_EFFORT_CAP_HOURS,
    format_roadmap_phase_annual_display,
    format_row_annual_cost_display,
    format_work_packets_total_display,
    phase_effort_hours_with_per_file_cap,
)


def _item(annual_cost: float, cost_basis: str = "severity_heuristic") -> dict:
    return {"annual_cost": annual_cost, "cost_basis": cost_basis}


def test_phase_aggregate_no_note_under_cap() -> None:
    txt, note = format_roadmap_phase_annual_display([_item(80_000), _item(40_000)])
    assert txt == "$120,000"
    assert note is None


def test_phase_caps_when_heuristic_ratio_high() -> None:
    stacked = [_item(200_000)] * 2
    txt, note = format_roadmap_phase_annual_display(stacked)
    assert txt.startswith(f"≤${PHASE_DISPLAY_CAP_USD:,.0f}*")
    assert "raw $400k" in txt
    assert note is not None and "Cap fires" in note


def test_phase_caps_when_total_absurd_even_if_not_heuristic_heavy() -> None:
    stacked = [_item(200_000, "churn_evidence"), _item(200_000, "churn_evidence")]
    txt, note = format_roadmap_phase_annual_display(stacked)
    assert txt.startswith(f"≤${PHASE_DISPLAY_CAP_USD:,.0f}*")
    assert "raw" in txt
    assert note is not None


def test_row_heuristic_soft_cap_suffix() -> None:
    row = format_row_annual_cost_display(90_000, "severity_heuristic")
    assert row == "≤$35,000*"


def test_row_churn_allows_large_until_soft_cap() -> None:
    assert "$250,000" in format_row_annual_cost_display(250_000, "churn_evidence")
    huge = format_row_annual_cost_display(900_000, "churn_evidence")
    assert huge.startswith("≤$") and "500,000" in huge


@dataclass
class _Pkt:
    finding_fingerprints: list[str]


@dataclass
class _Ff:
    fingerprint: str
    annual_cost: float
    cost_basis: str = "severity_heuristic"


def test_phase_effort_cap_dedups_stacked_findings_on_same_file() -> None:
    items = [{"file_path": "a.py", "effort_hours": 60.0}]  # one file, 60h stacked
    raw, capped = phase_effort_hours_with_per_file_cap(items)
    assert raw == 60.0
    assert capped == PHASE_PER_FILE_EFFORT_CAP_HOURS


def test_phase_effort_cap_preserves_distinct_files() -> None:
    items = [
        {"file_path": "a.py", "effort_hours": 10.0},
        {"file_path": "b.py", "effort_hours": 5.0},
    ]
    raw, capped = phase_effort_hours_with_per_file_cap(items)
    assert raw == 15.0
    assert capped == 15.0  # neither file exceeds cap


def test_phase_effort_cap_keeps_findings_without_file_uncapped() -> None:
    items = [
        {"file_path": None, "effort_hours": 80.0},
        {"file_path": "", "effort_hours": 20.0},
    ]
    raw, capped = phase_effort_hours_with_per_file_cap(items)
    assert raw == 100.0
    assert capped == 100.0  # standalone (no file_path) findings stay un-capped


def test_work_packets_display_dedupes_fingerprints() -> None:
    packets = [_Pkt(["fp1"]), _Pkt(["fp1", "fp2"])]  # fp1 once
    findings = [
        _Ff("fp1", 200_000),
        _Ff("fp2", 200_000),
    ]
    txt, note = format_work_packets_total_display(packets, findings)
    assert txt.startswith(f"≤${PHASE_DISPLAY_CAP_USD:,.0f}*")
    assert note is not None
