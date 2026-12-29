"""Bounded reader for generic FBQ archives."""

from __future__ import annotations

import struct
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from typing import BinaryIO

import lz4.block  # type: ignore[import-untyped]

from muteinous.plugins.video_games.formats.containers.zip_archive import (
    MAX_NAME_LENGTH,
    unsafe_name,
)
from muteinous.plugins.video_games.formats.errors import (
    MalformedFormat,
    ReadCancelled,
    UnsupportedFormat,
)

HEAD_SIZE = 64
MAX_ENTRIES = 200_000
MAX_INDEX_SIZE = 64 * 1024 * 1024
CHUNK = 64 * 1024


@dataclass(frozen=True, slots=True)
class FBQEntry:
    name: str
    flag: int
    uncompressed_size: int
    stored_size: int
    offset: int


@dataclass(frozen=True, slots=True)
class FBQDirectory:
    version: int
    entries: tuple[FBQEntry, ...]
    problems: tuple[tuple[str, Exception], ...]


def matches_head(head: bytes) -> bool:
    if len(head) < 14:
        return False
    version, count, index_size = struct.unpack_from("<III", head)
    if (
        version not in (2, 3)
        or not 1 <= count <= MAX_ENTRIES
        or not count * 19 <= index_size <= MAX_INDEX_SIZE
    ):
        return False
    name = head[12:].split(b"\0", 1)[0]
    return bool(name) and all(byte >= 0x20 and byte != 0x7F for byte in name)


def _read(stream: BinaryIO, count: int) -> bytes:
    data = stream.read(count)
    if len(data) != count:
        raise MalformedFormat("Truncated FBQ archive")
    return data


def read_fbq(
    stream: BinaryIO, size: int, *, cancelled: Callable[[], bool] | None = None
) -> FBQDirectory:
    if size < 12:
        raise MalformedFormat("Truncated FBQ header")
    stream.seek(0)
    version, count, index_size = struct.unpack("<III", _read(stream, 12))
    if version not in (2, 3):
        raise UnsupportedFormat("Unsupported FBQ version")
    if count > MAX_ENTRIES or index_size > MAX_INDEX_SIZE:
        raise UnsupportedFormat("FBQ index exceeds supported size limit")
    if 12 + index_size > size or count * 19 > index_size:
        raise MalformedFormat("Invalid FBQ index size")
    index = _read(stream, index_size)
    raw_entries: list[tuple[str, int, int, int, int, bool]] = []
    position = 0
    for _ in range(count):
        if cancelled is not None and cancelled():
            raise ReadCancelled("FBQ read cancelled")
        end = index.find(b"\0", position)
        if end < 0 or end + 18 > len(index):
            raise MalformedFormat("Truncated FBQ index record")
        raw_name = index[position:end]
        offset, flag, uncompressed, stored, _checksum = struct.unpack_from(
            "<IBIII", index, end + 1
        )
        try:
            name = raw_name.decode("utf-8")
        except UnicodeDecodeError:
            name = raw_name.decode("utf-8", errors="replace")
            raw_entries.append((name, flag, uncompressed, stored, offset, False))
            position = end + 18
            continue
        raw_entries.append((name, flag, uncompressed, stored, offset, True))
        position = end + 18
    if position != len(index):
        raise MalformedFormat("Trailing bytes in FBQ index")
    total_stored = 0
    for _, _, _, stored, offset, _ in raw_entries:
        if offset != total_stored:
            raise MalformedFormat("FBQ entries are not contiguous")
        total_stored += stored
    if 12 + index_size + total_stored != size:
        raise MalformedFormat("FBQ data does not end at archive boundary")

    counts = Counter(name for name, *_rest, valid in raw_entries if valid)
    entries: list[FBQEntry] = []
    problems: list[tuple[str, Exception]] = []
    for name, flag, uncompressed, stored, relative, valid in raw_entries:
        entry = FBQEntry(name, flag, uncompressed, stored, 12 + index_size + relative)
        if not valid:
            problems.append((name, UnsupportedFormat("FBQ name is not UTF-8")))
            continue
        error: Exception | None = None
        if len(name) > MAX_NAME_LENGTH:
            error = MalformedFormat(
                f"FBQ name exceeds the {MAX_NAME_LENGTH}-character limit"
            )
        elif unsafe_name(name):
            error = MalformedFormat("Unsafe FBQ name")
        elif counts[name] > 1:
            error = MalformedFormat("Duplicate FBQ name")
        elif (version == 2 and flag not in (0, 1)) or (
            version == 3 and flag not in (0, 1, 2)
        ):
            error = UnsupportedFormat("Unsupported FBQ compression flag")
        elif flag == 1 and uncompressed != stored:
            error = MalformedFormat("FBQ stored size mismatch")
        elif flag != 1 and (not uncompressed or not stored):
            error = MalformedFormat("Invalid empty FBQ compressed entry")
        elif flag != 1 and (
            uncompressed
            > stored * (88 if version == 2 else 255) + (0 if version == 2 else 16)
        ):
            error = MalformedFormat("FBQ decoded size exceeds supported bound")
        if error is not None:
            problems.append((name, error))
        else:
            entries.append(entry)
    return FBQDirectory(version, tuple(entries), tuple(problems))


def _decode_lzf(
    raw: bytes,
    expected: int,
    cancelled: Callable[[], bool] | None,
    *,
    exact: bool = True,
) -> bytes:
    output = bytearray()
    position = 0
    while position < len(raw) and (exact or len(output) < expected):
        if cancelled is not None and cancelled():
            raise ReadCancelled("FBQ read cancelled")
        control = raw[position]
        position += 1
        if control < 32:
            length = control + 1
            if position + length > len(raw) or (
                exact and len(output) + length > expected
            ):
                raise MalformedFormat("Invalid FBQ LZF literal")
            output.extend(
                raw[position : position + min(length, expected - len(output))]
            )
            position += length
        else:
            length = control >> 5
            if length == 7:
                if position >= len(raw):
                    raise MalformedFormat("Truncated FBQ LZF length")
                length += raw[position]
                position += 1
            if position >= len(raw):
                raise MalformedFormat("Truncated FBQ LZF distance")
            distance = ((control & 31) << 8 | raw[position]) + 1
            position += 1
            length += 2
            if distance > len(output) or (exact and len(output) + length > expected):
                raise MalformedFormat("Invalid FBQ LZF back-reference")
            for _ in range(min(length, expected - len(output))):
                output.append(output[-distance])
    if exact and len(output) != expected:
        raise MalformedFormat("FBQ LZF decoded size mismatch")
    if exact and position != len(raw):
        raise MalformedFormat("Trailing input in FBQ LZF block")
    return bytes(output)


def _decode(
    directory: FBQDirectory,
    entry: FBQEntry,
    raw: bytes,
    cancelled: Callable[[], bool] | None,
) -> bytes:
    if entry.flag == 0 and directory.version == 2:
        return _decode_lzf(raw, entry.uncompressed_size, cancelled)
    try:
        result = lz4.block.decompress(raw, uncompressed_size=entry.uncompressed_size)
    except Exception as error:
        raise MalformedFormat("Invalid FBQ LZ4 block") from error
    if len(result) != entry.uncompressed_size:
        raise MalformedFormat("FBQ decoded size mismatch")
    return bytes(result)


def read_head(
    stream: BinaryIO,
    directory: FBQDirectory,
    entry: FBQEntry,
    count: int,
    *,
    max_compressed_bytes: int,
    cancelled: Callable[[], bool] | None = None,
) -> bytes:
    wanted = min(count, entry.uncompressed_size)
    if (
        entry.flag != 1
        and max(entry.stored_size, entry.uncompressed_size) > max_compressed_bytes
    ):
        raise UnsupportedFormat("FBQ compressed entry exceeds supported limit")
    if entry.flag == 1:
        stream.seek(entry.offset)
        return _read(stream, wanted)
    stream.seek(entry.offset)
    amount = (
        entry.stored_size
        if directory.version == 3
        else min(entry.stored_size, 2 * wanted + 264)
    )
    raw = _read(stream, amount)
    if directory.version == 2:
        return _decode_lzf(raw, wanted, cancelled, exact=False)
    decoded = _decode(directory, entry, raw, cancelled)
    return decoded[:wanted]


def copy_entry(
    stream: BinaryIO,
    directory: FBQDirectory,
    entry: FBQEntry,
    write: Callable[[bytes], object],
    *,
    max_compressed_bytes: int,
    cancelled: Callable[[], bool] | None = None,
) -> None:
    def check() -> None:
        if cancelled is not None and cancelled():
            raise ReadCancelled("FBQ read cancelled")

    check()
    if entry.flag == 1:
        stream.seek(entry.offset)
        remaining = entry.stored_size
        while remaining:
            check()
            block = _read(stream, min(CHUNK, remaining))
            remaining -= len(block)
            write(block)
        return
    if max(entry.stored_size, entry.uncompressed_size) > max_compressed_bytes:
        raise UnsupportedFormat("FBQ compressed entry exceeds supported limit")
    stream.seek(entry.offset)
    raw = _read(stream, entry.stored_size)
    decoded = _decode(directory, entry, raw, cancelled)
    if len(decoded) != entry.uncompressed_size:
        raise MalformedFormat("FBQ decoded size mismatch")
    for start in range(0, len(decoded), CHUNK):
        check()
        write(decoded[start : start + CHUNK])
