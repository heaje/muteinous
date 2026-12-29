"""Small synthetic IoStore builder independent of the production parser."""

from __future__ import annotations

import hashlib
import struct
import zlib
from collections.abc import Callable
from dataclasses import dataclass

import blake3


@dataclass(frozen=True, slots=True)
class IoStoreFixtureEntry:
    path: str
    content: bytes
    method: str = ""


def _string(value: str) -> bytes:
    raw = value.encode("utf-8") + b"\0"
    return struct.pack("<i", len(raw)) + raw


def _compress(
    method: str, data: bytes, compressor: Callable[[bytes], bytes] | None
) -> bytes:
    if compressor is not None:
        return compressor(data)
    if method == "Zlib":
        return zlib.compress(data)
    if method == "Gzip":
        import gzip

        return gzip.compress(data, mtime=0)
    if method == "Zstd":
        import compression.zstd

        return bytes(compression.zstd.compress(data))
    if method == "LZ4":
        import lz4.block  # type: ignore[import-untyped]

        return bytes(lz4.block.compress(data, store_size=False))
    return data


def build_iostore(
    entries: tuple[IoStoreFixtureEntry, ...],
    *,
    version: int = 8,
    block_size: int = 64 * 1024,
    method: str = "",
    compressor: Callable[[bytes], bytes] | None = None,
    hash_kind: str = "sha1",
    partition_size: int = 0,
    signed: bool = False,
    encrypted: bool = False,
    indexed: bool = True,
    seed_count: int = 0,
) -> tuple[bytes, dict[int, bytes]]:
    if not 1 <= block_size <= 0xFFFFFF:
        raise ValueError("invalid fixture block size")
    method_names = (method,) if method else ()
    method_len = max(
        (len(name.encode("ascii")) + 1 for name in method_names), default=0
    )
    blocks: list[tuple[int, int, int, int]] = []
    volumes: dict[int, bytearray] = {0: bytearray()}
    logical_offsets: list[tuple[int, int]] = []
    chunk_hashes: list[bytes] = []
    logical_data = bytearray()
    for entry in entries:
        offset = len(logical_data)
        logical_data.extend(entry.content)
        logical_offsets.append((offset, len(entry.content)))
        if hash_kind == "blake3":
            chunk_hashes.append(blake3.blake3(entry.content).digest()[:20])
        else:
            chunk_hashes.append(hashlib.sha1(entry.content).digest())
    for at in range(0, len(logical_data), block_size):
        piece = bytes(logical_data[at : at + block_size])
        stored = _compress(method, piece, compressor)
        if partition_size and len(volumes[max(volumes)]) + len(stored) > partition_size:
            partition = max(volumes) + 1
            volumes[partition] = bytearray()
        else:
            partition = max(volumes)
        local = len(volumes[partition])
        disk = partition * partition_size + local if partition_size else local
        volumes[partition].extend(stored)
        blocks.append((disk, len(stored), len(piece), 1 if method else 0))

    # Directory tree: root directory, flat file list, flat names table.
    dirs = struct.pack("<i", 1) + struct.pack(
        "<IIII", 0xFFFFFFFF, 0xFFFFFFFF, 0xFFFFFFFF, 0 if entries else 0xFFFFFFFF
    )
    file_data = b"".join(
        struct.pack(
            "<III", index, index + 1 if index + 1 < len(entries) else 0xFFFFFFFF, index
        )
        for index in range(len(entries))
    )
    names = struct.pack("<i", len(entries)) + b"".join(
        _string(entry.path) for entry in entries
    )
    dir_index = _string("") + dirs + struct.pack("<i", len(entries)) + file_data + names

    ids = b"".join(struct.pack("<QI", index + 1, 0) for index in range(len(entries)))
    offset_data = b"".join(
        start.to_bytes(5, "big") + length.to_bytes(5, "big")
        for start, length in logical_offsets
    )
    block_data = b"".join(
        disk.to_bytes(5, "little")
        + compressed.to_bytes(3, "little")
        + decoded.to_bytes(3, "little")
        + bytes((method_index,))
        for disk, compressed, decoded, method_index in blocks
    )
    method_data = b"".join(
        name.encode().ljust(method_len, b"\0") for name in method_names
    )
    flags = (
        (1 if method else 0)
        | (2 if encrypted else 0)
        | (4 if signed else 0)
        | (8 if indexed else 0)
    )
    if not indexed:
        dir_index = b""
    header = bytearray(144)
    header[:16] = b"-==--==--==--==-"
    header[16] = version
    struct.pack_into("<I", header, 20, 144)
    struct.pack_into("<I", header, 24, len(entries))
    struct.pack_into("<I", header, 28, len(blocks))
    struct.pack_into("<I", header, 32, 12)
    struct.pack_into("<I", header, 36, len(method_names))
    struct.pack_into("<I", header, 40, method_len)
    struct.pack_into("<I", header, 44, block_size)
    struct.pack_into("<I", header, 48, len(dir_index))
    struct.pack_into("<I", header, 52, max(volumes) + 1)
    struct.pack_into("<Q", header, 56, 0)
    header[80] = flags
    struct.pack_into("<I", header, 84, seed_count)
    struct.pack_into("<Q", header, 88, partition_size)
    out = bytearray(header)
    out.extend(ids)
    out.extend(offset_data)
    out.extend(bytes(seed_count * 4))
    out.extend(block_data)
    out.extend(method_data)
    if signed:
        out.extend(struct.pack("<I", 0))
        out.extend(bytes(len(blocks) * 20))
    out.extend(dir_index)
    for digest in chunk_hashes:
        out.extend(digest)
        out.extend(bytes(13 if version < 8 else 4))
    return bytes(out), {index: bytes(data) for index, data in volumes.items()}
