"""Confidence tier mapping vs numeric confidence (td-ec437f)."""

from __future__ import annotations

import pytest

from tech_debt_scanner.models import (
    DebtCategory,
    DebtFinding,
    DebtSubcategory,
    Severity,
)


@pytest.mark.parametrize(
    ("confidence", "tier", "label"),
    [
        (1.0, "strong", "high"),
        (0.9, "strong", "high"),
        (0.89, "moderate", "medium"),
        (0.6, "moderate", "medium"),
        (0.59, "heuristic", "low"),
        (0.0, "heuristic", "low"),
    ],
)
def test_confidence_tier_and_label_buckets(
    confidence: float,
    tier: str,
    label: str,
) -> None:
    f = DebtFinding(
        id="x",
        category=DebtCategory.CODE,
        subcategory=DebtSubcategory.COMPLEXITY,
        severity=Severity.HIGH,
        title="t",
        description="d",
        confidence=confidence,
        rule="r",
        fingerprint="fp",
    )
    assert f.confidence_tier == tier
    assert f.confidence_label == label
