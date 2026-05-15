"""NDJSON reporter — outputs compact, agent-friendly newline-delimited JSON."""

from __future__ import annotations

import json
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from tech_debt_scanner.models import ScanResult

from tech_debt_scanner.reporters.console_display import primary_location_hint


def _pick_str_attr(obj: object, name: str, default: str = "") -> str:
    raw = getattr(obj, name, default)
    return raw if isinstance(raw, str) else default


class NDJSONReporter:
    """Outputs scan results as newline-delimited JSON for agent/LLM consumption.

    Each line is a self-contained JSON object. The stream starts with a summary
    record and is followed by one finding record per line. This format is ideal
    for pre-commit hooks and agent pipelines because it is:

    - Stream-parseable (no need to load a full JSON array into memory)
    - Compact (no indentation whitespace)
    - Easy to filter with standard Unix tools (grep, jq, etc.)
    """

    def report(
        self,
        result: "ScanResult",
        output_path: str | Path | None = None,
        *,
        primary_location: bool = False,
    ) -> str:
        """Generate NDJSON output.

        Args:
            result: The scan result to serialize.
            output_path: Optional file path to write to.

        Returns:
            The NDJSON string (one JSON object per line).
        """
        lines: list[str] = []

        # Summary record
        dup_n = int(result.duplicates_consolidated)
        score_status = _pick_str_attr(result, "score_status", "applicable")
        banner = _pick_str_attr(result, "scan_scope_banner")
        summary_score = (
            None if score_status == "not_applicable" else int(result.score.total)
        )
        summary_grade = (
            "NA" if score_status == "not_applicable" else str(result.score.grade)
        )

        summary = {
            "type": "summary",
            "project": result.project_name,
            "timestamp": result.scan_timestamp,
            "duration_seconds": result.scan_duration_seconds,
            "findings": result.total_findings,
            "critical": result.critical_count,
            "high": result.high_count,
            "medium": result.medium_count,
            "low": result.low_count,
            "score_status": score_status,
            "scan_scope_banner": banner or None,
            "score": summary_score,
            "grade": summary_grade,
            "files_scanned": result.total_files_scanned,
            "candidate_source_files": result.candidate_source_files,
            "source_coverage_pct": round(result.source_coverage_pct, 1),
            "duplicates_consolidated": dup_n,
            "scan_notes": list(result.scan_notes),
            "scan_quality": result.scan_quality,
            "scan_quality_reasons": list(result.scan_quality_reasons),
        }
        lines.append(json.dumps(summary, ensure_ascii=False))

        # Stable, deterministic ordering for diff-friendly NDJSON streams (td-0c98a9)
        findings_sorted = sorted(
            result.findings,
            key=lambda f: (
                (f.fingerprint or ""),
                f.rule or "",
                f.title or "",
                f.file_path or "",
                f.line_start or 0,
                f.severity.value,
                f.id or "",
            ),
        )

        # One compact finding per line
        for finding in findings_sorted:
            rec = {
                "type": "finding",
                "fingerprint": finding.fingerprint,
                "rule": finding.rule,
                "severity": finding.severity.value,
                "category": finding.category.value,
                "title": finding.title,
                "file": finding.file_path,
                "line": finding.line_start,
                "complexity_scope": finding.complexity_scope,
                "remediation": finding.remediation,
                "confidence": finding.confidence,
                "confidence_tier": finding.confidence_tier,
            }
            if primary_location:
                root = getattr(result, "project_root", None)
                hint = primary_location_hint(
                    finding.file_path,
                    finding.line_start,
                    root=root,
                    max_len=512,
                )
                if hint != "—":
                    rec["primary_location"] = hint
            lines.append(json.dumps(rec, ensure_ascii=False))

        ndjson_str = "\n".join(lines) + "\n"

        if output_path:
            path = Path(output_path)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(ndjson_str, encoding="utf-8")

        return ndjson_str
