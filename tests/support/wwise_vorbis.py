"""Deterministic synthetic Wwise Vorbis packet fixtures."""

from __future__ import annotations

import random
import struct
from collections.abc import Sequence


class _Writer:
    def __init__(self) -> None:
        self.bits: list[int] = []

    def put(self, value: int, width: int) -> None:
        self.bits.extend((value >> bit) & 1 for bit in range(width))

    def finish(self) -> bytes:
        result = bytearray((len(self.bits) + 7) // 8)
        for index, bit in enumerate(self.bits):
            result[index // 8] |= bit << (index % 8)
        return bytes(result)


def _setup(channels: int, mode_count: int) -> bytes:
    bits = _Writer()
    bits.put(1, 8)  # two codebooks
    bits.put(0, 10)  # classbook
    bits.put(0, 10)  # value book
    bits.put(0, 6)  # one floor
    bits.put(1, 5)  # one partition
    bits.put(0, 4)
    bits.put(0, 3)  # dimension one
    bits.put(0, 2)  # no subclasses
    bits.put(0, 8)  # book zero
    bits.put(0, 2)
    bits.put(10, 4)
    bits.put(512, 10)
    bits.put(0, 6)  # one residue
    bits.put(1, 2)
    bits.put(0, 24)
    bits.put(256, 24)
    bits.put(31, 24)
    bits.put(0, 6)  # one classification
    bits.put(0, 8)
    bits.put(1, 3)
    bits.put(0, 1)
    bits.put(1, 8)
    bits.put(0, 6)  # one mapping
    bits.put(0, 1)  # one submap
    bits.put(int(channels == 2), 1)
    if channels == 2:
        bits.put(0, 8)  # one coupling step
        bits.put(0, 1)
        bits.put(1, 1)
    bits.put(0, 2)
    bits.put(0, 8)
    bits.put(0, 8)
    bits.put(0, 8)
    bits.put(mode_count - 1, 6)
    for mode in range(mode_count):
        bits.put(int(mode == 1), 1)
        bits.put(0, 8)
    return bits.finish()


def packet_pairs(data: bytes) -> tuple[tuple[int, int], ...]:
    """Return payload offsets and sizes in a fixture built by this module."""
    position = 12
    while position + 8 <= len(data):
        name, length = struct.unpack_from("<4sI", data, position)
        body = position + 8
        if name == b"data":
            cursor, result = 0, []
            while cursor < length:
                if cursor == 0:
                    # seek table and setup packet are skipped using the fixture fields.
                    fmt_at = data.index(b"fmt ")
                    fmt_body = fmt_at + 8
                    first = struct.unpack_from("<I", data, fmt_body + 0x2C)[0]
                    cursor = first
                size = struct.unpack_from("<H", data, body + cursor)[0]
                result.append((body + cursor + 2, size))
                cursor += size + 2
            return tuple(result)
        position = body + length
    raise ValueError("fixture has no data chunk")


def build_vorbis_wem(
    modes: Sequence[int] = (0, 1, 0, 1, 0, 1, 0, 1),
    *,
    channels: int = 1,
    rate: int = 48000,
    seek_entries: int = 0,
    frames: int | None = None,
    extra_chunks: Sequence[tuple[bytes, bytes]] = (),
    seed: int = 1,
) -> bytes:
    if not modes or any(mode not in (0, 1, 2) for mode in modes):
        raise ValueError("fixture modes must be zero, one, or two")
    positions: list[int] = []
    previous = 0
    for mode in modes:
        current = 2048 if mode == 1 else 256
        positions.append(
            0 if not positions else positions[-1] + (previous + current) // 4
        )
        previous = current
    frames = positions[-1] if frames is None else frames
    mode_count = max(modes) + 1
    setup = _setup(channels, mode_count)
    first = seek_entries * 4 + 2 + len(setup)
    fmt = bytearray(0x42)
    struct.pack_into("<HHI", fmt, 0, 0xFFFF, channels, rate)
    struct.pack_into("<HHH", fmt, 0x0C, 0, 0, 0x30)
    struct.pack_into("<I", fmt, 0x18, frames)
    struct.pack_into("<I", fmt, 0x28, seek_entries * 4)
    struct.pack_into("<I", fmt, 0x2C, first)
    fmt[0x40:0x42] = bytes((8, 11))
    rng = random.Random(seed)
    data = bytearray(seek_entries * 4)
    data.extend(struct.pack("<H", len(setup)))
    data.extend(setup)
    for mode in modes:
        packet = _Writer()
        packet.put(mode, (mode_count - 1).bit_length())
        for _ in range(channels):
            packet.put(1, 1)
            packet.put(200, 8)
            packet.put(200, 8)
        packet.bits.extend([0] * 8)
        payload = bytearray(packet.finish())
        payload.extend(rng.randrange(1, 256) for _ in range(max(0, 40 - len(payload))))
        payload = payload[:40]
        data.extend(struct.pack("<H", len(payload)))
        data.extend(payload)
    chunks = b"fmt " + struct.pack("<I", len(fmt)) + fmt
    for name, body in extra_chunks:
        chunks += name + struct.pack("<I", len(body)) + body
    chunks += b"data" + struct.pack("<I", len(data)) + data
    return b"RIFF" + struct.pack("<I", len(chunks) + 4) + b"WAVE" + chunks
