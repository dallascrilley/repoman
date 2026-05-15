"""Polisher protocol + null implementation."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class PolishInput:
    """Prose-only inputs sent to an LLM polisher.

    Machine fields (severity, paths, line numbers, costs, fingerprints) are
    deliberately NOT included so the polisher cannot fabricate them.
    """

    title: str
    remediation: str
    # Optional context (read-only) the model may use to phrase prose, but must
    # not echo verbatim or rewrite into machine fields:
    category: str = ""
    rule: str = ""


@dataclass(frozen=True)
class PolishedText:
    """Polisher output. Only contains prose fields; everything else stays as-is."""

    title: str
    remediation: str

    @classmethod
    def passthrough(cls, src: PolishInput) -> "PolishedText":
        return cls(title=src.title, remediation=src.remediation)


class Polisher(Protocol):
    """Minimal interface a polisher must satisfy."""

    model_id: str
    prompt_version: str

    def polish(self, item: PolishInput) -> PolishedText: ...


class NullPolisher:
    """A no-op polisher — returns input verbatim. Used when the feature is off."""

    model_id: str = "none"
    prompt_version: str = "v0"

    def polish(self, item: PolishInput) -> PolishedText:
        return PolishedText.passthrough(item)
