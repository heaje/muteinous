"""Bounded parser for Infinity Engine KEY V1 resource tables."""

from __future__ import annotations

import struct
from collections.abc import Callable
from typing import BinaryIO

from muteinous.plugins.video_games.formats.errors import (
    MalformedFormat,
    ReadCancelled,
    UnsupportedFormat,
)

SIGNATURE = b"KEY V1  "
MAX_BIF_COUNT = 4096
MAX_RESOURCE_COUNT = 1_000_000


def normalize_bif_name(value: bytes) -> str:
    return (
        value.split(b"\0", 1)[0]
        .decode("latin-1")
        .replace("\\", "/")
        .replace(":", "/")
        .lstrip("/")
        .casefold()
    )


def read_key(
    stream: BinaryIO, size: int, *, cancelled: Callable[[], bool] | None = None
) -> dict[str, dict[int, tuple[str, int]]]:
    if size < 24:
        raise MalformedFormat("Truncated KEY header")
    stream.seek(0)
    header = stream.read(24)
    if len(header) != 24:
        raise MalformedFormat("Truncated KEY header")
    if header[:8] != SIGNATURE:
        raise MalformedFormat("Unknown KEY signature")
    bif_count, resource_count, bif_offset, resource_offset = struct.unpack_from(
        "<IIII", header, 8
    )
    if bif_offset > size or bif_count * 12 > size - bif_offset:
        raise MalformedFormat("KEY BIF table exceeds file size")
    if resource_offset > size or resource_count * 14 > size - resource_offset:
        raise MalformedFormat("KEY resource table exceeds file size")
    if bif_count > MAX_BIF_COUNT or resource_count > MAX_RESOURCE_COUNT:
        raise UnsupportedFormat("KEY table count exceeds supported limit")
    stream.seek(bif_offset)
    raw_bifs = stream.read(bif_count * 12)
    if len(raw_bifs) != bif_count * 12:
        raise MalformedFormat("Truncated KEY BIF table")
    bif_names: list[str] = []
    for pos in range(0, len(raw_bifs), 12):
        if cancelled is not None and cancelled():
            raise ReadCancelled("KEY read cancelled")
        _length, name_offset, name_length, _location = struct.unpack_from(
            "<IIHH", raw_bifs, pos
        )
        if name_offset > size or name_length > size - name_offset:
            raise MalformedFormat("KEY BIF name exceeds file size")
        stream.seek(name_offset)
        name = stream.read(name_length)
        if len(name) != name_length:
            raise MalformedFormat("Truncated KEY BIF name")
        bif_names.append(normalize_bif_name(name))
    stream.seek(resource_offset)
    raw_resources = stream.read(resource_count * 14)
    if len(raw_resources) != resource_count * 14:
        raise MalformedFormat("Truncated KEY resource table")
    result: dict[str, dict[int, tuple[str, int]]] = {}
    conflicts: dict[str, set[int]] = {}
    for pos in range(0, len(raw_resources), 14):
        if cancelled is not None and cancelled():
            raise ReadCancelled("KEY read cancelled")
        raw_name = raw_resources[pos : pos + 8].split(b"\0", 1)[0]
        resource_type, locator = struct.unpack_from("<HI", raw_resources, pos + 8)
        bif_index, tileset, file_index = (
            locator >> 20,
            (locator >> 14) & 0x3F,
            locator & 0x3FFF,
        )
        if not raw_name or tileset or bif_index >= len(bif_names):
            continue
        resource_name = "".join(
            chr(byte) if 0x20 <= byte <= 0x7E else f"\\x{byte:02x}" for byte in raw_name
        )
        bif_name = bif_names[bif_index]
        current = result.setdefault(bif_name, {})
        previous = current.get(file_index)
        if previous is not None and previous != (resource_name, resource_type):
            conflicts.setdefault(bif_name, set()).add(file_index)
        else:
            current[file_index] = (resource_name, resource_type)
    for bif_name, indices in conflicts.items():
        for index in indices:
            result[bif_name].pop(index, None)
    return result
