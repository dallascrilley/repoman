"""Console reporter — renders scan results as a rich terminal dashboard."""

from __future__ import annotations

from typing import TYPE_CHECKING

from tech_debt_scanner.models import (
    DebtCategory,
    Severity,
    complexity_scope_breakdown_counts,
)
from tech_debt_scanner.reporters.console_display import (
    build_roadmap_collapsed_preview,
    complexity_scope_tests_dir_skew_note,
    grade_signal_bridge_text,
    primary_location_hint,
    relativize_known_root,
    rollup_quick_wins_console,
    should_show_grade_signal_bridge,
)
from tech_debt_scanner.reporters.cost_basis_text import (
    cost_basis_counts as _cost_basis_counts,
    format_cost_basis_summary as _format_cost_basis_summary,
)
from tech_debt_scanner.reporters.economics_display import (
    PHASE_PER_FILE_EFFORT_CAP_HOURS,
    format_roadmap_phase_annual_display,
    format_row_annual_cost_display,
    phase_effort_hours_with_per_file_cap,
)

if TYPE_CHECKING:
    from tech_debt_scanner.models import ScanResult
    from tech_debt_scanner.polishers.base import Polisher


class ConsoleReporter:
    """Formats and prints scan results to the console with rich formatting."""

    def __init__(
        self,
        use_rich: bool = True,
        *,
        verbose_roadmap: bool = False,
        polisher: "Polisher | None" = None,
    ):
        self.use_rich = use_rich
        self.verbose_roadmap = verbose_roadmap
        self.polisher = polisher
        self._polished_count = 0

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
        root = getattr(result, "project_root", None)

        # Header
        score = result.score
        if result.score_status == "not_applicable":
            score_color = "dim"
        else:
            score_color = (
                "green"
                if score.total >= 800
                else "yellow"
                if score.total >= 600
                else "red"
            )

        banner_prefix = ""
        if result.scan_scope_banner:
            banner_prefix = f"{result.scan_scope_banner}\n"

        header = Panel(
            Text(
                f"Tech Debt Scanner — Analysis Report\n"
                f"{banner_prefix}"
                f"Project: {result.project_name}\n"
                f"Scanned: {result.total_files_scanned} files, "
                f"Candidates: {result.candidate_source_files} files, "
                f"Coverage: {result.source_coverage_pct:.1f}%\n"
                f"Lines: {result.total_lines_scanned:,} in "
                f"{result.scan_duration_seconds:.1f}s\n"
                f"Scan quality: {result.scan_quality.upper()}",
                justify="center",
            ),
            border_style="blue",
        )
        console.print(header)

        health_lines = [
            f"Verdict: {result.scan_quality.upper()}",
            (
                "Files scanned: "
                f"{result.total_files_scanned}/{result.candidate_source_files} "
                f"({result.source_coverage_pct:.1f}% apparent coverage)"
            ),
            (
                "Signal: HIGH = configured include dirs matched scan paths directly; "
                "MEDIUM/LOW suggests inferred/discovered roots, partial coverage, or empty scope "
                "(see scan quality panel)."
            ),
        ]
        health_border = (
            "green"
            if result.scan_quality == "high"
            else "yellow"
            if result.scan_quality == "medium"
            else "red"
        )
        console.print(
            Panel(
                Text("\n".join(health_lines), justify="left"),
                title="Scan health",
                border_style=health_border,
            )
        )

        if result.scan_quality_reasons:
            console.print(
                Panel(
                    Text("\n".join(result.scan_quality_reasons), justify="left"),
                    title="🎯 Scan quality rationale",
                    border_style=(
                        "green"
                        if result.scan_quality == "high"
                        else "yellow"
                        if result.scan_quality == "medium"
                        else "red"
                    ),
                )
            )

        if result.scan_notes:
            if result.scan_quality == "low":
                scope_border = "red"
            elif (
                result.scan_quality == "medium" and result.used_inferred_workspace_roots
            ):
                scope_border = "yellow"
            elif result.scan_quality == "high":
                scope_border = "cyan"
            else:
                scope_border = "yellow"
            console.print(
                Panel(
                    Text("\n".join(result.scan_notes), justify="left"),
                    title="📂 Scan scope",
                    border_style=scope_border,
                )
            )

        # Score
        score_panel = Panel(
            Text(
                f"DEBT SCORE: {result.debt_total_display} / 1000  "
                f"[{result.grade_display}] — {result.level_display}",
                style=f"bold {score_color}",
                justify="center",
            ),
            border_style=score_color,
        )
        console.print(score_panel)

        if should_show_grade_signal_bridge(
            score_status=result.score_status,
            scan_quality=result.scan_quality,
            grade=result.score.grade,
        ):
            console.print(
                Panel(
                    Text(grade_signal_bridge_text(), justify="left"),
                    title="📌 Grade vs scan signal",
                    border_style="cyan",
                )
            )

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
                else "yellow"
                if diff.new_count < 5
                else "red"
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
            (
                f"{result.debt_total_display}/1000"
                if result.score_status == "applicable"
                else "—"
            ),
            style="bold",
        )
        console.print(cat_table)
        self._print_complexity_scope_breakdown_rich(console, result)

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
                    f"  {Severity.CRITICAL.emoji} [{f.severity.value.upper()}] "
                    f"{relativize_known_root(f.title, root)}"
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
            qw_table.add_column("Tier", justify="right")
            qw_table.add_column("Impact", justify="right")
            qw_table.add_column("Effort (hrs)", justify="right")
            qw_table.add_column("ROI (months)", justify="right")
            qw_table.add_column("Annual Cost", justify="right")

            for i, (f_rep, _cnt, title_disp) in enumerate(
                rollup_quick_wins_console(result.quick_wins, root=root)[:10], 1
            ):
                conf_style = (
                    "green"
                    if f_rep.confidence_tier == "strong"
                    else "yellow"
                    if f_rep.confidence_tier == "moderate"
                    else "red"
                )
                # Prefer polished prose when the orchestrator wrote one for
                # this fingerprint — raw stays on the finding for fallback.
                pol = result.llm_polished.get(getattr(f_rep, "fingerprint", "") or "")
                if pol and pol.get("title"):
                    title_disp = pol["title"]
                    self._polished_count += 1
                title_cell = (
                    title_disp if len(title_disp) <= 80 else f"{title_disp[:77]}..."
                )
                qw_table.add_row(
                    str(i),
                    title_cell,
                    f"[{conf_style}]{f_rep.confidence_tier}[/{conf_style}] "
                    f"({f_rep.confidence_label})",
                    str(f_rep.impact_score),
                    str(f_rep.effort_hours),
                    str(f_rep.roi_months),
                    format_row_annual_cost_display(f_rep.annual_cost, f_rep.cost_basis),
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
            adv_table.add_column("Where", style="dim", max_width=28)
            adv_table.add_column("Finding")
            adv_table.add_column("Tier / label", justify="right")
            adv_table.add_column("Evidence", style="dim")

            advisory = [f for f in result.findings if f.is_advisory]
            for i, f in enumerate(advisory[:10], 1):
                evidence_str = f.evidence[0][:60] if f.evidence else "—"
                title_plain = relativize_known_root(f.title, root)
                adv_table.add_row(
                    str(i),
                    primary_location_hint(f.file_path, f.line_start, root=root),
                    title_plain[:70],
                    f"[red]{f.confidence_tier}[/red] / {f.confidence_label} "
                    f"({f.confidence:.0%})",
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

        roadmap_cost_notes: list[str] = []
        any_effort_capped = False
        for phase in ["quick_wins", "short_term", "long_term"]:
            items = road.get(phase, [])
            raw_effort, capped_effort = phase_effort_hours_with_per_file_cap(items)
            if capped_effort < raw_effort:
                any_effort_capped = True
            cost_cell, cost_note = format_roadmap_phase_annual_display(items)
            if cost_note:
                roadmap_cost_notes.append(cost_note)
            phase_label = {
                "quick_wins": "Week 1-2",
                "short_term": "Month 1-3",
                "long_term": "Quarter 2-4",
            }.get(phase, phase)
            effort_cell = (
                f"{capped_effort:.0f} (raw {raw_effort:.0f})"
                if capped_effort < raw_effort
                else f"{capped_effort:.0f}"
            )
            roadmap_table.add_row(
                phase_label,
                str(len(items)),
                effort_cell,
                cost_cell,
            )
        console.print(roadmap_table)
        calibration_notes: list[str] = []
        if any_effort_capped:
            calibration_notes.append(
                f"Effort: per-file cap of {PHASE_PER_FILE_EFFORT_CAP_HOURS:.0f}h "
                "applied — multiple findings on one file share a single refactor "
                'pass. "raw" is the un-capped stacked sum.'
            )
        if roadmap_cost_notes:
            calibration_notes.extend(dict.fromkeys(roadmap_cost_notes))
        if calibration_notes:
            console.print(
                Panel(
                    Text("\n".join(calibration_notes)),
                    title="Roadmap calibration",
                    border_style="dim",
                )
            )

        phases_order = ["quick_wins", "short_term", "long_term"]
        if any(len(road.get(p, [])) > 0 for p in phases_order):
            if self.verbose_roadmap:
                for phase in phases_order:
                    items = road.get(phase, [])
                    if not items:
                        continue
                    phase_label = {
                        "quick_wins": "Week 1-2",
                        "short_term": "Month 1-3",
                        "long_term": "Quarter 2-4",
                    }.get(phase, phase)
                    detail = Table(
                        title=f"📋 Roadmap — {phase_label} ({len(items)} items)",
                        box=box.ROUNDED,
                    )
                    detail.add_column("#", justify="right", style="dim")
                    detail.add_column("Sev", justify="right")
                    detail.add_column("Finding")
                    detail.add_column("Eff h", justify="right")
                    detail.add_column("ROI mo", justify="right")
                    detail.add_column("Annual", justify="right")
                    for i, item in enumerate(items, 1):
                        title_cell = relativize_known_root(
                            str(item.get("title", "") or ""), root
                        )
                        if len(title_cell) > 78:
                            title_cell = f"{title_cell[:75]}..."
                        detail.add_row(
                            str(i),
                            str(item.get("severity", "") or "—"),
                            title_cell,
                            f"{float(item.get('effort_hours') or 0):.0f}",
                            str(item.get("roi_months", "") or "—"),
                            format_row_annual_cost_display(
                                float(item.get("annual_cost") or 0),
                                item.get("cost_basis"),
                            ),
                        )
                    console.print(detail)
            else:
                preview = build_roadmap_collapsed_preview(road, root=root)
                if preview:
                    console.print(
                        Panel(
                            Text(preview, justify="left"),
                            title="📋 Roadmap detail (top items per phase)",
                            border_style="cyan",
                        )
                    )
                    console.print(
                        Text(
                            "Tip: pass --verbose for full phased roadmap tables.",
                            style="dim",
                        )
                    )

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
                    relativize_known_root(p.title, root)[:60],
                    str(len(p.files)),
                    f"{p.total_effort_hours:.0f}h",
                    f"{p.combined_roi_months:.0f}",
                )
            console.print(wp_table)

        filtered_n = len(getattr(result, "llm_filtered_fingerprints", set()) or set())
        polished_n = self._polished_count or len(
            getattr(result, "llm_polished", {}) or {}
        )
        if self.polisher is not None and (polished_n > 0 or filtered_n > 0):
            details = []
            if polished_n > 0:
                details.append(f"{polished_n} item(s) tightened")
            if filtered_n > 0:
                details.append(
                    f"{filtered_n} item(s) hidden as severity/impact mismatch — "
                    "see debt_report_<ts>.llm_filtered.jsonl for reasons"
                )
            console.print(
                Panel(
                    Text(
                        "LLM polish "
                        + " · ".join(details)
                        + f". Model: {self.polisher.model_id} "
                        f"(prompt {self.polisher.prompt_version}). Severity, "
                        "file paths, line numbers, and costs come from the "
                        "scanner — the model only rewrites human-facing prose "
                        "and flags severity mismatches. Raw findings stay "
                        "intact in JSON / NDJSON outputs."
                    ),
                    title="LLM polish",
                    border_style="dim",
                )
            )

        console.print()

    def _report_plain(self, result: "ScanResult") -> None:
        """Plain text fallback when rich is not available."""
        print("=" * 60)
        print("  TECH DEBT SCANNER — Analysis Report")
        print(f"  Project: {result.project_name}")
        print(
            f"  Scanned: {result.total_files_scanned} files, "
            f"{result.total_lines_scanned:,} lines in "
            f"{result.scan_duration_seconds:.1f}s"
        )
        print(
            f"  Candidate source files: {result.candidate_source_files} "
            f"(coverage {result.source_coverage_pct:.1f}%)"
        )
        print(f"  Scan quality: {result.scan_quality.upper()}")
        if getattr(result, "scan_scope_banner", ""):
            print(f"  Scope / grading: {result.scan_scope_banner}")

        print("\n  SCAN HEALTH:")
        print(
            "    Interpretation: MED/HIGH verdicts summarize scope fidelity (include_dirs,"
            " coverage, inferred or discovered source directories)."
        )
        print(
            f"    Files vs candidates: {result.total_files_scanned}/"
            f"{result.candidate_source_files} ({result.source_coverage_pct:.1f}%)"
        )

        print("=" * 60)
        if result.scan_quality_reasons:
            print("  SCAN QUALITY RATIONALE:")
            for reason in result.scan_quality_reasons:
                print(f"    - {reason}")
        if result.scan_notes:
            print()
            if result.scan_quality == "low":
                print("  SCAN SCOPE (low signal — review hints):")
            elif (
                result.scan_quality == "medium" and result.used_inferred_workspace_roots
            ):
                print("  SCAN SCOPE (inferred/discovered roots — review hints):")
            else:
                print("  SCAN SCOPE:")
            for line in result.scan_notes:
                print(f"    {line}")
        print()
        print(
            "  DEBT SCORE: "
            f"{result.debt_total_display} / 1000 "
            f"[{result.grade_display}] — {result.level_display}"
        )
        if should_show_grade_signal_bridge(
            score_status=result.score_status,
            scan_quality=result.scan_quality,
            grade=result.score.grade,
        ):
            print("  NOTE (grade vs scan signal):")
            for raw in grade_signal_bridge_text().split("\n"):
                print(f"    {raw}")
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
        self._print_complexity_scope_breakdown_plain(result)
        print(f"  {'-' * 55}")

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

        print(f"  {'-' * 55}")
        print(
            f"  {'TOTAL':<20} {result.total_findings:>6} {result.critical_count:>6} "
            f"{result.high_count:>6} {result.medium_count:>6} {result.low_count:>6}"
        )
        print()

    @staticmethod
    def _complexity_scope_counts(result: "ScanResult") -> dict[str, dict[str, int]]:
        return complexity_scope_breakdown_counts(result.findings)

    def _print_complexity_scope_breakdown_rich(
        self, console, result: "ScanResult"
    ) -> None:
        from rich.table import Table
        from rich import box

        counts = self._complexity_scope_counts(result)
        if (
            counts["production"]["total"] == 0
            and counts["test"]["total"] == 0
            and counts["unknown"]["total"] == 0
        ):
            return

        table = Table(title="Complexity Scope Breakdown", box=box.ROUNDED)
        table.add_column("Scope", style="cyan")
        table.add_column("Total", justify="right")
        table.add_column("Critical", justify="right", style="red")
        table.add_column("High", justify="right", style="yellow")
        table.add_column("Medium", justify="right")
        table.add_column("Low", justify="right", style="green")
        for scope in ("production", "test", "unknown"):
            row = counts[scope]
            if row["total"] == 0 and scope == "unknown":
                continue
            label = "Unknown" if scope == "unknown" else scope.title()
            table.add_row(
                label,
                str(row["total"]),
                str(row["critical"]),
                str(row["high"]),
                str(row["medium"]),
                str(row["low"]),
            )
        console.print(table)
        skew = complexity_scope_tests_dir_skew_note(
            result.findings, project_root=getattr(result, "project_root", None)
        )
        if skew:
            from rich.text import Text

            console.print(Text(skew, style="dim"))

    def _print_complexity_scope_breakdown_plain(self, result: "ScanResult") -> None:
        counts = self._complexity_scope_counts(result)
        if (
            counts["production"]["total"] == 0
            and counts["test"]["total"] == 0
            and counts["unknown"]["total"] == 0
        ):
            return
        print()
        print("  COMPLEXITY SCOPE BREAKDOWN:")
        for scope in ("production", "test", "unknown"):
            row = counts[scope]
            if row["total"] == 0 and scope == "unknown":
                continue
            label = "Unknown" if scope == "unknown" else scope.title()
            print(
                f"    {label:<11} total={row['total']} "
                f"crit={row['critical']} high={row['high']} "
                f"med={row['medium']} low={row['low']}"
            )

        skew = complexity_scope_tests_dir_skew_note(
            result.findings, project_root=getattr(result, "project_root", None)
        )
        if skew:
            print()
            print(f"  Complexity scope note: {skew}")

        if result.findings:
            print("  COST ESTIMATE BASIS (annual $ mix):")
            print(
                f"    {_format_cost_basis_summary(_cost_basis_counts(result.findings))}"
            )
            print()

        if result.critical_count > 0:
            print("  CRITICAL FINDINGS:")
            root_pf = getattr(result, "project_root", None)
            for f in result.findings_by_severity(Severity.CRITICAL)[:5]:
                print(
                    f"    🔴 [{f.subcategory.value}] "
                    f"{relativize_known_root(f.title, root_pf)}"
                )
                if f.code_snippet:
                    for line in f.code_snippet.split("\n")[:5]:
                        print(f"       {line}")
                    if len(f.code_snippet.split("\n")) > 5:
                        print("       ...")
                    print()
            print()

        if result.quick_wins:
            print("  QUICK WINS:")
            root_pw = getattr(result, "project_root", None)
            for i, (f, _cnt, disp) in enumerate(
                rollup_quick_wins_console(result.quick_wins, root=root_pw)[:5], 1
            ):
                annual_show = format_row_annual_cost_display(
                    f.annual_cost, f.cost_basis
                )
                print(
                    f"    {i}. {disp} (effort: {f.effort_hours}h, "
                    f"annual cost: {annual_show}, basis: {f.cost_basis})"
                )
            print()

        if result.advisory_count > 0:
            print("  ADVISORY (low confidence — review only):")
            root_adv = getattr(result, "project_root", None)
            advisory_pf = [f for f in result.findings if f.is_advisory][:8]
            for i, f in enumerate(advisory_pf, 1):
                loc = primary_location_hint(f.file_path, f.line_start, root=root_adv)
                tit = relativize_known_root(f.title, root_adv)
                tit_short = tit[:68] + ("…" if len(tit) > 69 else "")
                print(f"    {i}. [{loc}] {tit_short}")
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
                root_pkt = getattr(result, "project_root", None)
                title_show = relativize_known_root(p.title, root_pkt)[:60]
                print(
                    f"    #{p.priority} {phase} {title_show} "
                    f"({len(p.files)} files, {p.total_effort_hours:.0f}h, "
                    f"ROI {p.combined_roi_months:.0f}mo)"
                )
            print()
