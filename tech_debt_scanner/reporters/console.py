"""Console reporter — renders scan results as a rich terminal dashboard."""

from __future__ import annotations

from typing import TYPE_CHECKING

from tech_debt_scanner.models import DebtCategory, Severity

if TYPE_CHECKING:
    from tech_debt_scanner.models import DebtFinding, ScanResult


def _cost_basis_counts(findings: list["DebtFinding"]) -> dict[str, int]:
    """Count findings by impact cost_basis (td-85fc6e)."""
    counts: dict[str, int] = {}
    for finding in findings:
        basis = getattr(finding, "cost_basis", None) or "severity_heuristic"
        counts[basis] = counts.get(basis, 0) + 1
    return counts


def _format_cost_basis_summary(counts: dict[str, int]) -> str:
    """Single-line summary for console panels."""
    labels = (
        ("churn_evidence", "Git churn (evidence)"),
        ("severity_heuristic", "Severity heuristic"),
        ("manual_estimate", "Manual estimate"),
    )
    known = {key for key, _ in labels}
    parts: list[str] = []
    for key, label in labels:
        n = counts.get(key, 0)
        if n:
            parts.append(f"{label}: {n}")
    for key in sorted(k for k in counts if k not in known):
        n = counts[key]
        if n:
            parts.append(f"{key}: {n}")
    return " · ".join(parts) if parts else "—"


class ConsoleReporter:
    """Formats and prints scan results to the console with rich formatting."""

    def __init__(self, use_rich: bool = True):
        self.use_rich = use_rich

    def report(self, result: "ScanResult") -> None:
        """Print the full scan report to stdout."""
        try:
            use_rich = self.use_rich
        except ImportError:
            use_rich = False

        if use_rich:
            self._report_rich(result)
        else:
            self._report_plain(result)

    def _report_rich(self, result: "ScanResult") -> None:
        from rich.console import Console
        from rich.table import Table
        from rich.panel import Panel
        from rich.text import Text
        from rich import box

        console = Console()

        # Header
        score = result.score
        score_color = (
            "green" if score.total >= 800 else "yellow" if score.total >= 600 else "red"
        )

        header = Panel(
            Text(
                f"Tech Debt Scanner — Analysis Report\n"
                f"Project: {result.project_name}\n"
                f"Scanned: {result.total_files_scanned} files, "
                f"{result.total_lines_scanned:,} lines in "
                f"{result.scan_duration_seconds:.1f}s",
                justify="center",
            ),
            border_style="blue",
        )
        console.print(header)

        # Score
        score_panel = Panel(
            Text(
                f"DEBT SCORE: {score.total} / 1000  [{score.grade}] — {score.level}",
                style=f"bold {score_color}",
                justify="center",
            ),
            border_style=score_color,
        )
        console.print(score_panel)

        if result.duplicates_consolidated:
            console.print(
                Panel(
                    Text(
                        f"{result.duplicates_consolidated} duplicate detector hit(s) "
                        "consolidated by fingerprint (highest severity kept).",
                        justify="center",
                    ),
                    title="🔗 Dedup",
                    border_style="dim",
                )
            )

        # Baseline diff summary (td-e33b03)
        if result.baseline_diff is not None:
            diff = result.baseline_diff
            lines = []
            if diff.new_count > 0:
                lines.append(f"⚠️  {diff.new_count} new findings (not in baseline)")
            else:
                lines.append("✅ 0 new findings — all debt is accepted baseline debt")
            lines.append(
                f"✅ {len(diff.resolved_findings)} resolved (no longer present)"
            )
            lines.append(
                f"✓  {len(diff.matched_findings)} matched (existing accepted debt)"
            )
            if diff.version_changed_entries:
                lines.append(
                    f"🔄 {len(diff.version_changed_entries)} findings need re-review (scanner version changed)"
                )

            diff_style = (
                "green"
                if diff.new_count == 0
                else "yellow" if diff.new_count < 5 else "red"
            )
            diff_panel = Panel(
                Text("\n".join(lines), justify="left"),
                title="📊 Baseline Comparison",
                border_style=diff_style,
            )
            console.print(diff_panel)

        # Category breakdown table
        cat_table = Table(title="Category Breakdown", box=box.ROUNDED)
        cat_table.add_column("Category", style="cyan")
        cat_table.add_column("Items", justify="right")
        cat_table.add_column("Critical", justify="right", style="red")
        cat_table.add_column("High", justify="right", style="yellow")
        cat_table.add_column("Medium", justify="right")
        cat_table.add_column("Low", justify="right", style="green")
        cat_table.add_column("Advisory", justify="right", style="dim")
        cat_table.add_column("Score", justify="right")

        totals = {
            "items": 0,
            "critical": 0,
            "high": 0,
            "medium": 0,
            "low": 0,
            "advisory": 0,
        }
        for cat in DebtCategory:
            items = result.findings_by_category(cat)
            crit = sum(1 for f in items if f.severity == Severity.CRITICAL)
            high = sum(1 for f in items if f.severity == Severity.HIGH)
            med = sum(1 for f in items if f.severity == Severity.MEDIUM)
            low = sum(1 for f in items if f.severity == Severity.LOW)
            adv = sum(1 for f in items if f.is_advisory)
            cat_score = score.categories.get(cat.value, 0)

            cat_table.add_row(
                cat.value.replace("_", " ").title(),
                str(len(items)),
                str(crit),
                str(high),
                str(med),
                str(low),
                str(adv) if adv > 0 else "-",
                f"{cat_score}/200",
            )

            totals["items"] += len(items)
            totals["critical"] += crit
            totals["high"] += high
            totals["medium"] += med
            totals["low"] += low
            totals["advisory"] += adv

        cat_table.add_row(
            "TOTAL",
            str(totals["items"]),
            str(totals["critical"]),
            str(totals["high"]),
            str(totals["medium"]),
            str(totals["low"]),
            str(totals["advisory"]) if totals["advisory"] > 0 else "-",
            f"{score.total}/1000",
            style="bold",
        )
        console.print(cat_table)

        if result.findings:
            cb_counts = _cost_basis_counts(result.findings)
            cost_basis_panel = Panel(
                Text(
                    "Annual $ estimates mix severity, optional manual metrics, and "
                    "git touch frequency when history is sufficient.\n"
                    + _format_cost_basis_summary(cb_counts),
                    justify="left",
                ),
                title="Cost estimate basis",
                border_style="dim",
            )
            console.print(cost_basis_panel)

        # Critical findings
        if result.critical_count > 0:
            console.print()
            crit_lines = []
            for f in result.findings_by_severity(Severity.CRITICAL)[:10]:
                crit_lines.append(
                    f"  {Severity.CRITICAL.emoji} [{f.severity.value.upper()}] {f.title}"
                )
                if f.code_snippet:
                    snippet_preview = f.code_snippet.split("\n")[:4]
                    for line in snippet_preview:
                        crit_lines.append(f"      {line}")
                    if len(f.code_snippet.split("\n")) > 4:
                        crit_lines.append("      ...")
                    crit_lines.append("")
            crit_panel = Panel(
                "\n".join(crit_lines),
                title="🔥 CRITICAL FINDINGS",
                border_style="red",
            )
            console.print(crit_panel)

        # Quick wins
        if result.quick_wins:
            console.print()
            qw_table = Table(
                title="⚡ Quick Wins (High Impact, Low Effort)", box=box.ROUNDED
            )
            qw_table.add_column("#", justify="right")
            qw_table.add_column("Finding")
            qw_table.add_column("Confidence", justify="right")
            qw_table.add_column("Impact", justify="right")
            qw_table.add_column("Effort (hrs)", justify="right")
            qw_table.add_column("ROI (months)", justify="right")
            qw_table.add_column("Annual Cost", justify="right")

            for i, f in enumerate(result.quick_wins[:10], 1):
                conf_style = (
                    "green"
                    if f.confidence >= 0.9
                    else "yellow" if f.confidence >= 0.6 else "red"
                )
                qw_table.add_row(
                    str(i),
                    f.title[:80],
                    f"[{conf_style}]{f.confidence_label}[/{conf_style}]",
                    str(f.impact_score),
                    str(f.effort_hours),
                    str(f.roi_months),
                    f"${f.annual_cost:,.0f}",
                )
            console.print(qw_table)

        # Advisory findings
        if result.advisory_count > 0:
            console.print()
            adv_table = Table(
                title=f"🔍 Advisory Findings ({result.advisory_count} — low confidence, for review only)",
                box=box.ROUNDED,
            )
            adv_table.add_column("#", justify="right")
            adv_table.add_column("Finding")
            adv_table.add_column("Confidence", justify="right")
            adv_table.add_column("Evidence", style="dim")

            advisory = [f for f in result.findings if f.is_advisory]
            for i, f in enumerate(advisory[:10], 1):
                evidence_str = f.evidence[0][:60] if f.evidence else "—"
                adv_table.add_row(
                    str(i),
                    f.title[:70],
                    f"[red]{f.confidence_label}[/red] ({f.confidence:.0%})",
                    evidence_str,
                )
            console.print(adv_table)

        # Roadmap summary
        console.print()
        road = result.roadmap
        roadmap_table = Table(title="📋 Remediation Roadmap", box=box.ROUNDED)
        roadmap_table.add_column("Phase")
        roadmap_table.add_column("Items")
        roadmap_table.add_column("Total Effort (hrs)")
        roadmap_table.add_column("Total Annual Cost")

        for phase in ["quick_wins", "short_term", "long_term"]:
            items = road.get(phase, [])
            total_effort = sum(i["effort_hours"] for i in items)
            total_cost = sum(i["annual_cost"] for i in items)
            phase_label = {
                "quick_wins": "Week 1-2",
                "short_term": "Month 1-3",
                "long_term": "Quarter 2-4",
            }.get(phase, phase)
            roadmap_table.add_row(
                phase_label,
                str(len(items)),
                f"{total_effort:.0f}",
                f"${total_cost:,.0f}",
            )
        console.print(roadmap_table)

        # Work packets (td-c3dc78)
        wp = result.work_packets
        if wp.packets:
            console.print()
            wp_table = Table(
                title="📦 Remediation Work Packets (Agent-Ready)", box=box.ROUNDED
            )
            wp_table.add_column("#", justify="right")
            wp_table.add_column("Phase")
            wp_table.add_column("Packet")
            wp_table.add_column("Files", justify="right")
            wp_table.add_column("Effort", justify="right")
            wp_table.add_column("ROI (mo)", justify="right")

            for p in wp.packets[:15]:
                phase_emoji = {
                    "quick_win": "⚡",
                    "short_term": "📋",
                    "long_term": "🗓️",
                }.get(p.phase, "")
                wp_table.add_row(
                    str(p.priority),
                    f"{phase_emoji} {p.phase.replace('_', ' ').title()}",
                    p.title[:60],
                    str(len(p.files)),
                    f"{p.total_effort_hours:.0f}h",
                    f"{p.combined_roi_months:.0f}",
                )
            console.print(wp_table)

        console.print()

    def _report_plain(self, result: "ScanResult") -> None:
        """Plain text fallback when rich is not available."""
        score = result.score
        print("=" * 60)
        print("  TECH DEBT SCANNER — Analysis Report")
        print(f"  Project: {result.project_name}")
        print(
            f"  Scanned: {result.total_files_scanned} files, "
            f"{result.total_lines_scanned:,} lines in "
            f"{result.scan_duration_seconds:.1f}s"
        )
        print("=" * 60)
        print()
        print(f"  DEBT SCORE: {score.total} / 1000 [{score.grade}] — {score.level}")
        if result.duplicates_consolidated:
            print(
                f"  🔗 {result.duplicates_consolidated} duplicate detector hit(s) "
                "consolidated by fingerprint"
            )
        print()

        # Baseline diff summary (plain)
        if result.baseline_diff is not None:
            diff = result.baseline_diff
            print("  BASELINE COMPARISON:")
            if diff.new_count > 0:
                print(f"    ⚠️  {diff.new_count} new findings (not in baseline)")
            else:
                print("    ✅ 0 new findings — all accepted baseline debt")
            print(f"    ✅ {len(diff.resolved_findings)} resolved (no longer present)")
            print(
                f"    ✓  {len(diff.matched_findings)} matched (existing accepted debt)"
            )
            if diff.version_changed_entries:
                print(f"    🔄 {len(diff.version_changed_entries)} need re-review")
            print()

        # Suppression summary (td-f7eb39)
        if result.suppressions.total_suppressed > 0:
            print("  SUPPRESSIONS:")
            print(f"    🔇 {result.suppressions.total_suppressed} active suppressions")
            if result.suppressions.expired:
                print(f"    ⏰ {len(result.suppressions.expired)} expired (re-emerged)")
            if result.suppressions.stale_count > 0:
                print(
                    f"    🕰️  {result.suppressions.stale_count} stale (>90 days since last seen)"
                )
            print()

        print(
            f"  {'Category':<20} {'Items':>6} {'Crit':>6} {'High':>6} {'Med':>6} {'Low':>6}"
        )
        print(f"  {'-'*55}")

        for cat in DebtCategory:
            items = result.findings_by_category(cat)
            print(
                f"  {cat.value.replace('_', ' ').title():<20} "
                f"{len(items):>6} "
                f"{sum(1 for f in items if f.severity == Severity.CRITICAL):>6} "
                f"{sum(1 for f in items if f.severity == Severity.HIGH):>6} "
                f"{sum(1 for f in items if f.severity == Severity.MEDIUM):>6} "
                f"{sum(1 for f in items if f.severity == Severity.LOW):>6}"
            )

        print(f"  {'-'*55}")
        print(
            f"  {'TOTAL':<20} {result.total_findings:>6} {result.critical_count:>6} "
            f"{result.high_count:>6} {result.medium_count:>6} {result.low_count:>6}"
        )
        print()

        if result.findings:
            print("  COST ESTIMATE BASIS (annual $ mix):")
            print(f"    {_format_cost_basis_summary(_cost_basis_counts(result.findings))}")
            print()

        if result.critical_count > 0:
            print("  CRITICAL FINDINGS:")
            for f in result.findings_by_severity(Severity.CRITICAL)[:5]:
                print(f"    🔴 [{f.subcategory.value}] {f.title}")
                if f.code_snippet:
                    for line in f.code_snippet.split("\n")[:5]:
                        print(f"       {line}")
                    if len(f.code_snippet.split("\n")) > 5:
                        print("       ...")
                    print()
            print()

        if result.quick_wins:
            print("  QUICK WINS:")
            for i, f in enumerate(result.quick_wins[:5], 1):
                print(
                    f"    {i}. {f.title} (effort: {f.effort_hours}h, "
                    f"annual cost: ${f.annual_cost:,.0f})"
                )
            print()

        # Forecast (td-0b0992)
        if result.trend_projection and result.trend_projection.get("projected_scores"):
            proj = result.trend_projection
            print("  FORECAST:")
            print(f"    Trend: {proj.get('trend', 'unknown')}")
            print(f"    Avg delta: {proj.get('average_delta', 0):.1f} points/scan")
            scores = proj.get("projected_scores", {})
            if scores:
                print(
                    "    Projected: "
                    + " | ".join(f"{k}={v}" for k, v in scores.items())
                )
            capacity = proj.get("remediation_capacity", {})
            if capacity:
                print(
                    f"    Capacity needed: {capacity.get('weekly_hours', 0):.1f}h/week, "
                    f"{capacity.get('monthly_hours', 0):.1f}h/month"
                )
            crossings = proj.get("threshold_crossings", {})
            if crossings:
                print("    ⚠️  Threshold crossings:")
                for grade, info in crossings.items():
                    print(
                        f"       Grade {grade} ({info['threshold']}): "
                        f"{info['projected_quarter']} ({info['risk']} risk)"
                    )
            print()

        # Work packets (plain)
        wp = result.work_packets
        if wp.packets:
            print(
                f"  WORK PACKETS: {len(wp.packets)} packets, "
                f"{wp.total_effort:.0f}h total"
            )
            for p in wp.packets[:10]:
                phase = {"quick_win": "⚡", "short_term": "📋", "long_term": "🗓️"}.get(
                    p.phase, ""
                )
                print(
                    f"    #{p.priority} {phase} {p.title[:60]} "
                    f"({len(p.files)} files, {p.total_effort_hours:.0f}h, "
                    f"ROI {p.combined_roi_months:.0f}mo)"
                )
            print()
