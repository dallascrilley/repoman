"""Work packet generator — converts findings into agent-ready remediation packets.

Groups related findings by file, computes blast radius, establishes
dependency ordering, and generates agent-ready packets with exact files,
behavior-lock advice, suggested tests, and acceptance criteria.

Design record: td-c3dc78
"""

from __future__ import annotations

from collections import defaultdict
from pathlib import Path
from typing import TYPE_CHECKING

from tech_debt_scanner.models import (
    DebtFinding,
    Severity,
    WorkPacket,
    WorkPacketResult,
)

if TYPE_CHECKING:
    from tech_debt_scanner.config import ScannerConfig

# Dependency depth ordering: lower-numbered directories should be fixed first
# because changes there ripple upward through dependent modules.
# Project-wide buckets: never exceed this many unrelated findings per packet.
_PW_CHUNK_MAX = 5

_SENTINEL_PW = "@pw:"

_DEPTH_ORDER: dict[str, int] = {
    "utils": 0,
    "base": 0,
    "config": 0,
    "models": 1,
    "analyzers": 2,
    "scanners": 3,
    "reporters": 3,
    "cli": 4,
    "main": 4,
}


class WorkPacketGenerator:
    """Generates ordered remediation work packets from debt findings."""

    def __init__(self, config: "ScannerConfig"):
        self.config = config
        self._counter = 0

    def generate(self, findings: list[DebtFinding]) -> WorkPacketResult:
        """Generate dependency-ordered work packets from findings.

        Only scored (non-advisory) findings are included in packets.
        """
        if not findings:
            return WorkPacketResult()

        # Filter out advisory findings
        scored = [f for f in findings if not f.is_advisory]

        scoped = [f for f in scored if f.file_path]
        project_wide = [f for f in scored if not f.file_path]

        # Group scoped findings by file path; partition project-wide separately
        file_groups = self._group_by_file(scoped)
        file_groups.update(self._partition_project_wide(project_wide))

        # Merge related groups (directories) when project is large enough
        merged = self._merge_related(file_groups)

        # Create packets
        packets = []
        for file_key, group_findings in merged.items():
            packet = self._create_packet(file_key, group_findings)
            packets.append(packet)

        # Dependency-order the packets
        packets = self._order_by_dependency(packets)

        # Assign phases
        packets = self._assign_phases(packets)

        # Assign priority numbers
        for i, p in enumerate(packets, 1):
            p.priority = i
            p.id = f"wp-{i:04d}"

        return WorkPacketResult(packets=packets)

    def _group_by_file(
        self, findings: list[DebtFinding]
    ) -> dict[str, list[DebtFinding]]:
        """Group findings by their primary file path."""
        groups: dict[str, list[DebtFinding]] = {}
        for f in findings:
            key = f.file_path or ""
            if not key:
                continue
            if key not in groups:
                groups[key] = []
            groups[key].append(f)
        return groups

    def _partition_project_wide(
        self, findings: list[DebtFinding]
    ) -> dict[str, list[DebtFinding]]:
        """Split findings with no ``file_path`` into PR-sized coherent buckets."""

        def _natural_key(cat: str, sub: str, rule: str) -> str:
            return f"{cat}/{sub}/{rule}"

        if not findings:
            return {}

        buckets: defaultdict[str, list[DebtFinding]] = defaultdict(list)
        for finding in findings:
            key = _natural_key(
                finding.category.value,
                finding.subcategory.value,
                finding.rule,
            )
            buckets[key].append(finding)

        out: dict[str, list[DebtFinding]] = {}
        for base_key, flist in buckets.items():
            flist.sort(key=lambda f: f.severity.weight, reverse=True)
            chunks = (len(flist) + _PW_CHUNK_MAX - 1) // _PW_CHUNK_MAX
            for ci in range(chunks):
                chunk = flist[ci * _PW_CHUNK_MAX : (ci + 1) * _PW_CHUNK_MAX]
                suffix = ""
                if chunks > 1:
                    suffix = f"#{ci + 1}"
                out[f"{_SENTINEL_PW}{base_key}{suffix}"] = chunk
        return out

    def _merge_related(
        self, groups: dict[str, list[DebtFinding]]
    ) -> dict[str, list[DebtFinding]]:
        """Merge small groups of related files in the same directory."""
        preserved = {k: v for k, v in groups.items() if k.startswith(_SENTINEL_PW)}
        path_groups = {
            k: v for k, v in groups.items() if not k.startswith(_SENTINEL_PW)
        }

        if len(path_groups) <= 10:
            merged: dict[str, list[DebtFinding]] = dict(path_groups)
            merged.update(preserved)
            return merged

        merged = {}
        dir_buckets: dict[str, list[str]] = {}

        for file_path in path_groups:
            parent = str(Path(file_path).parent)
            if parent not in dir_buckets:
                dir_buckets[parent] = []
            dir_buckets[parent].append(file_path)

        for parent, files in dir_buckets.items():
            if len(files) == 1:
                fp = files[0]
                merged[fp] = path_groups[fp]
            else:
                # Merge: use the directory as the key
                all_findings: list[DebtFinding] = []
                for fp in files:
                    all_findings.extend(path_groups[fp])
                merged[parent] = all_findings

        merged.update(preserved)
        return merged

    def _focus_label(self, file_key: str) -> str:
        """Stable human label for grouping key (POSIX path or project-scope bucket)."""

        if file_key.startswith(_SENTINEL_PW):
            rest = file_key[len(_SENTINEL_PW) :]
            if "#" in rest:
                payload, slice_no = rest.rsplit("#", maxsplit=1)
                suffix = f" [part {slice_no}]"
            else:
                payload, suffix = rest, ""
            segments = payload.split("/", 2)
            if len(segments) >= 3:
                category = segments[0]
                subcategory = segments[1]
                rule = segments[2]
                return f"project scope — {rule} ({category}.{subcategory})" + suffix
            return f"project scope — {payload.replace('/', '.')}" + suffix

        normalized = file_key.replace("\\", "/")
        slash = "/" in normalized
        dotted = "." in Path(normalized).name
        if slash and not dotted:
            # Directory merge bundles (often end with basename without extension).
            leaf = normalized.rstrip("/").rsplit("/", maxsplit=1)[-1]
            has_ext = "." in leaf and leaf.rsplit(".", maxsplit=1)[-1].isalnum()
            if not leaf or not has_ext:
                return normalized.rstrip("/") + "/"
        return normalized

    def _create_packet(self, file_key: str, findings: list[DebtFinding]) -> WorkPacket:
        """Create a work packet from a group of findings."""
        # Sort findings by severity descending
        findings.sort(key=lambda f: f.severity.weight, reverse=True)
        primary = findings[0]

        # Files to modify — actual paths captured on findings even for project-scope packets.
        files = sorted({f.file_path for f in findings if f.file_path}) or (
            [file_key] if not file_key.startswith(_SENTINEL_PW) else []
        )

        # Combined metrics
        total_effort = sum(f.effort_hours for f in findings)
        total_cost = sum(f.annual_cost for f in findings)
        avg_roi = sum(f.roi_months for f in findings if f.roi_months > 0) / max(
            sum(1 for f in findings if f.roi_months > 0), 1
        )

        # Blast radius: other files in the same directory + imported modules
        blast = self._compute_blast_radius(files, findings)

        # Behavior lock
        behavior_lock = self._generate_behavior_lock(findings)

        # Suggested tests
        suggested_tests = self._generate_tests(findings, files)

        # Acceptance criteria
        acceptance = self._generate_acceptance(findings)

        # Dependencies
        deps = self._compute_dependencies(findings, file_key)

        # Average confidence
        avg_conf = sum(f.confidence for f in findings) / max(len(findings), 1)

        # Evidence
        evidence = []
        for f in findings[:3]:
            evidence.extend(f.evidence[:2])

        focus = self._focus_label(file_key)

        return WorkPacket(
            id="",  # assigned later
            title=f"Address {len(findings)} findings in {focus}",
            description=(
                f"Address {len(findings)} technical debt findings "
                f"({'Critical' if any(f.severity == Severity.CRITICAL for f in findings) else 'High' if any(f.severity == Severity.HIGH for f in findings) else 'Mixed'} priority). "
                f"Primary: {primary.title}"
            ),
            phase="short_term",  # assigned later
            files=files,
            finding_ids=[f.id for f in findings],
            finding_fingerprints=[f.fingerprint for f in findings],
            total_effort_hours=round(total_effort, 1),
            total_annual_cost=round(total_cost, 2),
            combined_roi_months=round(avg_roi, 1),
            blast_radius=blast,
            behavior_lock=behavior_lock,
            suggested_tests=suggested_tests,
            acceptance_criteria=acceptance,
            dependency_notes=deps,
            confidence=round(avg_conf, 2),
            evidence_summary=evidence[:6],
        )

    def _compute_blast_radius(
        self, files: list[str], findings: list[DebtFinding]
    ) -> list[str]:
        """Estimate which other files/dirs might be affected by changes."""
        affected = set()
        for fp in files:
            if fp == "project-wide":
                continue
            parent = str(Path(fp).parent)
            # Adjacent files in same directory
            affected.add(parent)
            # Parent directories
            parts = Path(parent).parts
            for i in range(len(parts)):
                affected.add(str(Path(*parts[: i + 1])))

        # Metrics: how many places are affected
        for f in findings:
            if f.metrics.get("affected_files"):
                af = f.metrics["affected_files"]
                if isinstance(af, int) and af > 1:
                    affected.add(f"~{af} dependent files")

        return sorted(affected)[:8]

    def _generate_behavior_lock(self, findings: list[DebtFinding]) -> str:
        """Generate advice on how to verify no regression after fixes."""
        sevs = {f.severity for f in findings}
        if Severity.CRITICAL in sevs:
            return (
                "Run full test suite + manual review. These are critical issues — "
                "any regression could cause production impact. Verify with integration "
                "tests before merging."
            )
        elif Severity.HIGH in sevs:
            return (
                "Run unit + integration tests for all modified files. "
                "Verify related functionality still works. Review complexity changes "
                "with a peer."
            )
        else:
            return (
                "Run unit tests for modified files. Verify linting and formatting "
                "still pass. Basic smoke test of affected features."
            )

    def _generate_tests(
        self, findings: list[DebtFinding], files: list[str]
    ) -> list[str]:
        """Generate suggested test additions."""
        tests = []
        if not files and findings:
            sample = findings[0]
            tests.append(
                f"Exercise scanner rule `{sample.rule}` / `{sample.category.value}.{sample.subcategory.value}` coverage"
            )
        for fp in files[:3]:
            stem = Path(fp).stem
            tests.append(f"Add/update unit tests for {stem}")
        for f in findings:
            sub = f.subcategory.value.replace("_", " ")
            if sub not in " ".join(tests):
                tests.append(f"Verify {sub} improvement with regression test")
                break
        return tests[:5]

    def _generate_acceptance(self, findings: list[DebtFinding]) -> list[str]:
        """Generate acceptance criteria for the packet."""
        criteria = []
        total = len(findings)

        # Count severities
        crit = sum(1 for f in findings if f.severity == Severity.CRITICAL)
        high = sum(1 for f in findings if f.severity == Severity.HIGH)

        if crit > 0:
            criteria.append(f"All {crit} critical issue(s) resolved and verified")
        if high > 0:
            criteria.append(f"All {high} high-priority issue(s) resolved")

        # Complexity-specific
        complexity = [f for f in findings if f.subcategory.value == "complexity"]
        if complexity:
            criteria.append(
                f"Cyclomatic complexity reduced for {len(complexity)} function(s)"
            )

        # Duplication
        dups = [f for f in findings if f.subcategory.value == "duplication"]
        if dups:
            criteria.append("Duplicated code extracted and consolidated")

        criteria.append(
            f"All {total} finding(s) addressed — re-scan shows 0 in this packet"
        )
        criteria.append("No new critical or high findings introduced")

        return criteria[:6]

    def _compute_dependencies(
        self, findings: list[DebtFinding], file_key: str
    ) -> list[str]:
        """Compute dependency notes — what must be done first."""
        deps = []
        if file_key.startswith(_SENTINEL_PW):
            return deps

        # Files in utils/ or base/ have no upstream dependencies
        # Files in scanners/ depend on models/ and utils/
        # Files in reporters/ depend on models/
        # Files in cli/ depend on everything

        parts = Path(file_key).parts
        if "cli" in parts:
            deps.append("Complete all scanner and reporter packets first")
        elif "reporters" in parts:
            deps.append("Complete model changes before reporter work")
        elif "scanners" in parts:
            deps.append("Complete model and utility changes first")
        elif "analyzers" in parts:
            deps.append("Complete model changes before analyzer work")

        return deps

    def _order_by_dependency(self, packets: list[WorkPacket]) -> list[WorkPacket]:
        """Sort packets by dependency depth (low-level first)."""

        def _depth(p: WorkPacket) -> int:
            for fp in p.files:
                pobj = Path(fp)
                # Check directory parts
                for part in pobj.parts:
                    if part in _DEPTH_ORDER:
                        return _DEPTH_ORDER[part]
                # Check filename stem (e.g., cli.py → cli)
                if pobj.stem in _DEPTH_ORDER:
                    return _DEPTH_ORDER[pobj.stem]
            return 5  # unknown — sort last

        return sorted(packets, key=lambda p: (_depth(p), -p.total_annual_cost))

    def _assign_phases(self, packets: list[WorkPacket]) -> list[WorkPacket]:
        """Assign roadmap phases based on effort thresholds."""
        qw_max = self.config.impact.quick_win.max_effort_hours
        st_max = self.config.impact.roadmap.short_term_max_effort

        for p in packets:
            if p.total_effort_hours <= qw_max:
                p.phase = "quick_win"
            elif p.total_effort_hours <= st_max:
                p.phase = "short_term"
            else:
                p.phase = "long_term"

        return packets
