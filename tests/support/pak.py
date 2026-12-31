"""Small synthetic standard-pak builder, independent of the production reader."""

from __future__ import annotations

import gzip
import hashlib
import struct
import zlib
from collections.abc import Callable
from dataclasses import dataclass

from Crypto.Cipher import AES


def _encrypt_blocks(parts: tuple[bytes, ...], key: bytes) -> tuple[bytes, ...]:
    cipher = AES.new(key, AES.MODE_ECB)
    return tuple(
        cipher.encrypt(part + bytes((-len(part)) % AES.block_size)) for part in parts
    )


@dataclass(frozen=True)
class PakFixtureEntry:
    path: str
    content: bytes
    method: str = ""
    block_size: int = 0
    encrypted: bool = False
    compressor: Callable[[bytes], bytes] | None = None
    deleted: bool = False


def _string(value: str) -> bytes:
    encoded = value.encode("utf-8") + b"\0"
    return struct.pack("<i", len(encoded)) + encoded


def build_pak(
    entries: tuple[PakFixtureEntry, ...],
    *,
    version: int = 5,
    mount: str = "../../../",
    encrypted_index: bool = False,
    key: bytes | None = None,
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
        if item.compressor is not None:
            stored_parts = tuple(item.compressor(part) for part in pieces)
        elif item.method == "Zlib":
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
        else:
            stored_parts = pieces
        encrypted = item.encrypted and key is not None
        clear_parts = stored_parts
        if encrypted:
            assert key is not None
            stored_parts = _encrypt_blocks(stored_parts, key)
        selector = (
            methods.index(item.method) + 1
            if version >= 8 and item.method
            # Before version 8 the method is a flag; 4 means custom (Oodle).
            else ({"": 0, "Zlib": 1, "Gzip": 2, "Oodle": 4}.get(item.method, 0))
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
        for part, clear_part in zip(stored_parts, clear_parts):
            block_ranges.append(
                (
                    cursor if version <= 4 else cursor - offset,
                    cursor + len(clear_part)
                    if version <= 4
                    else cursor - offset + len(clear_part),
                )
            )
            cursor += (
                (len(clear_part) + AES.block_size - 1) & ~(AES.block_size - 1)
                if encrypted
                else len(part)
            )
        stored = b"".join(stored_parts)
        if encrypted and item.method:
            stored_size = sum(
                (len(part) + AES.block_size - 1) & ~(AES.block_size - 1)
                for part in clear_parts
            )
        else:
            stored_size = len(stored) if item.method else len(item.content)
        digest = hashlib.sha1(stored if item.method else stored[:stored_size]).digest()
        flags = int(item.encrypted) | (int(item.deleted) << 1)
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
            stored_size,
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
            stored_size,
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
        if item.encrypted and not item.method:
            data.extend(bytes((-len(stored)) % AES.block_size))
        index_record = prefix
        records.append(_string(item.path) + index_record)
    index = _string(mount) + struct.pack("<I", len(entries)) + b"".join(records)
    index_hash = hashlib.sha1(index).digest()
    if encrypted_index and key is not None:
        index += bytes((-len(index)) % AES.block_size)
        index_hash = hashlib.sha1(index).digest()
        index = AES.new(key, AES.MODE_ECB).encrypt(index)
    index_offset = len(data)
    data.extend(index)
    footer = struct.pack("<IIQQ", 0x5A6F12E1, version, index_offset, len(index))
    footer += index_hash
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
    return build_v11_pak_many(
        (
            PakFixtureEntry(
                path,
                content,
                method=method,
                block_size=block_size,
                compressor=compressor,
            ),
        ),
        key=None,
        encrypted_index=False,
        version=version,
        compact_block_size=compact_block_size,
    )


def build_v11_pak_many(
    entries: tuple[PakFixtureEntry, ...],
    *,
    key: bytes | None = None,
    encrypted_index: bool = False,
    version: int = 11,
    compact_block_size: int | None = None,
) -> bytes:
    """Build a compact-entry/full-directory V10/V11 archive."""
    data = bytearray()
    methods = ("Zlib", "Gzip", "Zstd", "LZ4", "Oodle")
    blob = bytearray()
    directories: dict[str, list[tuple[str, int]]] = {}
    compact_sizes: list[int] = []
    for item in entries:
        if item.deleted:
            directory, basename = (
                item.path.rsplit("/", 1) if "/" in item.path else ("", item.path)
            )
            directories.setdefault(directory, []).append((basename, -(1 << 31)))
            continue
        entry_offset = len(data)
        block_size = item.block_size
        pieces = (
            tuple(
                item.content[start : start + block_size]
                for start in range(0, len(item.content), block_size)
            )
            if block_size
            else (item.content,)
        )
        if not item.content:
            pieces = ()
        if item.compressor is not None:
            clear_parts = tuple(item.compressor(part) for part in pieces)
        elif item.method == "Zlib":
            clear_parts = tuple(zlib.compress(part) for part in pieces)
        elif item.method == "Gzip":
            clear_parts = tuple(gzip.compress(part, mtime=0) for part in pieces)
        elif item.method == "LZ4":
            import lz4.block

            clear_parts = tuple(
                lz4.block.compress(part, store_size=False) for part in pieces
            )
        elif item.method == "Zstd":
            import compression.zstd

            clear_parts = tuple(compression.zstd.compress(part) for part in pieces)
        else:
            clear_parts = pieces
        encrypted = item.encrypted and key is not None
        if encrypted:
            assert key is not None
            stored_parts = _encrypt_blocks(clear_parts, key)
        else:
            stored_parts = clear_parts
        stored = b"".join(stored_parts)
        selector = methods.index(item.method) + 1 if item.method else 0
        block_count = len(stored_parts) if selector else 0
        stored_size = (
            sum((len(part) + 15) & ~15 for part in clear_parts)
            if encrypted and selector
            else (len(stored) if selector else len(item.content))
        )
        digest_data = stored if selector else stored[:stored_size]
        digest = hashlib.sha1(digest_data).digest()
        header_size = 24 + 4 + 20 + (4 + 16 * block_count if selector else 0) + 5
        ranges = []
        position = header_size
        for clear_part in clear_parts:
            ranges.append((position, position + len(clear_part)))
            position += (len(clear_part) + 15) & ~15 if encrypted else len(clear_part)
        local = (
            struct.pack("<QQQI", 0, stored_size, len(item.content), selector) + digest
        )
        if selector:
            local += struct.pack("<I", block_count)
            local += b"".join(struct.pack("<QQ", *pair) for pair in ranges)
        local += bytes((int(item.encrypted),)) + struct.pack("<I", block_size)
        data.extend(local)
        data.extend(stored)
        if encrypted and not selector:
            data.extend(bytes((-len(stored)) % 16))
        reference = len(blob)
        compact_size = block_size if compact_block_size is None else compact_block_size
        compact_sizes.append(compact_size)
        block_code = (
            compact_size // 2048
            if compact_size and compact_size % 2048 == 0 and compact_size // 2048 < 63
            else (63 if compact_size else 0)
        )
        compact_bits = (
            (1 << 31)
            | (1 << 30)
            | (int(encrypted) << 22)
            | (selector << 23)
            | block_code
        )
        if selector:
            compact_bits |= block_count << 6
        compact = struct.pack("<I", compact_bits)
        if block_code == 63:
            compact += struct.pack("<I", compact_size)
        compact += struct.pack("<II", entry_offset, len(item.content))
        if selector:
            compact += struct.pack("<Q", stored_size)
            compact += b"".join(struct.pack("<I", len(part)) for part in clear_parts)
        blob.extend(compact)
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
    secondary_bytes = bytes(secondary)
    secondary_hash_input = secondary_bytes
    secondary_stored = secondary_bytes
    if encrypted_index and key is not None:
        secondary_hash_input += bytes((-len(secondary_hash_input)) % 16)
        secondary_stored = AES.new(key, AES.MODE_ECB).encrypt(secondary_hash_input)
    primary_prefix = _string("../../../") + struct.pack("<IQII", len(entries), 0, 0, 1)
    primary_size = len(primary_prefix) + 16 + 20 + 4 + len(blob) + 4
    primary_stored_size = (
        (primary_size + AES.block_size - 1) & ~(AES.block_size - 1)
        if encrypted_index and key is not None
        else primary_size
    )
    secondary_offset = index_offset + primary_stored_size
    primary = (
        primary_prefix
        + struct.pack("<QQ", secondary_offset, len(secondary_stored))
        + hashlib.sha1(secondary_hash_input).digest()
        + struct.pack("<I", len(blob))
        + blob
        + struct.pack("<I", 0)
    )
    primary_hash_input = primary
    primary_stored = primary
    if encrypted_index and key is not None:
        primary_hash_input += bytes((-len(primary_hash_input)) % AES.block_size)
        primary_stored = AES.new(key, AES.MODE_ECB).encrypt(primary_hash_input)
    if len(primary) != primary_size:
        raise AssertionError("synthetic V11 primary index size mismatch")
    data.extend(primary_stored)
    data.extend(secondary_stored)
    footer = struct.pack(
        "<IIQQ", 0x5A6F12E1, version, index_offset, len(primary_stored)
    )
    footer += hashlib.sha1(primary_hash_input).digest()
    footer = bytes(16) + bytes((int(encrypted_index),)) + footer
    footer += b"".join(name.encode().ljust(32, b"\0") for name in methods)
    data.extend(footer)
    return bytes(data)
