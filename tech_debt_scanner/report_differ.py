"""Report diff engine — compares two JSON scan reports by fingerprint.

Classifies findings as new, resolved, worsened, improved, or unchanged.
Uses stable fingerprints (td-66902d) for cross-scan identity matching.

Design record: td-fe0a00
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from tech_debt_scanner.models import ReportDiffResult

# Severity ordering for worsen/improve comparison
_SEVERITY_ORDER = {"critical": 4, "high": 3, "medium": 2, "low": 1, "": 0}


class ReportDiffer:
    """Compares two JSON scan reports and produces a classified diff."""

    def diff_files(self, path_a: str | Path, path_b: str | Path) -> ReportDiffResult:
        """Compare two report files on disk.

        Args:
            path_a: Path to the earlier (baseline) report.
            path_b: Path to the later (current) report.

        Returns:
            A ReportDiffResult with classified changes.
        """
        report_a = self._load(path_a)
        report_b = self._load(path_b)
        return self.diff(report_a, report_b)

    def diff(
        self, report_a: dict[str, Any], report_b: dict[str, Any]
    ) -> ReportDiffResult:
        """Compare two loaded report dicts.

        Args:
            report_a: Earlier report (baseline).
            report_b: Later report (current).

        Returns:
            A ReportDiffResult with classified changes.
        """
        result = ReportDiffResult(
            report_a_timestamp=report_a.get("scan_timestamp", ""),
            report_b_timestamp=report_b.get("scan_timestamp", ""),
            report_a_project=report_a.get("project_name", ""),
            report_b_project=report_b.get("project_name", ""),
        )

        findings_a = {
            f["fingerprint"]: f
            for f in report_a.get("findings", [])
            if f.get("fingerprint")
        }
        findings_b = {
            f["fingerprint"]: f
            for f in report_b.get("findings", [])
            if f.get("fingerprint")
        }

        fps_a = set(findings_a.keys())
        fps_b = set(findings_b.keys())

        # New: in B but not in A
        for fp in fps_b - fps_a:
            f = findings_b[fp]
            f["_diff_status"] = "new"
            result.new_findings.append(f)

        # Resolved: in A but not in B
        for fp in fps_a - fps_b:
            f = findings_a[fp]
            f["_diff_status"] = "resolved"
            result.resolved_findings.append(f)

        # Compare matched findings for worsen/improve/unchanged
        for fp in fps_a & fps_b:
            fa = findings_a[fp]
            fb = findings_b[fp]
            status = self._classify_change(fa, fb)
            fb["_diff_status"] = status

            if status == "worsened":
                result.worsened_findings.append(fb)
            elif status == "improved":
                result.improved_findings.append(fb)
            else:
                result.unchanged_findings.append(fb)

        return result

    def _classify_change(self, fa: dict[str, Any], fb: dict[str, Any]) -> str:
        """Classify a matched finding as worsened, improved, or unchanged.

        Severity change takes priority over impact_score change.
        """
        sev_a = _SEVERITY_ORDER.get(fa.get("severity", ""), 0)
        sev_b = _SEVERITY_ORDER.get(fb.get("severity", ""), 0)

        if sev_b > sev_a:
            return "worsened"
        if sev_b < sev_a:
            return "improved"

        # Same severity — compare impact scores
        impact_a = fa.get("impact_score", 0)
        impact_b = fb.get("impact_score", 0)

        if impact_a > 0 and impact_b > impact_a * 1.2:
            return "worsened"
        if impact_a > 0 and impact_b < impact_a * 0.8:
            return "improved"

        return "unchanged"

    @staticmethod
    def _load(path: str | Path) -> dict[str, Any]:
        """Load a JSON report file."""
        with open(path, encoding="utf-8") as f:
            return json.load(f)
