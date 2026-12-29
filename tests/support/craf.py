"""Synthetic CRAF archive builder."""

from __future__ import annotations

import zlib


def build_craf(
    entries: list[tuple[bytes, bool]], *, chunk_size: int = 64
) -> tuple[bytes, tuple[int, ...]]:
    if chunk_size < 16:
        raise ValueError("chunk_size must be at least 16")
    archive = bytearray(b"CRAF" + b"synthetic header and table bytes")
    positions: list[int] = []
    for bank, compressed in entries:
        archive.extend(bytes((-len(archive)) % 512))
        if compressed:
            archive.extend(b"chunkhdr")
            positions.append(len(archive))
            chunks = [
                bank[index : index + chunk_size]
                for index in range(0, len(bank), chunk_size)
            ]
            for index, chunk in enumerate(chunks):
                if index:
                    archive.extend(bytes((-len(archive)) % 4))
                    archive.extend(b"chunkhdr")
                archive.extend(zlib.compress(chunk))
        else:
            positions.append(len(archive))
            archive.extend(bank)
    return bytes(archive), tuple(positions)
