"""Polish + filter orchestrator.

Runs the configured polisher across critical/high findings, populates
``result.llm_polished`` (prose lookup) and ``result.llm_filtered_fingerprints``
(bogus set), and writes a sidecar JSONL with the filtered finding records and
the LLM's reason. The polisher itself is per-finding and idempotent (cache
keyed on prose hash), so re-running a scan is cheap.

Why only critical/high? The user-approved criterion is "trivial dressed up as
critical." Medium / low findings are by definition not critical, so they can't
be dressed up — running the model on them adds cost and risk without value.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import TYPE_CHECKING

from tech_debt_scanner.polishers.base import Judgment, PolishInput

if TYPE_CHECKING:
    from tech_debt_scanner.models import DebtFinding, ScanResult
    from tech_debt_scanner.polishers.base import Polisher


_BOGUS_CANDIDATE_SEVERITIES = {"critical", "high"}


def _severity_value(finding: "DebtFinding") -> str:
    sev = getattr(finding, "severity", None)
    if hasattr(sev, "value"):
        return str(sev.value).lower()
    return str(sev or "").lower()


def _judge_finding(polisher: "Polisher", finding: "DebtFinding") -> Judgment:
    sev = _severity_value(finding)
    item = PolishInput(
        title=str(getattr(finding, "title", "") or ""),
        remediation=str(getattr(finding, "remediation", "") or ""),
        severity=sev,
        category=str(getattr(finding, "category", "") or ""),
        rule=str(getattr(finding, "rule", "") or ""),
    )
    return polisher.polish(item)


def polish_and_filter(
    result: "ScanResult",
    polisher: "Polisher",
    *,
    sidecar_path: Path | None = None,
) -> tuple[int, int]:
    """Run the polisher across candidate findings.

    Mutates ``result.llm_polished`` and ``result.llm_filtered_fingerprints``.
    Writes ``sidecar_path`` (JSONL) with one row per filtered finding when
    provided.

    Returns ``(polished_count, filtered_count)``.
    """
    polished_count = 0
    filtered_rows: list[dict[str, object]] = []

    for finding in result.findings:
        sev = _severity_value(finding)
        if sev not in _BOGUS_CANDIDATE_SEVERITIES:
            continue  # Only critical/high can be "dressed up as critical"
        fp = getattr(finding, "fingerprint", "") or ""
        if not fp:
            continue
        try:
            judgment = _judge_finding(polisher, finding)
        except Exception:
            # Never let a polish failure abort the scan render.
            continue

        # Store polished prose for reporters (raw stays on the finding).
        if (
            judgment.title != finding.title
            or judgment.remediation != getattr(finding, "remediation", "")
        ):
            result.llm_polished[fp] = {
                "title": judgment.title,
                "remediation": judgment.remediation,
            }
            polished_count += 1

        if judgment.is_bogus:
            result.llm_filtered_fingerprints.add(fp)
            filtered_rows.append(
                {
                    "fingerprint": fp,
                    "title": finding.title,
                    "severity": sev,
                    "category": str(getattr(finding, "category", "") or ""),
                    "rule": str(getattr(finding, "rule", "") or ""),
                    "file_path": getattr(finding, "file_path", None),
                    "bogus_reason": judgment.bogus_reason,
                    "model_id": polisher.model_id,
                    "prompt_version": polisher.prompt_version,
                }
            )

    if filtered_rows and sidecar_path is not None:
        sidecar_path.parent.mkdir(parents=True, exist_ok=True)
        with sidecar_path.open("w", encoding="utf-8") as fh:
            for row in filtered_rows:
                fh.write(json.dumps(row, ensure_ascii=False) + "\n")

    return polished_count, len(filtered_rows)


def apply_filter_view(result: "ScanResult") -> None:
    """Strip LLM-filtered fingerprints from human-facing views in place.

    Mutates ``result.findings``, ``result.quick_wins``, and roadmap phase
    lists so reporters that iterate them naturally hide bogus findings. The
    original records are preserved in the sidecar JSONL written earlier.

    No-op when ``llm_filtered_fingerprints`` is empty.
    """
    drop = result.llm_filtered_fingerprints
    if not drop:
        return

    def _alive(f) -> bool:
        return (getattr(f, "fingerprint", "") or "") not in drop

    def _dict_alive(d) -> bool:
        return (d.get("fingerprint") or "") not in drop

    result.findings = [f for f in result.findings if _alive(f)]
    result.quick_wins = [f for f in result.quick_wins if _alive(f)]
    for phase, items in list(result.roadmap.items()):
        result.roadmap[phase] = [i for i in items if _dict_alive(i)]
