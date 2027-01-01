"""Read-only UE3 package tables and bounded logical block access."""

from __future__ import annotations

import struct
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from typing import BinaryIO, cast

from muteinous.plugins.video_games.formats.containers.compression import decode_block
from muteinous.plugins.video_games.formats.errors import (
    MalformedFormat,
    ReadCancelled,
    UnsupportedFormat,
)

TAG = 0x9E2A83C1
MAX_BLOCK = 1024 * 1024
MAX_TABLE = 500_000
MAX_NAME_CHARS = 16 * 1024 * 1024
MAX_BLOCK_ENTRIES = 65_536
MAX_CHUNKS = 65536
_ALLOWED_FLAGS = 0x3F


class _CutOff(MalformedFormat):
    """The file itself proves that declared package data is missing."""


@dataclass(frozen=True, slots=True)
class Chunk:
    logical: int
    size: int
    stored: int
    stored_size: int
    block_size: int
    blocks: tuple[tuple[int, int], ...]


@dataclass(frozen=True, slots=True)
class Import:
    class_package: int
    class_name: int
    outer: int
    name: int
    number: int


@dataclass(frozen=True, slots=True)
class Export:
    class_index: int
    outer: int
    name: int
    number: int
    serial_size: int
    serial_offset: int


class Package:
    def __init__(
        self,
        file_size: int,
        method: str,
        chunks: tuple[Chunk, ...],
        logical_size: int,
        version: int,
        names: tuple[str, ...],
        imports: tuple[Import, ...],
        exports: tuple[Export, ...],
        licensee: int,
        modified: bool = False,
    ) -> None:
        self.file_size = file_size
        self.method = method
        self.chunks = chunks
        self.logical_size = logical_size
        self.version = version
        self.licensee = licensee
        self.modified = modified
        self.names = names
        self.imports = imports
        self.exports = exports
        self._cache: tuple[tuple[int, int], bytes] | None = None

    def read(self, stream: BinaryIO, offset: int, size: int) -> bytes:
        if offset < 0 or size < 0 or offset > self.logical_size - size:
            raise MalformedFormat("Unreal package range exceeds logical size")
        if not self.chunks:
            stream.seek(offset)
            value = stream.read(size)
            if len(value) != size:
                raise MalformedFormat("Truncated Unreal package")
            return value
        if offset < self.chunks[0].logical:
            raise MalformedFormat("Unreal package read precedes compressed data")
        result = bytearray()
        at = offset
        while len(result) < size:
            chunk = next(
                (
                    entry
                    for entry in self.chunks
                    if entry.logical <= at < entry.logical + entry.size
                ),
                None,
            )
            if chunk is None:
                raise MalformedFormat("Unreal package read crosses a chunk gap")
            rel = at - chunk.logical
            block_index, inside = divmod(rel, chunk.block_size)
            if block_index >= len(chunk.blocks):
                raise MalformedFormat("Unreal package block index is invalid")
            cache_key = (chunk.stored, block_index)
            compressed, decoded_size = chunk.blocks[block_index]
            # Package is shared between analysis threads; read the cache once.
            cached = self._cache
            if cached is not None and cached[0] == cache_key:
                decoded = cached[1]
            else:
                disk_at = chunk.stored + 16 + len(chunk.blocks) * 8
                disk_at += sum(item[0] for item in chunk.blocks[:block_index])
                stream.seek(disk_at)
                stored = stream.read(compressed)
                if len(stored) != compressed:
                    raise MalformedFormat("Truncated Unreal compressed block")
                decoded = decode_block(self.method, stored, decoded_size)
                self._cache = (cache_key, decoded)
            part = decoded[inside : inside + size - len(result)]
            if not part:
                raise MalformedFormat("Unreal package block is shorter than declared")
            result.extend(part)
            at += len(part)
        return bytes(result)


class _Cursor:
    def __init__(self, package: Package, stream: BinaryIO, offset: int):
        self.package, self.stream, self.pos = package, stream, offset

    def take(self, count: int) -> bytes:
        data = self.package.read(self.stream, self.pos, count)
        self.pos += count
        return data

    def i32(self) -> int:
        return cast(int, struct.unpack("<i", self.take(4))[0])

    def u32(self) -> int:
        return cast(int, struct.unpack("<I", self.take(4))[0])

    def string(self) -> str:
        count = self.i32()
        if count == -(1 << 31) or abs(count) > 1024:
            raise MalformedFormat("Invalid Unreal package string length")
        if not count:
            return ""
        if count > 0:
            raw = self.take(count)
            if not raw.endswith(b"\0"):
                raise MalformedFormat("Invalid Unreal package string terminator")
            return raw[:-1].decode("latin-1")
        raw = self.take(-count * 2)
        if not raw.endswith(b"\0\0"):
            raise MalformedFormat("Invalid Unreal package string terminator")
        try:
            return raw[:-2].decode("utf-16-le")
        except UnicodeDecodeError as error:
            raise MalformedFormat("Invalid Unreal package string") from error


def _exact(stream: BinaryIO, size: int) -> bytes:
    data = stream.read(size)
    if len(data) != size:
        raise MalformedFormat("Truncated Unreal package header")
    return data


def _i32(stream: BinaryIO) -> int:
    return cast(int, struct.unpack("<i", _exact(stream, 4))[0])


def _read_package_body(
    stream: BinaryIO,
    file_size: int,
    version: int,
    licensee: int,
    *,
    table_gap: int = 0,
    compression_gap: int = 0,
    variant: bool = False,
    name_tail: int = 8,
    cancelled: Callable[[], bool] | None = None,
) -> Package:
    def check() -> None:
        if cancelled is not None and cancelled():
            raise ReadCancelled("Unreal package read cancelled")

    if version == 0:
        raise UnsupportedFormat("Fully compressed Unreal packages are not supported")
    if version < 491 or version > 900:
        raise UnsupportedFormat("Unsupported Unreal package version")
    total_header_size = _i32(stream)
    folder_length = _i32(stream)
    if abs(folder_length) > 1024 or folder_length == -(1 << 31):
        raise MalformedFormat("Invalid Unreal package folder name")
    stream.seek(
        stream.tell() + (folder_length if folder_length > 0 else -folder_length * 2)
    )
    stream.seek(stream.tell() + 4 + table_gap)  # package flags and optional gap
    (
        name_count,
        name_offset,
        export_count,
        export_offset,
        import_count,
        import_offset,
    ) = (_i32(stream) for _ in range(6))
    depends_offset = _i32(stream) if version >= 415 else 0
    if version >= 623:
        stream.seek(stream.tell() + 12)
    if version >= 584:
        stream.seek(stream.tell() + 4)
    stream.seek(stream.tell() + 16)  # GUID
    generations = _i32(stream)
    if generations < 0 or generations > 1024:
        raise MalformedFormat("Invalid Unreal package generation count")
    stream.seek(stream.tell() + generations * (12 if version >= 322 else 8))
    stream.seek(stream.tell() + 8 + compression_gap)  # engine/cooker and optional gap
    compression_flags = struct.unpack("<I", _exact(stream, 4))[0]
    chunk_count = _i32(stream)
    if chunk_count < 0 or chunk_count > MAX_CHUNKS:
        raise UnsupportedFormat("Unreal package chunk count exceeds limit")
    method_id = compression_flags & 15
    if compression_flags == 0x400:
        method_id = 4
        method = "Oodle"
    elif compression_flags & ~_ALLOWED_FLAGS or method_id not in (0, 1, 2):
        raise UnsupportedFormat("Unsupported Unreal package compression")
    else:
        method = {1: "Zlib", 2: "LZO"}.get(method_id, "")
    if method_id == 0 and chunk_count:
        raise UnsupportedFormat("Uncompressed Unreal package declares chunks")
    raw_chunks = [
        struct.unpack("<IIII", _exact(stream, 16)) for _ in range(chunk_count)
    ]
    data_start = stream.tell()
    chunks: list[Chunk] = []
    logical_end: int | None = None
    stored_end = data_start
    total_block_entries = 0
    for logical, output_size, stored, stored_size in raw_chunks:
        check()
        if output_size <= 0 or (logical_end is not None and logical != logical_end):
            raise MalformedFormat("Unreal package chunks are not contiguous")
        if stored < stored_end:
            raise MalformedFormat("Unreal package compressed range is invalid")
        if stored > file_size or stored_size > file_size - stored:
            if stored <= file_size and file_size - stored >= 16:
                stream.seek(stored)
                chunk_header = stream.read(16)
                tag, declared_block, compressed_total, uncompressed_total = (
                    struct.unpack("<IIII", chunk_header)
                )
                count = (
                    (output_size + declared_block - 1) // declared_block
                    if declared_block
                    else 0
                )
                if (
                    tag == TAG
                    and 1 <= declared_block <= MAX_BLOCK
                    and uncompressed_total == output_size
                    and 16 + 8 * count + compressed_total <= stored_size
                ):
                    raise _CutOff(
                        "Unreal package is cut off: shorter than its chunk table says"
                    )
            elif chunks and stored == stored_end:
                raise _CutOff(
                    "Unreal package is cut off: shorter than its chunk table says"
                )
            raise MalformedFormat("Unreal package compressed range is invalid")
        stream.seek(stored)
        tag, block_size, compressed_total, uncompressed_total = struct.unpack(
            "<IIII", _exact(stream, 16)
        )
        if tag != TAG or not 1 <= block_size <= MAX_BLOCK:
            raise MalformedFormat("Invalid Unreal compressed chunk header")
        if uncompressed_total != output_size:
            raise MalformedFormat("Unreal compressed chunk size mismatch")
        count = (output_size + block_size - 1) // block_size
        total_block_entries += count
        if total_block_entries > MAX_BLOCK_ENTRIES:
            raise UnsupportedFormat(
                "Unreal package block table exceeds supported limit"
            )
        blocks = tuple(struct.unpack("<II", _exact(stream, 8)) for _ in range(count))
        compressed_sum = sum(pair[0] for pair in blocks)
        if compressed_sum != compressed_total:
            raise MalformedFormat("Unreal compressed block total mismatch")
        if 16 + count * 8 + compressed_sum > stored_size:
            raise MalformedFormat("Unreal compressed chunk exceeds stored range")
        for index, (compressed, decoded) in enumerate(blocks):
            required = (
                block_size if index + 1 < count else output_size - index * block_size
            )
            if decoded != required or compressed > block_size + block_size // 16 + 67:
                raise MalformedFormat("Invalid Unreal compressed block sizes")
        chunks.append(
            Chunk(logical, output_size, stored, stored_size, block_size, blocks)
        )
        logical_end = logical + output_size
        stored_end = stored + stored_size
    logical_size = chunks[-1].logical + chunks[-1].size if chunks else file_size
    temporary = Package(
        file_size, method, tuple(chunks), logical_size, version, (), (), (), licensee
    )
    if (
        name_count < 0
        or name_count > MAX_TABLE
        or export_count < 0
        or export_count > MAX_TABLE
        or import_count < 0
        or import_count > MAX_TABLE
    ):
        raise UnsupportedFormat("Unreal package table exceeds supported limit")
    if variant:

        def name_table_ends(tail: int) -> bool:
            cursor = _Cursor(temporary, stream, name_offset)
            try:
                for _ in range(name_count):
                    cursor.string()
                    if tail:
                        cursor.take(tail)
            except MalformedFormat:
                return False
            return cursor.pos == import_offset

        if name_table_ends(0):
            name_tail = 0
        elif name_table_ends(8):
            name_tail = 8
    try:
        if (
            name_offset < 0
            or name_offset > logical_size
            or export_offset < 0
            or export_offset > logical_size
            or import_offset < 0
            or import_offset > logical_size
        ):
            raise MalformedFormat("Unreal package table offset exceeds logical size")
        names_cursor = _Cursor(temporary, stream, name_offset)
        names = []
        total_name_chars = 0
        for _ in range(name_count):
            check()
            name = names_cursor.string()
            total_name_chars += len(name)
            if total_name_chars > MAX_NAME_CHARS:
                raise UnsupportedFormat(
                    "Unreal package name table exceeds supported limit"
                )
            names.append(name)
            if name_tail:
                names_cursor.take(name_tail)
        imports_cursor = _Cursor(temporary, stream, import_offset)
        imports = []
        for _ in range(import_count):
            check()
            (
                class_package,
                package_number,
                class_name,
                class_number,
                outer,
                name,
                number,
            ) = struct.unpack("<7i", imports_cursor.take(28))
            del package_number, class_number
            imports.append(Import(class_package, class_name, outer, name, number))
        exports_cursor = _Cursor(temporary, stream, export_offset)
        exports = []
        for _ in range(export_count):
            check()
            start = exports_cursor.pos
            class_index, _super, outer, name, number = struct.unpack(
                "<5i", exports_cursor.take(20)
            )
            exports_cursor.take(4)  # archetype
            exports_cursor.take(8)  # object flags
            serial_size, serial_offset = struct.unpack("<ii", exports_cursor.take(8))
            if version < 543:
                components = exports_cursor.i32()
                if components < 0 or components > MAX_TABLE:
                    raise MalformedFormat("Invalid Unreal component count")
                exports_cursor.take(components * 12)
            exports_cursor.take(4)
            generation_count = exports_cursor.i32()
            if generation_count < 0 or generation_count > 1024:
                raise MalformedFormat("Invalid Unreal export generation count")
            exports_cursor.take(generation_count * 4 + 16)
            if version >= 475:
                exports_cursor.take(4)
            if serial_size < 0 or serial_offset < 0:
                raise MalformedFormat("Unreal export data exceeds package")
            exports.append(
                Export(class_index, outer, name, number, serial_size, serial_offset)
            )
            if (
                version >= 415
                and exports_cursor.pos > depends_offset
                and depends_offset
            ):
                raise MalformedFormat("Unreal export table exceeds depends offset")
            if exports_cursor.pos <= start:
                raise MalformedFormat("Invalid Unreal export table")
        if version >= 415 and exports_cursor.pos != depends_offset:
            raise MalformedFormat("Unreal export table does not end at depends offset")
    except _CutOff:
        raise
    except MalformedFormat as error:
        if (
            compression_flags == 0
            and not chunks
            and total_header_size > file_size
            and data_start <= name_offset < import_offset
            and import_offset + 28 * import_count == export_offset
            and export_offset <= depends_offset <= total_header_size
            and name_count > 0
        ):
            try:
                first_name = _Cursor(temporary, stream, name_offset).string()
            except MalformedFormat:
                pass
            else:
                if first_name:
                    raise _CutOff(
                        "Unreal package is cut off: shorter than its header says"
                    ) from error
        raise
    beyond = any(
        export.serial_offset > logical_size
        or export.serial_size > logical_size - export.serial_offset
        for export in exports
    )
    if beyond:
        if (
            not chunks
            and depends_offset != 0
            and any(
                export.serial_size > 0
                and (
                    export.serial_offset > logical_size
                    or export.serial_size > logical_size - export.serial_offset
                )
                for export in exports
            )
            and all(
                export.serial_size <= 0 or export.serial_offset >= depends_offset
                for export in exports
            )
        ):
            raise _CutOff(
                "Unreal package is cut off: shorter than its export table says"
            )
        raise MalformedFormat("Unreal export data exceeds package")
    return Package(
        file_size,
        method,
        tuple(chunks),
        logical_size,
        version,
        tuple(names),
        tuple(imports),
        tuple(exports),
        licensee,
        variant,
    )


def classify_failure(error: Exception, licensee: int) -> Exception:
    """Classify malformed package data as unsupported for customized engines."""
    if isinstance(error, _CutOff):
        return error
    if licensee and isinstance(error, MalformedFormat):
        return UnsupportedFormat(
            f"Unreal package from a modified engine could not be read: {error}"
        )
    return error


@contextmanager
def package_reading(licensee: int) -> Iterator[None]:
    try:
        yield
    except Exception as error:
        classified = classify_failure(error, licensee)
        if classified is error:
            raise
        raise classified from error


def read_package(
    stream: BinaryIO,
    file_size: int,
    *,
    cancelled: Callable[[], bool] | None = None,
) -> Package:
    # Classify only errors after the complete header's licensee field is known.
    if file_size < 8:
        raise MalformedFormat("Truncated Unreal package")
    stream.seek(0)
    if struct.unpack("<I", _exact(stream, 4))[0] != TAG:
        raise MalformedFormat("Invalid Unreal package tag")
    version, licensee = struct.unpack("<HH", _exact(stream, 4))
    with package_reading(licensee):
        try:
            stream.seek(8)
            return _read_package_body(
                stream, file_size, version, licensee, cancelled=cancelled
            )
        except _CutOff:
            raise
        except (MalformedFormat, UnsupportedFormat) as original:
            if licensee == 0:
                raise
            choices = _variant_headers(stream, file_size, version)
            if not choices:
                raise original
            choices.sort(key=lambda item: (item[2], -item[0], -item[1]), reverse=True)
            table_gap, compression_gap, _compressed = choices[0]
            stream.seek(8)
            variant = _read_package_body(
                stream,
                file_size,
                version,
                licensee,
                table_gap=table_gap,
                compression_gap=compression_gap,
                variant=True,
                cancelled=cancelled,
            )
            return variant


def _variant_headers(
    stream: BinaryIO, file_size: int, version: int
) -> list[tuple[int, int, bool]]:
    """Return structurally plausible modified headers without reading tables."""
    result: list[tuple[int, int, bool]] = []
    for table_gap in (0, 4):
        for compression_gap in (0, 8):
            try:
                stream.seek(8)
                _i32(stream)
                folder_length = _i32(stream)
                if folder_length == -(1 << 31) or abs(folder_length) > 1024:
                    continue
                stream.seek(
                    stream.tell()
                    + (folder_length if folder_length > 0 else -folder_length * 2)
                )
                stream.seek(stream.tell() + 4 + table_gap)
                (
                    name_count,
                    name_offset,
                    export_count,
                    export_offset,
                    import_count,
                    import_offset,
                ) = (_i32(stream) for _ in range(6))
                depends_offset = _i32(stream) if version >= 415 else 0
                stream.seek(stream.tell() + (12 if version >= 623 else 0))
                stream.seek(stream.tell() + (4 if version >= 584 else 0) + 16)
                generations = _i32(stream)
                if not 0 <= generations <= 1024:
                    continue
                stream.seek(stream.tell() + generations * (12 if version >= 322 else 8))
                stream.seek(stream.tell() + 8 + compression_gap)
                flags = struct.unpack("<I", _exact(stream, 4))[0]
                chunk_count = _i32(stream)
                if not (
                    0 <= name_count <= MAX_TABLE
                    and 0 <= export_count <= MAX_TABLE
                    and 0 <= import_count <= MAX_TABLE
                ):
                    continue
                if not (
                    0 <= name_offset <= import_offset <= export_offset <= depends_offset
                ):
                    continue
                if chunk_count < 0 or chunk_count > MAX_CHUNKS:
                    continue
                if flags == 0x400:
                    method = "Oodle"
                elif flags == 0:
                    method = ""
                elif flags == 1:
                    method = "Zlib"
                elif flags == 2:
                    method = "LZO"
                else:
                    continue
                if (not method) != (chunk_count == 0):
                    continue
                chunk_pos = stream.tell()
                first_logical = (
                    struct.unpack("<I", _exact(stream, 4))[0] if chunk_count else None
                )
                header_end = chunk_pos + chunk_count * 16
                if chunk_count and first_logical != name_offset:
                    continue
                if not chunk_count and header_end > name_offset:
                    continue
                result.append((table_gap, compression_gap, bool(method)))
            except MalformedFormat, OSError, struct.error:
                continue
    return result
