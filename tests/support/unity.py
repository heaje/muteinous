"""Synthetic UnityFS bundles, serialized objects and AudioClip data."""

from __future__ import annotations

import struct

import lz4.block  # type: ignore[import-untyped]


def _lzma_literals(data: bytes) -> bytes:
    low, rng, cache, pending, out = 0, 0xFFFFFFFF, 0, 1, bytearray()
    probs: dict[tuple[object, ...], int] = {}

    def shift() -> None:
        nonlocal low, cache, pending
        if low < 0xFF000000 or low >= 1 << 32:
            carry, byte = low >> 32, cache
            while pending:
                out.append((byte + carry) & 0xFF)
                byte = 0xFF
                pending -= 1
            cache = (low >> 24) & 0xFF
        pending += 1
        low = (low & 0x00FFFFFF) << 8

    def bit(key: tuple[object, ...], value: int) -> None:
        nonlocal low, rng
        prob = probs.get(key, 1024)
        bound = (rng >> 11) * prob
        if value:
            low += bound
            rng -= bound
            probs[key] = prob - (prob >> 5)
        else:
            rng = bound
            probs[key] = prob + ((2048 - prob) >> 5)
        while rng < 1 << 24:
            rng <<= 8
            shift()

    previous = 0
    for position, byte in enumerate(data):
        bit(("match", position & 3), 0)
        node = 1
        for index in range(7, -1, -1):
            value = (byte >> index) & 1
            bit(("lit", previous >> 5, node), value)
            node = node * 2 + value
        previous = byte
    for _ in range(5):
        shift()
    return bytes(out)


def _lzma(data: bytes, dictionary_size: int = 1 << 23) -> bytes:
    return struct.pack("<BI", 0x5D, dictionary_size) + _lzma_literals(data)


def audio_clip(
    source: str, audio_size: int, *, name: str = "voice", odd: bool = False
) -> bytes:
    result = bytearray()

    def aligned_string(value: str) -> None:
        raw = value.encode()
        result.extend(struct.pack(">i", len(raw)))
        result.extend(raw)
        result.extend(bytes((-len(result)) & 3))

    aligned_string(name)
    result.extend(struct.pack(">4if", 0, 1, 8000, 16, 1.0))
    result.extend(b"\0\0")
    result.extend(bytes((-len(result)) & 3))
    result.extend(struct.pack(">i", 0))
    result.extend(b"\0\0\0")
    result.extend(bytes((-len(result)) & 3))
    aligned_string(source)
    result.extend(struct.pack(">QQi", 0, audio_size, 0))
    if odd:
        result.extend(b"x")
    return bytes(result)


def serialized_file(
    clips: list[tuple[int, bytes]],
    *,
    version: int = 21,
    type_tree: bool = False,
    file_data: bytes = b"",
    extra_types: tuple[int, ...] = (),
    object_type_indexes: tuple[int, ...] | None = None,
) -> bytes:
    metadata = bytearray(b"2021.3.20f1\0")
    metadata.extend(struct.pack(">iB", 0, int(type_tree)))
    class_ids = (83, *extra_types)
    metadata.extend(struct.pack(">i", len(class_ids)))
    for class_id in class_ids:
        metadata.extend(struct.pack(">iBh", class_id, 0, -1))
        metadata.extend(bytes(16))
        if type_tree:
            metadata.extend(struct.pack(">ii", 0, 0))
            if version >= 21:
                metadata.extend(struct.pack(">i", 0))
    metadata.extend(struct.pack(">i", len(clips)))
    metadata_start = 48 if version >= 22 else 20
    while (metadata_start + len(metadata)) & 3:
        metadata.append(0)
    data = bytearray(file_data)
    records: list[bytes] = []
    if object_type_indexes is None:
        object_type_indexes = (0,) * len(clips)
    for (path_id, obj), type_index in zip(clips, object_type_indexes):
        byte_start = len(data)
        data.extend(obj)
        records.append(
            struct.pack(">q", path_id)
            + struct.pack(">q" if version >= 22 else ">I", byte_start)
            + struct.pack(">Ii", len(obj), type_index)
        )
    metadata.extend(b"".join(records))
    data_offset = metadata_start + len(metadata)
    file_size = data_offset + len(data)
    if version >= 22:
        header = struct.pack(
            ">4IB3xIqqq",
            len(metadata),
            0xFFFFFFFF,
            version,
            0xFFFFFFFF,
            1,
            len(metadata),
            file_size,
            data_offset,
            0,
        )
    else:
        header = struct.pack(
            ">4IB3x", len(metadata), file_size, version, data_offset, 1
        )
    return header + bytes(metadata_start - len(header)) + bytes(metadata) + bytes(data)


def unity_bundle(
    nodes: list[tuple[str, bytes, int]],
    *,
    compression: int = 2,
    block_size: int = 1024 * 1024,
    flags: int = 0,
    revision: str = "2021.3.20f1",
    info_at_end: bool = False,
    lzma_dictionary_size: int = 1 << 23,
    block_modes: list[int] | None = None,
    declared_block_sizes: list[int] | None = None,
) -> bytes:
    payload = b"".join(data for _, data, _ in nodes)
    entries: list[bytes] = []
    offset = 0
    for name, data, node_flags in nodes:
        entries.append(
            struct.pack(">qqI", offset, len(data), node_flags) + name.encode() + b"\0"
        )
        offset += len(data)
    blocks = [
        payload[index : index + block_size]
        for index in range(0, len(payload), block_size)
    ]
    modes = block_modes or [compression] * len(blocks)
    if len(modes) != len(blocks):
        raise ValueError("one compression mode is required per block")
    declared_sizes = declared_block_sizes or list(map(len, blocks))
    if len(declared_sizes) != len(blocks):
        raise ValueError("one declared size is required per block")
    encoded_blocks = [
        block
        if mode == 0
        else _lzma(block, lzma_dictionary_size)
        if mode == 1
        else lz4.block.compress(block, store_size=False)
        for block, mode in zip(blocks, modes)
    ]
    info = bytearray(bytes(16) + struct.pack(">I", len(blocks)))
    for raw, encoded, mode, declared_size in zip(
        blocks, encoded_blocks, modes, declared_sizes
    ):
        info.extend(struct.pack(">IIH", declared_size, len(encoded), mode))
    info.extend(struct.pack(">I", len(nodes)))
    info.extend(b"".join(entries))
    info_bytes = bytes(info)
    info_encoded = (
        info_bytes
        if compression == 0
        else _lzma(info_bytes, lzma_dictionary_size)
        if compression == 1
        else lz4.block.compress(info_bytes, store_size=False)
    )
    prefix = (
        b"UnityFS\0" + struct.pack(">I", 7) + b"2021.3\0" + revision.encode() + b"\0"
    )
    header_length = len(prefix) + 20
    aligned_end = (header_length + 15) & ~15
    flags |= 0x40
    if info_at_end:
        flags |= 0x80
    if info_at_end:
        data_start = (aligned_end + 15) & ~15 if flags & 0x200 else aligned_end
        padding = data_start - header_length
        total = data_start + sum(map(len, encoded_blocks)) + len(info_encoded)
        header = prefix + struct.pack(
            ">qIII", total, len(info_encoded), len(info_bytes), compression | flags
        )
        return header + bytes(padding) + b"".join(encoded_blocks) + info_encoded
    data_start = aligned_end + len(info_encoded)
    if flags & 0x200:
        data_start = (data_start + 15) & ~15
    total = data_start + sum(map(len, encoded_blocks))
    header = prefix + struct.pack(
        ">qIII", total, len(info_encoded), len(info_bytes), compression | flags
    )
    return (
        header
        + bytes(aligned_end - header_length)
        + info_encoded
        + bytes(data_start - aligned_end - len(info_encoded))
        + b"".join(encoded_blocks)
    )
