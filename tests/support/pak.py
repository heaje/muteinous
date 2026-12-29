"""Small synthetic standard-pak builder, independent of the production reader."""

from __future__ import annotations

import gzip
import hashlib
import struct
import zlib
from collections.abc import Callable
from dataclasses import dataclass


@dataclass(frozen=True)
class PakFixtureEntry:
    path: str
    content: bytes
    method: str = ""
    block_size: int = 0
    encrypted: bool = False
    compressor: Callable[[bytes], bytes] | None = None


def _string(value: str) -> bytes:
    encoded = value.encode("utf-8") + b"\0"
    return struct.pack("<i", len(encoded)) + encoded


def build_pak(
    entries: tuple[PakFixtureEntry, ...],
    *,
    version: int = 5,
    mount: str = "../../../",
    encrypted_index: bool = False,
    frozen: bool = False,
    v8_four_slots: bool = False,
    index_offsets: tuple[int | None, ...] | None = None,
) -> bytes:
    if index_offsets is not None and len(index_offsets) != len(entries):
        raise ValueError("index_offsets must match the number of entries")
    methods = ("Zlib", "Gzip", "Zstd", "LZ4", "Oodle")
    method_slots = (
        (4 if v8_four_slots else 5) if version == 8 else (5 if version >= 8 else 0)
    )
    records: list[bytes] = []
    data = bytearray()
    for item_index, item in enumerate(entries):
        pieces = (
            tuple(
                item.content[start : start + item.block_size]
                for start in range(0, len(item.content), item.block_size)
            )
            if item.block_size
            else (item.content,)
        )
        if not item.content:
            pieces = ()
        if item.method == "Zlib":
            stored_parts = tuple(zlib.compress(part) for part in pieces)
        elif item.method == "Gzip":
            stored_parts = tuple(gzip.compress(part, mtime=0) for part in pieces)
        elif item.method == "LZ4":
            import lz4.block  # type: ignore[import-untyped]

            stored_parts = tuple(
                lz4.block.compress(part, store_size=False) for part in pieces
            )
        elif item.method == "Zstd":
            import compression.zstd

            stored_parts = tuple(compression.zstd.compress(part) for part in pieces)
        elif item.method == "Oodle" and item.compressor is not None:
            stored_parts = tuple(item.compressor(part) for part in pieces)
        else:
            stored_parts = pieces
        selector = (
            methods.index(item.method) + 1
            if version >= 8 and item.method
            else ({"": 0, "Zlib": 1, "Gzip": 2}.get(item.method, 0))
        )
        block_count = len(stored_parts) if item.method else 0
        width = 1 if version == 8 and method_slots == 4 else 4
        header_size = 24 + width + (8 if version == 1 else 0) + 20
        header_size += (
            (4 + 16 * block_count + 5)
            if version >= 3 and selector
            else (5 if version >= 3 else 0)
        )
        offset = len(data)
        payload_start = offset + header_size
        block_ranges = []
        cursor = payload_start
        for part in stored_parts:
            block_ranges.append(
                (
                    cursor if version <= 4 else cursor - offset,
                    cursor + len(part) if version <= 4 else cursor - offset + len(part),
                )
            )
            cursor += len(part)
        stored = b"".join(stored_parts)
        digest = hashlib.sha1(stored).digest()
        flags = int(item.encrypted)
        block_table = (
            struct.pack("<I", block_count)
            + b"".join(struct.pack("<QQ", start, end) for start, end in block_ranges)
            if selector and version >= 3
            else b""
        )
        trailer = struct.pack("<BI", flags, item.block_size) if version >= 3 else b""
        index_offset = offset
        if index_offsets is not None:
            override = index_offsets[item_index]
            if override is not None:
                index_offset = override
        prefix = _record_prefix(
            index_offset,
            len(stored),
            len(item.content),
            selector,
            width,
            version,
            digest,
            block_table=block_table,
            trailer=trailer,
        )
        local = _record_prefix(
            0,
            len(stored),
            len(item.content),
            selector,
            width,
            version,
            digest,
            block_table=block_table,
            trailer=trailer,
        )
        if len(local) != header_size:
            raise AssertionError("synthetic local header size mismatch")
        data.extend(local)
        data.extend(stored)
        index_record = prefix
        records.append(_string(item.path) + index_record)
    index = _string(mount) + struct.pack("<I", len(entries)) + b"".join(records)
    index_offset = len(data)
    data.extend(index)
    footer = struct.pack("<IIQQ", 0x5A6F12E1, version, index_offset, len(index))
    footer += hashlib.sha1(index).digest()
    if version == 9:
        footer += bytes((int(frozen),))
    if version >= 8:
        names = methods[:method_slots]
        footer += b"".join(name.encode().ljust(32, b"\0") for name in names)
    if version >= 7:
        data.extend(bytes(16))
    if version >= 4:
        data.extend(bytes((int(encrypted_index),)))
    data.extend(footer)
    return bytes(data)


def _record_prefix(
    offset: int,
    stored: int,
    size: int,
    selector: int,
    width: int,
    version: int,
    digest: bytes,
    *,
    block_table: bytes,
    trailer: bytes,
) -> bytes:
    result = struct.pack("<QQQ", offset, stored, size)
    result += struct.pack("<B" if width == 1 else "<I", selector)
    if version == 1:
        result += struct.pack("<Q", 0)
    return result + digest + block_table + trailer


def build_v11_pak(
    path: str,
    content: bytes,
    *,
    method: str = "",
    block_size: int = 0,
    version: int = 11,
    compact_block_size: int | None = None,
    compressor: Callable[[bytes], bytes] | None = None,
) -> bytes:
    """Build a compact-entry/full-directory V10/V11 archive with one file."""
    data = bytearray()
    methods = ("Zlib", "Gzip", "Zstd", "LZ4", "Oodle")
    pieces = (
        tuple(
            content[start : start + block_size]
            for start in range(0, len(content), block_size)
        )
        if block_size
        else (content,)
    )
    if method == "Zlib":
        stored_parts = tuple(zlib.compress(part) for part in pieces)
    elif method == "Gzip":
        stored_parts = tuple(gzip.compress(part, mtime=0) for part in pieces)
    elif method == "LZ4":
        import lz4.block

        stored_parts = tuple(
            lz4.block.compress(part, store_size=False) for part in pieces
        )
    elif method == "Zstd":
        import compression.zstd

        stored_parts = tuple(compression.zstd.compress(part) for part in pieces)
    elif method == "Oodle" and compressor is not None:
        stored_parts = tuple(compressor(part) for part in pieces)
    else:
        stored_parts = pieces
    stored = b"".join(stored_parts)
    digest = hashlib.sha1(stored).digest()
    selector = methods.index(method) + 1 if method else 0
    block_count = len(stored_parts) if selector else 0
    header_size = 24 + 4 + 20 + (4 + 16 * block_count if selector else 0) + 5
    ranges = []
    position = header_size
    for part in stored_parts:
        ranges.append((position, position + len(part)))
        position += len(part)
    local = struct.pack("<QQQI", 0, len(stored), len(content), selector) + digest
    if selector:
        local += struct.pack("<I", block_count)
        local += b"".join(struct.pack("<QQ", *pair) for pair in ranges)
    local += b"\0" + struct.pack("<I", block_size)
    data.extend(local)
    data.extend(stored)
    index_offset = len(data)
    directory_name, basename = path.rsplit("/", 1) if "/" in path else ("", path)
    secondary = struct.pack("<I", 1) + _string(
        f"/{directory_name}/" if directory_name else "/"
    )
    secondary += struct.pack("<I", 1) + _string(basename) + struct.pack("<i", 0)
    compact_size = block_size if compact_block_size is None else compact_block_size
    block_code = (
        compact_size // 2048
        if compact_size and compact_size % 2048 == 0 and compact_size // 2048 < 63
        else (63 if compact_size else 0)
    )
    compact_bits = (1 << 31) | (1 << 30) | (selector << 23) | block_code
    if selector:
        compact_bits |= block_count << 6
    compact = struct.pack("<I", compact_bits)
    if block_code == 63:
        compact += struct.pack("<I", compact_size)
    compact += struct.pack("<II", 0, len(content))
    if selector:
        compact += struct.pack("<Q", len(stored))
        compact += b"".join(struct.pack("<I", len(part)) for part in stored_parts)
    primary_prefix = _string("../../../") + struct.pack("<IQII", 1, 0, 0, 1)
    primary_size = len(primary_prefix) + 8 + 8 + 20 + 4 + len(compact) + 4
    secondary_offset = index_offset + primary_size
    primary = primary_prefix + struct.pack("<QQ", secondary_offset, len(secondary))
    primary += hashlib.sha1(secondary).digest()
    primary += struct.pack("<I", len(compact)) + compact + struct.pack("<I", 0)
    if len(primary) != primary_size:
        raise AssertionError("synthetic V11 primary index size mismatch")
    data.extend(primary)
    data.extend(secondary)
    footer = struct.pack("<IIQQ", 0x5A6F12E1, version, index_offset, len(primary))
    footer += hashlib.sha1(primary).digest()
    footer += b"".join(name.encode().ljust(32, b"\0") for name in methods)
    data.extend(footer)
    return bytes(data)


def build_v11_pak_many(entries: tuple[PakFixtureEntry, ...]) -> bytes:
    """Build a stored-entry V11 archive with a full-directory index."""
    data = bytearray()
    blob = bytearray()
    directories: dict[str, list[tuple[str, int]]] = {}
    for item in entries:
        position = len(data)
        content = item.content
        data.extend(
            struct.pack("<QQQI", 0, len(content), len(content), 0)
            + hashlib.sha1(content).digest()
            + b"\0"
            + struct.pack("<I", 0)
        )
        data.extend(content)
        reference = len(blob)
        blob.extend(struct.pack("<III", (1 << 31) | (1 << 30), position, len(content)))
        directory, basename = (
            item.path.rsplit("/", 1) if "/" in item.path else ("", item.path)
        )
        directories.setdefault(directory, []).append((basename, reference))

    secondary = bytearray(struct.pack("<I", len(directories)))
    for directory, files in directories.items():
        secondary.extend(_string(f"/{directory}/" if directory else "/"))
        secondary.extend(struct.pack("<I", len(files)))
        for basename, reference in files:
            secondary.extend(_string(basename))
            secondary.extend(struct.pack("<i", reference))

    index_offset = len(data)
    prefix = _string("../../../") + struct.pack("<IQII", len(entries), 0, 0, 1)
    primary_size = len(prefix) + 16 + 20 + 4 + len(blob) + 4
    secondary_offset = index_offset + primary_size
    primary = (
        prefix
        + struct.pack("<QQ", secondary_offset, len(secondary))
        + hashlib.sha1(secondary).digest()
        + struct.pack("<I", len(blob))
        + blob
        + struct.pack("<I", 0)
    )
    if len(primary) != primary_size:
        raise AssertionError("synthetic V11 primary index size mismatch")
    data.extend(primary)
    data.extend(secondary)
    methods = ("Zlib", "Gzip", "Zstd", "LZ4", "Oodle")
    footer = struct.pack("<IIQQ", 0x5A6F12E1, 11, index_offset, len(primary))
    footer += hashlib.sha1(primary).digest()
    footer += b"".join(name.encode().ljust(32, b"\0") for name in methods)
    data.extend(footer)
    return bytes(data)
