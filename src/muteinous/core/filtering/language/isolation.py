"""Conservative edit extents for mixed-language isolation."""

import math
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class EditGuard:
    before: float = 0.0
    after: float = 0.0
    fade: float = 0.0

    def __post_init__(self) -> None:
        if any(
            not math.isfinite(v) or v < 0 for v in (self.before, self.after, self.fade)
        ):
            raise ValueError("guard values must be finite and non-negative")


def edit_extent_frames(
    start: float, end: float, *, rate: int, frames: int, guard: EditGuard
) -> tuple[int, int]:
    duration = frames / rate
    if not (
        math.isfinite(start) and math.isfinite(end) and 0 <= start < end <= duration
    ):
        raise ValueError("invalid target interval")
    before = max(guard.before, guard.fade)
    after = max(guard.after, guard.fade)
    lo = max(0, math.floor(max(0.0, start - before) * rate))
    upper_seconds = end + after
    hi = frames if upper_seconds >= duration else math.ceil(upper_seconds * rate)
    return min(frames, lo), min(frames, hi)


def inward_frames(
    start: float, end: float, *, rate: int, frames: int
) -> tuple[int, int]:
    duration = frames / rate
    return (
        0 if start == 0 else math.ceil(start * rate),
        frames if end == duration else math.floor(end * rate),
    )


def merge_ranges(
    ranges: tuple[tuple[float, float], ...],
) -> tuple[tuple[float, float], ...]:
    merged: list[tuple[float, float]] = []
    for start, end in sorted(ranges):
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))
    return tuple(merged)
