"""Synthetic BIFF V1 archive builder."""

import struct
import zlib


def build_bif(entries: list[tuple[int, bytes, int]]) -> bytes:
    table_offset = 20
    data_offset = table_offset + 16 * len(entries)
    table = bytearray()
    payload = bytearray()
    for index, data, resource_type in entries:
        table.extend(
            struct.pack(
                "<IIIHH", index, data_offset + len(payload), len(data), resource_type, 0
            )
        )
        payload.extend(data)
    return (
        b"BIFFV1  "
        + struct.pack("<III", len(entries), 0, table_offset)
        + table
        + payload
    )


def build_compressed_bif(entries: list[tuple[int, bytes, int]]) -> bytes:
    plain = build_bif(entries)
    name = b"synthetic.bif"
    compressed = zlib.compress(plain)
    return (
        b"BIF V1.0"
        + struct.pack("<I", len(name))
        + name
        + struct.pack("<II", len(plain), len(compressed))
        + compressed
    )


def build_block_compressed_bif(
    entries: list[tuple[int, bytes, int]], block_size: int = 13
) -> bytes:
    plain = build_bif(entries)
    blocks = bytearray()
    for offset in range(0, len(plain), block_size):
        block = plain[offset : offset + block_size]
        compressed = zlib.compress(block)
        blocks.extend(struct.pack("<II", len(block), len(compressed)))
        blocks.extend(compressed)
    return b"BIFCV1.0" + struct.pack("<I", len(plain)) + blocks
