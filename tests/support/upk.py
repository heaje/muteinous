"""Synthetic UE3 package fixtures with generated Vorbis payloads."""

from __future__ import annotations

import io
import struct
import zlib
from fractions import Fraction
from typing import Any

import av
import numpy as np


def synthetic_ogg(frames: int = 48000) -> bytes:
    output = io.BytesIO()
    container = av.open(output, mode="w", format="ogg")
    stream: Any = container.add_stream("vorbis", rate=48000)
    stream.codec_context.layout = "stereo"
    stream.codec_context.options = {"strict": "experimental"}
    frame = av.AudioFrame.from_ndarray(
        np.full((1, frames * 2), 1200, dtype=np.int16),
        format="s16",
        layout="stereo",
    )
    frame.sample_rate = 48000
    frame.pts = 0
    frame.time_base = Fraction(1, 48000)
    for packet in stream.encode(frame):
        container.mux(packet)
    for packet in stream.encode(None):
        container.mux(packet)
    container.close()
    return output.getvalue()


def _name(value: str) -> bytes:
    raw = value.encode("latin-1") + b"\0"
    return struct.pack("<i", len(raw)) + raw + bytes(8)


def build_upk(
    ogg: bytes | None = None,
    *,
    compression: str = "none",
    block_size: int = 1024,
    two_chunks: bool = False,
    include_sound: bool = True,
    inline_name: str = "Wave",
    duplicate: bool = False,
    external_sounds: int = 0,
    external_name: str | None = None,
    external_size: int | None = None,
    external_offset: int | None = None,
    byte_property: bool = False,
    byte_enum: bool = False,
    outer_chain: tuple[str, ...] = (),
    broken_non_sound_outer: bool = False,
    version: int = 700,
    licensee: int = 0,
) -> bytes:
    """Build a package containing zero or more synthetic waves."""
    audio = ogg if ogg is not None else b"OggS"
    sound_names = [inline_name] if include_sound else []
    if duplicate and include_sound:
        sound_names.append("Wave")
    sound_names.extend(f"External_{index}" for index in range(external_sounds))
    if external_name is not None:
        sound_names = [name for name in sound_names if not name.startswith("External_")]
        sound_names.extend(external_name for _ in range(external_sounds))
    name_list = [
        "SoundNodeWave",
        "None",
        "RawData",
        "Wave",
        "ByteProp",
        "ByteProperty",
        "EnumName",
    ]
    name_list.extend(name for name in sound_names if name not in name_list)
    name_list.extend(name for name in outer_chain if name not in name_list)
    if broken_non_sound_outer:
        name_list.append("Unrelated")
    names = b"".join(_name(value) for value in name_list)
    sound_count = len(sound_names)
    export_count = sound_count + len(outer_chain) + int(broken_non_sound_outer) + 1
    if compression not in {"none", "zlib", "LZO"}:
        raise ValueError("unsupported synthetic compression")
    compressed = compression != "none"
    if two_chunks and not compressed:
        raise ValueError("two synthetic chunks require compression")
    summary_size = 108 - (12 if version < 623 else 0)
    name_offset = summary_size
    export_offset = name_offset + len(names)
    depends_offset = export_offset + export_count * 68
    filler = bytes(64 * 1024) if compressed else b""
    data_offset = depends_offset + len(filler)
    header_size = depends_offset

    def export_record(
        class_index: int,
        outer: int,
        name_index: int,
        serial_size: int,
        serial_offset: int,
    ) -> bytes:
        record = struct.pack("<5i", class_index, 0, outer, name_index, 0)
        record += struct.pack("<iQii", 0, 0, serial_size, serial_offset)
        return record + struct.pack("<Ii", 0, 0) + bytes(16) + struct.pack("<I", 0)

    class_record = export_record(0, 0, 0, 0, 0)
    outer_records = [
        export_record(
            0,
            ordinal + 1 if ordinal else 0,
            name_list.index(name),
            0,
            0,
        )
        for ordinal, name in enumerate(outer_chain)
    ]
    unrelated_records = (
        [export_record(0, export_count + 1, name_list.index("Unrelated"), 0, 0)]
        if broken_non_sound_outer
        else []
    )
    sound_records: list[bytes] = []
    serials: list[bytes] = []
    for object_name in sound_names:
        serial_start = data_offset + sum(map(len, serials))
        props = struct.pack("<i", 0)  # net index
        if byte_property:
            props += struct.pack("<ii", 4, 0)  # ByteProp FName
            props += struct.pack("<ii", 5, 0)  # ByteProperty FName
            props += struct.pack("<ii", 1, 0)  # one-byte property, array index
            if byte_enum:
                props += struct.pack("<ii", 6, 0)  # enum FName
            props += b"\x01"
        props += struct.pack("<ii", 1, 0)  # None terminates properties
        props += struct.pack("<IIii", 0, 0, 0, 0)  # RawData: empty
        external = object_name.startswith("External_") or object_name == external_name
        audio_offset = serial_start + len(props) + 16
        props += struct.pack(
            "<IIii",
            0x01 if external else 0,
            external_size if external and external_size is not None else len(audio),
            external_size if external and external_size is not None else len(audio),
            (
                external_offset
                if external and external_offset is not None
                else 0
                if external
                else audio_offset
            ),
        )
        serial = props + (b"" if external else audio)
        serials.append(serial)
        outer = len(outer_chain) + 1 if outer_chain else 0
        sound_records.append(
            export_record(
                1, outer, name_list.index(object_name), len(serial), serial_start
            )
        )
    exports = class_record + b"".join(outer_records + unrelated_records + sound_records)
    header = bytearray(struct.pack("<IHH", 0x9E2A83C1, version, licensee))
    header += struct.pack("<i", header_size)
    folder = b"Package\0"
    header += struct.pack("<i", len(folder)) + folder + struct.pack("<I", 0)
    header += struct.pack(
        "<6i",
        len(name_list),
        name_offset,
        export_count,
        export_offset,
        0,
        export_offset,
    )
    header += struct.pack("<i", depends_offset)
    header += bytes(12 if version >= 623 else 0)
    header += bytes(4 if version >= 584 else 0) + bytes(16) + struct.pack("<i", 0)
    method = {"none": 0, "zlib": 1, "LZO": 2}[compression]
    header += bytes(8) + struct.pack(
        "<Ii", method, 2 if two_chunks else int(compressed)
    )
    logical = names + exports + filler + b"".join(serials)
    body = b""
    if compressed:
        pieces = [logical]
        if two_chunks:
            split = len(logical) // 2
            pieces = [logical[:split], logical[split:]]
        chunk_bodies: list[bytes] = []
        descriptors: list[tuple[int, int, int, int]] = []
        physical_chunk = summary_size + 16 * len(pieces)
        logical_chunk = name_offset
        for piece in pieces:
            encoded_blocks = [
                zlib.compress(block) if compression == "zlib" else _lzo_literal(block)
                for block in (
                    piece[offset : offset + block_size]
                    for offset in range(0, len(piece), block_size)
                )
            ]
            block_entries = b"".join(
                struct.pack(
                    "<II",
                    len(encoded),
                    min(block_size, len(piece) - index * block_size),
                )
                for index, encoded in enumerate(encoded_blocks)
            )
            encoded = b"".join(encoded_blocks)
            chunk_body = (
                struct.pack(
                    "<IIII",
                    0x9E2A83C1,
                    block_size,
                    len(encoded),
                    len(piece),
                )
                + block_entries
                + encoded
            )
            descriptors.append(
                (logical_chunk, len(piece), physical_chunk, len(chunk_body))
            )
            chunk_bodies.append(chunk_body)
            logical_chunk += len(piece)
            physical_chunk += len(chunk_body)
        body = b"".join(chunk_bodies)
        header += b"".join(struct.pack("<IIII", *item) for item in descriptors)
    if len(header) != summary_size + (
        16 * (2 if two_chunks else 1) if compressed else 0
    ):
        raise AssertionError(f"fixture header is {len(header)} bytes")
    return bytes(header) + (body if compressed else logical)


def _lzo_literal(data: bytes) -> bytes:
    if len(data) <= 238:
        return bytes((17 + len(data),)) + data + b"\x11\x00\x00"
    remaining = len(data) - 18
    zeros, tail = divmod(remaining - 1, 255)
    return b"\x00" + bytes(zeros) + bytes((tail + 1,)) + data + b"\x11\x00\x00"
