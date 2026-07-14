"""Markdown reporter — generates a comprehensive Markdown report."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING

from tech_debt_scanner.models import (
    DebtCategory,
    Severity,
    complexity_scope_breakdown_counts,
)
from tech_debt_scanner.reporters.console_display import (
    complexity_scope_tests_dir_skew_note,
    primary_location_hint,
)
from tech_debt_scanner.reporters.cost_basis_text import (
    cost_basis_counts,
    format_cost_basis_summary,
)
from tech_debt_scanner.reporters.economics_display import (
    PHASE_PER_FILE_EFFORT_CAP_HOURS,
    format_aggregate_scan_annual_display,
    format_roadmap_phase_annual_display,
    format_row_annual_cost_display,
    format_work_packets_total_display,
    phase_effort_hours_with_per_file_cap,
)
from tech_debt_scanner.reporters.polish_lookup import (
    polished_remediation,
    polished_title,
)

if TYPE_CHECKING:
    from tech_debt_scanner.models import DebtFinding, ScanResult


class MarkdownReporter:
    """Generates a detailed Markdown report suitable for sharing with stakeholders."""

    def report(
        self, result: "ScanResult", output_path: str | Path | None = None
    ) -> str:
        """Generate a Markdown report.

        Args:
            result: The scan result.
            output_path: Optional file path to write to.

        Returns:
            The Markdown string.
        """
        md = self._build_report(result)

        if output_path:
            path = Path(output_path)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(md, encoding="utf-8")

        return md

    def _build_report(self, result: "ScanResult") -> str:
        score = result.score
        lines = []
        economics_notes: list[str] = []

        lines.append("# Technical Debt Analysis Report")
        lines.append("")
        lines.append(f"**Project:** {result.project_name}")
        lines.append(f"**Date:** {result.scan_timestamp}")
        lines.append(f"**Files Scanned:** {result.total_files_scanned}")
        lines.append(f"**Candidate Source Files:** {result.candidate_source_files}")
        lines.append(f"**Source Coverage:** {result.source_coverage_pct:.1f}%")
        lines.append(f"**Lines Analyzed:** {result.total_lines_scanned:,}")
        lines.append(f"**Scan Duration:** {result.scan_duration_seconds:.1f}s")
        lines.append(f"**Scan Quality:** {result.scan_quality.upper()}")
        if result.scan_scope_banner:
            lines.append(f"> **Scope / grading:** {result.scan_scope_banner}")
        if result.scan_quality_reasons:
            lines.append("**Scan Quality Rationale:**")
            for reason in result.scan_quality_reasons:
                lines.append(f"- {reason}")
        lines.append("")
        if result.scan_notes:
            lines.append("## Scan scope")
            lines.append("")
            if result.scan_quality == "low" or (
                result.scan_quality == "medium" and result.used_inferred_workspace_roots
            ):
                lines.append(
                    "> **Scope signal:** Scan quality is reduced or roots were inferred. "
                    "Review hints below."
                )
                lines.append("")
            for note in result.scan_notes:
                lines.append(f"- {note}")
            lines.append("")

        # Executive Summary
        lines.append("## Executive Summary")
        lines.append("")
        lines.append("| Metric | Value |")
        lines.append("|--------|-------|")
        lines.append(
            f"| **Debt Score** | {result.debt_total_display} / 1000 "
            f"({result.grade_display}) — {result.level_display} |"
        )
        lines.append(f"| **Total Findings** | {result.total_findings} |")
        lines.append(
            f"| **Source Coverage** | {result.total_files_scanned}/{result.candidate_source_files} "
            f"({result.source_coverage_pct:.1f}%) |"
        )
        lines.append(f"| **Scan Quality** | {result.scan_quality.upper()} |")
        if result.duplicates_consolidated:
            lines.append(
                f"| **Duplicates consolidated** | {result.duplicates_consolidated} "
                "(same fingerprint) |"
            )
        lines.append(f"| **Critical Items** | {result.critical_count} |")
        lines.append(f"| **High Priority** | {result.high_count} |")
        lines.append(f"| **Quick Wins** | {len(result.quick_wins)} |")

        # Get total remediation effort and cost
        total_effort = sum(f.effort_hours for f in result.findings)
        annual_disp, annual_note = format_aggregate_scan_annual_display(result.findings)
        lines.append(f"| **Total Remediation Effort** | {total_effort:.0f} hours |")
        lines.append(f"| **Estimated Annual Waste** | {annual_disp} |")
        if annual_note:
            economics_notes.append(annual_note)
        if result.findings:
            cb = cost_basis_counts(result.findings)
            lines.append(f"| **Cost basis mix** | {format_cost_basis_summary(cb)} |")
        lines.append("")

        # Baseline diff summary (td-e33b03)
        if result.baseline_diff is not None:
            d = result.baseline_diff
            lines.append("## 📊 Baseline Comparison")
            lines.append("")
            lines.append("| Metric | Count |")
            lines.append("|--------|-------|")
            lines.append(f"| **New Findings** | {d.new_count} |")
            lines.append(f"| **Resolved (auto)** | {len(d.resolved_findings)} |")
            lines.append(f"| **Matched (existing)** | {len(d.matched_findings)} |")
            if d.version_changed_entries:
                lines.append(
                    f"| **Version Changed** | {len(d.version_changed_entries)} |"
                )
            lines.append("")

            if d.new_count == 0:
                lines.append(
                    "✅ All findings are accepted baseline debt. No new violations."
                )
            else:
                lines.append(
                    f"⚠️ {d.new_count} new findings detected. These are not in "
                    f"the baseline and may block CI gates."
                )
            lines.append("")

        # Suppression summary (td-f7eb39)
        if result.suppressions.total_suppressed > 0:
            lines.append("## 🔇 Suppressions")
            lines.append("")
            lines.append("| Metric | Count |")
            lines.append("|--------|-------|")
            lines.append(
                f"| **Active Suppressions** | {result.suppressions.total_suppressed} |"
            )
            if result.suppressions.expired:
                lines.append(
                    f"| **Expired (re-emerged)** | {len(result.suppressions.expired)} |"
                )
            if result.suppressions.stale_count > 0:
                lines.append(
                    f"| **Stale (>90 days)** | {result.suppressions.stale_count} |"
                )
            lines.append("")
            lines.append("### Active Suppressions")
            lines.append("")
            for s in result.suppressions.active[:20]:
                expiry_note = f" (expires {s.expiry})" if s.expiry else ""
                lines.append(
                    f"- `{s.fingerprint[:24]}...` — {s.reason or 'No reason given'}"
                    f"{expiry_note} — owner: *{s.owner or 'unassigned'}*"
                )
            if len(result.suppressions.active) > 20:
                lines.append(
                    f"*({len(result.suppressions.active) - 20} more suppressed)*"
                )
            lines.append("")

        # Category Breakdown
        lines.append("## Category Breakdown")
        lines.append("")
        lines.append("| Category | Items | Critical | High | Medium | Low | Score |")
        lines.append("|----------|-------|----------|------|--------|-----|-------|")

        for cat in DebtCategory:
            items = result.findings_by_category(cat)
            lines.append(
                f"| {cat.value.replace('_', ' ').title()} | {len(items)} | "
                f"{sum(1 for f in items if f.severity == Severity.CRITICAL)} | "
                f"{sum(1 for f in items if f.severity == Severity.HIGH)} | "
                f"{sum(1 for f in items if f.severity == Severity.MEDIUM)} | "
                f"{sum(1 for f in items if f.severity == Severity.LOW)} | "
                f"{score.categories.get(cat.value, 0)}/200 |"
            )

        lines.append(
            f"| **TOTAL** | **{result.total_findings}** | **{result.critical_count}** | "
            f"**{result.high_count}** | **{result.medium_count}** | "
            f"**{result.low_count}** | **{score.total}/1000** |"
        )
        lines.append("")
        self._append_complexity_scope_breakdown(lines, result)

        # Critical Findings
        critical = result.findings_by_severity(Severity.CRITICAL)
        if critical:
            lines.append("## 🔴 Critical Findings")
            lines.append("")
            for f in critical:
                lines.extend(self._finding_markdown(f, result))
            lines.append("")

        # High Priority Findings
        high = result.findings_by_severity(Severity.HIGH)
        if high:
            lines.append("## 🟠 High Priority Findings")
            lines.append("")
            for f in high[:15]:
                lines.extend(self._finding_markdown(f, result))
            if len(high) > 15:
                lines.append(
                    f"*({len(high) - 15} more high-priority findings omitted)*"
                )
            lines.append("")

        # Quick Wins
        if result.quick_wins:
            lines.append("## ⚡ Quick Wins (Week 1-2)")
            lines.append("")
            lines.append(
                "| # | Finding | Impact | Effort | ROI | Annual cost | Cost basis |"
            )
            lines.append(
                "|---|---------|--------|--------|-----|-------------|------------|"
            )
            for i, f in enumerate(result.quick_wins[:10], 1):
                annual_cell = format_row_annual_cost_display(
                    f.annual_cost, f.cost_basis
                )
                title_cell = polished_title(result, f.fingerprint, f.title)[:70]
                lines.append(
                    f"| {i} | {title_cell} | {f.impact_score:.0f} | "
                    f"{f.effort_hours:.0f}h | {f.roi_months:.0f}mo | "
                    f"{annual_cell} | `{f.cost_basis}` |"
                )
            lines.append("")

        # Forecast & Budget (td-0b0992)
        if result.trend_projection and result.trend_projection.get("projected_scores"):
            proj = result.trend_projection
            lines.append("## 📈 Debt Forecast & Budget")
            lines.append("")
            lines.append(f"**Trend:** {proj.get('trend', 'unknown')}")
            lines.append(
                f"**Average delta:** {proj.get('average_delta', 0):.1f} points per scan"
            )
            lines.append("")

            scores = proj.get("projected_scores", {})
            if scores:
                lines.append("| Quarter | Projected Score |")
                lines.append("|---------|-----------------|")
                for q, score in scores.items():
                    grade = (
                        "A"
                        if score >= 900
                        else (
                            "B"
                            if score >= 800
                            else "C"
                            if score >= 700
                            else "D"
                            if score >= 600
                            else "F"
                        )
                    )
                    lines.append(f"| {q} | {score} ({grade}) |")
                lines.append("")

            capacity = proj.get("remediation_capacity", {})
            if capacity:
                lines.append("### Remediation Capacity Needed")
                lines.append("")
                lines.append("| Period | Hours |")
                lines.append("|--------|-------|")
                lines.append(f"| Weekly | {capacity.get('weekly_hours', 0):.1f}h |")
                lines.append(f"| Monthly | {capacity.get('monthly_hours', 0):.1f}h |")
                lines.append(
                    f"| Quarterly | {capacity.get('quarterly_hours', 0):.1f}h |"
                )
                lines.append("")

            crossings = proj.get("threshold_crossings", {})
            if crossings:
                lines.append("### ⚠️ Threshold Crossings")
                lines.append("")
                lines.append("| Grade | Threshold | Projected Quarter | Risk |")
                lines.append("|-------|-----------|-------------------|------|")
                for grade, info in crossings.items():
                    lines.append(
                        f"| {grade} | {info['threshold']} | {info['projected_quarter']} | {info['risk']} |"
                    )
                lines.append("")

            assumptions = proj.get("assumptions", [])
            if assumptions:
                lines.append("### Assumptions")
                lines.append("")
                for assumption in assumptions:
                    lines.append(f"- {assumption}")
                lines.append("")

        # Remediation Roadmap
        lines.append("## 📋 Remediation Roadmap")
        lines.append("")
        road = result.roadmap
        for phase, label in [
            ("quick_wins", "Phase 1: Quick Wins (Week 1-2)"),
            ("short_term", "Phase 2: Short-Term (Month 1-3)"),
            ("long_term", "Phase 3: Long-Term (Quarter 2-4)"),
        ]:
            items = road.get(phase, [])
            if not items:
                continue
            raw_effort, capped_effort = phase_effort_hours_with_per_file_cap(items)
            effort_display = (
                f"{capped_effort:.0f} hours (raw {raw_effort:.0f}h, per-file capped)"
                if capped_effort < raw_effort
                else f"{capped_effort:.0f} hours"
            )
            agg_cost, agg_note = format_roadmap_phase_annual_display(items)
            if agg_note:
                economics_notes.append(agg_note)
            lines.append(f"### {label}")
            lines.append("")
            lines.append(
                f"**Items:** {len(items)} | **Total Effort:** {effort_display} "
                f"| **Estimated Annual (aggregate):** {agg_cost}"
            )
            lines.append("")
            for i, item in enumerate(items[:5], 1):
                sev_emoji = {
                    "critical": "🔴",
                    "high": "🟠",
                    "medium": "🟡",
                    "low": "🟢",
                }.get(item["severity"], "")
                fp = item.get("fingerprint", "")
                title_disp = polished_title(result, fp, item.get("title", ""))
                lines.append(f"{i}. {sev_emoji} **{title_disp}**")
                basis = item.get("cost_basis", "severity_heuristic")
                row_cost = format_row_annual_cost_display(
                    float(item["annual_cost"]), basis
                )
                lines.append(
                    f"   - Effort: {item['effort_hours']:.0f}h | ROI: {item['roi_months']}mo | "
                    f"Annual cost: {row_cost} | Basis: `{basis}`"
                )
                raw_remed = item.get("remediation") or ""
                if raw_remed:
                    rem = polished_remediation(result, fp, raw_remed)
                    lines.append(f"   - Fix: {rem[:120]}")
                lines.append("")
            if len(items) > 5:
                lines.append(f"*({len(items) - 5} more items)*")
                lines.append("")
            lines.append("")

        # All Findings by Category
        lines.append("## Detailed Findings")
        lines.append("")
        for cat in DebtCategory:
            cat_findings = result.findings_by_category(cat)
            if not cat_findings:
                continue
            lines.append(
                f"### {cat.value.replace('_', ' ').title()} Debt ({len(cat_findings)})"
            )
            lines.append("")
            for f in cat_findings:
                lines.extend(self._finding_markdown(f, result))
            lines.append("")

        # Advisory Findings
        advisory = [f for f in result.findings if f.is_advisory]
        if advisory:
            lines.append("## 🔍 Advisory Findings (Low Confidence)")
            lines.append("")
            lines.append(
                f"*{len(advisory)} findings with confidence < 0.6. These are heuristic "
                f"detections that warrant human review but do not count against the debt score.*"
            )
            lines.append("")
            lines.append("### Advisory summary")
            lines.append("")
            lines.append("| # | Location | Finding |")
            lines.append("| --- | --- | --- |")
            root_md = getattr(result, "project_root", None)
            for i, f in enumerate(advisory[:15], 1):
                loc = primary_location_hint(
                    f.file_path, f.line_start, root=root_md, max_len=72
                )
                esc = loc.replace("`", "\\`")
                raw_tit = polished_title(result, f.fingerprint, f.title)
                tit = raw_tit.replace("|", "\\|")
                if len(tit) > 90:
                    tit = tit[:87] + "…"
                lines.append(f"| {i} | `{esc}` | {tit} |")
            lines.append("")
            for f in advisory:
                lines.extend(self._finding_markdown(f, result))
            lines.append("")

        # Work Packets (td-c3dc78)
        wp = result.work_packets
        if wp.packets:
            lines.append("## 📦 Remediation Work Packets")
            lines.append("")
            wp_cost_disp, wp_note = format_work_packets_total_display(
                wp.packets, result.findings
            )
            if wp_note:
                economics_notes.append(wp_note)
            lines.append(
                f"**Total packets:** {len(wp.packets)} | "
                f"**Total effort:** {wp.total_effort:.0f}h | "
                f"**Total annual cost (aggregate display):** {wp_cost_disp}"
            )
            lines.append("")

            for phase in ["quick_win", "short_term", "long_term"]:
                phase_packets = [p for p in wp.packets if p.phase == phase]
                if not phase_packets:
                    continue
                phase_label = {
                    "quick_win": "⚡ Quick Wins",
                    "short_term": "📋 Short Term",
                    "long_term": "🗓️ Long Term",
                }[phase]
                lines.append(f"### {phase_label} ({len(phase_packets)} packets)")
                lines.append("")

                for p in phase_packets:
                    lines.append(f"#### {p.title}")
                    lines.append("")
                    lines.append(
                        f"- **Priority:** #{p.priority} | **Effort:** {p.total_effort_hours:.0f}h | **ROI:** {p.combined_roi_months:.0f}mo"
                    )
                    lines.append(f"- **Files:** {', '.join(p.files[:5])}")
                    if len(p.files) > 5:
                        lines.append(f"  *(and {len(p.files) - 5} more)*")
                    if p.dependency_notes:
                        lines.append(
                            f"- **Dependencies:** {'; '.join(p.dependency_notes)}"
                        )
                    if p.blast_radius:
                        lines.append(
                            f"- **Blast Radius:** {', '.join(p.blast_radius[:3])}"
                        )
                    if p.behavior_lock:
                        lines.append(f"- **Behavior Lock:** {p.behavior_lock}")
                    if p.suggested_tests:
                        lines.append("- **Suggested Tests:**")
                        for t in p.suggested_tests[:3]:
                            lines.append(f"  - {t}")
                    if p.acceptance_criteria:
                        lines.append("- **Acceptance Criteria:**")
                        for ac in p.acceptance_criteria[:3]:
                            lines.append(f"  - {ac}")
                    lines.append("")

        # Prevention Recommendations
        lines.append("## 🛡️ Prevention Recommendations")
        lines.append("")
        lines.append(
            "1. **Automated Quality Gates**: Set up pre-commit hooks for complexity checks, "
            "duplication detection, and test coverage thresholds."
        )
        lines.append(
            "2. **CI/CD Integration**: Run the tech debt scanner in CI with gates that "
            "block PRs introducing new critical debt."
        )
        lines.append(
            "3. **Debt Budget**: Allocate 20% of sprint capacity to debt reduction. "
            "Track debt score trend over time."
        )
        lines.append(
            "4. **Dependency Automation**: Enable Dependabot or Renovate for automated "
            "dependency updates and security patches."
        )
        lines.append(
            "5. **Code Review Standards**: Require documentation and tests for all new "
            "public APIs. Enforce complexity limits in code review."
        )
        lines.append("")

        lines.append("---")
        lines.append("")
        lines.append("### Roadmap calibration")
        lines.append("")
        lines.append(
            "> **Effort hours**: per-file capped at "
            f"{PHASE_PER_FILE_EFFORT_CAP_HOURS:.0f}h (one engineer-week). Multiple "
            "findings on the same file share a single refactor pass (setup, "
            'context, review, tests). The "raw" figure is the un-capped stacked '
            "sum and over-counts shared context. JSON / NDJSON outputs preserve "
            "exact per-finding `effort_hours`."
        )
        lines.append("")
        lines.append(
            "> **Roadmap bucketing**: a file's stacked effort (not per-finding "
            "hours) decides whether its findings land in Short-Term or Long-Term. "
            "Quick wins remain ROI-driven per finding."
        )
        lines.append("")
        if economics_notes:
            lines.append(
                "> **Annual cost**: human-facing totals may cap stacked **severity "
                "heuristic** estimates when they exceed calibrated thresholds; "
                "JSON payloads keep exact numeric fields per finding."
            )
            lines.append("")
            for note in dict.fromkeys(economics_notes):
                lines.append(f"> {note}")
                lines.append("")

        lines.append("---")
        lines.append(
            f"*Report generated by [Tech Debt Scanner](https://github.com/user/tech-debt-scanner) "
            f"on {datetime.now().strftime('%Y-%m-%d %H:%M')}*"
        )
        lines.append("")

        return "\n".join(lines)

    def _finding_markdown(self, f: "DebtFinding", result: "ScanResult") -> list[str]:
        """Generate markdown for a single finding."""
        lines = []
        title_disp = polished_title(result, f.fingerprint, f.title)
        lines.append(f"#### {f.severity.emoji} {title_disp}")
        lines.append("")
        lines.append(f"{f.description}")
        lines.append("")

        if f.file_path:
            loc = ""
            if f.line_start:
                loc = f":{f.line_start}"
                if f.line_end and f.line_end > f.line_start:
                    loc += f"-{f.line_end}"
            lines.append(f"- **Location:** `{f.file_path}{loc}`")

        lines.append(f"- **Fingerprint:** `{f.fingerprint}`")
        lines.append(
            f"- **Category:** {f.category.value} / {f.subcategory.value} (rule: `{f.rule}`)"
        )
        lines.append(f"- **Severity:** {f.severity.value}")
        if f.complexity_scope:
            lines.append(f"- **Complexity Scope:** {f.complexity_scope}")
        lines.append(
            f"- **Confidence:** {f.confidence_label} ({f.confidence:.0%}); "
            f"tier `{f.confidence_tier}`"
        )
        lines.append(f"- **Impact Score:** {f.impact_score}")
        lines.append(f"- **Remediation Effort:** {f.effort_hours:.1f} hours")
        lines.append(
            f"- **Annual cost:** {format_row_annual_cost_display(f.annual_cost, f.cost_basis)} "
            f"(basis: `{f.cost_basis}`)"
        )
        lines.append(f"- **ROI:** {f.roi_months} months to break even")

        if f.evidence:
            lines.append("- **Evidence:**")
            for ev in f.evidence[:5]:
                lines.append(f"  - {ev}")

        if f.remediation:
            remed = polished_remediation(result, f.fingerprint, f.remediation)
            lines.append(f"- **Fix:** {remed}")

        if f.metrics:
            lines.append("- **Metrics:**")
            for key, val in list(f.metrics.items())[:10]:
                lines.append(f"  - {key}: {val}")

        lines.append("")
        return lines

    def _append_complexity_scope_breakdown(
        self, lines: list[str], result: "ScanResult"
    ) -> None:
        counts = complexity_scope_breakdown_counts(result.findings)

        if (
            counts["production"]["total"] == 0
            and counts["test"]["total"] == 0
            and counts["unknown"]["total"] == 0
        ):
            return

        lines.append("## Complexity Scope Breakdown")
        lines.append("")
        lines.append("| Scope | Total | Critical | High | Medium | Low |")
        lines.append("|-------|-------|----------|------|--------|-----|")
        for scope in ("production", "test", "unknown"):
            row = counts[scope]
            if row["total"] == 0 and scope == "unknown":
                continue
            label = "Unknown scope" if scope == "unknown" else scope.title()
            lines.append(
                f"| {label} | {row['total']} | {row['critical']} | "
                f"{row['high']} | {row['medium']} | {row['low']} |"
            )
        skew = complexity_scope_tests_dir_skew_note(
            result.findings, project_root=getattr(result, "project_root", None)
        )
        if skew:
            lines.append("")
            lines.append(f"> {skew}")
        lines.append("")
