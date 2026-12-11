"""Small, application-independent data model for catalog research."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal


@dataclass(frozen=True)
class Entry:
    id: str
    text: str
    strategy: Literal["whole", "stem", "phrase"]
    variants: tuple[str, ...] = ()
    exclusions: tuple[str, ...] = ()
    tier: str | None = None
    category: str | None = None
    contextual: bool | None = None
    regions: tuple[str, ...] | None = None
    source_ref: str | None = None


@dataclass(frozen=True)
class Catalog:
    name: str
    version: str
    entries: tuple[Entry, ...]
    global_exclusions: tuple[str, ...] = ()


@dataclass(frozen=True)
class Match:
    entry_id: str
    variant_text: str
    start: int
    end: int
    target_start: int | None = None
    target_end: int | None = None

    def __post_init__(self) -> None:
        if self.target_start is None:
            object.__setattr__(self, "target_start", self.start)
        if self.target_end is None:
            object.__setattr__(self, "target_end", self.end)
