"""HTML reporter — self-contained styled report for in-browser review."""

from __future__ import annotations

import html
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING

from tech_debt_scanner.reporters.cost_basis_text import (
    cost_basis_counts,
    format_cost_basis_summary,
)
from tech_debt_scanner.reporters.economics_display import (
    PHASE_PER_FILE_EFFORT_CAP_HOURS,
    format_aggregate_scan_annual_display,
    format_roadmap_phase_annual_display,
    format_row_annual_cost_display,
    phase_effort_hours_with_per_file_cap,
)
from tech_debt_scanner.reporters.polish_lookup import (
    polished_remediation,
    polished_title,
)

if TYPE_CHECKING:
    from tech_debt_scanner.models import ScanResult


_SEVERITY_COLORS = {
    "critical": "#b91c1c",
    "high": "#c2410c",
    "medium": "#a16207",
    "low": "#15803d",
    "info": "#475569",
}


_CSS = """
:root { color-scheme: light dark; }
* { box-sizing: border-box; }
body {
  font: 15px/1.5 -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
  max-width: 1100px; margin: 2rem auto; padding: 0 1.25rem;
  color: #0f172a; background: #fafafa;
}
@media (prefers-color-scheme: dark) {
  body { color: #e2e8f0; background: #0f172a; }
  .card { background: #1e293b; border-color: #334155; }
  .meta { color: #94a3b8; }
  th { background: #1e293b; border-color: #334155; }
  td { border-color: #334155; }
  details summary { background: #1e293b; }
  code, .mono { background: #0f172a; color: #cbd5e1; }
  .footer { color: #94a3b8; }
}
h1 { margin: 0 0 0.25rem; font-size: 1.75rem; }
h2 { margin: 2rem 0 0.75rem; font-size: 1.25rem; border-bottom: 1px solid #cbd5e1; padding-bottom: 0.25rem; }
h3 { margin: 1.25rem 0 0.5rem; font-size: 1.05rem; }
.meta { color: #64748b; font-size: 0.9rem; margin-bottom: 1.5rem; }
.card {
  background: #fff; border: 1px solid #e2e8f0; border-radius: 8px;
  padding: 1rem 1.25rem; margin: 0.75rem 0;
}
.grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(180px, 1fr)); gap: 0.75rem; }
.stat { padding: 0.75rem; border-radius: 6px; background: #f1f5f9; }
.stat .label { font-size: 0.8rem; text-transform: uppercase; letter-spacing: 0.04em; color: #64748b; }
.stat .value { font-size: 1.4rem; font-weight: 600; margin-top: 0.25rem; }
@media (prefers-color-scheme: dark) { .stat { background: #1e293b; } .stat .label { color: #94a3b8; } }
table { width: 100%; border-collapse: collapse; font-size: 0.9rem; margin: 0.5rem 0; }
th, td { padding: 0.5rem 0.75rem; border-bottom: 1px solid #e2e8f0; text-align: left; vertical-align: top; }
th { background: #f8fafc; font-weight: 600; }
td.num, th.num { text-align: right; font-variant-numeric: tabular-nums; }
.badge {
  display: inline-block; padding: 0.1rem 0.5rem; border-radius: 999px;
  font-size: 0.75rem; font-weight: 600; color: #fff; text-transform: uppercase;
  letter-spacing: 0.03em;
}
details { margin: 0.5rem 0; }
details summary {
  cursor: pointer; padding: 0.5rem 0.75rem; background: #f1f5f9;
  border-radius: 6px; font-weight: 600;
}
details summary::-webkit-details-marker { color: #64748b; }
details[open] summary { margin-bottom: 0.5rem; }
.note { border-left: 3px solid #cbd5e1; padding: 0.5rem 0.75rem; margin: 0.5rem 0; background: #f8fafc; font-size: 0.9rem; }
@media (prefers-color-scheme: dark) { .note { background: #0f172a; border-color: #475569; } }
code, .mono { font: 0.85rem/1.4 ui-monospace, "SF Mono", Menlo, monospace;
  background: #f1f5f9; padding: 0.1rem 0.35rem; border-radius: 3px; }
.path { word-break: break-all; }
.footer { margin: 2rem 0 1rem; color: #64748b; font-size: 0.85rem; text-align: center; }
.empty { color: #94a3b8; font-style: italic; }
"""


def _esc(value: object) -> str:
    return html.escape(str(value), quote=True)


def _severity_badge(sev: str) -> str:
    color = _SEVERITY_COLORS.get(sev.lower(), "#475569")
    return f'<span class="badge" style="background:{color}">{_esc(sev)}</span>'


class HTMLReporter:
    """Render a scan result as a self-contained HTML page."""

    def report(
        self, result: "ScanResult", output_path: str | Path | None = None
    ) -> str:
        doc = self._build(result)
        if output_path:
            path = Path(output_path)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(doc, encoding="utf-8")
        return doc

    def _build(self, result: "ScanResult") -> str:
        parts: list[str] = []
        parts.append("<!doctype html>")
        parts.append('<html lang="en"><head><meta charset="utf-8">')
        parts.append(
            f"<title>Tech Debt Report — {_esc(result.project_name)}</title>"
        )
        parts.append(
            '<meta name="viewport" content="width=device-width,initial-scale=1">'
        )
        parts.append(f"<style>{_CSS}</style></head><body>")

        parts.append(f"<h1>Technical Debt Report</h1>")
        parts.append(
            f'<div class="meta">'
            f"Project: <strong>{_esc(result.project_name)}</strong> · "
            f"Scanned: {_esc(result.scan_timestamp)} · "
            f"Duration: {result.scan_duration_seconds:.1f}s"
            f"</div>"
        )

        parts.extend(self._exec_summary(result))
        parts.extend(self._scope(result))
        parts.extend(self._roadmap(result))
        parts.extend(self._findings(result))
        parts.extend(self._calibration_footer(result))

        parts.append(
            '<div class="footer">Generated by '
            '<a href="https://github.com/dallascrilley/tech-debt-scanner">tech-debt-scanner</a> '
            f"on {datetime.now().strftime('%Y-%m-%d %H:%M')}</div>"
        )
        parts.append("</body></html>")
        return "\n".join(parts)

    def _exec_summary(self, result: "ScanResult") -> list[str]:
        out = ["<h2>Executive Summary</h2>", '<div class="card grid">']
        stats = [
            ("Debt Score", f"{result.debt_total_display} / 1000"),
            ("Grade", result.grade_display),
            ("Level", result.level_display),
            ("Findings", str(result.total_findings)),
            (
                "Files Scanned",
                f"{result.total_files_scanned} / {result.candidate_source_files} "
                f"({result.source_coverage_pct:.1f}%)",
            ),
            ("Scan Quality", result.scan_quality.upper()),
        ]
        for label, value in stats:
            out.append(
                f'<div class="stat"><div class="label">{_esc(label)}</div>'
                f'<div class="value">{_esc(value)}</div></div>'
            )
        out.append("</div>")

        agg_cost, agg_note = format_aggregate_scan_annual_display(result.findings)
        if agg_cost and agg_cost != "—":
            out.append(
                f'<p><strong>Estimated annual cost (aggregate):</strong> '
                f"{_esc(agg_cost)}</p>"
            )
        if agg_note:
            out.append(f'<div class="note">{_esc(agg_note)}</div>')

        cb_counts = cost_basis_counts(result.findings)
        if cb_counts:
            out.append(
                '<p><strong>Cost basis distribution:</strong> '
                f"{_esc(format_cost_basis_summary(cb_counts))}</p>"
            )
        return out

    def _scope(self, result: "ScanResult") -> list[str]:
        if not (result.scan_scope_banner or result.scan_notes):
            return []
        out = ["<h2>Scope & Scan Quality</h2>"]
        if result.scan_scope_banner:
            out.append(
                f'<div class="note"><strong>Scope:</strong> '
                f"{_esc(result.scan_scope_banner)}</div>"
            )
        if result.scan_quality_reasons:
            out.append("<p><strong>Scan quality rationale:</strong></p><ul>")
            for reason in result.scan_quality_reasons:
                out.append(f"<li>{_esc(reason)}</li>")
            out.append("</ul>")
        if result.scan_notes:
            out.append(
                '<details><summary>Scan notes '
                f"({len(result.scan_notes)})</summary><ul>"
            )
            for note in result.scan_notes:
                out.append(f"<li>{_esc(note)}</li>")
            out.append("</ul></details>")
        return out

    def _roadmap(self, result: "ScanResult") -> list[str]:
        road = result.roadmap
        out = ["<h2>Remediation Roadmap</h2>"]
        out.append('<table><thead><tr>')
        out.append(
            "<th>Phase</th><th class='num'>Items</th>"
            "<th class='num'>Effort (hrs)</th>"
            "<th class='num'>Annual Cost</th></tr></thead><tbody>"
        )
        phase_labels = [
            ("quick_wins", "Week 1-2 · Quick Wins"),
            ("short_term", "Month 1-3 · Short-Term"),
            ("long_term", "Quarter 2-4 · Long-Term"),
        ]
        for phase, label in phase_labels:
            items = road.get(phase, [])
            raw_h, capped_h = phase_effort_hours_with_per_file_cap(items)
            cost_cell, _ = format_roadmap_phase_annual_display(items)
            effort_cell = (
                f"{capped_h:.0f} <span class='mono'>(raw {raw_h:.0f})</span>"
                if capped_h < raw_h
                else f"{capped_h:.0f}"
            )
            out.append(
                f"<tr><td>{_esc(label)}</td>"
                f"<td class='num'>{len(items)}</td>"
                f"<td class='num'>{effort_cell}</td>"
                f"<td class='num'>{_esc(cost_cell)}</td></tr>"
            )
        out.append("</tbody></table>")

        for phase, label in phase_labels:
            items = road.get(phase, [])
            if not items:
                continue
            out.append(
                f"<details><summary>{_esc(label)} — {len(items)} items</summary>"
            )
            out.append(
                "<table><thead><tr><th>Severity</th><th>Finding</th>"
                "<th class='num'>Effort</th><th class='num'>ROI mo</th>"
                "<th class='num'>Annual $</th><th>Fix</th></tr></thead><tbody>"
            )
            for item in items:
                sev = str(item.get("severity") or "—")
                fp = item.get("fingerprint", "")
                title = polished_title(result, fp, str(item.get("title") or ""))
                eff = float(item.get("effort_hours") or 0.0)
                roi = item.get("roi_months", "—")
                cost = format_row_annual_cost_display(
                    float(item.get("annual_cost") or 0.0),
                    item.get("cost_basis"),
                )
                raw_fix = item.get("remediation") or ""
                fix = polished_remediation(result, fp, raw_fix)[:160]
                out.append(
                    f"<tr><td>{_severity_badge(sev)}</td>"
                    f"<td>{_esc(title)}</td>"
                    f"<td class='num'>{eff:.0f}h</td>"
                    f"<td class='num'>{_esc(roi)}</td>"
                    f"<td class='num'>{_esc(cost)}</td>"
                    f"<td>{_esc(fix)}</td></tr>"
                )
            out.append("</tbody></table></details>")

        advisory = road.get("advisory", [])
        if advisory:
            out.append(
                f"<details><summary>Advisory (low-confidence) — "
                f"{len(advisory)} items</summary>"
            )
            out.append(
                "<table><thead><tr><th>Severity</th><th>Finding</th>"
                "<th>Confidence</th></tr></thead><tbody>"
            )
            for item in advisory:
                adv_title = polished_title(
                    result,
                    item.get("fingerprint", ""),
                    str(item.get("title") or ""),
                )
                out.append(
                    f"<tr><td>{_severity_badge(str(item.get('severity') or '—'))}</td>"
                    f"<td>{_esc(adv_title)}</td>"
                    f"<td>{_esc(item.get('confidence_label') or '—')}</td></tr>"
                )
            out.append("</tbody></table></details>")

        return out

    def _findings(self, result: "ScanResult") -> list[str]:
        if not result.findings:
            return []
        by_category: dict[str, list] = {}
        for f in result.findings:
            cat = (
                f.category.value
                if hasattr(f.category, "value")
                else str(f.category)
            )
            by_category.setdefault(cat, []).append(f)

        out = ["<h2>Findings by Category</h2>"]
        for cat in sorted(by_category, key=lambda k: -len(by_category[k])):
            items = by_category[cat]
            out.append(
                f"<details><summary>{_esc(cat)} — {len(items)} findings</summary>"
            )
            out.append(
                "<table><thead><tr><th>Severity</th><th>Title</th>"
                "<th>Location</th><th class='num'>Effort</th>"
                "<th class='num'>Annual $</th></tr></thead><tbody>"
            )
            for f in items:
                sev = f.severity.value if hasattr(f.severity, "value") else str(f.severity)
                loc = f.file_path or "—"
                if getattr(f, "line_start", None):
                    loc = f"{loc}:{f.line_start}"
                cost = format_row_annual_cost_display(
                    float(getattr(f, "annual_cost", 0) or 0),
                    getattr(f, "cost_basis", None),
                )
                fin_title = polished_title(
                    result, getattr(f, "fingerprint", ""), f.title
                )
                out.append(
                    f"<tr><td>{_severity_badge(sev)}</td>"
                    f"<td>{_esc(fin_title)}</td>"
                    f"<td class='path mono'>{_esc(loc)}</td>"
                    f"<td class='num'>{getattr(f, 'effort_hours', 0):.0f}h</td>"
                    f"<td class='num'>{_esc(cost)}</td></tr>"
                )
            out.append("</tbody></table></details>")
        return out

    def _calibration_footer(self, _result: "ScanResult") -> list[str]:
        out = ["<h2>Roadmap Calibration</h2>"]
        out.append(
            f'<div class="note"><strong>Effort hours:</strong> per-file capped at '
            f"{PHASE_PER_FILE_EFFORT_CAP_HOURS:.0f}h (one engineer-week). Multiple "
            "findings on one file share a single refactor pass (setup, context, "
            "review, tests). The <em>raw</em> figure is the un-capped stacked sum "
            "and over-counts shared context. JSON / NDJSON outputs preserve exact "
            "per-finding <code>effort_hours</code>.</div>"
        )
        out.append(
            '<div class="note"><strong>Roadmap bucketing:</strong> a file\'s '
            "stacked effort decides whether its findings land in Short-Term or "
            "Long-Term. Quick wins remain ROI-driven per finding.</div>"
        )
        out.append(
            '<div class="note"><strong>Annual cost:</strong> heuristic-heavy '
            "aggregate phase totals are display-capped to avoid inflating trust "
            "before churn / manual calibration. The <em>raw</em> stacked sum is "
            "shown for transparency. Machine-readable outputs (JSON / NDJSON) "
            "keep exact <code>annual_cost</code> per finding.</div>"
        )
        return out
