"""GitHub issue packet reporter — exports findings/work packets as issue-ready Markdown."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from tech_debt_scanner.models import Severity

if TYPE_CHECKING:
    from tech_debt_scanner.models import DebtFinding, ScanResult, WorkPacket

from tech_debt_scanner.models import WorkPacket


class GitHubIssuePacketsReporter:
    """Render selected findings or work packets as GitHub issue-ready Markdown."""

    def report(
        self,
        result: "ScanResult",
        output_path: str | Path | None = None,
        issue_targets: list[str] | None = None,
    ) -> str:
        """Generate Markdown issue packets.

        Args:
            result: The scan result to export from.
            output_path: Optional file path to write to.
            issue_targets: Optional finding ids/fingerprints to scope the export.

        Returns:
            The generated Markdown string.
        """
        md = self._build_report(result, issue_targets or [])

        if output_path:
            path = Path(output_path)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(md)

        return md

    def _build_report(self, result: "ScanResult", issue_targets: list[str]) -> str:
        packets, fallback_findings = self._select_export_items(result, issue_targets)
        lines = [
            "# GitHub Issue Packets",
            "",
            (
                f"Generated from `{result.project_name}` with "
                f"{len(packets) + len(fallback_findings)} packet(s) covering {len(result.findings)} finding(s)."
            ),
            "",
        ]

        if issue_targets:
            lines.extend(
                [
                    "Scoped to targets:",
                    *[f"- `{target}`" for target in issue_targets],
                    "",
                ]
            )

        if not packets and not fallback_findings:
            lines.append("No issue packets matched the requested targets.")
            return "\n".join(lines).rstrip() + "\n"

        finding_map, fingerprint_map = self._finding_maps(result)

        export_packets = list(packets)
        export_packets.extend(
            self._packet_from_finding(finding, offset=len(packets) + idx)
            for idx, finding in enumerate(fallback_findings, 1)
        )

        for idx, packet in enumerate(export_packets, 1):
            packet_findings = self._packet_findings(
                packet, finding_map, fingerprint_map
            )
            lines.extend(self._packet_markdown(idx, packet, packet_findings))

        return "\n".join(lines).rstrip() + "\n"

    def _select_export_items(
        self, result: "ScanResult", issue_targets: list[str]
    ) -> tuple[list["WorkPacket"], list["DebtFinding"]]:
        packets = list(result.work_packets.packets)
        if not issue_targets:
            return packets, []

        finding_map, fingerprint_map = self._finding_maps(result)
        target_set = set(issue_targets)
        matched_packets = [
            packet
            for packet in packets
            if target_set.intersection(packet.finding_ids)
            or target_set.intersection(packet.finding_fingerprints)
        ]

        unresolved = [
            target
            for target in issue_targets
            if target not in finding_map and target not in fingerprint_map
        ]
        if unresolved:
            raise ValueError(
                "Issue packet target(s) not found: " + ", ".join(sorted(unresolved))
            )

        covered_ids = {
            finding_id
            for packet in matched_packets
            for finding_id in packet.finding_ids
        }
        covered_fingerprints = {
            fingerprint
            for packet in matched_packets
            for fingerprint in packet.finding_fingerprints
        }
        fallback_findings: list[DebtFinding] = []
        seen_ids: set[str] = set()
        for target in issue_targets:
            finding = finding_map.get(target) or fingerprint_map.get(target)
            if not finding or finding.id in seen_ids:
                continue
            if finding.id in covered_ids or (
                finding.fingerprint and finding.fingerprint in covered_fingerprints
            ):
                continue
            fallback_findings.append(finding)
            seen_ids.add(finding.id)

        return matched_packets, fallback_findings

    def _finding_maps(
        self, result: "ScanResult"
    ) -> tuple[dict[str, "DebtFinding"], dict[str, "DebtFinding"]]:
        findings = [*result.findings, *getattr(result, "suppressed_findings", [])]
        finding_map = {f.id: f for f in findings}
        fingerprint_map = {f.fingerprint: f for f in findings if f.fingerprint}
        return finding_map, fingerprint_map

    def _packet_findings(
        self,
        packet: "WorkPacket",
        finding_map: dict[str, "DebtFinding"],
        fingerprint_map: dict[str, "DebtFinding"],
    ) -> list["DebtFinding"]:
        findings: list[DebtFinding] = []
        seen: set[str] = set()
        for finding_id in packet.finding_ids:
            finding = finding_map.get(finding_id)
            if finding and finding.id not in seen:
                findings.append(finding)
                seen.add(finding.id)
        for fingerprint in packet.finding_fingerprints:
            finding = fingerprint_map.get(fingerprint)
            if finding and finding.id not in seen:
                findings.append(finding)
                seen.add(finding.id)
        return findings

    def _packet_from_finding(self, finding: "DebtFinding", offset: int) -> "WorkPacket":
        """Create a synthetic packet when a finding has no generated work packet."""
        annual_cost = finding.estimated_annual_cost or finding.annual_cost
        acceptance = finding.remediation or "Resolve the targeted finding."
        verification = (
            "Re-run the scanner and confirm the targeted finding no longer appears."
        )
        return WorkPacket(
            id=f"issue-fallback-{offset}",
            title=finding.title,
            description=finding.description,
            phase="short_term",
            priority=1,
            files=[finding.file_path] if finding.file_path else [],
            finding_ids=[finding.id],
            finding_fingerprints=[finding.fingerprint] if finding.fingerprint else [],
            total_effort_hours=finding.effort_hours,
            total_annual_cost=annual_cost,
            combined_roi_months=finding.roi_months,
            suggested_tests=[verification],
            acceptance_criteria=[acceptance],
            confidence=finding.confidence,
            evidence_summary=list(finding.evidence),
        )

    def _packet_markdown(
        self, index: int, packet: "WorkPacket", findings: list["DebtFinding"]
    ) -> list[str]:
        labels = self._labels(packet, findings)
        lines = [
            f"## Issue Packet {index}: {packet.title}",
            "",
            f"**Suggested title:** `{packet.title}`",
            f"**Labels:** {', '.join(f'`{label}`' for label in labels)}",
            "**Owner:** `TODO`",
            f"**Priority:** {packet.priority}",
            f"**Phase:** `{packet.phase}`",
            "",
            "### Summary",
            packet.description,
            "",
            "### Why This Matters",
            (
                f"- Estimated annual cost: {self._currency(packet.total_annual_cost)}"
                if packet.total_annual_cost
                else "- Estimated annual cost: not quantified"
            ),
            f"- Estimated effort: {packet.total_effort_hours:.1f}h",
            (
                f"- Combined ROI: {packet.combined_roi_months:.1f} month(s)"
                if packet.combined_roi_months
                else "- Combined ROI: not yet estimated"
            ),
            (
                f"- Confidence: {packet.confidence:.2f}"
                if packet.confidence
                else "- Confidence: not recorded"
            ),
            "",
        ]

        if packet.files:
            lines.extend(
                ["### Files In Scope", *[f"- `{file}`" for file in packet.files], ""]
            )

        if packet.blast_radius:
            lines.extend(
                ["### Blast Radius", *[f"- {item}" for item in packet.blast_radius], ""]
            )

        if packet.behavior_lock:
            lines.extend(["### Behavior Lock", packet.behavior_lock, ""])

        if findings:
            lines.extend(["### Findings", ""])
            for finding in findings:
                lines.extend(self._finding_markdown(finding))

        if packet.evidence_summary:
            lines.extend(
                [
                    "### Packet Evidence",
                    *[f"- {item}" for item in packet.evidence_summary],
                    "",
                ]
            )

        if packet.acceptance_criteria:
            lines.extend(
                [
                    "### Acceptance Criteria",
                    *[f"- [ ] {item}" for item in packet.acceptance_criteria],
                    "",
                ]
            )

        verification_items = list(packet.suggested_tests)
        if not verification_items:
            verification_items = [
                "Re-run the scanner and confirm the exported findings no longer appear."
            ]
        lines.extend(
            [
                "### Verification Checklist",
                *[f"- [ ] {item}" for item in verification_items],
                "",
            ]
        )

        if packet.dependency_notes:
            lines.extend(
                [
                    "### Dependency Notes",
                    *[f"- {item}" for item in packet.dependency_notes],
                    "",
                ]
            )

        return lines

    def _finding_markdown(self, finding: "DebtFinding") -> list[str]:
        location = finding.file_path or "project-wide"
        if finding.line_start:
            location = f"{location}:{finding.line_start}"

        lines = [
            f"#### {finding.severity.emoji} {finding.title}",
            f"- Location: `{location}`",
            f"- Rule: `{finding.rule}`",
            (
                f"- Fingerprint: `{finding.fingerprint}`"
                if finding.fingerprint
                else "- Fingerprint: n/a"
            ),
            f"- Remediation: {finding.remediation or 'Not specified'}",
            f"- Effort: {finding.effort_hours:.1f}h",
            (
                f"- Annual cost: {self._currency(finding.estimated_annual_cost or finding.annual_cost)}"
                if (finding.estimated_annual_cost or finding.annual_cost)
                else "- Annual cost: not quantified"
            ),
            (
                f"- ROI: {finding.roi_months:.1f} month(s)"
                if finding.roi_months
                else "- ROI: not yet estimated"
            ),
            f"- Confidence: {finding.confidence_label} ({finding.confidence:.2f}); "
            f"tier `{finding.confidence_tier}`",
        ]

        if finding.evidence:
            lines.extend(
                [
                    *["- Evidence: " + finding.evidence[0]],
                    *[f"  - {item}" for item in finding.evidence[1:]],
                ]
            )
        if finding.suggested_changes:
            lines.append("- Suggested changes:")
            for change in finding.suggested_changes:
                summary = (
                    change.get("summary") or change.get("description") or str(change)
                )
                lines.append(f"  - {summary}")
        lines.append("")
        return lines

    def _labels(self, packet: "WorkPacket", findings: list["DebtFinding"]) -> list[str]:
        labels = ["tech-debt", "work-order", f"phase:{packet.phase}"]
        severities = [finding.severity for finding in findings]
        if severities:
            highest = sorted(severities, key=self._severity_sort_key)[0]
            labels.append(f"severity:{highest.value}")
        categories = sorted({finding.category.value for finding in findings})
        labels.extend(f"category:{category}" for category in categories)
        return labels

    @staticmethod
    def _severity_sort_key(severity: Severity) -> int:
        order = {
            Severity.CRITICAL: 0,
            Severity.HIGH: 1,
            Severity.MEDIUM: 2,
            Severity.LOW: 3,
        }
        return order[severity]

    @staticmethod
    def _currency(value: float) -> str:
        return f"${value:,.0f}"
