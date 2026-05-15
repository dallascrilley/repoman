"""PR review reporter — concise Markdown for GitHub pull request comments.

Design record: td-75d93a

Produces a short, actionable comment that highlights only new or worsened
debt introduced by the PR. It is designed to be posted via GitHub CLI or
Actions without overwhelming developers with legacy debt.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from tech_debt_scanner.models import ScanResult


class PRReviewReporter:
    """Generates a concise Markdown comment for GitHub PR review."""

    @staticmethod
    def _scan_quality_label(result: "ScanResult") -> tuple[str, str]:
        """Return (normalized_quality, emoji) for scan signal banner."""
        raw = getattr(result, "scan_quality", None) or "high"
        q = str(raw).lower()
        if q not in ("high", "medium", "low"):
            q = "high"
        emoji = {"high": "🟢", "medium": "🟡", "low": "🔴"}[q]
        return q, emoji

    @staticmethod
    def _scan_signal_lines(result: "ScanResult") -> list[str]:
        """Markdown block: verdict + reasons (+ scope hint when low)."""
        q, emoji = PRReviewReporter._scan_quality_label(result)
        reasons = list(getattr(result, "scan_quality_reasons", None) or [])
        lines: list[str] = [
            f"### Scan signal: {emoji} **{q.upper()}**",
            "",
        ]
        if reasons:
            for reason in reasons:
                lines.append(f"- {reason}")
            lines.append("")
        if q == "low":
            hint = PRReviewReporter._low_signal_include_dir_hint(result)
            lines.append("**Include-dir hint**")
            lines.append("")
            lines.append(hint)
            lines.append("")
        return lines

    @staticmethod
    def _low_signal_include_dir_hint(result: "ScanResult") -> str:
        """Prefer collector-style note; otherwise a generic CLI hint."""
        for note in getattr(result, "scan_notes", None) or []:
            if "Suggested scope fix:" in note:
                return note.split("Suggested scope fix:", 1)[-1].strip()
        return (
            "Pass explicit scope, for example "
            "`tech-debt-scan --include-dirs src tests` or "
            '`target.include_dirs: ["src", "tests"]` in config.yaml '
            "so PR scans match real source trees."
        )

    def report(self, result: "ScanResult") -> str:
        """Generate a PR review comment.

        Args:
            result: The scan result (expected to have baseline_diff populated).

        Returns:
            A Markdown string suitable for a GitHub PR comment.
        """
        diff = result.baseline_diff
        new_findings = result.findings if diff is None else diff.new_findings

        lines: list[str] = []
        lines.append("## 🔍 Tech Debt Scan — PR Review")
        lines.append("")
        lines.extend(self._scan_signal_lines(result))

        if not new_findings:
            lines.append("✅ **No new technical debt detected in this PR.**")
            lines.append("")
            lines.append(
                "All findings are either accepted baseline debt or have been "
                "suppressed. Great work keeping the codebase clean!"
            )
            return "\n".join(lines)

        # Summary
        critical = [f for f in new_findings if f.severity.value == "critical"]
        high = [f for f in new_findings if f.severity.value == "high"]
        medium = [f for f in new_findings if f.severity.value == "medium"]
        low = [f for f in new_findings if f.severity.value == "low"]

        lines.append(
            f"⚠️ **{len(new_findings)} new finding(s)** detected in changed files."
        )
        lines.append("")

        if critical:
            lines.append(f"- 🔴 **{len(critical)}** critical")
        if high:
            lines.append(f"- 🟠 **{len(high)}** high")
        if medium:
            lines.append(f"- 🟡 **{len(medium)}** medium")
        if low:
            lines.append(f"- 🟢 **{len(low)}** low")
        lines.append("")

        # Critical / High details
        actionable = critical + high
        if actionable:
            lines.append("### Actionable Findings")
            lines.append("")
            for f in actionable[:10]:
                loc = f"{f.file_path}:{f.line_start}" if f.file_path else "project-wide"
                lines.append(f"**[{f.severity.value.upper()}]** {f.title}")
                lines.append(f"- **Location:** `{loc}`")
                lines.append(f"- **Rule:** `{f.rule}`")
                if f.remediation:
                    lines.append(f"- **Remediation:** {f.remediation}")
                lines.append(
                    f"- **Confidence tier:** {f.confidence_tier}"
                )
                lines.append(f"- **Fingerprint:** `{f.fingerprint}`")
                lines.append("")
            if len(actionable) > 10:
                lines.append(
                    f"*({len(actionable) - 10} more actionable findings omitted)*"
                )
                lines.append("")

        # Medium / Low summary
        non_actionable = medium + low
        if non_actionable:
            lines.append("### Advisory Findings")
            lines.append("")
            for f in non_actionable[:5]:
                loc = f"{f.file_path}:{f.line_start}" if f.file_path else "project-wide"
                lines.append(f"- [{f.severity.value.upper()}] {f.title} — `{loc}`")
            if len(non_actionable) > 5:
                lines.append(
                    f"- *({len(non_actionable) - 5} more advisory findings omitted)*"
                )
            lines.append("")

        # Suppression guidance
        lines.append("---")
        lines.append("")
        lines.append(
            "*If a finding is a false positive or intentionally accepted, "
            "suppress it with:*"
        )
        lines.append("```bash")
        lines.append(
            "tech-debt-scan --suppress <fingerprint> --reason 'Why this is OK'"
        )
        lines.append("```")
        lines.append(
            "*Or add an inline comment on the finding's line:* `# tds-suppress: reason`"
        )

        return "\n".join(lines)
