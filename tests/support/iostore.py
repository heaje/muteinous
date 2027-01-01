"""Small synthetic IoStore builder independent of the production parser."""

from __future__ import annotations

import hashlib
import struct
import zlib
from collections.abc import Callable
from dataclasses import dataclass

import blake3
from Crypto.Cipher import AES

from muteinous.core.archive_key import ArchiveKey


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
    archive_key: ArchiveKey | None = None,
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
        disk_data = stored
        disk_size = (len(stored) + 15) & ~15 if encrypted else len(stored)
        if encrypted:
            if archive_key is None:
                raise ValueError("encrypted fixture requires an archive key")
            disk_data += bytes([0xA5]) * (disk_size - len(stored))
            disk_data = AES.new(archive_key.value, AES.MODE_ECB).encrypt(disk_data)
        if partition_size and len(volumes[max(volumes)]) + disk_size > partition_size:
            partition = max(volumes) + 1
            volumes[partition] = bytearray()
        else:
            partition = max(volumes)
        local = len(volumes[partition])
        disk = partition * partition_size + local if partition_size else local
        volumes[partition].extend(disk_data)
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
    if encrypted and dir_index:
        if archive_key is None:
            raise ValueError("encrypted fixture requires an archive key")
        dir_index += bytes([0xA5]) * (-len(dir_index) % 16)
        dir_index = AES.new(archive_key.value, AES.MODE_ECB).encrypt(dir_index)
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


def build_cooked_soundwave(
    *,
    layout: int = 52,
    bulk_padding: bool = False,
    seek_block: bool = False,
    channels: int = 1,
    sample_rate: int = 48_000,
    samples: int = 3_840,
    payload: bytes = bytes(256),
    codec: str = "BINKA",
    duplicate_export: bool = False,
    bulk_chunks: int = 1,
) -> tuple[bytes, bytes]:
    """Build a small UE5 SoundWave package and its streamed bulk suffix."""
    if layout not in (44, 52):
        raise ValueError("unsupported fixture summary layout")
    if bulk_chunks < 1:
        raise ValueError("bulk_chunks must be positive")
    audio_block = b"\x99\x99" + struct.pack("<H", len(payload)) + payload
    if layout == 44:
        seek_count = 1
        header_seek = struct.pack("<H", 0)
        external = audio_block
        seek_bytes = len(header_seek)
        seek_block_bytes = b""
    else:
        seek_count = 0
        header_seek = b""
        seek_block_bytes = (
            b"SEEK" + struct.pack("<BHIi", 1, 0, 0, 1) + struct.pack("<H", 0)
            if seek_block
            else b""
        )
        external = seek_block_bytes + audio_block
        seek_bytes = 2 if seek_block else 0
    total_size = 28 + seek_bytes + len(audio_block)
    stream_header = b"ABEU" + struct.pack(
        "<BBHIIHHIHH",
        1,
        channels,
        0,
        sample_rate,
        samples,
        max(1024, len(payload)),
        1,
        total_size,
        seek_count,
        1,
    )
    inline = stream_header + header_seek
    pieces = [
        external[
            i * len(external) // bulk_chunks : (i + 1) * len(external) // bulk_chunks
        ]
        for i in range(bulk_chunks)
    ]
    names = b""
    encoded_codec = codec.encode("ascii")
    names += struct.pack("<IIQ", 1, len(encoded_codec), 0xC1640000)
    names += bytes(8) + bytes((0, len(encoded_codec))) + encoded_codec
    names_end_offset = layout + len(names)
    bulk_map = b""
    if layout == 52:
        entry = struct.pack("<qqqII", 0, -1, len(inline), 0x40, 0)
        bulk_offset = 0
        for piece in pieces:
            entry += struct.pack("<qqqII", bulk_offset, -1, len(piece), 0x10501, 0)
            bulk_offset += len(piece)
        if bulk_padding:
            bulk_map = (
                struct.pack("<Q", 4) + bytes(4) + struct.pack("<Q", len(entry)) + entry
            )
        else:
            bulk_map = struct.pack("<Q", len(entry)) + entry
    imported = names_end_offset + len(bulk_map)
    export_map = imported
    export_count = 2 if duplicate_export else 1
    bundle = export_map + 72 * export_count
    body_start = bundle
    body = struct.pack("<iII", bulk_chunks + 1, 0, 0)
    if layout == 44:
        body += struct.pack("<iIIIq", 1, 0x40, len(inline), len(inline), 0)
        body += inline + struct.pack("<ii", len(inline), len(inline))
        for piece in pieces:
            body += struct.pack("<iIIIq", 1, 0x10501, len(piece), len(piece), 0)
            body += struct.pack("<ii", len(piece), len(piece))
    else:
        body += struct.pack("<Ii", 5 if bulk_padding else 1, 0) + inline
        body += struct.pack("<ii", len(inline), len(inline))
        for index in range(bulk_chunks):
            piece = pieces[index]
            body += struct.pack("<Ii", 3, index + 1)
            body += struct.pack("<iiI", len(piece), len(piece), 0)
    package = bytearray(body_start + len(body))
    struct.pack_into("<II", package, 0, 0, 128)
    struct.pack_into("<I", package, 20, 128)
    struct.pack_into("<iiii", package, 24, imported, 0, export_map, bundle)
    package[layout : layout + len(names)] = names
    package[names_end_offset:imported] = bulk_map
    serial_offset = body_start - 128 if layout == 52 else body_start
    for index in range(export_count):
        record = export_map + index * 72
        struct.pack_into("<QQ", package, record, serial_offset, len(body))
        struct.pack_into("<Q", package, record + 32, 0x44F26264628E498D)
    package[body_start:] = body
    return bytes(package), external
