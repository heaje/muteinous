"""Synthetic UE3 package fixtures with generated Vorbis payloads."""

from __future__ import annotations

import io
import json
import struct
import zlib
from collections.abc import Sequence
from fractions import Fraction
from typing import Any

import av
import numpy as np

from muteinous.plugins.video_games.formats.audio.base import AudioFormat
from muteinous.plugins.video_games.formats.audio.containers import bank_format
from muteinous.plugins.video_games.formats.audio.isb import isb_format
from muteinous.plugins.video_games.formats.audio.upk import upk_format
from tests.support.wwise import build_wem
from tests.support.wwise_banks import build_bank


def make_upk_format() -> AudioFormat:
    return upk_format(bank_format(None), isb_format(None))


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


def _fname(index: int) -> bytes:
    return struct.pack("<ii", index, 0)


def _property_object(name_index: int, value: int) -> bytes:
    return (
        _fname(name_index)
        + _fname(1)
        + struct.pack("<ii", 4, 0)
        + struct.pack("<i", value)
    )


def _riff_chunk(tag: bytes, body: bytes) -> bytes:
    return (
        tag + struct.pack("<I", len(body)) + body + (bytes(1) if len(body) & 1 else b"")
    )


def build_standin_isact_blob() -> bytes:
    config = json.dumps(
        {
            "sounds": [(b"\x10\x00" * 32).hex()],
            "channels": 1,
            "rate": 8000,
        }
    ).encode()
    payload = b"STANDIN1" + struct.pack("<I", len(config)) + config
    body = b"isbf" + _riff_chunk(b"data", payload)
    isbf = b"RIFF" + struct.pack("<I", len(body)) + body
    return struct.pack("<I", 0) + isbf


def build_isact_blob(
    *, index_only: bool = False, malformed_size: bool = False
) -> bytes:
    title = _riff_chunk(b"titl", b"synthetic")
    sample = _riff_chunk(b"soff" if index_only else b"data", b"sample")
    listing = _riff_chunk(b"LIST", b"samp" + title + sample)
    isbf_body = b"isbf" + listing
    isbf = b"RIFF" + struct.pack("<I", len(isbf_body)) + isbf_body
    if malformed_size:
        isbf = isbf[:4] + struct.pack("<I", len(isbf_body) + 4096) + isbf[8:]
    icbf_body = b"icbf"
    icbf = b"RIFF" + struct.pack("<I", len(icbf_body)) + icbf_body
    return struct.pack("<I", 0) + icbf + isbf


def build_upk_exports(
    exports: Sequence[tuple[str, str, int, tuple[int, ...], bytes]],
    *,
    imports: Sequence[tuple[str, int]] = (),
    empty: bool = False,
    licensee: int = 0,
    table_gap: bool = False,
    compression_gap: bool = False,
    name_flags: bool = True,
) -> bytes:
    """Build synthetic packages from (class, name, outer, objects, serial) exports."""
    names = (
        []
        if empty
        else [
            "None",
            "ObjectProperty",
            "SoundNodeWave",
            "WwiseBank",
            "SoundStreamingData",
            *(f"Object{index}" for index in range(32)),
        ]
    )
    class_names = list(dict.fromkeys(item[0] for item in exports))
    all_imports = [(name, 0) for name in class_names] + list(imports)
    for class_name, name, _outer, _objects, _serial in exports:
        for value in (class_name, name):
            if value not in names:
                names.append(value)
    for name, _outer in imports:
        if name not in names:
            names.append(name)
    name_bytes = b"".join(
        _name(value) if name_flags else _name(value)[:-8] for value in names
    )
    summary_size = 108
    name_offset = summary_size + (4 if table_gap else 0) + (8 if compression_gap else 0)
    import_offset = name_offset + len(name_bytes)
    export_offset = import_offset + 28 * len(all_imports)
    depends_offset = export_offset + 68 * len(exports)
    serial_offset = depends_offset
    serials: list[bytes] = []
    records: list[bytes] = []
    for class_name, name, outer, objects, raw_serial in exports:
        if raw_serial.startswith(b"BROKEN_TAGS"):
            props = struct.pack("<i", 0) + _fname(len(names) + 1)
            raw_serial = raw_serial[len(b"BROKEN_TAGS") :]
        else:
            props = struct.pack("<i", 0)
            for object_index, object_ref in enumerate(objects):
                prop_name = f"Object{object_index}"
                if prop_name not in names:
                    raise ValueError(
                        "Object property fixture names must be predeclared"
                    )
                props += _property_object(names.index(prop_name), object_ref)
            props += _fname(0)
        start = serial_offset + sum(map(len, serials))
        raw = bytearray(raw_serial)
        if raw == b"EMPTY_BULKS":
            words = [0] * 19
            for item in (5, 10, 14, 18):
                words[item] = start + len(props) + item * 4 + 4
            raw = bytearray(struct.pack("<19I", *words))
        bank_at = raw.find(b"BKHD")
        if bank_at >= 24 and raw[bank_at - 24 : bank_at - 16] == bytes(8):
            struct.pack_into("<I", raw, bank_at - 4, start + len(props) + bank_at)
        if class_name == "SoundNodeWave" and raw != b"EMPTY_BULKS" and len(raw) >= 32:
            if raw[28:32] == bytes(4):
                struct.pack_into("<I", raw, 28, start + len(props) + 32)
        serial = props + bytes(raw)
        serials.append(serial)
        records.append(
            _fixture_export_record(
                -(
                    next(
                        i
                        for i, item_class in enumerate(class_names, 1)
                        if item_class == class_name
                    )
                ),
                outer,
                names.index(name),
                len(serial),
                start,
            )
        )
    import_bytes = b"".join(
        struct.pack("<7i", 0, 0, 0, 0, outer, names.index(name), 0)
        for name, outer in all_imports
    )
    header_size = depends_offset
    header = bytearray(struct.pack("<IHH", 0x9E2A83C1, 700, licensee))
    header += struct.pack("<i", header_size)
    folder = b"Package\0"
    header += struct.pack("<i", len(folder)) + folder + struct.pack("<I", 0)
    if table_gap:
        header += bytes(4)
    header += struct.pack(
        "<6i",
        len(names),
        name_offset,
        len(exports),
        export_offset,
        len(all_imports),
        import_offset,
    )
    header += struct.pack("<i", depends_offset)
    header += bytes(12) + bytes(4) + bytes(16) + struct.pack("<i", 0)
    header += (
        bytes(8) + (bytes(8) if compression_gap else b"") + struct.pack("<Ii", 0, 0)
    )
    if len(header) != summary_size + (4 if table_gap else 0) + (
        8 if compression_gap else 0
    ):
        raise AssertionError("synthetic summary size mismatch")
    return (
        bytes(header)
        + name_bytes
        + import_bytes
        + b"".join(records)
        + b"".join(serials)
    )


def _fixture_export_record(
    class_index: int, outer: int, name_index: int, serial_size: int, serial_offset: int
) -> bytes:
    return (
        struct.pack("<5i", class_index, 0, outer, name_index, 0)
        + struct.pack("<iQii", 0, 0, serial_size, serial_offset)
        + struct.pack("<Ii", 0, 0)
        + bytes(16)
        + struct.pack("<I", 0)
    )


def wwise_export(
    name: str = "Bank", media_id: int = 7
) -> tuple[str, str, int, tuple[int, ...], bytes]:
    bank = build_bank([(media_id, build_wem(tag=1))])
    bulk = struct.pack("<IIII", 0, len(bank), len(bank), 0)
    return "WwiseBank", name, 0, (), bytes(8) + bulk + bank


def wave_with_isact(blob: bytes) -> tuple[str, str, int, tuple[int, ...], bytes]:
    bank = blob[4:]
    return (
        "SoundNodeWave",
        "Wave",
        0,
        (),
        struct.pack("<8I", 0, 0, 0, 0, 0, len(bank), len(bank), 0) + bank,
    )


def streaming_isact(
    blob: bytes, name: str = "Bank", *, padding: int = 1024
) -> tuple[str, str, int, tuple[int, ...], bytes]:
    data = struct.pack("<I", len(blob)) + blob
    return "SoundStreamingData", name, 0, (), data + bytes(max(0, padding - len(data)))


def audio_less_wave(
    name: str = "Wave", objects: tuple[int, ...] = ()
) -> tuple[str, str, int, tuple[int, ...], bytes]:
    return "SoundNodeWave", name, 0, objects, b"EMPTY_BULKS"


def broken_streaming_export(
    with_bank: bool,
) -> tuple[str, str, int, tuple[int, ...], bytes]:
    bank = build_isact_blob() if with_bank else bytes(1024)
    raw = b"BROKEN_TAGS" + bytes(320) + bank
    return "SoundStreamingData", "Stream", 0, (), raw + bytes(max(0, 1024 - len(raw)))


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
    table_gap: bool = False,
    compression_gap: bool = False,
    name_flags: bool = True,
    oodle: bool = False,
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
    names = b"".join(
        _name(value) if name_flags else _name(value)[:-8] for value in name_list
    )
    sound_count = len(sound_names)
    export_count = sound_count + len(outer_chain) + int(broken_non_sound_outer) + 1
    if compression not in {"none", "zlib", "LZO"}:
        raise ValueError("unsupported synthetic compression")
    compressed = compression != "none" or oodle
    if two_chunks and not compressed:
        raise ValueError("two synthetic chunks require compression")
    summary_size = 108 - (12 if version < 623 else 0)
    name_offset = summary_size + (4 if table_gap else 0) + (8 if compression_gap else 0)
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
    if table_gap:
        header += bytes(4)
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
    header += (
        bytes(8)
        + (bytes(8) if compression_gap else b"")
        + struct.pack(
            "<Ii",
            0x400 if oodle else method,
            2 if two_chunks else int(compressed or oodle),
        )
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
        physical_chunk = (
            summary_size
            + (4 if table_gap else 0)
            + (8 if compression_gap else 0)
            + 16 * len(pieces)
        )
        logical_chunk = name_offset
        for piece in pieces:
            encoded_blocks = [
                zlib.compress(block)
                if compression == "zlib" or oodle
                else _lzo_literal(block)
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
    if len(header) != summary_size + (4 if table_gap else 0) + (
        8 if compression_gap else 0
    ) + (16 * (2 if two_chunks else 1) if compressed else 0):
        raise AssertionError(f"fixture header is {len(header)} bytes")
    return bytes(header) + (body if compressed else logical)


def _lzo_literal(data: bytes) -> bytes:
    if len(data) <= 238:
        return bytes((17 + len(data),)) + data + b"\x11\x00\x00"
    remaining = len(data) - 18
    zeros, tail = divmod(remaining - 1, 255)
    return b"\x00" + bytes(zeros) + bytes((tail + 1,)) + data + b"\x11\x00\x00"
