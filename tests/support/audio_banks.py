"""Small synthetic bank builders for audio container contract tests."""

from __future__ import annotations

import json
import struct

PCM = b"\x01\x00\x02\x00"


def marker(sounds: list[str] | None = None) -> bytes:
    config = {
        "channels": 1,
        "rate": 8000,
        "sounds": sounds or [PCM.hex(), (b"\x03\x00\x04\x00").hex()],
        "encoding": "Synthetic PCM16",
    }
    raw = json.dumps(config).encode()
    return b"STANDIN1" + struct.pack("<I", len(raw)) + raw


def fsb5(payload: bytes | None = None, count: int = 1) -> bytes:
    data = marker() if payload is None else payload
    return (
        b"FSB5"
        + struct.pack("<5I", 0, count, 0, 0, len(data))
        + bytes(0x40 - 24)
        + data
    )


def fsb4(encrypted: bool = False) -> bytes:
    value = bytearray(0x30 + 4)
    value[:4] = b"FSB4"
    struct.pack_into("<3I", value, 4, 1, 0, 4)
    struct.pack_into("<I", value, 0x14, 4 if encrypted else 0)
    return bytes(value)


def fmod_bank(payload: bytes | None = None) -> bytes:
    snd = fsb5() if payload is None else payload
    chunk = b"SND " + struct.pack("<I", len(snd)) + snd
    body = b"FEV " + chunk
    return b"RIFF" + struct.pack("<I", len(body)) + body


def fmod_container(banks: list[bytes]) -> bytes:
    chunks = b"".join(b"SND " + struct.pack("<I", len(bank)) + bank for bank in banks)
    body = b"FEV " + chunks
    return b"RIFF" + struct.pack("<I", len(body)) + body


def isb_bank() -> bytes:
    body = b"isbf" + marker()
    return b"RIFF" + struct.pack("<I", len(body)) + body


def sead_bank(
    kind: bytes = b"sabf",
    *,
    codec: int = 7,
    flag: int = 0,
    ciph: int | None = None,
    high_bits: bool = False,
    codecs: list[int] | None = None,
    codec_zero_has_data: bool = False,
) -> bytes:
    material_codecs = [codec] if codecs is None else codecs
    tags = (
        (b"snd ", b"seq ", b"trk ", b"mtrl")
        if kind == b"sabf"
        else (b"musc", b"inst", b"mtrl")
    )
    table = 0x20
    material_section = table + len(tags) * 0x10
    materials: list[tuple[int, int, int]] = []
    position = material_section + 0x20
    for material_codec in material_codecs:
        extra_size = (
            0x40
            if material_codec == 7
            else (1 if material_codec == 0 and codec_zero_has_data else 0)
        )
        materials.append((position, position + 0x20, position + 0x30))
        position += 0x20 + extra_size
    data = bytearray(position)
    data[:4] = kind
    struct.pack_into("<H", data, 0x06, 1)
    data[9] = 0
    for index, tag in enumerate(tags):
        at = table + index * 0x10
        data[at : at + 4] = tag
        struct.pack_into("<I", data, at + 8, material_section if tag == b"mtrl" else at)
    struct.pack_into("<H", data, material_section + 4, len(materials))
    for index, (material, extra, hca) in enumerate(materials):
        struct.pack_into(
            "<I",
            data,
            material_section + 0x10 + 4 * index,
            material - material_section,
        )
        material_codec = material_codecs[index]
        data[material + 5] = material_codec
        if material_codec == 7:
            struct.pack_into("<I", data, material + 0x14, 0x40)
            data[extra + 0x0D] = flag
            data[hca : hca + 4] = b"HCA\x00"
            struct.pack_into(">H", data, hca + 6, 0x30)
            if ciph is not None:
                encoded = (
                    bytes(byte | 0x80 for byte in b"ciph") if high_bits else b"ciph"
                )
                data[hca + 8 : hca + 12] = encoded
                struct.pack_into(">H", data, hca + 12, ciph)
        elif material_codec == 0 and codec_zero_has_data:
            struct.pack_into("<I", data, material + 0x14, 1)
    data.extend(marker([PCM.hex()] * len(materials)))
    struct.pack_into("<I", data, 0x0C, len(data))
    return bytes(data)


def sead_hca_bank(
    *,
    channels: int = 1,
    frames_per_material: int = 8,
    versions: list[int] | None = None,
    flags: list[int] | None = None,
    codecs: list[int] | None = None,
    shared: bool = False,
) -> bytes:
    """Build a compact SEAD bank containing synthetic HCA material records."""
    from tests.support.hca import hca_stream

    versions = versions or [0x0200]
    count = len(versions)
    flags = flags or [0] * count
    codecs = codecs or [7] * count
    tags = (b"snd ", b"seq ", b"trk ", b"mtrl")
    section = 0x20 + len(tags) * 0x10
    material_base = section + 0x20
    records = []
    for index in range(count):
        header, frames = hca_stream(
            channels,
            version=versions[index],
            frames=frames_per_material,
        )
        records.append((header, frames, flags[index], codecs[index]))
    unique_count = 1 if shared else count
    offsets = []
    at = material_base
    for header, frames, _flag, codec in records[:unique_count]:
        offsets.append((at, at + 0x20, header, frames, codec))
        at += 0x20 + (0x10 + len(header) + len(frames) if codec == 7 else 0)
    if shared:
        offsets = [offsets[0]] * count
    total = at
    data = bytearray(total)
    data[:4] = b"sabf"
    struct.pack_into("<H", data, 0x06, 1)
    data[9] = 0
    for idx, tag in enumerate(tags):
        entry = 0x20 + idx * 0x10
        data[entry : entry + 4] = tag
        struct.pack_into("<I", data, entry + 8, section if tag == b"mtrl" else entry)
    struct.pack_into("<H", data, section + 4, count)
    for index, (record, (material, extra, header, frames, _)) in enumerate(
        zip(records, offsets, strict=True)
    ):
        hca, frames, flag, codec = record
        struct.pack_into("<I", data, section + 0x10 + index * 4, material - section)
        data[material + 4] = channels
        data[material + 5] = codec
        struct.pack_into("<I", data, material + 8, 48000)
        if codec == 7:
            extra_size = 0x10 + len(header)
            struct.pack_into("<II", data, material + 0x14, extra_size, len(frames))
            data[extra + 2 : extra + 4] = len(header).to_bytes(2, "little")
            data[extra + 4 : extra + 6] = (128).to_bytes(2, "little")
            data[extra + 0x0D] = flag
            data[extra + 0x10 : extra + extra_size] = header
            payload_at = extra + extra_size
            data[payload_at : payload_at + len(frames)] = frames
            struct.pack_into("<I", data, material + 0x18, len(frames))
    struct.pack_into("<I", data, 0x0C, len(data))
    return bytes(data)
