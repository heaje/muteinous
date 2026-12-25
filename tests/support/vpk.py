from __future__ import annotations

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
