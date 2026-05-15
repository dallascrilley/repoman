"""Console display normalization (paths, rollup, grade bridge heuristic)."""

from __future__ import annotations

from pathlib import Path

import pytest

from tech_debt_scanner.models import (
    DebtCategory,
    DebtFinding,
    DebtSubcategory,
    Severity,
)
from tech_debt_scanner.config import ScannerConfig
from tech_debt_scanner.core import TechDebtScanner
from tech_debt_scanner.reporters.console_display import (
    ROADMAP_COLLAPSED_PREVIEW_N,
    build_roadmap_collapsed_preview,
    primary_location_hint,
    relativize_known_root,
    rollup_quick_wins_console,
    should_show_grade_signal_bridge,
)


def test_relativize_strips_prefix(tmp_path: Path) -> None:
    long = tmp_path / "svc" / "mod.py"
    long.parent.mkdir(parents=True)
    text = str(long)
    assert relativize_known_root(text, tmp_path).replace("\\", "/") == "svc/mod.py"


def test_relativize_embedded_prefix_in_title(tmp_path: Path) -> None:
    root = tmp_path.resolve()
    p = root / "pkg" / "x.py"
    p.parent.mkdir(parents=True)
    p.write_text("1\n", encoding="utf-8")
    title = f"Between {p} and {root / 'pkg' / 'y.py'}"
    stripped = relativize_known_root(title, root).replace("\\", "/")
    assert not stripped.startswith(str(root.as_posix()))
    assert "between" in stripped.lower()


@pytest.mark.parametrize(
    ("score_status", "quality", "grade", "want"),
    [
        ("applicable", "high", "D", True),
        ("applicable", "high", "A", False),
        ("not_applicable", "high", "D", False),
        ("applicable", "low", "D", False),
        ("applicable", "high", "C", True),
    ],
)
def test_grade_bridge_heuristic(
    score_status: str,
    quality: str,
    grade: str,
    want: bool,
) -> None:
    assert (
        should_show_grade_signal_bridge(
            score_status=score_status,
            scan_quality=quality,
            grade=grade,
        )
        is want
    )


def _qw(
    *,
    fid: str,
    title: str,
    fingerprint: str = "fp1",
    rule: str = "duplicate-code-lines",
    impact_score: float = 11.0,
) -> DebtFinding:
    return DebtFinding(
        id=fid,
        category=DebtCategory.CODE,
        subcategory=DebtSubcategory.DUPLICATION,
        severity=Severity.MEDIUM,
        title=title,
        description="d",
        fingerprint=fingerprint,
        rule=rule,
        confidence=0.85,
        impact_score=impact_score,
        effort_hours=0.3,
        roi_months=3.0,
        annual_cost=180.0,
    )


def test_rollup_quick_wins_merges_identical_buckets(tmp_path: Path) -> None:
    root = tmp_path.resolve()
    a = root / "p" / "a.py"
    b = root / "p" / "b.py"
    a.parent.mkdir(parents=True)
    a.write_text("x\n", encoding="utf-8")
    b.write_text("x\n", encoding="utf-8")
    same_title = f"Duplicate code between {a} and {b}"
    wins = [
        _qw(fid="f1", title=same_title, fingerprint="fp1"),
        _qw(fid="f2", title=same_title, fingerprint="fp2"),
        _qw(fid="f3", title=same_title, fingerprint="fp3"),
    ]

    rolled = rollup_quick_wins_console(wins, root=root)
    assert len(rolled) == 1
    _rep, cnt, disp = rolled[0]
    assert cnt == 3
    assert "(×3)" in disp


def test_build_roadmap_collapsed_preview_limits_rows(tmp_path: Path) -> None:
    road = {
        "quick_wins": [{"title": f"T{i}", "severity": "high"} for i in range(5)],
        "short_term": [],
        "long_term": [],
    }
    txt = build_roadmap_collapsed_preview(
        road, root=tmp_path, preview_n=ROADMAP_COLLAPSED_PREVIEW_N
    )
    assert "5 items (showing top 3)" in txt
    assert "high: T0" in txt and "high: T2" in txt
    assert "high: T3" not in txt


def test_scanner_threads_console_verbose_to_reporter() -> None:
    cfg = ScannerConfig.default()
    assert cfg.console_verbose is False
    cfg.console_verbose = True
    scanner = TechDebtScanner(cfg)
    assert scanner.console_reporter.verbose_roadmap is True


def test_primary_location_hint_with_line(tmp_path: Path) -> None:
    root = tmp_path.resolve()
    p = root / "agents.md"
    p.write_text("x\n")
    hint = primary_location_hint(str(p), 42, root=root)
    assert hint == "agents.md:42"


def test_primary_location_hint_truncates(tmp_path: Path) -> None:
    root = tmp_path.resolve()
    deep = root / "a" / "b" / "c" / "long_name_here.py"
    deep.parent.mkdir(parents=True)
    deep.write_text("1")
    hint = primary_location_hint(str(deep), 99, root=root, max_len=20)
    assert hint.endswith("…")
    assert len(hint) == 20
