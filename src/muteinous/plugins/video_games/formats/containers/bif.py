"""Bounded parser for Infinity Engine BIFF V1 archives."""

from __future__ import annotations

import struct
from collections.abc import Callable
from dataclasses import dataclass
from typing import BinaryIO

from muteinous.plugins.video_games.formats.errors import (
    MalformedFormat,
    ReadCancelled,
    UnsupportedFormat,
)

SIGNATURE = b"BIFFV1  "
HEADER_SIZE = 20
ENTRY_SIZE = 16


@dataclass(frozen=True, slots=True)
class BIFEntry:
    index: int
    offset: int
    size: int
    resource_type: int


def read_bif(
    stream: BinaryIO, size: int, *, cancelled: Callable[[], bool] | None = None
) -> tuple[BIFEntry, ...]:
    if size < HEADER_SIZE:
        raise MalformedFormat("Truncated BIF header")
    stream.seek(0)
    header = stream.read(HEADER_SIZE)
    if len(header) != HEADER_SIZE:
        raise MalformedFormat("Truncated BIF header")
    signature = header[:8]
    if signature in (b"BIF V1.0", b"BIFCV1.0"):
        raise UnsupportedFormat("Compressed BIF archives are unsupported")
    if signature != SIGNATURE:
        raise MalformedFormat("Unknown BIF signature")
    count, _tilesets, table_offset = struct.unpack_from("<III", header, 8)
    if count > 0x4000:
        raise MalformedFormat("BIF file entry count exceeds supported limit")
    if table_offset > size or count * ENTRY_SIZE > size - table_offset:
        raise MalformedFormat("BIF file table exceeds archive size")
    stream.seek(table_offset)
    raw = stream.read(count * ENTRY_SIZE)
    if len(raw) != count * ENTRY_SIZE:
        raise MalformedFormat("Truncated BIF file table")
    entries: list[BIFEntry] = []
    indices: set[int] = set()
    for position in range(0, len(raw), ENTRY_SIZE):
        if cancelled is not None and cancelled():
            raise ReadCancelled("BIF read cancelled")
        locator, offset, entry_size, resource_type, _unknown = struct.unpack_from(
            "<IIIHH", raw, position
        )
        index = locator & 0x3FFF
        if index in indices:
            raise MalformedFormat("Duplicate BIF file index")
        indices.add(index)
        if offset > size or entry_size > size - offset:
            raise MalformedFormat("BIF entry exceeds archive size")
        entries.append(BIFEntry(index, offset, entry_size, resource_type))
    return tuple(entries)
