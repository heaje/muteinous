"""Resolve line and file selectors against a review."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from muteinous.workflow.service import Review


@dataclass(frozen=True, slots=True)
class Selection:
    exclude: frozenset[str]
    chosen: frozenset[str] | None
    unknown: tuple[str, ...]


def select_lines(
    review: Review, *, only: Sequence[str] = (), leave_out: Sequence[str] = ()
) -> Selection:
    ids = {segment.id for segment in review.scan.segments}
    dependencies = review.scan.dependencies

    def resolve(selectors: Sequence[str]) -> tuple[set[str], tuple[str, ...]]:
        selected: set[str] = set()
        unknown: list[str] = []
        for selector in selectors:
            if selector in ids:
                selected.add(selector)
                continue
            path = selector.replace("\\", "/").casefold()
            matches = {
                segment_id
                for segment_id, files in dependencies.items()
                if any(item.replace("\\", "/").casefold() == path for item in files)
            }
            if matches:
                selected.update(matches)
            else:
                unknown.append(selector)
        return selected, tuple(unknown)

    chosen, unknown_only = resolve(only)
    excluded, unknown_leave = resolve(leave_out)
    if only:
        excluded.update(ids - chosen)
    unknown = tuple(dict.fromkeys((*unknown_only, *unknown_leave)))
    return Selection(frozenset(excluded), frozenset(chosen) if only else None, unknown)
