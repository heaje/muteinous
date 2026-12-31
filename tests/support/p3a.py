"""Synthetic P3A archive builder with an independent XXH64 implementation."""

import compression.zstd
import struct

import lz4.block  # type: ignore[import-untyped]

P1 = 11400714785074694791
P2 = 14029467366897019727
P3 = 1609587929392839161
P4 = 9650029242287828579
P5 = 2870177450012600261
MASK = (1 << 64) - 1


def xxh64(data: bytes) -> int:
    def rot(x: int, n: int) -> int:
        return ((x << n) | (x >> (64 - n))) & MASK

    def round_(acc: int, value: int) -> int:
        return rot((acc + value * P2) & MASK, 31) * P1 & MASK

    i = 0
    if len(data) >= 32:
        v1, v2, v3, v4 = (P1 + P2) & MASK, P2, 0, (-P1) & MASK
        while i <= len(data) - 32:
            v1 = round_(v1, int.from_bytes(data[i : i + 8], "little"))
            i += 8
            v2 = round_(v2, int.from_bytes(data[i : i + 8], "little"))
            i += 8
            v3 = round_(v3, int.from_bytes(data[i : i + 8], "little"))
            i += 8
            v4 = round_(v4, int.from_bytes(data[i : i + 8], "little"))
            i += 8
        h = (rot(v1, 1) + rot(v2, 7) + rot(v3, 12) + rot(v4, 18)) & MASK
        for value in (v1, v2, v3, v4):
            h = ((h ^ round_(0, value)) * P1 + P4) & MASK
    else:
        h = P5
    h = (h + len(data)) & MASK
    while i <= len(data) - 8:
        h = (
            rot(h ^ round_(0, int.from_bytes(data[i : i + 8], "little")), 27) * P1 + P4
        ) & MASK
        i += 8
    if i <= len(data) - 4:
        h = (
            rot(h ^ (int.from_bytes(data[i : i + 4], "little") * P1 & MASK), 23) * P2
            + P3
        ) & MASK
        i += 4
    while i < len(data):
        h = rot(h ^ (data[i] * P5 & MASK), 11) * P1 & MASK
        i += 1
    h ^= h >> 33
    h = h * P2 & MASK
    h ^= h >> 29
    h = h * P3 & MASK
    h ^= h >> 32
    return h & MASK


def build_p3a(
    entries: list[tuple[str, bytes, int]],
    *,
    version: int = 1200,
    dictionary: bytes | None = None,
    empty_without_frame: bool = False,
    alignment: int = 1,
) -> bytes:
    """Build records from (name, content, compression) tuples."""
    entry_size = 296 if version == 1100 else 304
    table_size = len(entries) * entry_size
    prefix_size = 32 + (16 if version == 1200 else 0)
    dictionary_blob = (
        b""
        if dictionary is None
        else b"P3ADICT\0" + struct.pack("<Q", len(dictionary)) + dictionary
    )
    offset = prefix_size + table_size + len(dictionary_blob)
    payloads: list[bytes] = []
    records = bytearray()
    for name, data, method in entries:
        offset = (offset + alignment - 1) // alignment * alignment
        if empty_without_frame and not data:
            packed = b""
        elif method == 0:
            packed = data
        elif method == 1:
            packed = lz4.block.compress(data, store_size=False)
        else:
            compressor = compression.zstd.ZstdCompressor(
                zstd_dict=(
                    compression.zstd.ZstdDict(
                        dictionary,
                        is_raw=not dictionary.startswith(b"\x37\xa4\x30\xec"),
                    )
                    if method == 3 and dictionary
                    else None
                )
            )
            packed = compressor.compress(data) + compressor.flush()
        field = name.encode().ljust(256, b"\0")
        records += field + struct.pack(
            "<QQQQQ", method, len(packed), len(data), offset, xxh64(packed)
        )
        if version == 1200:
            records += struct.pack("<Q", xxh64(data))
        payloads.append(packed)
        offset += len(packed)
    end = (offset + alignment - 1) // alignment * alignment
    header24 = b"PH3ARCV\0" + struct.pack(
        "<IIQ", int(dictionary is not None), version, len(entries)
    )
    header = header24 + struct.pack("<Q", xxh64(header24))
    extended = b""
    if version == 1200:
        tail = struct.pack("<II", 16, 304)
        extended = struct.pack("<Q", xxh64(tail)) + tail
    prefix = header + extended + records + dictionary_blob
    result = bytearray(prefix)
    for payload in payloads:
        result.extend(b"\0" * ((-len(result)) % alignment))
        result.extend(payload)
    result.extend(b"\0" * (end - len(result)))
    return bytes(result)
