"""Tests for debt forecast analyzer — projections, thresholds, capacity."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

from tech_debt_scanner.analyzers.forecast import ForecastAnalyzer
from tech_debt_scanner.config import ScannerConfig
from tech_debt_scanner.models import (
    DebtCategory,
    DebtFinding,
    DebtScore,
    DebtSubcategory,
    ScanResult,
    Severity,
)


# ── Helpers ────────────────────────────────────────────────────────────


def _cfg() -> ScannerConfig:
    return ScannerConfig.default()


def _result_with_history(scores: list[int]) -> ScanResult:
    """Create a ScanResult with historical score entries."""
    result = ScanResult(project_name="test")
    result.score = DebtScore(total=scores[-1])
    result.history = [
        {"timestamp": f"2026-01-0{i}T00:00:00", "score": {"total": s}}
        for i, s in enumerate(scores, 1)
    ]
    return result


def _finding(severity: Severity = Severity.HIGH, effort: float = 4.0) -> DebtFinding:
    return DebtFinding(
        id="f-1",
        category=DebtCategory.CODE,
        subcategory=DebtSubcategory.COMPLEXITY,
        severity=severity,
        title="Test",
        description="Test",
        effort_hours=effort,
        annual_cost=1000.0,
        rule="test",
        fingerprint="v1:test:test:test:a1b2c3d4:e5f6a7b8",
    )


# ── Basic projections ──────────────────────────────────────────────────


def test_insufficient_data():
    """Fewer than 2 history entries returns empty forecast with message."""
    analyzer = ForecastAnalyzer(_cfg())
    result = _result_with_history([850])
    forecast = analyzer.analyze(result)
    assert forecast.data_points == 0
    assert any("Insufficient" in a for a in forecast.assumptions)


def test_improving_trend():
    """Positive delta yields improving trend and upward projections."""
    analyzer = ForecastAnalyzer(_cfg())
    result = _result_with_history([700, 750, 800])
    forecast = analyzer.analyze(result)
    assert forecast.trend == "improving"
    assert forecast.average_delta > 0
    assert forecast.projected_scores["Q1"] >= 800


def test_worsening_trend():
    """Negative delta yields worsening trend and downward projections."""
    analyzer = ForecastAnalyzer(_cfg())
    result = _result_with_history([900, 850, 800])
    forecast = analyzer.analyze(result)
    assert forecast.trend == "worsening"
    assert forecast.average_delta < 0
    assert forecast.projected_scores["Q1"] <= 800


def test_stable_trend():
    """Small delta yields stable trend."""
    analyzer = ForecastAnalyzer(_cfg())
    result = _result_with_history([800, 801, 800])
    forecast = analyzer.analyze(result)
    assert forecast.trend == "stable"


# ── Threshold crossings ────────────────────────────────────────────────


def test_threshold_crossings_for_worsening():
    """Worsening trend produces threshold crossing predictions."""
    analyzer = ForecastAnalyzer(_cfg())
    result = _result_with_history([950, 920, 890])
    forecast = analyzer.analyze(result)
    assert "A" in forecast.threshold_crossings or "B" in forecast.threshold_crossings


def test_no_crossings_when_improving():
    """Improving trend has no downward threshold crossings."""
    analyzer = ForecastAnalyzer(_cfg())
    result = _result_with_history([600, 700, 800])
    forecast = analyzer.analyze(result)
    assert forecast.threshold_crossings == {}


# ── Capacity ───────────────────────────────────────────────────────────


def test_capacity_positive_when_worsening():
    """Worsening trend requires positive remediation capacity."""
    analyzer = ForecastAnalyzer(_cfg())
    result = _result_with_history([900, 850, 800])
    result.findings = [_finding(Severity.HIGH, 4.0)]
    forecast = analyzer.analyze(result)
    assert forecast.monthly_hours_needed > 0


def test_capacity_low_when_stable():
    """Stable trend requires only maintenance capacity."""
    analyzer = ForecastAnalyzer(_cfg())
    result = _result_with_history([800, 801, 800])
    result.findings = [_finding(Severity.HIGH, 4.0)]
    forecast = analyzer.analyze(result)
    assert forecast.monthly_hours_needed >= 0


def test_no_capacity_when_no_findings():
    """No findings means zero capacity needed."""
    analyzer = ForecastAnalyzer(_cfg())
    result = _result_with_history([900, 850, 800])
    result.findings = []
    forecast = analyzer.analyze(result)
    assert forecast.monthly_hours_needed == 0.0


# ── Churn integration ──────────────────────────────────────────────────


def test_churn_data_included_when_available():
    """Git churn metrics are surfaced when git is available."""
    analyzer = ForecastAnalyzer(_cfg())
    result = _result_with_history([900, 850, 800])
    result.findings = [_finding()]

    with patch("tech_debt_scanner.utils.git_utils.GitAnalyzer") as MockGit:
        mock_git = MagicMock()
        mock_git.available = True
        mock_git.get_historical_debt_trends.return_value = [
            {"quarter": "2026_Q1", "commits": 30, "files_touched": 15},
        ]
        MockGit.return_value = mock_git

        forecast = analyzer.analyze(result)
        assert forecast.churn_rate > 0
        assert any("commits/month" in a for a in forecast.assumptions)


def test_churn_fallback_when_unavailable():
    """When git is unavailable, assumptions note the fallback."""
    analyzer = ForecastAnalyzer(_cfg())
    result = _result_with_history([900, 850, 800])
    result.findings = [_finding()]

    with patch("tech_debt_scanner.utils.git_utils.GitAnalyzer") as MockGit:
        mock_git = MagicMock()
        mock_git.available = False
        MockGit.return_value = mock_git

        forecast = analyzer.analyze(result)
        assert any("unavailable" in a for a in forecast.assumptions)


# ── Serialization ──────────────────────────────────────────────────────


def test_to_dict_structure():
    """ForecastResult.to_dict() contains expected keys."""
    analyzer = ForecastAnalyzer(_cfg())
    result = _result_with_history([900, 850, 800])
    result.findings = [_finding()]
    forecast = analyzer.analyze(result)
    data = forecast.to_dict()

    assert "average_delta" in data
    assert "trend" in data
    assert "projected_scores" in data
    assert "threshold_crossings" in data
    assert "remediation_capacity" in data
    assert "churn" in data
    assert "assumptions" in data
