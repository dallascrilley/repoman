"""JSON reporter — outputs scan results as structured JSON."""

from __future__ import annotations

import json
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from tech_debt_scanner.models import ScanResult


class JSONReporter:
    """Outputs scan results as JSON for machine consumption or archival."""

    def __init__(self, indent: int = 2):
        self.indent = indent

    def report(
        self, result: "ScanResult", output_path: str | Path | None = None
    ) -> str:
        """Generate JSON output.

        Args:
            result: The scan result to serialize.
            output_path: Optional file path to write to.

        Returns:
            The JSON string.
        """
        data = result.summary_dict()
        json_str = json.dumps(data, indent=self.indent, ensure_ascii=False)

        if output_path:
            path = Path(output_path)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json_str, encoding="utf-8")

        return json_str
