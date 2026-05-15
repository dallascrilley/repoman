"""Polisher protocol + null implementation.

A polisher both tightens prose AND (narrowly) judges whether a finding is
bogus — specifically when its severity claim is mismatched with its prose
("trivial dressed up as critical"). Machine fields (severity, file paths,
line numbers, costs, fingerprints) are deliberately kept OUT of the
polisher's writable surface — the schema only allows ``title``,
``remediation``, ``is_bogus``, and ``bogus_reason``.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class PolishInput:
    """Prose + read-only context sent to a polisher."""

    title: str
    remediation: str
    # Read-only context the model may use to JUDGE (e.g. severity/impact
    # mismatch) but must not rewrite into machine fields.
    severity: str = ""
    category: str = ""
    rule: str = ""


@dataclass(frozen=True)
class Judgment:
    """Polisher output. Prose tightening + narrow bogus-flag.

    The dataclass shape is itself a contract — no severity, paths, line
    numbers, costs, or fingerprints live here, so they cannot be fabricated
    even if the model misbehaves.
    """

    title: str
    remediation: str
    is_bogus: bool = False
    bogus_reason: str = ""

    @classmethod
    def passthrough(cls, src: PolishInput) -> "Judgment":
        return cls(title=src.title, remediation=src.remediation)


# Back-compat alias so older imports keep working through this rename.
PolishedText = Judgment


class Polisher(Protocol):
    """Minimal interface a polisher must satisfy."""

    model_id: str
    prompt_version: str

    def polish(self, item: PolishInput) -> Judgment: ...


class NullPolisher:
    """A no-op polisher — returns input verbatim, never flags bogus."""

    model_id: str = "none"
    prompt_version: str = "v0"

    def polish(self, item: PolishInput) -> Judgment:
        return Judgment.passthrough(item)
