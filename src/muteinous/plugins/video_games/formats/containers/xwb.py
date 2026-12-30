"""Bounded parser for little-endian Microsoft XACT wave-bank tables."""

from __future__ import annotations

import struct
from collections.abc import Callable
from dataclasses import dataclass
from typing import BinaryIO

from muteinous.plugins.video_games.formats.audio.staged import MAX_BANK_SOUNDS
from muteinous.plugins.video_games.formats.errors import (
    MalformedFormat,
    ReadCancelled,
    UnsupportedFormat,
)

SEGMENT_COUNT = 5
BANK_DATA_SIZE = 96


@dataclass(frozen=True, slots=True)
class WaveEntry:
    index: int
    duration: int
    format: int
    offset: int
    length: int
    compact: bool


@dataclass(frozen=True, slots=True)
class WaveBank:
    tool_version: int
    wave_offset: int
    wave_length: int
    entry_count: int
    entries: tuple[WaveEntry, ...]
    seeks: tuple[int | None, ...]


def read_xwb(
    stream: BinaryIO, size: int, *, cancelled: Callable[[], bool] | None = None
) -> WaveBank:
    def check() -> None:
        if cancelled is not None and cancelled():
            raise ReadCancelled("XWB listing cancelled")

    def exact(offset: int, length: int, message: str) -> bytes:
        check()
        if offset < 0 or length < 0 or offset > size or length > size - offset:
            raise MalformedFormat(message)
        stream.seek(offset)
        data = stream.read(length)
        check()
        if len(data) != length:
            raise MalformedFormat(message)
        return data

    if size < 8:
        raise MalformedFormat("Truncated XWB header")
    header = exact(0, min(size, 12), "Truncated XWB header")
    if header[:4] == b"DNBW":
        raise UnsupportedFormat("Big-endian Xbox 360 XWB banks are unsupported")
    if header[:4] != b"WBND":
        raise UnsupportedFormat("Not a Microsoft XACT wave bank")
    tool = struct.unpack_from("<I", header, 4)[0]
    if not 35 <= tool <= 46:
        raise UnsupportedFormat(f"Unsupported XWB tool version {tool}")
    table_offset = 12 if tool >= 42 else 8
    if tool >= 42:
        if len(header) < 12:
            raise MalformedFormat("Truncated XWB version header")
        header_version = struct.unpack_from("<I", header, 8)[0]
        if header_version not in (42, 43, 44):
            raise UnsupportedFormat(f"Unsupported XWB header version {header_version}")

    raw_table = exact(table_offset, SEGMENT_COUNT * 8, "Truncated XWB segment table")
    segments = tuple(
        struct.unpack_from("<II", raw_table, index * 8)
        for index in range(SEGMENT_COUNT)
    )
    bank_offset, bank_length = segments[0]
    if bank_length < BANK_DATA_SIZE:
        raise MalformedFormat("Truncated XWB bank data")
    bank = exact(bank_offset, BANK_DATA_SIZE, "Truncated XWB bank data")
    flags, count = struct.unpack_from("<II", bank)
    if count > MAX_BANK_SOUNDS:
        raise UnsupportedFormat("XWB entry count exceeds supported limit")
    meta_size = struct.unpack_from("<I", bank, 72)[0]
    compact_format = struct.unpack_from("<I", bank, 84)[0]
    alignment = struct.unpack_from("<I", bank, 80)[0]
    compact = bool(flags & 0x00020000)
    expected_size = 4 if compact else 24
    if meta_size != expected_size:
        raise UnsupportedFormat(f"Unsupported XWB entry element size {meta_size}")
    if compact and not alignment:
        raise MalformedFormat("Compact XWB bank has zero alignment")

    meta_offset, meta_length = segments[1]
    physical_meta = max(0, size - meta_offset)
    available_count = min(count, meta_length // meta_size, physical_meta // meta_size)
    raw_entries = (
        exact(
            meta_offset,
            available_count * meta_size,
            "XWB entry table is truncated",
        )
        if available_count
        else b""
    )
    wave_offset, wave_length = segments[4]
    entries: list[WaveEntry] = []
    for index in range(available_count):
        check()
        if compact:
            packed = struct.unpack_from("<I", raw_entries, index * 4)[0]
            offset = (packed & 0x1FFFFF) * alignment
            deviation = packed >> 21
            if index + 1 < count:
                if index + 1 >= available_count:
                    length = -1
                else:
                    next_packed = struct.unpack_from(
                        "<I", raw_entries, (index + 1) * 4
                    )[0]
                    end = (next_packed & 0x1FFFFF) * alignment
                    length = end - offset - deviation
            else:
                length = wave_length - offset - deviation
            duration, fmt = 0, compact_format
        else:
            duration_flags, fmt, offset, length, _loop_start, _loop_length = (
                struct.unpack_from("<IIIIII", raw_entries, index * 24)
            )
            duration = duration_flags >> 4
        entries.append(WaveEntry(index, duration, fmt, offset, length, compact))

    seek_values: list[int | None] = [None] * count
    seek_offset, seek_length = segments[2]
    physical_seek = max(0, size - seek_offset)
    if tool >= 42 and seek_length >= count * 4 and physical_seek >= count * 4:
        offsets = exact(seek_offset, count * 4, "XWB seek table is truncated")
        base = count * 4
        for index in range(count):
            check()
            relative = struct.unpack_from("<I", offsets, index * 4)[0]
            if (
                relative == 0xFFFFFFFF
                or relative > seek_length - base - 4
                or relative > physical_seek - base - 4
            ):
                continue
            at = base + relative
            n = struct.unpack_from(
                "<I", exact(seek_offset + at, 4, "Invalid XWB seek table")
            )[0]
            if (
                n == 0
                or n > (seek_length - at - 4) // 4
                or n > (physical_seek - at - 4) // 4
            ):
                continue
            last_value = exact(
                seek_offset + at + 4 + (n - 1) * 4,
                4,
                "Invalid XWB seek table",
            )
            seek_values[index] = struct.unpack_from("<I", last_value)[0]
    return WaveBank(
        tool,
        wave_offset,
        wave_length,
        count,
        tuple(entries),
        tuple(seek_values),
    )
