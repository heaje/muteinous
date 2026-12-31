"""Rewrite selected entries in a P3A archive while preserving its layout."""

from __future__ import annotations

import compression.zstd
import struct
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import BinaryIO

import lz4.block  # type: ignore[import-untyped]

from muteinous.infrastructure.sources.fingerprints import (
    SourceHasher,
    fingerprint_file,
    open_stable_source,
)
from muteinous.infrastructure.sources.validity import StaleSourceEvidenceError
from muteinous.models.source import SourceFingerprint
from muteinous.plugins.video_games.formats.containers.p3a import (
    CHUNK,
    P3ADirectory,
    P3AEntry,
    copy_entry,
    read_p3a,
)
from muteinous.plugins.video_games.formats.containers.p3a_writer import xxh64
from muteinous.plugins.video_games.formats.errors import (
    MalformedFormat,
    ReadCancelled,
    UnsupportedFormat,
)


def _cancel(cancelled: Callable[[], bool] | None) -> None:
    if cancelled is not None and cancelled():
        raise ReadCancelled("P3A rewrite cancelled")


def _read_at(stream: BinaryIO, offset: int, size: int) -> bytes:
    stream.seek(offset)
    data = stream.read(size)
    if len(data) != size:
        raise MalformedFormat("Truncated P3A archive")
    return data


def _copy(
    source: BinaryIO,
    output: BinaryIO,
    offset: int,
    size: int,
    cancelled: Callable[[], bool] | None,
) -> None:
    source.seek(offset)
    while size:
        _cancel(cancelled)
        block = source.read(min(CHUNK, size))
        if not block:
            raise MalformedFormat("Source ended during P3A copy")
        output.write(block)
        size -= len(block)


def _write_replacement(output: BinaryIO, data: bytes) -> None:
    output.write(data)


def _header_size(version: int) -> int:
    return 48 if version == 1200 else 32


def _entry_size(version: int) -> int:
    return 304 if version == 1200 else 296


def _align(value: int, alignment: int) -> int:
    return (value + alignment - 1) // alignment * alignment


def _metadata(
    stream: BinaryIO, size: int, directory: P3ADirectory
) -> tuple[bytes, bytes, list[bytes], int]:
    header_size = _header_size(directory.version)
    header = _read_at(stream, 0, header_size)
    count = len(directory.entries)
    table_start = header_size
    table_end = table_start + count * _entry_size(directory.version)
    records = [
        _read_at(
            stream,
            table_start + i * _entry_size(directory.version),
            _entry_size(directory.version),
        )
        for i in range(count)
    ]
    flags = struct.unpack_from("<I", header, 8)[0]
    dictionary_blob = b""
    data_start = table_end
    if flags == 1:
        prefix = _read_at(stream, data_start, 16)
        length = struct.unpack_from("<Q", prefix, 8)[0]
        dictionary_blob = prefix + _read_at(stream, data_start + 16, length)
        data_start += 16 + length
    if data_start > size:
        raise MalformedFormat("P3A metadata exceeds archive")
    return header, dictionary_blob, records, data_start


def _layout(
    stream: BinaryIO,
    entries: tuple[P3AEntry, ...],
    table_indices: Mapping[str, int],
    data_start: int,
    size: int,
) -> tuple[list[P3AEntry], int, bool, bool]:
    physical = sorted(
        entries,
        key=lambda entry: (
            entry.offset,
            entry.compressed_size,
            table_indices[entry.name],
        ),
    )
    alignment = 0
    for entry in entries:
        alignment |= entry.offset
    alignment &= -alignment
    alignment = alignment or 1
    padded = False
    pos = data_start
    for entry in physical:
        expected = _align(pos, alignment)
        if entry.offset != expected:
            raise UnsupportedFormat("P3A data layout cannot be reproduced")
        gap = _read_at(stream, pos, expected - pos)
        if gap:
            padded = True
            if any(gap):
                raise UnsupportedFormat("P3A data layout cannot be reproduced")
        pos = expected + entry.compressed_size
    trailing_padding = pos < size
    if trailing_padding:
        trailing = _read_at(stream, pos, size - pos)
        if any(trailing):
            raise UnsupportedFormat("P3A data layout cannot be reproduced")
        if not padded or size != _align(pos, alignment):
            raise UnsupportedFormat("P3A data layout cannot be reproduced")
    elif pos != size:
        raise UnsupportedFormat("P3A data layout cannot be reproduced")
    return physical, alignment, padded, trailing_padding


def _verify(
    source: Path,
    staged: Path,
    original: P3ADirectory,
    header: bytes,
    dictionary_blob: bytes,
    records: list[bytes],
    alignment: int,
    padded: bool,
    trailing_padding: bool,
    replacement_fingerprints: Mapping[str, SourceFingerprint],
    replacement_sizes: Mapping[str, int],
    cancelled: Callable[[], bool] | None,
) -> None:
    try:
        with (
            open_stable_source(source) as (old, _),
            open_stable_source(staged) as (
                new,
                new_size,
            ),
        ):
            _cancel(cancelled)
            newer = read_p3a(new, new_size, cancelled=cancelled)
            if (
                newer.problems
                or newer.version != original.version
                or len(newer.entries) != len(original.entries)
            ):
                raise MalformedFormat("Staged P3A metadata differs")
            new_header, new_dict, new_records, new_start = _metadata(
                new, new_size, newer
            )
            if new_header != header or new_dict != dictionary_blob:
                raise MalformedFormat("Staged P3A header differs")
            new_by_name = {entry.name: entry for entry in newer.entries}
            # Records remain in table order; names identify their source records.
            names = [record[:256].rstrip(b"\0").decode("utf-8") for record in records]
            new_names = [
                record[:256].rstrip(b"\0").decode("utf-8") for record in new_records
            ]
            if names != new_names:
                raise MalformedFormat("Staged P3A table order differs")
            for old_record, new_record in zip(records, new_records, strict=True):
                if old_record[:264] != new_record[:264]:
                    raise MalformedFormat("Staged P3A entry identity differs")
            table_indices = {name: index for index, name in enumerate(names)}
            physical = sorted(
                original.entries,
                key=lambda entry: (
                    entry.offset,
                    entry.compressed_size,
                    table_indices[entry.name],
                ),
            )
            pos = new_start
            for old_entry in physical:
                _cancel(cancelled)
                expected_offset = _align(pos, alignment) if padded else pos
                new_entry = new_by_name[old_entry.name]
                if new_entry.offset != expected_offset:
                    raise MalformedFormat("Staged P3A layout differs")
                if any(_read_at(new, pos, expected_offset - pos)):
                    raise MalformedFormat("Staged P3A padding differs")
                record_index = table_indices[old_entry.name]
                old_record = records[record_index]
                new_record = new_records[record_index]
                if old_entry.name not in replacement_fingerprints:
                    expected = bytearray(old_record)
                    actual = bytearray(new_record)
                    expected[280:288] = actual[280:288]
                    if expected != actual:
                        raise MalformedFormat("Unchanged P3A record differs")
                    for offset in range(old_entry.compressed_size):
                        if offset % CHUNK == 0:
                            _cancel(cancelled)
                        n = min(CHUNK, old_entry.compressed_size - offset)
                        if _read_at(old, old_entry.offset + offset, n) != _read_at(
                            new, new_entry.offset + offset, n
                        ):
                            raise MalformedFormat("Unchanged P3A bytes differ")
                else:
                    replacement = _entry_fingerprint(new, newer, new_entry, cancelled)
                    if (
                        replacement != replacement_fingerprints[old_entry.name]
                        or new_entry.uncompressed_size
                        != replacement_sizes[old_entry.name]
                    ):
                        raise MalformedFormat("Staged P3A replacement differs")
                    stored = _read_at(new, new_entry.offset, new_entry.compressed_size)
                    if new_entry.stored_hash != xxh64(stored):
                        raise MalformedFormat("Staged P3A stored hash differs")
                    if original.version == 1200:
                        content = bytearray()
                        copy_entry(
                            new,
                            newer,
                            new_entry,
                            content.extend,
                            max_compressed_bytes=max(
                                new_entry.compressed_size,
                                new_entry.uncompressed_size,
                                1,
                            ),
                            cancelled=cancelled,
                        )
                        if new_entry.content_hash != xxh64(bytes(content)):
                            raise MalformedFormat("Staged P3A content hash differs")
                pos = expected_offset + new_entry.compressed_size
            expected_end = (
                (pos + alignment - 1) // alignment * alignment
                if trailing_padding
                else pos
            )
            if new_size != expected_end:
                raise MalformedFormat("Staged P3A size differs")
            if trailing_padding and any(_read_at(new, pos, new_size - pos)):
                raise MalformedFormat("Staged P3A trailing padding differs")
    except UnsupportedFormat as error:
        raise MalformedFormat("Staged P3A layout is invalid") from error


def _entry_fingerprint(
    stream: BinaryIO,
    directory: P3ADirectory,
    entry: P3AEntry,
    cancelled: Callable[[], bool] | None,
) -> SourceFingerprint:
    hasher = SourceHasher()
    copy_entry(
        stream,
        directory,
        entry,
        hasher.update,
        max_compressed_bytes=max(entry.compressed_size, entry.uncompressed_size, 1),
        cancelled=cancelled,
    )
    return hasher.fingerprint()


def rewrite_p3a(
    source: Path,
    staged: Path,
    replacements: Mapping[str, Path],
    *,
    fingerprint: SourceFingerprint,
    cancelled: Callable[[], bool] | None = None,
) -> SourceFingerprint:
    if not replacements:
        raise UnsupportedFormat("At least one P3A entry replacement is required")
    created = False
    try:
        with open_stable_source(source) as (src, size):
            hasher = SourceHasher()
            while True:
                _cancel(cancelled)
                block = src.read(CHUNK)
                if not block:
                    break
                hasher.update(block)
            if hasher.bytes_read != size or hasher.fingerprint() != fingerprint:
                raise StaleSourceEvidenceError("P3A source fingerprint changed")
            directory = read_p3a(src, size, cancelled=cancelled)
            if directory.problems:
                raise UnsupportedFormat("P3A archive has invalid entries")
            entry_names = {entry.name for entry in directory.entries}
            if any(name not in entry_names for name in replacements):
                raise UnsupportedFormat("P3A entry does not exist")
            header, dictionary_blob, records, data_start = _metadata(
                src, size, directory
            )
            table_indices = {
                record[:256].rstrip(b"\0").decode("utf-8"): index
                for index, record in enumerate(records)
            }
            physical, alignment, padded, trailing_padding = _layout(
                src, directory.entries, table_indices, data_start, size
            )
            repl_fps = {
                name: fingerprint_file(path, cancelled=cancelled)
                for name, path in replacements.items()
            }
            repl_sizes = {
                name: path.stat().st_size for name, path in replacements.items()
            }
            updated_records = list(records)
            out = staged.open("xb")
            created = True
            with out:
                out.write(header)
                out.write(b"\0" * (len(records) * _entry_size(directory.version)))
                out.write(dictionary_blob)
                for entry in physical:
                    _cancel(cancelled)
                    pos = out.tell()
                    target = _align(pos, alignment) if padded else pos
                    out.write(b"\0" * (target - pos))
                    record_index = table_indices[entry.name]
                    record = bytearray(records[record_index])
                    if entry.name in replacements:
                        data = replacements[entry.name].read_bytes()
                        if entry.compression == 0:
                            stored = data
                        elif entry.compression == 1:
                            stored = lz4.block.compress(data, store_size=False)
                        else:
                            original_stored = _read_at(
                                src, entry.offset, entry.compressed_size
                            )
                            opts: dict[int, int] = {
                                int(
                                    compression.zstd.CompressionParameter.checksum_flag
                                ): int(bool(original_stored[4] & 4))
                            }
                            stored = compression.zstd.compress(
                                data,
                                options=opts,
                                zstd_dict=directory.dictionary
                                if entry.compression == 3
                                else None,
                            )
                        _write_replacement(out, stored)
                        struct.pack_into(
                            "<QQQQ",
                            record,
                            264,
                            len(stored),
                            len(data),
                            target,
                            xxh64(stored),
                        )
                        if directory.version == 1200:
                            struct.pack_into("<Q", record, 296, xxh64(data))
                    else:
                        _copy(src, out, entry.offset, entry.compressed_size, cancelled)
                        struct.pack_into("<Q", record, 280, target)
                    updated_records[record_index] = bytes(record)
                pos = out.tell()
                if trailing_padding:
                    out.write(b"\0" * (_align(pos, alignment) - pos))
                out.seek(_header_size(directory.version))
                for output_record in updated_records:
                    out.write(output_record)
        _verify(
            source,
            staged,
            directory,
            header,
            dictionary_blob,
            records,
            alignment,
            padded,
            trailing_padding,
            repl_fps,
            repl_sizes,
            cancelled,
        )
        return fingerprint_file(staged, cancelled=cancelled)
    except BaseException as error:
        if created:
            try:
                staged.unlink()
            except OSError as cleanup:
                error.add_note(f"Could not remove staged P3A: {cleanup}")
        raise
