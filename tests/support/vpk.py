from __future__ import annotations

import hashlib
import struct
import zlib
from collections.abc import Sequence


def build_vpk(
    name: str,
    content: bytes,
    *,
    version: int = 1,
    preload_size: int = 0,
    chunked: bool = False,
    entries: Sequence[tuple[str, bytes, int, bool]] | None = None,
) -> tuple[bytes, bytes | None]:
    members = entries or ((name, content, preload_size, chunked),)
    trees: dict[str, list[tuple[str, bytes, int, int, int, int]]] = {}
    chunk_data = bytearray()
    embedded = bytearray()
    for entry_name, entry_content, entry_preload_size, entry_chunked in members:
        dot = entry_name.rfind(".")
        extension = entry_name[dot + 1 :] if dot >= 0 else " "
        stem = entry_name[:dot] if dot >= 0 else entry_name
        preload = entry_content[:entry_preload_size]
        data = entry_content[entry_preload_size:]
        archive_index = 0 if entry_chunked else 0x7FFF
        target = chunk_data if entry_chunked else embedded
        offset = len(target)
        target.extend(data)
        trees.setdefault(extension, []).append(
            (stem, entry_content, len(preload), archive_index, offset, len(data))
        )
    tree = bytearray()
    for extension, records in trees.items():
        tree.extend(extension.encode() + b"\0")
        tree.extend(b" \0")
        for (
            stem,
            entry_content,
            preload_size_item,
            archive_index,
            offset,
            data_size,
        ) in records:
            preload = entry_content[:preload_size_item]
            tree.extend(stem.encode() + b"\0")
            tree.extend(
                struct.pack(
                    "<IHHIIH",
                    zlib.crc32(entry_content) & 0xFFFFFFFF,
                    len(preload),
                    archive_index,
                    offset,
                    data_size,
                    0xFFFF,
                )
            )
            tree.extend(preload)
        tree.extend(b"\0\0")
    tree.extend(b"\0")
    header = struct.pack("<III", 0x55AA1234, version, len(tree))
    if version == 2:
        header += struct.pack("<IIII", len(embedded), 0, 0, 0)
    return header + tree + embedded, bytes(chunk_data) if chunk_data else None


def build_vpk_set(
    entries: list[tuple[str, bytes, int, int | None]],
    *,
    version: int = 2,
    piece: int | None = None,
    pad: int = 0,
) -> tuple[bytes, dict[int, bytes]]:
    grouped: dict[
        tuple[bytes, bytes], list[tuple[bytes, bytes, int, int, int, int]]
    ] = {}
    embedded = bytearray()
    chunks: dict[int, bytearray] = {}
    for name, content, preload_len, chunk_index in entries:
        dot = name.rfind(".")
        ext = name[dot + 1 :] if dot >= 0 else " "
        fullstem = name[:dot] if dot >= 0 else name
        directory, _, stem_text = fullstem.rpartition("/")
        ext_raw, dir_raw = ext.encode(), (directory or " ").encode()
        preload, data = content[:preload_len], content[preload_len:]
        key = 0x7FFF if chunk_index is None else chunk_index
        blob = (
            embedded
            if chunk_index is None
            else chunks.setdefault(chunk_index, bytearray())
        )
        offset = len(blob)
        blob.extend(data)
        blob.extend(b"P" * pad)
        grouped.setdefault((ext_raw, dir_raw), []).append(
            (stem_text.encode(), content, len(preload), key, offset, len(data))
        )
    tree = bytearray()
    for (extension_bytes, directory_bytes), records in grouped.items():
        tree.extend(extension_bytes + b"\0" + directory_bytes + b"\0")
        for record_stem, content_bytes, plen, key, offset, size in records:
            tree.extend(
                record_stem
                + b"\0"
                + struct.pack(
                    "<IHHIIH",
                    zlib.crc32(content_bytes) & 0xFFFFFFFF,
                    plen,
                    key,
                    offset,
                    size,
                    0xFFFF,
                )
                + content_bytes[:plen]
            )
        tree.extend(b"\0\0")
    tree.extend(b"\0")
    prefix = struct.pack("<III", 0x55AA1234, version, len(tree))
    if version == 1:
        return prefix + tree + embedded, {k: bytes(v) for k, v in chunks.items()}
    if piece is None:
        return prefix + struct.pack(
            "<IIII", len(embedded), 0, 0, 0
        ) + tree + embedded, {k: bytes(v) for k, v in chunks.items()}
    records_raw = bytearray()
    sections = [(0x7FFF, bytes(embedded)), *[(k, bytes(v)) for k, v in chunks.items()]]
    for key, section in sections:
        for offset in range(0, len(section), piece):
            data = section[offset : offset + piece]
            records_raw.extend(
                struct.pack(
                    "<III16s", key, offset, len(data), hashlib.md5(data).digest()
                )
            )
    other_size = 48
    header = prefix + struct.pack(
        "<IIII", len(embedded), len(records_raw), other_size, 0
    )
    first = header + tree + embedded + records_raw
    first_two = hashlib.md5(tree).digest() + hashlib.md5(records_raw).digest()
    hashes = first_two + hashlib.md5(first + first_two).digest()
    return first + hashes, {k: bytes(v) for k, v in chunks.items()}
