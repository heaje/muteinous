"""Bounded read-only parser for Unreal IoStore table-of-contents files."""

from __future__ import annotations

import struct
from collections.abc import Callable
from dataclasses import dataclass
from typing import BinaryIO

from Crypto.Cipher import AES

from muteinous.core.archive_key import ArchiveKey
from muteinous.plugins.video_games.formats.containers.pak import (
    CHUNK_SIZE,
    MAX_BLOCK_OUTPUT,
    MAX_BLOCK_STORED,
    MAX_ENTRIES,
    MAX_INDEX_BYTES,
    MAX_NAME_LENGTH,
    MAX_TOTAL_BLOCKS,
    MAX_TOTAL_PATH_CHARACTERS,
)
from muteinous.plugins.video_games.formats.containers.zip_archive import unsafe_name
from muteinous.plugins.video_games.formats.errors import (
    IncorrectKey,
    KeyRequired,
    MalformedFormat,
    ReadCancelled,
    SkippedContent,
    UnsupportedFormat,
)

MAGIC = b"-==--==--==--==-"
HEADER_SIZE = 144
MAX_PARTITIONS = 1024


@dataclass(frozen=True, slots=True)
class IoStoreBlock:
    disk_offset: int
    compressed_size: int
    uncompressed_size: int
    method: str
    partition: int


@dataclass(frozen=True, slots=True)
class IoStoreChunk:
    index: int
    path: str
    offset: int
    size: int
    digest: bytes
    error: Exception | None = None


@dataclass(frozen=True, slots=True)
class IoStoreDirectory:
    version: int
    entry_count: int
    block_size: int
    partition_count: int
    partition_size: int
    methods: tuple[str, ...]
    block_table: bytes
    chunks: tuple[IoStoreChunk, ...]
    block_count: int
    encrypted: bool = False

    def block(self, index: int) -> IoStoreBlock:
        if not 0 <= index < self.block_count:
            raise MalformedFormat("IoStore block index is out of range")
        raw = self.block_table[index * 12 : index * 12 + 12]
        disk_offset = int.from_bytes(raw[:5], "little")
        compressed = int.from_bytes(raw[5:8], "little")
        uncompressed = int.from_bytes(raw[8:11], "little")
        method_index = raw[11]
        if method_index > len(self.methods):
            raise MalformedFormat("invalid IoStore compression method index")
        method = "" if method_index == 0 else self.methods[method_index - 1]
        if uncompressed > self.block_size or uncompressed > MAX_BLOCK_OUTPUT:
            raise MalformedFormat("IoStore block output exceeds limit")
        if compressed > MAX_BLOCK_STORED:
            raise MalformedFormat("IoStore block input exceeds limit")
        if not compressed and uncompressed:
            raise MalformedFormat("empty IoStore compressed block")
        if not method and compressed != uncompressed:
            raise MalformedFormat("stored IoStore block sizes disagree")
        partition = 0
        local = disk_offset
        if self.version >= 3 and self.partition_count > 1:
            if self.partition_size <= 0:
                raise MalformedFormat("invalid IoStore partition size")
            partition, local = divmod(disk_offset, self.partition_size)
            if partition >= self.partition_count:
                raise MalformedFormat("IoStore block partition is out of range")
        return IoStoreBlock(local, compressed, uncompressed, method, partition)


class _Reader:
    def __init__(self, data: bytes):
        self.data, self.pos = data, 0

    def take(self, count: int) -> bytes:
        if count < 0 or count > len(self.data) - self.pos:
            raise MalformedFormat("truncated IoStore directory index")
        result = self.data[self.pos : self.pos + count]
        self.pos += count
        return result

    def number(self, fmt: str) -> int:
        size = struct.calcsize(fmt)
        return int(struct.unpack(fmt, self.take(size))[0])

    def string(self) -> str:
        length = self.number("<i")
        if length == -(1 << 31):
            raise MalformedFormat("invalid IoStore string length")
        if not length:
            return ""
        width = 2 if length < 0 else 1
        units = abs(length)
        if units > MAX_NAME_LENGTH * 4 + 2:
            raise MalformedFormat("IoStore name exceeds size limit")
        raw = self.take(units * width)
        try:
            if width == 1:
                if not raw.endswith(b"\0") or b"\0" in raw[:-1]:
                    raise MalformedFormat("invalid IoStore string terminator")
                value = raw[:-1].decode("utf-8", "strict")
            else:
                if not raw.endswith(b"\0\0"):
                    raise MalformedFormat("invalid IoStore string terminator")
                value = raw[:-2].decode("utf-16-le", "strict")
        except UnicodeError as error:
            raise MalformedFormat("invalid IoStore string encoding") from error
        if len(value) > MAX_NAME_LENGTH:
            raise MalformedFormat("IoStore name exceeds size limit")
        return value


def _check(cancelled: Callable[[], bool] | None) -> None:
    if cancelled is not None and cancelled():
        raise ReadCancelled("IoStore read cancelled")


def _exact(
    stream: BinaryIO,
    offset: int,
    size: int,
    bound: int,
    cancelled: Callable[[], bool] | None,
) -> bytes:
    if offset < 0 or size < 0 or offset > bound or size > bound - offset:
        raise MalformedFormat("IoStore region lies outside archive bounds")
    stream.seek(offset)
    result = bytearray()
    while len(result) < size:
        _check(cancelled)
        part = stream.read(min(CHUNK_SIZE, size - len(result)))
        if not part:
            raise MalformedFormat("truncated IoStore archive")
        result.extend(part)
    return bytes(result)


def is_encrypted(
    stream: BinaryIO,
    size: int,
    *,
    cancelled: Callable[[], bool] | None = None,
) -> bool:
    """Read only the IoStore header and report its encryption flag."""
    header = _exact(stream, 0, 81, size, cancelled)
    if header[:16] != MAGIC:
        raise UnsupportedFormat("not an Unreal IoStore archive")
    return bool(header[80] & 2)


def max_chunk_size(
    stream: BinaryIO,
    size: int,
    *,
    cancelled: Callable[[], bool] | None = None,
) -> int:
    """Return the largest declared logical chunk length from the TOC table."""
    header = _exact(stream, 0, HEADER_SIZE, size, cancelled)
    if header[:16] != MAGIC:
        raise UnsupportedFormat("not an Unreal IoStore archive")
    entries = struct.unpack_from("<I", header, 24)[0]
    if entries > MAX_ENTRIES:
        raise UnsupportedFormat("IoStore table exceeds supported limits")
    offsets = _exact(
        stream,
        HEADER_SIZE + entries * 12,
        entries * 10,
        size,
        cancelled,
    )
    return max(
        (
            int.from_bytes(offsets[index + 5 : index + 10], "big")
            for index in range(0, len(offsets), 10)
        ),
        default=0,
    )


def _directory_paths(
    data: bytes,
    entry_count: int,
    cancelled: Callable[[], bool] | None,
    *,
    encrypted: bool = False,
) -> dict[int, str]:
    reader = _Reader(data)
    reader.string()  # Mount point is deliberately not part of entry identity.
    dir_count = reader.number("<i")
    if dir_count < 0 or dir_count > MAX_ENTRIES:
        raise MalformedFormat("invalid IoStore directory count")
    dirs = list(struct.iter_unpack("<IIII", reader.take(dir_count * 16)))
    file_count = reader.number("<i")
    if file_count < 0 or file_count > MAX_ENTRIES:
        raise MalformedFormat("invalid IoStore file count")
    files = list(struct.iter_unpack("<III", reader.take(file_count * 12)))
    string_count = reader.number("<i")
    if string_count < 0 or string_count > MAX_ENTRIES:
        raise MalformedFormat("invalid IoStore string count")
    strings = [reader.string() for _ in range(string_count)]
    if reader.pos != len(data) and not (encrypted and len(data) - reader.pos <= 15):
        raise MalformedFormat("unexpected trailing IoStore directory data")
    none = 0xFFFFFFFF
    paths: dict[int, str] = {}
    visited_dirs: set[int] = set()
    visited_files: set[int] = set()
    stack: list[tuple[int, str]] = [(0, "")]
    total_path_chars = 0

    def child_path(prefix: str, name: str) -> str:
        nonlocal total_path_chars
        value = f"{prefix}/{name}" if prefix else name
        if len(value) > 4096:
            raise MalformedFormat("IoStore path exceeds size limit")
        total_path_chars += len(value)
        if total_path_chars > MAX_TOTAL_PATH_CHARACTERS:
            raise UnsupportedFormat("IoStore path data exceeds supported limit")
        return value

    while stack:
        _check(cancelled)
        dir_index, prefix = stack.pop()
        if dir_index >= len(dirs) or dir_index in visited_dirs:
            raise MalformedFormat("invalid or shared IoStore directory node")
        visited_dirs.add(dir_index)
        _name, child, _sibling, first_file = dirs[dir_index]
        file_index = first_file
        while file_index != none:
            _check(cancelled)
            if file_index >= len(files) or file_index in visited_files:
                raise MalformedFormat("invalid or shared IoStore file node")
            visited_files.add(file_index)
            name_index, next_file, user_data = files[file_index]
            if name_index >= len(strings):
                raise MalformedFormat("IoStore file name index is out of range")
            name = strings[name_index]
            path = child_path(prefix, name)
            if user_data >= entry_count:
                raise MalformedFormat("IoStore file chunk index is out of range")
            if user_data in paths:
                raise MalformedFormat("IoStore chunk has multiple file names")
            paths[user_data] = path
            file_index = next_file
        child_chain: list[int] = []
        child_seen: set[int] = set()
        while child != none:
            if child >= len(dirs) or child in visited_dirs or child in child_seen:
                raise MalformedFormat("invalid or cyclic IoStore directory tree")
            child_seen.add(child)
            child_chain.append(child)
            child = dirs[child][2]
        for child_index in reversed(child_chain):
            name_index = dirs[child_index][0]
            if name_index >= len(strings):
                raise MalformedFormat("IoStore directory name index is out of range")
            name = strings[name_index]
            stack.append((child_index, child_path(prefix, name)))
    return paths


def read_directory(
    stream: BinaryIO,
    size: int,
    *,
    cancelled: Callable[[], bool] | None = None,
    archive_key: ArchiveKey | None = None,
) -> IoStoreDirectory:
    header = _exact(stream, 0, HEADER_SIZE, size, cancelled)
    if header[:16] != MAGIC:
        raise UnsupportedFormat("not an Unreal IoStore archive")
    if size > MAX_INDEX_BYTES:
        raise UnsupportedFormat("IoStore index exceeds supported limit")
    version = header[16]
    if version not in range(2, 9):
        raise UnsupportedFormat("unknown IoStore version")
    toc_size, entries, block_count, block_entry_size = struct.unpack_from(
        "<IIII", header, 20
    )
    method_count, method_len, block_size, dir_size, partitions = struct.unpack_from(
        "<IIIII", header, 36
    )
    partition_size = struct.unpack_from("<Q", header, 88)[0]
    overflow_count = struct.unpack_from("<I", header, 96)[0]
    flags = header[80]
    encrypted = bool(flags & 2)
    if toc_size != HEADER_SIZE or block_entry_size != 12:
        raise MalformedFormat("invalid IoStore header sizes")
    if entries > MAX_ENTRIES or block_count > MAX_TOTAL_BLOCKS:
        raise UnsupportedFormat("IoStore table exceeds supported limits")
    if partitions > MAX_PARTITIONS:
        raise UnsupportedFormat("IoStore partition count exceeds limit")
    if not 1 <= block_size <= MAX_BLOCK_OUTPUT:
        raise MalformedFormat("invalid IoStore compression block size")
    if method_count > 32 or method_len > 64:
        raise UnsupportedFormat("IoStore method table exceeds supported limits")
    if dir_size > MAX_INDEX_BYTES:
        raise UnsupportedFormat("IoStore directory index exceeds supported limit")
    if encrypted and not flags & 8 and not dir_size and entries:
        raise UnsupportedFormat("encrypted IoStore container has no file-name index")
    if encrypted and dir_size % AES.block_size:
        raise MalformedFormat("encrypted IoStore directory index is not block aligned")
    if encrypted and archive_key is None:
        raise KeyRequired("Encrypted IoStore directory index requires a key")
    cursor = HEADER_SIZE

    def region(length: int, *, limit: int = MAX_INDEX_BYTES) -> bytes:
        nonlocal cursor
        if length < 0 or length > limit:
            raise UnsupportedFormat("IoStore declared region exceeds supported limit")
        value = _exact(stream, cursor, length, size, cancelled)
        cursor += length
        return value

    region(entries * 12, limit=MAX_INDEX_BYTES)
    offsets = region(entries * 10, limit=MAX_INDEX_BYTES)
    if version >= 4:
        seed_count = struct.unpack_from("<I", header, 84)[0]
        region(seed_count * 4)
    if version >= 5:
        region(overflow_count * 4)
    block_table = region(block_count * 12, limit=MAX_INDEX_BYTES)
    method_data = region(method_count * method_len, limit=MAX_INDEX_BYTES)
    methods = []
    for index in range(method_count):
        raw = method_data[index * method_len : (index + 1) * method_len]
        if b"\0" in raw:
            raw = raw.split(b"\0", 1)[0]
        try:
            methods.append(raw.decode("ascii", "strict"))
        except UnicodeDecodeError as method_error:
            raise MalformedFormat(
                "invalid IoStore compression method"
            ) from method_error
    accepted = {
        "zlib": "Zlib",
        "gzip": "Gzip",
        "zstd": "Zstd",
        "lz4": "LZ4",
        "oodle": "Oodle",
    }
    methods = [accepted.get(method.casefold(), "Unsupported") for method in methods]
    if flags & 4:
        hash_size = struct.unpack("<I", region(4))[0]
        if hash_size > MAX_INDEX_BYTES // 2:
            raise UnsupportedFormat("IoStore signed hash region exceeds limit")
        region(hash_size * 2 + block_count * 20)
    directory_data = region(dir_size)
    if encrypted:
        assert archive_key is not None
        directory_data = AES.new(archive_key.value, AES.MODE_ECB).decrypt(
            directory_data
        )
    meta_size = 33 if version < 8 else 24
    meta = region(entries * meta_size, limit=MAX_INDEX_BYTES)
    try:
        paths = (
            _directory_paths(directory_data, entries, cancelled, encrypted=encrypted)
            if flags & 8 and dir_size
            else {}
        )
    except ReadCancelled:
        raise
    except (MalformedFormat, UnsupportedFormat) as error:
        if encrypted:
            raise IncorrectKey(
                "IoStore key is incorrect or encryption is unverifiable"
            ) from error
        raise
    if not flags & 8 and not dir_size and entries:
        raise SkippedContent("IoStore container has no file-name index")
    if (not flags & 8 or not dir_size) and entries:
        raise UnsupportedFormat("IoStore container has no file names")
    chunks = []
    path_counts: dict[str, int] = {}
    for path in paths.values():
        path_counts[path] = path_counts.get(path, 0) + 1
    for index in range(entries):
        _check(cancelled)
        chunk_path = paths.get(index)
        if chunk_path is None:
            continue
        offset = int.from_bytes(offsets[index * 10 : index * 10 + 5], "big")
        length = int.from_bytes(offsets[index * 10 + 5 : index * 10 + 10], "big")
        hash_at = index * meta_size
        digest = meta[hash_at : hash_at + 20]
        chunk_error: Exception | None = None
        if unsafe_name(chunk_path):
            chunk_error = MalformedFormat("unsafe IoStore entry name")
        if path_counts[chunk_path] > 1:
            chunk_error = MalformedFormat("duplicate IoStore entry path")
        if offset + length > (block_count * block_size):
            chunk_error = MalformedFormat("IoStore chunk exceeds logical block space")
        chunks.append(
            IoStoreChunk(index, chunk_path, offset, length, digest, chunk_error)
        )
    covered_blocks = sum(
        0
        if chunk.size == 0
        else (chunk.offset + chunk.size - 1) // block_size
        - chunk.offset // block_size
        + 1
        for chunk in chunks
    )
    if covered_blocks > block_count + len(chunks):
        raise MalformedFormat("IoStore chunk block coverage exceeds supported bound")
    return IoStoreDirectory(
        version,
        entries,
        block_size,
        partitions,
        partition_size,
        tuple(methods),
        block_table,
        tuple(chunks),
        block_count,
        encrypted,
    )
