"""Bounded, read-only indexing and access for ZIP archive entries."""

from __future__ import annotations

import struct
import zipfile
import zlib
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from typing import BinaryIO

from muteinous.plugins.video_games.formats.errors import (
    MalformedFormat,
    ReadCancelled,
    UnsupportedFormat,
)

MAX_DIRECTORY_BYTES = 32 * 1024 * 1024
MAX_ENTRIES = 200_000
MAX_NAME_LENGTH = 1024
_CHUNK_SIZE = 64 * 1024
_LOCAL_HEADER = struct.Struct("<4s2B4HL2L2H")


@dataclass(frozen=True, slots=True)
class ZipEntry:
    """A central-directory entry and its bounded local-record range."""

    name: str
    offset: int
    size: int
    data_offset: int
    compressed_size: int
    file_size: int
    method: int
    crc: int


@dataclass(frozen=True, slots=True)
class ZipProblem:
    """An entry omitted from an otherwise readable archive index."""

    name: str
    error: Exception


@dataclass(frozen=True, slots=True)
class ZipDirectory:
    """Usable entries and isolated entry-level problems."""

    entries: tuple[ZipEntry, ...]
    problems: tuple[ZipProblem, ...]


def _check_cancelled(cancelled: Callable[[], bool] | None) -> None:
    if cancelled is not None and cancelled():
        raise ReadCancelled("ZIP read cancelled")


class _DirectoryStream:
    """ZipFile adapter limiting individual reads and observing cancellation."""

    def __init__(self, source: BinaryIO, cancelled: Callable[[], bool] | None) -> None:
        self.source = source
        self.cancelled = cancelled

    def seek(self, offset: int, whence: int = 0) -> int:
        _check_cancelled(self.cancelled)
        if whence == 0:
            target = offset
        elif whence == 1:
            target = self.source.tell() + offset
        elif whence == 2:
            self.source.seek(0, 2)
            target = self.source.tell() + offset
        else:
            raise ValueError("invalid seek mode")
        if target < 0:
            raise OSError("negative seek")
        return self.source.seek(target, 0)

    def tell(self) -> int:
        return self.source.tell()

    def read(self, count: int = -1) -> bytes:
        _check_cancelled(self.cancelled)
        if count < 0:
            position = self.source.tell()
            self.source.seek(0, 2)
            count = max(0, self.source.tell() - position)
            self.source.seek(position)
        if count > MAX_DIRECTORY_BYTES:
            raise UnsupportedFormat("ZIP directory read exceeds supported size limit")
        result = self.source.read(count)
        _check_cancelled(self.cancelled)
        return result


def _read_at(
    stream: BinaryIO,
    offset: int,
    count: int,
    cancelled: Callable[[], bool] | None,
) -> bytes:
    _check_cancelled(cancelled)
    stream.seek(offset)
    data = stream.read(count)
    _check_cancelled(cancelled)
    if len(data) != count:
        raise MalformedFormat("truncated ZIP local record")
    return data


def _unsafe_name(name: str) -> bool:
    components = name.replace("\\", "/").split("/")
    return (
        not name
        or len(name) > MAX_NAME_LENGTH
        or name.startswith(("/", "\\"))
        or (len(name) >= 2 and name[1] == ":")
        or ".." in components
        or any(ord(character) < 32 or ord(character) == 127 for character in name)
    )


def read_directory(
    stream: BinaryIO,
    size: int,
    *,
    cancelled: Callable[[], bool] | None = None,
) -> ZipDirectory:
    """Index ZIP entries without reading or decompressing their payloads."""
    if size < 0:
        raise MalformedFormat("negative ZIP size")
    _check_cancelled(cancelled)
    try:
        archive = zipfile.ZipFile(_DirectoryStream(stream, cancelled))
        infos = archive.infolist()
        if len(infos) > MAX_ENTRIES:
            raise UnsupportedFormat("ZIP entry count exceeds supported size limit")
        start_dir = archive.start_dir
        candidates: list[tuple[zipfile.ZipInfo, ZipEntry]] = []
        problems: list[ZipProblem] = []
        name_counts: dict[str, int] = {}
        for info in infos:
            if not info.orig_filename.endswith("/"):
                name_counts[info.orig_filename] = (
                    name_counts.get(info.orig_filename, 0) + 1
                )
        duplicate_names = {name for name, count in name_counts.items() if count > 1}
        problems.extend(
            ZipProblem(name[:MAX_NAME_LENGTH], MalformedFormat("duplicate ZIP name"))
            for name in duplicate_names
        )
        for info in sorted(infos, key=lambda item: item.header_offset):
            _check_cancelled(cancelled)
            name = info.orig_filename
            if name.endswith("/"):
                continue
            if name in duplicate_names:
                continue
            if _unsafe_name(name):
                problems.append(
                    ZipProblem(
                        name[:MAX_NAME_LENGTH], MalformedFormat("unsafe ZIP name")
                    )
                )
                continue
            try:
                if not 0 <= info.header_offset < start_dir:
                    raise MalformedFormat("ZIP local header offset is outside archive")
                header = _read_at(stream, info.header_offset, 30, cancelled)
                values = _LOCAL_HEADER.unpack(header)
                signature, flags, method = values[0], values[3], values[4]
                name_length, extra_length = values[-2:]
                if signature != b"PK\x03\x04":
                    raise MalformedFormat("invalid ZIP local header signature")
                raw_name = _read_at(
                    stream, info.header_offset + 30, name_length, cancelled
                )
                try:
                    local_name = raw_name.decode("utf-8" if flags & 0x800 else "cp437")
                except UnicodeDecodeError as error:
                    raise MalformedFormat("invalid ZIP local name encoding") from error
                if local_name != name or method != info.compress_type:
                    raise MalformedFormat("ZIP local header disagrees with directory")
                data_offset = 30 + name_length + extra_length
                record_size = data_offset + info.compress_size
                if info.header_offset + record_size > start_dir:
                    raise MalformedFormat("ZIP entry data overlaps central directory")
                flags |= info.flag_bits
                if flags & (1 | 0x40):
                    raise UnsupportedFormat("encrypted ZIP entries are unsupported")
                if flags & 0x20:
                    raise UnsupportedFormat("patched ZIP data is unsupported")
                if method not in (0, 8):
                    raise UnsupportedFormat(
                        f"unsupported ZIP compression method {method}"
                    )
                if method == 0 and info.compress_size != info.file_size:
                    raise MalformedFormat("stored ZIP entry sizes differ")
                entry = ZipEntry(
                    name,
                    info.header_offset,
                    record_size,
                    data_offset,
                    info.compress_size,
                    info.file_size,
                    method,
                    info.CRC,
                )
                candidates.append((info, entry))
            except (MalformedFormat, UnsupportedFormat) as error:
                problems.append(ZipProblem(name[:MAX_NAME_LENGTH], error))

        ranges = sorted(
            (entry.offset, entry.offset + entry.size) for _, entry in candidates
        )
        if any(left[1] > right[0] for left, right in zip(ranges, ranges[1:])):
            raise MalformedFormat("overlapping ZIP local records")
        return ZipDirectory(tuple(entry for _, entry in candidates), tuple(problems))
    except MalformedFormat, UnsupportedFormat, ReadCancelled, OSError:
        raise
    except NotImplementedError as exc:
        raise UnsupportedFormat("unsupported ZIP feature") from exc
    except (
        zipfile.BadZipFile,
        struct.error,
        UnicodeDecodeError,
        OverflowError,
        ValueError,
    ) as exc:
        raise MalformedFormat("invalid ZIP archive") from exc


def _raw_chunks(
    stream: BinaryIO,
    entry: ZipEntry,
    cancelled: Callable[[], bool] | None,
    read_size: int = _CHUNK_SIZE,
) -> Iterator[bytes]:
    remaining = entry.size
    while remaining:
        _check_cancelled(cancelled)
        count = min(remaining, read_size)
        data = stream.read(count)
        if not data:
            raise MalformedFormat("truncated ZIP entry")
        remaining -= len(data)
        yield data


def _entry_parts(
    stream: BinaryIO,
    entry: ZipEntry,
    cancelled: Callable[[], bool] | None,
    read_size: int,
) -> Iterator[bytes]:
    _check_cancelled(cancelled)
    stream.seek(entry.offset)
    header_remaining = entry.data_offset
    crc = 0
    output_size = 0
    inflater = zlib.decompressobj(-15) if entry.method == 8 else None
    for raw in _raw_chunks(stream, entry, cancelled, read_size):
        if header_remaining:
            header_part = raw[:header_remaining]
            header_remaining -= len(header_part)
            raw = raw[len(header_part) :]
            if not raw:
                continue
        if entry.method == 0:
            result = raw
            crc = zlib.crc32(result, crc)
            output_size += len(result)
            if output_size > entry.file_size:
                raise MalformedFormat("ZIP output exceeds declared size")
            yield result
        else:
            assert inflater is not None
            pending = raw
            drain = True
            while pending or drain:
                _check_cancelled(cancelled)
                try:
                    result = inflater.decompress(pending, _CHUNK_SIZE)
                except zlib.error as exc:
                    raise MalformedFormat("invalid ZIP deflate stream") from exc
                pending = inflater.unconsumed_tail
                drain = not pending and len(result) == _CHUNK_SIZE
                crc = zlib.crc32(result, crc)
                output_size += len(result)
                if output_size > entry.file_size:
                    raise MalformedFormat("ZIP output exceeds declared size")
                if result:
                    yield result
                if not pending and inflater.unused_data:
                    raise MalformedFormat("trailing data in ZIP deflate stream")
    if entry.method == 8 and (inflater is None or not inflater.eof):
        raise MalformedFormat("incomplete ZIP deflate stream")
    if output_size != entry.file_size or crc & 0xFFFFFFFF != entry.crc:
        raise MalformedFormat("ZIP entry size or CRC mismatch")


def iter_entry(
    stream: BinaryIO,
    entry: ZipEntry,
    *,
    cancelled: Callable[[], bool] | None = None,
) -> Iterator[bytes]:
    """Yield validated decompressed entry data in chunks no larger than 64 KiB."""
    yield from _entry_parts(stream, entry, cancelled, _CHUNK_SIZE)


def read_entry_head(
    stream: BinaryIO,
    entry: ZipEntry,
    count: int,
    *,
    cancelled: Callable[[], bool] | None = None,
) -> bytes:
    """Read at most ``count`` leading decompressed bytes without CRC validation."""
    if count <= 0:
        return b""
    _check_cancelled(cancelled)
    stream.seek(entry.offset + entry.data_offset)
    remaining = entry.compressed_size
    inflater = zlib.decompressobj(-15) if entry.method == 8 else None
    result = bytearray()
    pending = b""
    drain = False
    while len(result) < count and (remaining or pending or drain):
        _check_cancelled(cancelled)
        if not pending and not drain:
            raw = stream.read(min(4096, remaining))
            if not raw:
                raise MalformedFormat("truncated ZIP entry")
            remaining -= len(raw)
            pending = raw
        if inflater is None:
            result.extend(pending[: count - len(result)])
            pending = b""
        else:
            try:
                output_limit = min(4096, count - len(result))
                chunk = inflater.decompress(pending, output_limit)
            except zlib.error as exc:
                raise MalformedFormat("invalid ZIP deflate stream") from exc
            pending = inflater.unconsumed_tail
            drain = not pending and len(chunk) == output_limit
            result.extend(chunk)
    return bytes(result)
