"""Scan-scoped, explicit language evidence (never inferred transcripts)."""

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class LanguagePortion:
    """Value for one explicitly tagged range in the portions mapping."""

    tag: str
    audio: tuple[float, float] | None = None
    text: tuple[int, int] | None = None
