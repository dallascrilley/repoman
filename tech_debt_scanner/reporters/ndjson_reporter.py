"""NDJSON reporter — outputs compact, agent-friendly newline-delimited JSON."""

from __future__ import annotations

import json
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from tech_debt_scanner.models import ScanResult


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
        self, result: "ScanResult", output_path: str | Path | None = None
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
        dup_raw = getattr(result, "duplicates_consolidated", 0)
        dup_n = (
            dup_raw if isinstance(dup_raw, int) and not isinstance(dup_raw, bool) else 0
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
            "score": result.score.total,
            "grade": result.score.grade,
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
            }
            lines.append(json.dumps(rec, ensure_ascii=False))

        ndjson_str = "\n".join(lines) + "\n"

        if output_path:
            path = Path(output_path)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(ndjson_str, encoding="utf-8")

        return ndjson_str
