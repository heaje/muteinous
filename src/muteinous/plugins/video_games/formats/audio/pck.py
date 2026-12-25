"""Bounded reader for Wwise AKPK package indexes."""

from __future__ import annotations

import struct
from dataclasses import dataclass
from typing import BinaryIO, Callable

from ..errors import MalformedFormat, ReadCancelled, UnsupportedFormat

_PREFIX_SIZE = 28
_MAX_HEADER_SIZE = 32 * 1024 * 1024
_MAX_LANGUAGES = 4096
_MAX_ENTRIES = 500_000


@dataclass(frozen=True, slots=True)
class PackageEntry:
    kind: str
    language: str
    file_id: int
    offset: int
    size: int


def _check_cancelled(cancelled: Callable[[], bool] | None) -> None:
    if cancelled is not None and cancelled():
        raise ReadCancelled("package read cancelled")


def _read_at(
    stream: BinaryIO, offset: int, count: int, cancelled: Callable[[], bool] | None
) -> bytes:
    _check_cancelled(cancelled)
    try:
        stream.seek(offset)
        data = stream.read(count)
    except (OSError, ValueError) as exc:
        raise MalformedFormat("package index could not be read") from exc
    _check_cancelled(cancelled)
    if len(data) != count:
        raise MalformedFormat("truncated package index")
    return data


def _language_name(raw: bytes) -> str:
    if len(raw) >= 2 and raw[1] == 0:
        end = next(
            (i for i in range(0, len(raw) - 1, 2) if raw[i : i + 2] == b"\0\0"),
            -1,
        )
        if end < 0:
            raise MalformedFormat("unterminated language name")
        try:
            name = raw[:end].decode("utf-16-le", errors="strict")
        except UnicodeDecodeError as exc:
            raise MalformedFormat("invalid language name") from exc
    else:
        end = raw.find(b"\0")
        if end < 0:
            raise MalformedFormat("unterminated language name")
        try:
            name = raw[:end].decode("ascii", errors="strict")
        except UnicodeDecodeError as exc:
            raise MalformedFormat("invalid language name") from exc
    if (
        not 1 <= len(name) <= 64
        or ":" in name
        or not all(character.isprintable() for character in name)
    ):
        raise MalformedFormat("invalid language name")
    return name


def read_package(
    stream: BinaryIO,
    size: int,
    *,
    cancelled: Callable[[], bool] | None = None,
) -> tuple[PackageEntry, ...]:
    """Return package entries without reading any media payload."""
    _check_cancelled(cancelled)
    magic_size = min(max(size, 0), 4)
    magic = _read_at(stream, 0, magic_size, cancelled)
    if magic != b"AKPK":
        raise UnsupportedFormat("not an AKPK package")
    if size < _PREFIX_SIZE:
        raise MalformedFormat("truncated package header")
    prefix = _read_at(stream, 0, _PREFIX_SIZE, cancelled)
    header_size, version, language_size, bank_size, stream_size, external_size = (
        struct.unpack_from("<6I", prefix, 4)
    )
    if version != 1:
        raise UnsupportedFormat("unsupported AKPK version")
    header_end = 8 + header_size
    if (
        header_size < 20
        or header_end > size
        or language_size > header_size
        or 28 + language_size > header_end
    ):
        raise MalformedFormat("invalid package header size")
    tables_total = language_size + bank_size + stream_size + external_size
    if 20 + tables_total != header_size:
        raise MalformedFormat("package section sizes do not match header")
    if header_size > _MAX_HEADER_SIZE:
        raise UnsupportedFormat("package header exceeds supported size limit")

    language_map = _read_at(stream, 28, language_size, cancelled)
    if len(language_map) < 4:
        raise MalformedFormat("truncated language map")
    language_count = struct.unpack_from("<I", language_map)[0]
    if 4 + language_count * 8 > len(language_map):
        raise MalformedFormat("invalid language count")
    if language_count > _MAX_LANGUAGES:
        raise UnsupportedFormat("language count exceeds supported size limit")
    strings_start = 4 + language_count * 8
    languages: dict[int, str] = {}
    language_names: set[str] = set()
    for index in range(language_count):
        _check_cancelled(cancelled)
        string_offset, language_id = struct.unpack_from(
            "<II", language_map, 4 + index * 8
        )
        if (
            string_offset < strings_start
            or string_offset >= len(language_map)
            or language_id in languages
        ):
            raise MalformedFormat("invalid language map entry")
        name = _language_name(language_map[string_offset:])
        if name in language_names:
            raise MalformedFormat("duplicate language name")
        languages[language_id] = name
        language_names.add(name)

    entries: list[PackageEntry] = []
    identities: set[tuple[str, str, int]] = set()
    table_offset = 28 + language_size
    total_entries = 0
    for kind, section_size, record_size in (
        ("bank", bank_size, 20),
        ("stream", stream_size, 20),
        ("external", external_size, 24),
    ):
        if section_size < 4:
            raise MalformedFormat("invalid package table size")
        table = _read_at(stream, table_offset, section_size, cancelled)
        count = struct.unpack_from("<I", table)[0]
        if 4 + count * record_size != section_size:
            raise MalformedFormat("invalid package table count")
        total_entries += count
        if total_entries > _MAX_ENTRIES:
            raise UnsupportedFormat("entry count exceeds supported size limit")
        for index in range(count):
            _check_cancelled(cancelled)
            raw = table[4 + index * record_size : 4 + (index + 1) * record_size]
            if kind == "external":
                low, high, block_size, entry_size, start_block, language_id = (
                    struct.unpack("<6I", raw)
                )
                file_id = low | (high << 32)
            else:
                file_id, block_size, entry_size, start_block, language_id = (
                    struct.unpack("<5I", raw)
                )
            if language_id not in languages:
                raise MalformedFormat("unknown package language id")
            if entry_size:
                if block_size < 1:
                    raise MalformedFormat("invalid package block size")
                offset = start_block * block_size
                if (
                    offset < header_end
                    or offset > size
                    or (kind == "bank" and entry_size > size - offset)
                ):
                    raise MalformedFormat("package entry is outside the file")
                identity = (kind, languages[language_id], file_id)
                if identity in identities:
                    raise MalformedFormat("duplicate package entry identity")
                identities.add(identity)
                entries.append(
                    PackageEntry(
                        kind, languages[language_id], file_id, offset, entry_size
                    )
                )
        table_offset += section_size
    if table_offset != header_end:
        raise MalformedFormat("package tables do not end at header boundary")
    return tuple(entries)
