"""Synthetic Wwise bank bytes for parser contract tests."""

from __future__ import annotations

import struct
from collections.abc import Sequence


def _chunk(tag: bytes, body: bytes) -> bytes:
    return tag + struct.pack("<I", len(body)) + body


def build_bank(
    media: Sequence[tuple[int, bytes]],
    *,
    version: int = 128,
    extra_chunks: Sequence[tuple[bytes, bytes]] = (),
) -> bytes:
    """Build a minimal synthetic bank with its media in DIDX order."""
    body = bytearray()
    entries = bytearray()
    for media_id, payload in media:
        entries += struct.pack("<III", media_id, len(body), len(payload))
        body += payload
    chunks = [_chunk(b"BKHD", struct.pack("<II", version, 1))]
    if media:
        chunks.append(_chunk(b"DIDX", bytes(entries)))
        chunks.append(_chunk(b"DATA", bytes(body)))
    chunks.extend(_chunk(tag, chunk_body) for tag, chunk_body in extra_chunks)
    return b"".join(chunks)
