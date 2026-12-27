"""Exact reads shared by the game audio readers."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Protocol

from muteinous.plugins.video_games.formats.errors import MalformedFormat

_COPY_WINDOW = 64 * 1024


class SeekableSource(Protocol):
    def seek(self, offset: int) -> int: ...

    def read(self, count: int = -1) -> bytes: ...


def read_exact(
    source: SeekableSource,
    count: int,
    truncated: str,
    *,
    offset: int | None = None,
    check: Callable[[], None] | None = None,
) -> bytes:
    """Read the requested byte count, optionally checking cancellation."""
    if check is not None:
        check()
    if offset is not None:
        source.seek(offset)
    data = source.read(count)
    if check is not None:
        check()
    if len(data) != count:
        raise MalformedFormat(truncated)
    return data


def read_within(
    source: SeekableSource,
    offset: int,
    count: int,
    size: int,
    *,
    outside: str,
    truncated: str,
) -> bytes:
    """Read an exact range that lies inside a known source size."""
    if offset < 0 or count < 0 or offset + count > size:
        raise MalformedFormat(outside)
    return read_exact(source, count, truncated, offset=offset)


def copy_exact(
    source: SeekableSource,
    size: int,
    path: Path,
    *,
    observe: Callable[[bytes], None] | None,
    check: Callable[[], None],
    short: str,
    long: str,
) -> None:
    """Copy exactly the declared source bytes to a staged file."""
    source.seek(0)
    remaining = size
    with path.open("wb") as output:
        while remaining:
            check()
            block = source.read(min(_COPY_WINDOW, remaining))
            if not block:
                raise MalformedFormat(short)
            output.write(block)
            if observe is not None:
                observe(block)
            remaining -= len(block)
        if source.read(1):
            raise MalformedFormat(long)
