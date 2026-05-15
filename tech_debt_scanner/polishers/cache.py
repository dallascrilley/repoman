"""Content-hash cache for polisher output (JSONL on disk).

Keyed by ``(model_id, prompt_version, sha256(title|remediation|category|rule))``
so changing the prompt or model invalidates entries naturally. JSONL keeps the
cache append-only and trivial to inspect / diff.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from tech_debt_scanner.polishers.base import Judgment, PolishInput


def _hash_input(item: PolishInput) -> str:
    payload = (
        f"{item.title}\x00{item.remediation}\x00"
        f"{item.severity}\x00{item.category}\x00{item.rule}"
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


class PolishCache:
    """Append-only JSONL cache. In-memory dict for the active session."""

    def __init__(self, path: Path | str | None = None):
        self._mem: dict[str, Judgment] = {}
        self._path = Path(path) if path else None
        if self._path and self._path.exists():
            self._load()

    @staticmethod
    def key(model_id: str, prompt_version: str, item: PolishInput) -> str:
        return f"{model_id}|{prompt_version}|{_hash_input(item)}"

    def get(
        self, model_id: str, prompt_version: str, item: PolishInput
    ) -> Judgment | None:
        return self._mem.get(self.key(model_id, prompt_version, item))

    def put(
        self,
        model_id: str,
        prompt_version: str,
        item: PolishInput,
        judgment: Judgment,
    ) -> None:
        k = self.key(model_id, prompt_version, item)
        self._mem[k] = judgment
        if self._path:
            self._append(k, judgment)

    def _append(self, key: str, judgment: Judgment) -> None:
        assert self._path is not None
        self._path.parent.mkdir(parents=True, exist_ok=True)
        row: dict[str, Any] = {
            "key": key,
            "title": judgment.title,
            "remediation": judgment.remediation,
            "is_bogus": judgment.is_bogus,
            "bogus_reason": judgment.bogus_reason,
        }
        with self._path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")

    def _load(self) -> None:
        assert self._path is not None
        with self._path.open(encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                try:
                    row = json.loads(line)
                except json.JSONDecodeError:
                    continue
                key = row.get("key")
                if not key:
                    continue
                self._mem[key] = Judgment(
                    title=row.get("title", ""),
                    remediation=row.get("remediation", ""),
                    is_bogus=bool(row.get("is_bogus", False)),
                    bogus_reason=row.get("bogus_reason", ""),
                )

    def __len__(self) -> int:
        return len(self._mem)
