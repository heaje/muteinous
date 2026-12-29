"""Synthetic FBQ archives for contract tests."""

import struct

import lz4.block  # type: ignore[import-untyped]


def _lzf_literals(data: bytes) -> bytes:
    return b"".join(
        bytes((len(block) - 1,)) + block
        for start in range(0, len(data), 32)
        if (block := data[start : start + 32])
    )


def build_fbq(entries: list[tuple[str, bytes, int]], *, version: int = 3) -> bytes:
    records = bytearray()
    payloads: list[bytes] = []
    offset = 0
    for name, data, flag in entries:
        if flag == 1:
            stored = data
        elif version == 2:
            stored = _lzf_literals(data)
        else:
            stored = lz4.block.compress(data, store_size=False)
        records += (
            name.encode()
            + b"\0"
            + struct.pack("<IBIII", offset, flag, len(data), len(stored), 0)
        )
        payloads.append(stored)
        offset += len(stored)
    return (
        struct.pack("<III", version, len(entries), len(records))
        + records
        + b"".join(payloads)
    )
