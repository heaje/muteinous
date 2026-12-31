"""Small synthetic Wwise media fixtures and a deterministic stand-in provider."""

from __future__ import annotations

import struct
import sys
from collections.abc import Callable
from pathlib import Path

from muteinous.infrastructure.tools.vgmstream import VgmstreamDecoder


def build_wem(
    data: bytes = b"\x01\x00\x02\x00",
    *,
    tag: int = 0xFFFF,
    channels: int = 1,
    rate: int = 8000,
    loop: tuple[int, int] | None = None,
) -> bytes:
    fmt = struct.pack(
        "<HHIIHH", tag, channels, rate, rate * channels * 2, channels * 2, 16
    )
    if tag == 0xFFFE:
        fmt += struct.pack("<HHI", 8, 16, 0)
    chunks = b"fmt " + struct.pack("<I", len(fmt)) + fmt
    if loop is not None:
        smpl = struct.pack("<7I", 0, 0, 0, 0, 0, 0, 1) + struct.pack(
            "<6I", 0, 0, loop[0], loop[1] - 1, 0, 0
        )
        chunks += b"smpl" + struct.pack("<I", len(smpl)) + smpl
    chunks += b"data" + struct.pack("<I", len(data)) + data
    return b"RIFF" + struct.pack("<I", len(chunks) + 4) + b"WAVE" + chunks


def stand_in_provider(
    *, decoded_rate: int | None = None
) -> Callable[[], VgmstreamDecoder]:
    script = Path(__file__).with_name("vgmstream_stand_in.py")
    command: tuple[str, ...] = (sys.executable, "-I", str(script))
    if decoded_rate is not None:
        command += ("--rate", str(decoded_rate))
    return lambda: VgmstreamDecoder(command)
