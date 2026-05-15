"""Console-only display normalization (paths, Quick Win rollup) — UX helpers."""

from __future__ import annotations

from collections import OrderedDict
from pathlib import Path

from tech_debt_scanner.models import DebtFinding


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
