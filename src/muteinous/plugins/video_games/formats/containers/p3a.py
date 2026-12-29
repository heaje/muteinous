"""Bounded reader for PH3ARCV P3A archives."""

from __future__ import annotations

import compression.zstd
import struct
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from typing import BinaryIO

import lz4.block  # type: ignore[import-untyped]

from muteinous.plugins.video_games.formats.containers.zip_archive import unsafe_name
from muteinous.plugins.video_games.formats.errors import (
    MalformedFormat,
    ReadCancelled,
    UnsupportedFormat,
)

MAGIC = b"PH3ARCV\0"
ENTRY_SIZES = {1100: 296, 1200: 304}
CHUNK = 64 * 1024


class Xxh64Check:
    """Use zstd's frame checksum, which is low 32-bit XXH64 (RFC 8878 §3.1.1).

    Only the low 32 bits of the stored XXH64 are compared.
    """

    def __init__(self) -> None:
        self.decoder = compression.zstd.ZstdDecompressor()
        self.decoder.decompress(b"\x28\xb5\x2f\xfd\x04\x58")

    def update(self, data: bytes) -> None:
        for start in range(0, len(data), 128 * 1024):
            block = data[start : start + 128 * 1024]
            self.decoder.decompress((len(block) << 3).to_bytes(3, "little") + block)

    def matches(self, expected: int) -> bool:
        try:
            self.decoder.decompress(
                b"\x01\x00\x00" + (expected & 0xFFFFFFFF).to_bytes(4, "little")
            )
        except compression.zstd.ZstdError:
            return False
        return self.decoder.eof


def _matches(data: bytes, expected: int) -> bool:
    checker = Xxh64Check()
    checker.update(data)
    return checker.matches(expected)


@dataclass(frozen=True, slots=True)
class P3AEntry:
    name: str
    compression: int
    compressed_size: int
    uncompressed_size: int
    offset: int
    stored_hash: int
    content_hash: int | None


@dataclass(frozen=True, slots=True)
class P3ADirectory:
    entries: tuple[P3AEntry, ...]
    problems: tuple[tuple[str, Exception], ...]
    version: int
    dictionary: compression.zstd.ZstdDict | None


def _read(stream: BinaryIO, count: int) -> bytes:
    data = stream.read(count)
    if len(data) != count:
        raise MalformedFormat("Truncated P3A archive")
    return data


def read_p3a(
    stream: BinaryIO, size: int, *, cancelled: Callable[[], bool] | None = None
) -> P3ADirectory:
    if size < 32:
        raise MalformedFormat("Truncated P3A header")
    stream.seek(0)
    header = _read(stream, 32)
    if header[:8] != MAGIC:
        raise MalformedFormat("Invalid P3A magic")
    flags, version, count, checksum = struct.unpack_from("<IIQQ", header, 8)
    if not _matches(header[:24], checksum):
        raise MalformedFormat("Invalid P3A header checksum")
    if version not in ENTRY_SIZES or flags not in (0, 1):
        raise UnsupportedFormat("Unsupported P3A version or flags")
    entry_size = ENTRY_SIZES[version]
    position = 32
    if version == 1200:
        ext = _read(stream, 16)
        if not _matches(ext[8:], struct.unpack_from("<Q", ext)[0]):
            raise MalformedFormat("Invalid P3A extended header checksum")
        ext_size, declared = struct.unpack_from("<II", ext, 8)
        if ext_size != 16 or declared != 304:
            raise UnsupportedFormat("Unsupported P3A entry layout")
        position += 16
    if count > 200_000:
        raise UnsupportedFormat("P3A entry count exceeds supported limit")
    table_bytes = count * entry_size
    table_end = position + table_bytes
    if table_end > size:
        raise MalformedFormat("P3A table exceeds archive size")
    table = _read(stream, table_bytes)
    dictionary = None
    data_start = table_end
    if flags:
        if size - data_start < 16:
            raise MalformedFormat("Truncated P3A dictionary")
        stream.seek(data_start)
        prefix = _read(stream, 16)
        if prefix[:8] != b"P3ADICT\0":
            raise MalformedFormat("Invalid P3A dictionary magic")
        length = struct.unpack_from("<Q", prefix, 8)[0]
        if length > 16 * 1024 * 1024:
            raise UnsupportedFormat("P3A dictionary exceeds supported limit")
        if length > size - data_start - 16:
            raise MalformedFormat("Truncated P3A dictionary")
        data = _read(stream, length)
        try:
            dictionary = compression.zstd.ZstdDict(
                data, is_raw=not data.startswith(b"\x37\xa4\x30\xec")
            )
        except Exception as error:
            raise MalformedFormat("Invalid P3A dictionary") from error
        data_start += 16 + length
    entries: list[P3AEntry] = []
    problems: list[tuple[str, Exception]] = []
    names: list[tuple[P3AEntry, str]] = []
    for index in range(count):
        if cancelled is not None and cancelled():
            raise ReadCancelled("P3A read cancelled")
        raw = table[index * entry_size : (index + 1) * entry_size]
        name_raw = raw[:256].rstrip(b"\0")
        try:
            name = name_raw.decode("utf-8")
        except UnicodeDecodeError:
            name = name_raw.decode("utf-8", errors="replace")
            problems.append((name, UnsupportedFormat("P3A name is not UTF-8")))
            continue
        comp, compressed, uncompressed, offset, stored_hash = struct.unpack_from(
            "<QQQQQ", raw, 256
        )
        content_hash = (
            struct.unpack_from("<Q", raw, 296)[0] if version == 1200 else None
        )
        entry = P3AEntry(
            name, comp, compressed, uncompressed, offset, stored_hash, content_hash
        )
        names.append((entry, name))
    counts = Counter(name for _, name in names)
    for entry, name in names:
        if unsafe_name(name):
            problems.append((name, MalformedFormat("Unsafe P3A name")))
        elif counts[name] > 1:
            problems.append((name, MalformedFormat("Duplicate P3A name")))
        elif entry.compression > 3:
            problems.append((name, UnsupportedFormat("Unsupported P3A compression")))
        elif entry.compression == 3 and dictionary is None:
            problems.append((name, MalformedFormat("P3A dictionary is missing")))
        elif (
            entry.offset < data_start
            or entry.offset > size
            or entry.compressed_size > size - entry.offset
        ):
            problems.append((name, MalformedFormat("P3A entry exceeds archive bounds")))
        elif (
            entry.compression == 0 and entry.compressed_size != entry.uncompressed_size
        ):
            problems.append((name, MalformedFormat("P3A stored size mismatch")))
        elif (
            version == 1200
            and entry.compression == 0
            and entry.stored_hash != entry.content_hash
        ):
            problems.append((name, MalformedFormat("P3A stored hashes differ")))
        else:
            entries.append(entry)
    return P3ADirectory(
        tuple(sorted(entries, key=lambda item: item.offset)),
        tuple(problems),
        version,
        dictionary,
    )


def read_head(
    stream: BinaryIO,
    directory: P3ADirectory,
    entry: P3AEntry,
    count: int,
    *,
    max_compressed_bytes: int,
    cancelled: Callable[[], bool] | None = None,
) -> bytes:
    """Read a prefix; checksums are verified only by a full ``copy_entry`` read."""
    wanted = min(count, entry.uncompressed_size)
    if (
        entry.compression != 0
        and max(entry.compressed_size, entry.uncompressed_size) > max_compressed_bytes
    ):
        raise UnsupportedFormat("P3A compressed entry exceeds supported limit")
    if entry.compressed_size == 0:
        if entry.uncompressed_size != 0:
            raise MalformedFormat("P3A empty stored data declares non-empty content")
        return b""
    if entry.compression == 0:
        stream.seek(entry.offset)
        return _read(stream, wanted)
    if entry.compression == 1:
        stream.seek(entry.offset)
        raw = _read(stream, entry.compressed_size)
        try:
            decoded = lz4.block.decompress(
                raw, uncompressed_size=entry.uncompressed_size
            )
        except Exception as error:
            raise MalformedFormat("Invalid P3A LZ4 block") from error
        if len(decoded) != entry.uncompressed_size:
            raise MalformedFormat("P3A decoded size mismatch")
        return bytes(decoded[:wanted])
    stream.seek(entry.offset)
    decoder = compression.zstd.ZstdDecompressor(
        zstd_dict=directory.dictionary if entry.compression == 3 else None
    )
    remaining = entry.compressed_size
    output = bytearray()
    try:
        while len(output) < wanted and not decoder.eof:
            if cancelled is not None and cancelled():
                raise ReadCancelled("P3A read cancelled")
            if decoder.needs_input:
                if not remaining:
                    break
                block = _read(stream, min(CHUNK, remaining))
                remaining -= len(block)
            else:
                block = b""
            output.extend(decoder.decompress(block, wanted - len(output)))
    except compression.zstd.ZstdError as error:
        raise MalformedFormat("Invalid P3A zstd prefix") from error
    if len(output) < wanted:
        raise MalformedFormat("P3A prefix is truncated")
    return bytes(output)


def copy_entry(
    stream: BinaryIO,
    directory: P3ADirectory,
    entry: P3AEntry,
    write: Callable[[bytes], object],
    *,
    max_compressed_bytes: int,
    cancelled: Callable[[], bool] | None = None,
) -> None:
    def check() -> None:
        if cancelled is not None and cancelled():
            raise ReadCancelled("P3A read cancelled")

    check()
    if entry.compressed_size == 0:
        if entry.uncompressed_size != 0:
            raise MalformedFormat("P3A empty stored data declares non-empty content")
        if not _matches(b"", entry.stored_hash):
            raise MalformedFormat("P3A stored checksum mismatch")
        if (
            directory.version == 1200
            and entry.content_hash is not None
            and not _matches(b"", entry.content_hash)
        ):
            raise MalformedFormat("P3A content checksum mismatch")
        return
    if entry.compression == 0:
        checker = Xxh64Check()
        stream.seek(entry.offset)
        remaining = entry.compressed_size
        while remaining:
            check()
            block = _read(stream, min(CHUNK, remaining))
            remaining -= len(block)
            checker.update(block)
            write(block)
        if not checker.matches(entry.stored_hash):
            raise MalformedFormat("P3A stored checksum mismatch")
        return
    if max(entry.compressed_size, entry.uncompressed_size) > max_compressed_bytes:
        raise UnsupportedFormat("P3A compressed entry exceeds supported limit")
    stream.seek(entry.offset)
    raw = _read(stream, entry.compressed_size)
    if not _matches(raw, entry.stored_hash):
        raise MalformedFormat("P3A stored checksum mismatch")
    try:
        if entry.compression == 1:
            decoded = lz4.block.decompress(
                raw, uncompressed_size=entry.uncompressed_size
            )
        else:
            decoder = compression.zstd.ZstdDecompressor(
                zstd_dict=directory.dictionary if entry.compression == 3 else None
            )
            decoded = decoder.decompress(raw, entry.uncompressed_size + 1)
            if not decoder.eof or decoder.unused_data:
                raise MalformedFormat("Invalid P3A zstd frame")
    except MalformedFormat, UnsupportedFormat:
        raise
    except Exception as error:
        raise MalformedFormat("Invalid P3A compressed entry") from error
    if len(decoded) != entry.uncompressed_size:
        raise MalformedFormat("P3A decoded size mismatch")
    if (
        directory.version == 1200
        and entry.content_hash is not None
        and not _matches(decoded, entry.content_hash)
    ):
        raise MalformedFormat("P3A content checksum mismatch")
    for start in range(0, len(decoded), CHUNK):
        check()
        write(decoded[start : start + CHUNK])
