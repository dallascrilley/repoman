"""Console-only display normalization (paths, Quick Win rollup) — UX helpers."""

from __future__ import annotations

from collections import OrderedDict
from pathlib import Path

from tech_debt_scanner.models import (
    DebtFinding,
    ScanResult,
    complexity_scope_breakdown_counts,
)


def relativize_known_root(text: str, root: Path | None) -> str:
    """Replace leading absolute ``root`` prefixes in mixed text with repo-relative snippets."""
    if not root or not text:
        return text
    try:
        r = Path(root).resolve().as_posix()
    except OSError:
        r = Path(root).expanduser().as_posix()
    t = text.replace("\\", "/").strip()
    if not t:
        return text
    if t.startswith(r + "/"):
        return t[len(r) + 1 :]
    if t == r:
        return "."
    if r + "/" in t:
        return t.replace(r + "/", "")
    return text


def rollup_quick_wins_console(
    winners: list[DebtFinding],
    *,
    root: Path | None,
    max_detail_rows: int = 50,
) -> list[tuple[DebtFinding, int, str]]:
    """Merge duplicate-looking quick-win rows; return representative, count, display title."""

    working = winners[:max_detail_rows]

    def bucket_key(f: DebtFinding) -> tuple:
        t = relativize_known_root(f.title, root).strip()
        return (
            f.rule or "",
            t,
            round(f.impact_score, 2),
            round(f.effort_hours, 2),
            round(f.roi_months, 2),
            round(f.annual_cost, 0),
            f.severity.value,
            f.confidence_tier,
        )

    buckets: OrderedDict[tuple, list[DebtFinding]] = OrderedDict()
    for f in working:
        k = bucket_key(f)
        buckets.setdefault(k, []).append(f)

    out: list[tuple[DebtFinding, int, str]] = []
    for grp in buckets.values():
        rep = grp[0]
        cnt = len(grp)
        base = relativize_known_root(rep.title, root).strip()
        if cnt > 1:
            display = f"{base} (×{cnt})"
        else:
            display = base
        out.append((rep, cnt, display))
    return out


def should_show_grade_signal_bridge(
    *,
    score_status: str,
    scan_quality: str,
    grade: str,
) -> bool:
    """HIGH scan signal with a middling—or-worse grade needs a clarity line."""
    if score_status != "applicable":
        return False
    if str(scan_quality).lower() != "high":
        return False
    return grade in {"C", "D", "F"}


GRADE_SIGNAL_BRIDGE_LINES = (
    "Letter grade reflects severity-weighted issue volume vs configured thresholds—not "
    "whether the scan is trustworthy.",
    "HIGH scan quality means coverage and include_dirs fidelity look good for this pass.",
)


def grade_signal_bridge_text() -> str:
    return "\n".join(GRADE_SIGNAL_BRIDGE_LINES)


def _repo_has_root_tests_subtree(project_root: Path) -> bool:
    """Strict trigger: repository root contains ``tests/`` subtree only."""
    return (project_root / "tests").is_dir()


def complexity_scope_tests_dir_skew_note(
    findings: list[DebtFinding],
    *,
    project_root: Path | None,
) -> str | None:
    """Footer when test dirs exist on disk but no complexity is bucketed as test.

    Avoids misreading Test=0 as “tests have no complexity” when attribution is path-based.
    """
    if not project_root:
        return None
    try:
        pr = Path(project_root).resolve()
    except OSError:
        pr = Path(project_root)
    if not _repo_has_root_tests_subtree(pr):
        return None

    counts = complexity_scope_breakdown_counts(findings)
    if counts["test"]["total"] != 0:
        return None
    other = counts["production"]["total"] + counts["unknown"]["total"]
    if other <= 0:
        return None

    return (
        "Repository has a top-level tests/ directory, but Complexity Scope shows "
        "Test=0. The Test bucket only counts complexity findings attributed via "
        "CodeDebtScanner._is_test_related_file (path segments like tests/test/spec "
        "plus test-oriented filenames). Files that do not match stay under Production "
        "or Unknown—Test=0 is not proof that tests lack complexity."
    )


def append_complexity_scope_skew_scan_note(result: ScanResult) -> None:
    """Append same prose as reporter footers to ``scan_notes`` for JSON/NDJSON."""
    note = complexity_scope_tests_dir_skew_note(
        result.findings, project_root=result.project_root
    )
    if note:
        result.scan_notes.append(note)


def primary_location_hint(
    file_path: str | None,
    line_start: int | None,
    *,
    root: Path | None,
    max_len: int = 48,
) -> str:
    """Repo-relative ``path`` or ``path:line`` for compact console / NDJSON hints."""
    if not file_path:
        return "—"
    rel = relativize_known_root(str(file_path), root).strip() or str(file_path)
    tail = f"{rel}:{line_start}" if line_start else rel
    if len(tail) > max_len:
        return tail[: max_len - 1] + "…"
    return tail


ROADMAP_COLLAPSED_PREVIEW_N = 3

_ROADMAP_PHASE_LABELS: dict[str, str] = {
    "quick_wins": "Week 1-2",
    "short_term": "Month 1-3",
    "long_term": "Quarter 2-4",
}


def build_roadmap_collapsed_preview(
    roadmap: dict[str, list[dict]],
    *,
    root: Path | None,
    preview_n: int = ROADMAP_COLLAPSED_PREVIEW_N,
    phases: tuple[str, ...] = ("quick_wins", "short_term", "long_term"),
) -> str:
    """Plain-text preview for Rich Panel when roadmap verbosity is collapsed."""
    lines: list[str] = []
    for phase in phases:
        items = roadmap.get(phase) or []
        if not items:
            continue
        label = _ROADMAP_PHASE_LABELS.get(phase, phase)
        shown = min(preview_n, len(items))
        lines.append(f"{label} — {len(items)} items (showing top {shown})")
        for item in items[:preview_n]:
            raw_title = str(item.get("title", "") or "")
            title = relativize_known_root(raw_title, root).strip()
            if len(title) > 90:
                title = title[:87] + "..."
            sev = item.get("severity", "") or "?"
            lines.append(f"  • {sev}: {title}")
        lines.append("")
    return "\n".join(lines).rstrip()
