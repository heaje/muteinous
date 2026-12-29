"""Small bounded parser for cooked Unreal Engine 5 package metadata."""

from __future__ import annotations

import struct
from dataclasses import dataclass
from typing import cast

from muteinous.plugins.video_games.formats.errors import (
    MalformedFormat,
    ReadCancelled,
    UnsupportedFormat,
)

# CityHash64 of "/script/engine/soundwave" encoded as UTF-16LE (top bits 01).
SOUNDWAVE_CLASS = 0x44F26264628E498D
NAME_HASH_VERSION = 0xC1640000
MAX_PACKAGE_BYTES = 1024 * 1024


@dataclass(frozen=True, slots=True)
class BulkEntry:
    offset: int
    size: int
    flags: int


@dataclass(frozen=True, slots=True)
class CookedPackage:
    names: tuple[str, ...]
    exports: tuple[tuple[int, int, int], ...]
    header_size: int
    cooked_header_size: int
    layout: int
    bulk: tuple[BulkEntry, ...]


@dataclass(frozen=True, slots=True)
class CookedAudio:
    inline: bytes
    bulk_size: int
    bulk_offsets: tuple[tuple[int, int], ...]


def _check(cancelled: object) -> None:
    if callable(cancelled) and cancelled():
        raise ReadCancelled("Cooked package read cancelled")


def _u32(data: bytes, pos: int) -> int:
    if pos < 0 or pos + 4 > len(data):
        raise MalformedFormat("truncated cooked package")
    return cast(int, struct.unpack_from("<I", data, pos)[0])


def _i32(data: bytes, pos: int) -> int:
    if pos < 0 or pos + 4 > len(data):
        raise MalformedFormat("truncated cooked package")
    return cast(int, struct.unpack_from("<i", data, pos)[0])


def _parse_names(
    data: bytes, start: int, cancelled: object
) -> tuple[tuple[str, ...], int]:
    count, total = _u32(data, start), _u32(data, start + 4)
    if count > 1_000_000 or total > len(data):
        raise MalformedFormat("invalid cooked package name map")
    if (
        start + 16 > len(data)
        or struct.unpack_from("<Q", data, start + 8)[0] != NAME_HASH_VERSION
    ):
        raise MalformedFormat("invalid cooked package name map")
    pos = start + 16
    hash_bytes = count * 8
    if hash_bytes > len(data) - pos:
        raise MalformedFormat("truncated cooked package name hashes")
    pos += hash_bytes
    if count * 2 > len(data) - pos:
        raise MalformedFormat("truncated cooked package name headers")
    headers = data[pos : pos + count * 2]
    pos += count * 2
    strings = data[pos : pos + total]
    if len(strings) != total:
        raise MalformedFormat("truncated cooked package names")
    names: list[str] = []
    at = 0
    for index in range(count):
        _check(cancelled)
        first, second = headers[index * 2 : index * 2 + 2]
        length = ((first & 0x7F) << 8) | second
        width = 2 if first & 0x80 else 1
        if width == 2 and at & 1:
            at += 1
        byte_length = length * width
        if byte_length > len(strings) - at:
            raise MalformedFormat("truncated cooked package name")
        try:
            name = strings[at : at + byte_length].decode(
                "utf-16-le" if width == 2 else "latin-1"
            )
        except UnicodeError as error:
            raise MalformedFormat("invalid cooked package name") from error
        names.append(name)
        at += byte_length
    if at != len(strings):
        # Name-map trailing alignment bytes are not valid string content.
        if any(strings[at:]):
            raise MalformedFormat("inconsistent cooked package name map")
    return tuple(names), pos + total


def parse_package(data: bytes, *, cancelled: object = None) -> CookedPackage | None:
    """Parse supported package structures; return None before SoundWave recognition."""
    try:
        if len(data) < 44 or _u32(data, 0) != 0:
            return None
        header_size = _u32(data, 4)
        cooked_header_size = _u32(data, 20)
        imported, _imports, export_map, bundle = (
            _i32(data, 24),
            _i32(data, 28),
            _i32(data, 32),
            _i32(data, 36),
        )
        if (
            header_size > len(data)
            or imported < 0
            or export_map < imported
            or bundle < export_map
            or bundle > len(data)
            or header_size < 44
        ):
            return None
        layout = None
        for candidate in (44, 52):
            if candidate > len(data):
                continue
            try:
                _parse_names(data, candidate, cancelled)
            except MalformedFormat:
                continue
            layout = candidate
            break
        if layout is None:
            return None
        names, names_end = _parse_names(data, layout, cancelled)
        bulk: list[BulkEntry] = []
        if layout == 52:
            pos = names_end
            map_starts = [pos]
            if pos + 8 <= imported:
                pad = struct.unpack_from("<Q", data, pos)[0]
                if pad <= imported - pos - 16:
                    map_starts.append(pos + 8 + pad)
            valid_maps = [
                map_start
                for map_start in map_starts
                if map_start + 8 <= imported
                and (
                    lambda length: (
                        length % 32 == 0 and map_start + 8 + length == imported
                    )
                )(struct.unpack_from("<Q", data, map_start)[0])
            ]
            if len(valid_maps) != 1:
                return None
            map_start = valid_maps[0]
            bulk_bytes = struct.unpack_from("<Q", data, map_start)[0]
            entry_pos = map_start + 8
            for _ in range(bulk_bytes // 32):
                _check(cancelled)
                offset, duplicate, size, flags, _pad = struct.unpack_from(
                    "<qqqII", data, entry_pos
                )
                if offset < 0 or size < 0:
                    return None
                bulk.append(BulkEntry(offset, size, flags))
                entry_pos += 32
            if entry_pos != imported:
                return None
        elif names_end != imported:
            return None
        if export_map > bundle or (bundle - export_map) % 72:
            return None
        exports: list[tuple[int, int, int]] = []
        for pos in range(export_map, bundle, 72):
            _check(cancelled)
            offset, size = struct.unpack_from("<QQ", data, pos)
            class_index = struct.unpack_from("<Q", data, pos + 32)[0]
            exports.append((offset, size, class_index))
        if not any(item[2] == SOUNDWAVE_CLASS for item in exports):
            return None
        return CookedPackage(
            names, tuple(exports), header_size, cooked_header_size, layout, tuple(bulk)
        )
    except MalformedFormat, struct.error, OverflowError:
        return None


def parse_soundwave(
    data: bytes,
    package: CookedPackage,
    *,
    cancelled: object = None,
) -> CookedAudio:
    exports = [item for item in package.exports if item[2] == SOUNDWAVE_CLASS]
    if len(exports) != 1:
        raise UnsupportedFormat("multiple SoundWave exports are unsupported")
    offset, size, _class = exports[0]
    relative = offset if package.layout == 52 else offset - package.cooked_header_size
    start = package.header_size + relative
    if relative < 0 or size > len(data) - max(0, start):
        raise MalformedFormat("SoundWave export lies outside cooked package")
    end = start + size
    body = data[start:end]
    binka_index = next(
        (i for i, name in enumerate(package.names) if name == "BINKA"), None
    )
    if binka_index is None:
        raise UnsupportedFormat("cooked SoundWave codec is not BINKA")
    marker = struct.pack("<II", binka_index, 0)
    candidates: list[CookedAudio] = []
    at = body.find(marker, 4)
    while at != -1:
        _check(cancelled)
        chunks = _i32(body, at - 4)
        if 0 < chunks <= 1_000_000:
            try:
                parsed_records = _parse_records(
                    body, at + 8, chunks, package, cancelled
                )
            except MalformedFormat, struct.error, UnsupportedFormat:
                pass
            else:
                if parsed_records[0] == len(body):
                    candidates.append(parsed_records[1])
        at = body.find(marker, at + 1)
    if len(candidates) != 1:
        raise MalformedFormat(
            "cooked audio record is corrupt or uses an unsupported layout"
        )
    audio_record = candidates[0]
    if len(audio_record.inline) < 28 or audio_record.inline[:4] != b"ABEU":
        raise MalformedFormat("invalid Bink Audio stream header")
    version, channels, reserved = struct.unpack_from("<BBH", audio_record.inline, 4)
    _rate, samples = struct.unpack_from("<II", audio_record.inline, 8)
    max_packet, flags, total_size, seek_count, frames_per_entry = struct.unpack_from(
        "<HHIHH", audio_record.inline, 16
    )
    if version != 1 or flags != 1 or reserved:
        raise UnsupportedFormat("unsupported Bink Audio header version or flags")
    if channels not in (1, 2):
        raise UnsupportedFormat("Bink Audio supports mono or stereo only")
    if (
        not _rate
        or _rate >= 1 << 31
        or not samples
        or not max_packet
        or total_size < 28 + seek_count * 2
    ):
        raise MalformedFormat("invalid Bink Audio stream header values")
    if seek_count and not frames_per_entry:
        raise MalformedFormat("invalid Bink Audio seek table")
    return audio_record


def _parse_records(
    body: bytes,
    pos: int,
    chunks: int,
    package: CookedPackage,
    cancelled: object,
) -> tuple[int, CookedAudio]:
    inline = b""
    offsets: list[tuple[int, int]] = []
    expected_bulk = 0
    for index in range(chunks):
        _check(cancelled)
        if package.layout == 44:
            cooked, bulk_flags, count, stored, offset = struct.unpack_from(
                "<iII Iq", body, pos
            )
            pos += 24
            if cooked != 1:
                raise MalformedFormat(
                    "cooked audio record is corrupt or uses an unsupported layout"
                )
            inline_chunk = bool(bulk_flags & 0x40)
            if inline_chunk != (index == 0):
                raise MalformedFormat(
                    "cooked audio record is corrupt or uses an unsupported layout"
                )
            if count < 0 or (inline_chunk and stored > len(body) - pos):
                raise MalformedFormat("invalid cooked audio record size")
            if inline_chunk:
                payload = body[pos : pos + stored]
                inline = payload
                pos += stored
            else:
                offsets.append((offset, stored))
                expected_bulk += stored
            data_size, audio_size = struct.unpack_from("<ii", body, pos)
            pos += 8
            if count != stored or data_size != stored or audio_size != stored:
                raise MalformedFormat("inconsistent cooked audio record size")
        else:
            flags, bulk_index = struct.unpack_from("<Ii", body, pos)
            pos += 8
            if flags & ~7 or not flags & 1:
                raise MalformedFormat(
                    "cooked audio record is corrupt or uses an unsupported layout"
                )
            if bulk_index < 0 or bulk_index >= len(package.bulk):
                raise MalformedFormat("cooked audio bulk index is out of range")
            entry = package.bulk[bulk_index]
            stored = entry.size
            inline_chunk = bool(entry.flags & 0x40)
            if inline_chunk != (index == 0):
                raise MalformedFormat(
                    "cooked audio record is corrupt or uses an unsupported layout"
                )
            if inline_chunk:
                if stored > len(body) - pos:
                    raise MalformedFormat("truncated inline cooked audio")
                inline = body[pos : pos + stored]
                pos += stored
            else:
                offsets.append((entry.offset, stored))
                expected_bulk += stored
            data_size, audio_size = struct.unpack_from("<ii", body, pos)
            pos += 8
            if data_size != stored or audio_size != stored:
                raise MalformedFormat("inconsistent cooked audio record size")
            if flags & 2:
                pos += 4
    return pos, CookedAudio(inline, expected_bulk, tuple(offsets))
