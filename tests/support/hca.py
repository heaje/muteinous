"""Synthetic HCA streams for format contract tests."""

from __future__ import annotations

import struct

from muteinous.plugins.video_games.formats.audio.hca import crc16


def _chunk(tag: bytes, payload: bytes) -> bytes:
    return tag + payload


def hca_stream(
    channels: int = 1,
    *,
    frames: int = 8,
    version: int = 0x0200,
    frame_size: int = 128,
    cipher: int | None = 0,
    variable: bool = False,
) -> tuple[bytes, bytes]:
    fmt = _chunk(
        b"fmt\0",
        bytes((channels,))
        + (48000).to_bytes(3, "big")
        + struct.pack(">IHH", frames, 0, 0),
    )
    comp = _chunk(
        b"comp",
        struct.pack(">H", 0 if variable else frame_size)
        + bytes((1, 15, channels, 1, 8, 8, 0, 0, 0, 0)),
    )
    ciph = b"" if cipher is None else _chunk(b"ciph", struct.pack(">H", cipher))
    body = b"HCA\0" + struct.pack(
        ">HH", version, 8 + len(fmt + comp + ciph + b"pad\0") + 2
    )
    body += fmt + comp + ciph + b"pad\0"
    header = body + crc16(body).to_bytes(2, "big")
    output = bytearray()
    for _ in range(frames):
        bits = "1" * 16 + "0" * 16
        for _channel in range(channels):
            bits += "111" + "101000" * 8
        packed = bytes(int(bits[i : i + 8], 2) for i in range(0, len(bits), 8))
        frame = bytearray(b"\xff\xff" + packed[2:])
        frame.extend(b"\x55" * (frame_size - 2 - len(frame)))
        frame.extend(bytes(2))
        frame[-2:] = crc16(bytes(frame[:-2])).to_bytes(2, "big")
        output.extend(frame)
    return header, bytes(output)
