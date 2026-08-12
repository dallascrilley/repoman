"""Suppression manager — accountable, time-bounded finding exceptions.


Supports:
  - File-based suppressions (.repoman-suppressions.json)
  - Inline comment suppressions (# repoman-suppress: reason)
  - Expiry tracking with re-emergence of expired suppressions
  - Last-seen updates across scans
"""

from __future__ import annotations

import json
import re
from datetime import datetime, timedelta
from pathlib import Path
from typing import TYPE_CHECKING, Any

from repoman.models import DebtFinding, SuppressionEntry, SuppressionResult
from repoman.utils.file_utils import read_file_lines

if TYPE_CHECKING:
    from repoman.config import ScannerConfig


# Inline suppression patterns by comment style
INLINE_PATTERNS: dict[str, list[str]] = {
    # Prefer the current marker; keep Plumbline/TDS spellings so brownfield
    # trees do not need a mass comment rewrite on day one of the rebrand.
    "hash": [
        r"#\s*repoman-suppress[:\s]\s*(.*)",
        r"#\s*plumbline-suppress[:\s]\s*(.*)",
        r"#\s*tds-suppress[:\s]\s*(.*)",
    ],
    "slash": [
        r"//\s*repoman-suppress[:\s]\s*(.*)",
        r"//\s*plumbline-suppress[:\s]\s*(.*)",
        r"//\s*tds-suppress[:\s]\s*(.*)",
    ],
    "block": [
        r"/\*\s*repoman-suppress[:\s]\s*(.*?)\*/",
        r"/\*\s*plumbline-suppress[:\s]\s*(.*?)\*/",
        r"/\*\s*tds-suppress[:\s]\s*(.*?)\*/",
    ],
    "html": [
        r"<!--\s*repoman-suppress[:\s]\s*(.*?)-->",
        r"<!--\s*plumbline-suppress[:\s]\s*(.*?)-->",
        r"<!--\s*tds-suppress[:\s]\s*(.*?)-->",
    ],
}

COMMENT_STYLE_MAP: dict[str, str] = {
    "python": "hash",
    "javascript": "slash",
    "typescript": "slash",
    "java": "slash",
    "ruby": "hash",
    "go": "slash",
    "rust": "slash",
    "swift": "slash",
    "kotlin": "slash",
    "csharp": "slash",
    "php": "slash",
    "scala": "slash",
    "cpp": "slash",
    "c": "slash",
    "shell": "hash",
    "yaml": "hash",
    "sql": "slash",
    "html": "html",
    "xml": "html",
    "vue": "html",
    "svelte": "html",
    "css": "block",
    "scss": "block",
}


class SuppressionManager:
    """Manages suppression lifecycle: load, match, expiry, inline parsing."""

    DEFAULT_PATH = ".repoman-suppressions.json"
    LEGACY_PATHS = (
        ".plumbline-suppressions.json",
        ".tds-suppressions.json",
    )

    def __init__(
        self,
        project_root: Path,
        config: "ScannerConfig",
        suppressions_path: str | None = None,
    ):
        self.project_root = Path(project_root)
        self.config = config
        if suppressions_path:
            self._path = self.project_root / suppressions_path
        else:
            configured = getattr(config, "suppressions_file", self.DEFAULT_PATH)
            candidate = self.project_root / configured
            if not candidate.exists() and configured == self.DEFAULT_PATH:
                for legacy in self.LEGACY_PATHS:
                    legacy_path = self.project_root / legacy
                    if legacy_path.exists():
                        candidate = legacy_path
                        break
            self._path = candidate
        self._behavior = getattr(config, "suppressions_behavior", "omit")
        self._default_expiry_days = getattr(
            config, "suppressions_default_expiry_days", None
        )
        self._enable_inline = getattr(config, "suppressions_enable_inline", True)

    # ── File I/O ─────────────────────────────────────────────────────────

    def load(self) -> dict[str, SuppressionEntry]:
        """Load suppressions from the JSON file."""
        if not self._path.exists():
            return {}
        try:
            data = json.loads(self._path.read_text(encoding="utf-8"))
            entries: dict[str, SuppressionEntry] = {}
            for fp, entry_data in data.get("suppressions", {}).items():
                entries[fp] = SuppressionEntry.from_dict(fp, entry_data)
            return entries
        except (json.JSONDecodeError, KeyError, TypeError):
            return {}

    def save(self, entries: dict[str, SuppressionEntry]) -> None:
        """Write suppressions back to disk."""
        self._path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "format": "repoman-suppressions",
            "version": 1,
            "updated_at": datetime.now().isoformat(),
            "suppressions": {fp: e.to_dict() for fp, e in entries.items()},
        }
        self._path.write_text(
            json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8"
        )

    # ── CRUD ─────────────────────────────────────────────────────────────

    def add(
        self,
        fingerprint: str,
        reason: str = "",
        owner: str = "",
        expiry: str | None = None,
    ) -> SuppressionEntry:
        """Add or update a suppression entry."""
        entries = self.load()
        entry = SuppressionEntry(
            fingerprint=fingerprint,
            reason=reason,
            owner=owner,
            expiry=expiry,
            created_at=datetime.now().isoformat(),
            last_seen=datetime.now().isoformat(),
        )
        entries[fingerprint] = entry
        self.save(entries)
        return entry

    def remove(self, fingerprint: str) -> bool:
        """Remove a suppression by fingerprint."""
        entries = self.load()
        if fingerprint in entries:
            del entries[fingerprint]
            self.save(entries)
            return True
        return False

    # ── Inline parsing ───────────────────────────────────────────────────

    def parse_inline_suppressions(self, files: list[Path]) -> dict[str, str]:
        """Scan source files for inline repoman-suppress comments.

        Returns a dict mapping fingerprint-ish keys (file_path:line) to reasons.
        """
        results: dict[str, str] = {}
        for fp in files:
            rel = str(fp.relative_to(self.project_root)).replace("\\", "/")
            lines = read_file_lines(fp)
            suffix = fp.suffix
            lang = _lang_from_suffix(suffix)
            style = COMMENT_STYLE_MAP.get(lang, "hash")
            patterns = INLINE_PATTERNS.get(style, [])

            for line_idx, line in enumerate(lines, start=1):
                for pat in patterns:
                    match = re.search(pat, line)
                    if match:
                        reason = match.group(1).strip()
                        key = f"{rel}:{line_idx}"
                        results[key] = reason
        return results

    # ── Apply to findings ────────────────────────────────────────────────

    def apply(
        self,
        findings: list[DebtFinding],
        files: list[Path],
    ) -> tuple[list[DebtFinding], SuppressionResult]:
        """Apply suppressions to a list of findings.

        Returns:
            (filtered_findings, suppression_result)
        """
        file_entries = self.load()
        inline = self.parse_inline_suppressions(files) if self._enable_inline else {}

        result = SuppressionResult()
        filtered: list[DebtFinding] = []
        updated_entries = dict(file_entries)
        dirty = False

        for finding in findings:
            fp = finding.fingerprint

            # Check file-based suppression
            entry = file_entries.get(fp)

            # Check inline suppression (match by file:line)
            if not entry and finding.file_path and finding.line_start:
                rel = finding.file_path.replace("\\", "/")
                inline_key = f"{rel}:{finding.line_start}"
                if inline_key in inline:
                    entry = SuppressionEntry(
                        fingerprint=fp,
                        reason=inline[inline_key],
                        owner="inline",
                    )
                    updated_entries[fp] = entry
                    dirty = True
                    result.inline_matches.append(fp)

            if entry:
                # Update last_seen
                entry.last_seen = datetime.now().isoformat()
                updated_entries[fp] = entry
                dirty = True

                if entry.is_expired:
                    result.expired.append(entry)
                    filtered.append(finding)
                else:
                    result.active.append(entry)
                    if self._behavior == "downgrade":
                        finding.confidence = 0.3
                        filtered.append(finding)
                    # else omit — do not add to filtered
            else:
                filtered.append(finding)

        # Persist updated last_seen timestamps
        if dirty:
            self.save(updated_entries)

        return filtered, result

    # ── Stats ────────────────────────────────────────────────────────────

    def stats(self) -> dict[str, Any]:
        """Return summary statistics for the suppression file."""
        entries = self.load()
        total = len(entries)
        expired = sum(1 for e in entries.values() if e.is_expired)
        stale = sum(
            1
            for e in entries.values()
            if not e.is_expired
            and datetime.now() - datetime.fromisoformat(e.last_seen)
            > timedelta(days=90)
        )
        return {
            "total": total,
            "expired": expired,
            "stale": stale,
            "file": str(self._path),
        }


def _lang_from_suffix(suffix: str) -> str:
    from repoman.utils.file_utils import EXTENSION_LANG_MAP

    return EXTENSION_LANG_MAP.get(suffix, "unknown")
