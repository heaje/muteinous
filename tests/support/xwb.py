"""Synthetic Microsoft XACT wave-bank fixtures."""

from __future__ import annotations

import struct
from collections.abc import Sequence


def make_xwb(
    pcm: bytes | Sequence[bytes],
    *,
    bits: int = 16,
    rate: int = 8000,
    channels: int = 1,
    tool: int = 46,
    version: int = 44,
    compact: bool = False,
    codec_tag: int | Sequence[int] = 0,
    alignment: int = 1,
    deviations: Sequence[int] | None = None,
    duration: int = 0,
    align_field: int = 0,
    seek_tables: Sequence[Sequence[int] | None] | None = None,
) -> bytes:
    payloads = (pcm,) if isinstance(pcm, bytes) else tuple(pcm)
    tags = (
        (codec_tag,) * len(payloads) if isinstance(codec_tag, int) else tuple(codec_tag)
    )
    if len(tags) != len(payloads):
        raise ValueError("one codec tag is required per entry")
    devs = tuple(deviations or (0,) * len(payloads))
    if len(devs) != len(payloads):
        raise ValueError("one compact deviation is required per entry")
    seeks = tuple(seek_tables or (None,) * len(payloads))
    if len(seeks) != len(payloads):
        raise ValueError("one seek table is required per entry")
    formats = tuple(
        (
            (1 << 31 if bits == 16 else 0)
            | (rate << 5)
            | (channels << 2)
            | (align_field << 23)
            | tag
        )
        for tag in tags
    )
    if compact:
        if alignment <= 0:
            raise ValueError("compact alignment must be positive")
        flags, entry_size = 0x00020000, 4
        compact_format = formats[0]
        wave = bytearray()
        offsets: list[int] = []
        for payload, deviation in zip(payloads, devs):
            while len(wave) % alignment:
                wave.append(0)
            offsets.append(len(wave))
            wave.extend(payload)
            wave.extend(bytes(deviation))
        metadata = b"".join(
            struct.pack("<I", (offset // alignment) | (deviation << 21))
            for offset, deviation in zip(offsets, devs)
        )
    else:
        flags, entry_size = 0, 24
        compact_format = formats[0]
        wave = bytearray()
        metadata_parts: list[bytes] = []
        for payload, fmt in zip(payloads, formats):
            offset = len(wave)
            wave.extend(payload)
            metadata_parts.append(
                struct.pack("<IIIIII", duration << 4, fmt, offset, len(payload), 0, 0)
            )
        metadata = b"".join(metadata_parts)
    bank = (
        struct.pack("<II", flags, len(payloads))
        + bytes(64)
        + struct.pack("<IIII", entry_size, 0, alignment, compact_format)
        + bytes(8)
    )
    table_start = 12 if tool >= 42 else 8
    header = b"WBND" + struct.pack("<I", tool)
    if tool >= 42:
        header += struct.pack("<I", version)
    bank_offset = table_start + 40
    meta_offset = bank_offset + len(bank)
    seek_offset = meta_offset + len(metadata)
    header += struct.pack("<II", bank_offset, len(bank))
    header += struct.pack("<II", meta_offset, len(metadata))
    seek_array_size = len(payloads) * 4
    seek_offsets: list[int] = []
    seek_data = bytearray()
    for values in seeks:
        if values is None:
            seek_offsets.append(0xFFFFFFFF)
            continue
        seek_offsets.append(len(seek_data))
        seek_data.extend(struct.pack("<I", len(values)))
        seek_data.extend(b"".join(struct.pack("<I", value) for value in values))
    seek_segment = b"".join(struct.pack("<I", value) for value in seek_offsets) + bytes(
        seek_data
    )
    header += struct.pack("<II", seek_offset, seek_array_size + len(seek_data))
    header += struct.pack("<II", seek_offset, 0)
    wave_offset = seek_offset + len(seek_segment)
    header += struct.pack("<II", wave_offset, len(wave))
    return header + bank + metadata + seek_segment + bytes(wave)
