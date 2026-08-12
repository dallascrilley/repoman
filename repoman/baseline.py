"""Baseline manager — create, load, update, prune, and diff baseline files.

The baseline captures accepted (known) debt so CI can focus on new or
worsened findings. It is a JSON file keyed by stable finding fingerprints.

Operations:
  create  — Scan and capture all current findings as accepted
  update  — Add newly accepted findings to an existing baseline
  compare — Diff current scan against baseline; report new/worsened only
  prune   — Remove stale entries no longer present in scans

"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

from repoman.models import (
    BaselineDiff,
    BaselineFile,
    DebtFinding,
)


class BaselineManager:
    """Manages the baseline file lifecycle."""

    DEFAULT_BASELINE_PATH = ".repoman-baseline.json"
    # Pre-RepoMan filenames still load so existing trees do not break mid-migrate.
    LEGACY_BASELINE_PATHS = (
        ".plumbline-baseline.json",
        ".tds-baseline.json",
    )

    def __init__(self, project_root: Path, baseline_path: str | None = None):
        self.project_root = Path(project_root)
        if baseline_path:
            self._path = self.project_root / baseline_path
        else:
            candidate = self.project_root / self.DEFAULT_BASELINE_PATH
            if not candidate.exists():
                for legacy in self.LEGACY_BASELINE_PATHS:
                    legacy_path = self.project_root / legacy
                    if legacy_path.exists():
                        candidate = legacy_path
                        break
            self._path = candidate

    @property
    def exists(self) -> bool:
        return self._path.exists()

    # ── Create ─────────────────────────────────────────────────────────

    def create(
        self,
        findings: list[DebtFinding],
        project_name: str,
        scanner_version: str = "1.0.0",
    ) -> BaselineFile:
        """Create a new baseline from current scan findings.

        Captures all current findings as accepted debt. This is the
        first step in adopting baseline-driven CI.
        """
        baseline = BaselineFile(
            project_name=project_name,
            scanner_version=scanner_version,
        )
        for f in findings:
            baseline.add(f)

        self._save(baseline)
        return baseline

    # ── Load ───────────────────────────────────────────────────────────

    def load(self) -> BaselineFile | None:
        """Load the baseline file from disk."""
        if not self._path.exists():
            return None

        try:
            data = json.loads(self._path.read_text(encoding="utf-8"))
            return BaselineFile.from_dict(data)
        except (json.JSONDecodeError, KeyError, TypeError) as e:
            import sys

            print(
                f"Warning: failed to load baseline from {self._path}: {e}",
                file=sys.stderr,
            )
            return None

    # ── Update ─────────────────────────────────────────────────────────

    def update(
        self, findings: list[DebtFinding], scanner_version: str = "1.0.0"
    ) -> BaselineFile:
        """Update baseline: add new findings, mark resolved ones.

        Adds all current findings to the baseline. Findings already present
        are preserved. Does NOT remove stale entries — use prune() for that.
        """
        baseline = self.load() or BaselineFile(
            project_name=self.project_root.name,
            scanner_version=scanner_version,
        )

        for f in findings:
            if not baseline.contains(f.fingerprint):
                baseline.add(f)

        self._save(baseline)
        return baseline

    # ── Compare / Diff ─────────────────────────────────────────────────

    def diff(
        self, findings: list[DebtFinding], scanner_version: str = "1.0.0"
    ) -> BaselineDiff:
        """Compare current scan findings against the baseline.

        Returns a BaselineDiff with:
          - new_findings:     findings not in baseline → these are violations
          - resolved_findings: fingerprints that were in baseline but no longer
                               appear in the scan → these are automatically resolved
          - matched_findings:  fingerprints present in both baseline and scan
          - stale_entries:     fingerprints in baseline whose scanner_version
                               doesn't match → needs re-review
        """
        baseline = self.load()

        if baseline is None:
            # No baseline exists — all findings are "new"
            return BaselineDiff(
                new_findings=findings,
                resolved_findings=[],
                matched_findings=[],
                stale_entries=[],
                version_changed_entries=[],
            )

        baseline_fps = set(baseline.findings.keys())
        scan_fps = {f.fingerprint for f in findings}

        # New: in scan but not in baseline
        new = [f for f in findings if f.fingerprint not in baseline_fps]

        # Resolved: in baseline but not in scan
        resolved = sorted(baseline_fps - scan_fps)

        # Matched: in both
        matched = sorted(baseline_fps & scan_fps)

        # Version-changed: in baseline but scanner_version differs
        version_changed = [
            fp
            for fp in matched
            if baseline.findings[fp].scanner_version != scanner_version
        ]

        return BaselineDiff(
            new_findings=new,
            resolved_findings=resolved,
            matched_findings=matched,
            stale_entries=[],
            version_changed_entries=version_changed,
        )

    # ── Prune ──────────────────────────────────────────────────────────

    def prune(self, scanned_fingerprints: set[str]) -> int:
        """Remove stale entries — findings no longer present in any scan.

        Returns the number of pruned entries.
        """
        baseline = self.load()
        if baseline is None:
            return 0

        stale = set(baseline.findings.keys()) - scanned_fingerprints
        for fp in stale:
            baseline.remove(fp)

        self._save(baseline)
        return len(stale)

    # ── Save ───────────────────────────────────────────────────────────

    def _save(self, baseline: BaselineFile) -> None:
        """Write baseline to disk."""
        self._path.parent.mkdir(parents=True, exist_ok=True)
        baseline.updated_at = datetime.now().isoformat()
        data = baseline.to_dict()
        self._path.write_text(
            json.dumps(data, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
