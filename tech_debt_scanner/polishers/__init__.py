"""Optional LLM polish pass for human-facing report prose.

Polishers tighten titles and remediation text **without** touching machine
fields (severity, file_path, line_start/line_end, effort_hours, annual_cost,
fingerprint, confidence). Disabled by default — gate via CLI / env.
"""

from tech_debt_scanner.polishers.base import (
    Judgment,
    NullPolisher,
    PolishedText,
    Polisher,
    PolishInput,
)
from tech_debt_scanner.polishers.cache import PolishCache

__all__ = [
    "Judgment",
    "NullPolisher",
    "PolishCache",
    "PolishInput",
    "PolishedText",
    "Polisher",
]
