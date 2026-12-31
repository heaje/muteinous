"""Independent builders for synthetic legacy cooked SoundWave packages."""

from __future__ import annotations

import struct
from dataclasses import dataclass

TAG = 0x9E2A83C1


@dataclass(frozen=True)
class LegacyFixture:
    uasset: bytes
    uexp: bytes
    ubulk: bytes | None


def encode_opus_packets(
    frame_count: int = 5, *, chirp: bool = False
) -> tuple[bytes, ...]:
    """Encode deterministic mono packets with the installed libopus encoder."""
    import av
    import numpy as np

    encoder = av.CodecContext.create("libopus", "w")
    encoder.sample_rate = 48000
    encoder.layout = "mono"
    encoder.format = "fltp"
    if chirp:
        time = np.arange(960 * frame_count, dtype=np.float32) / 48000
        signal = np.sin(2 * np.pi * (180 * time + 900 * time**2))
    else:
        signal = np.zeros(960 * frame_count, dtype=np.float32)
    frame = av.AudioFrame.from_ndarray(
        signal.reshape(1, -1),
        format="fltp",
        layout="mono",
    )
    frame.sample_rate = 48000
    packets = tuple(bytes(packet) for packet in encoder.encode(frame))
    packets += tuple(bytes(packet) for packet in encoder.encode(None))
    if not packets:
        raise RuntimeError("libopus did not produce packets")
    return packets


def first_opus_packet_frames(packet: bytes, channels: int = 1) -> int:
    import av

    decoder = av.CodecContext.create("libopus", "r")
    decoder.extradata = (
        b"OpusHead"
        + bytes((1, channels))
        + b"\0\0"
        + (48000).to_bytes(4, "little")
        + b"\0\0\0"
    )
    decoder.sample_rate = 48000
    decoder.layout = "mono" if channels == 1 else "stereo"
    return decoder.decode(av.Packet(packet))[0].samples


def build_package(
    codec: str,
    payload: bytes,
    *,
    external: tuple[bytes, ...] = (),
    codec_name: str | None = None,
    soundwave_exports: int = 1,
    audio_sizes: tuple[int, ...] | None = None,
    inline_offset_delta: int = 0,
    inline_disk_delta: int = 0,
    legacy_version: int = -7,
    ue5_version: int = 0,
    export_stride: int = 104,
    import_stride: int = 28,
    soft_object_paths: bool = False,
    holds_soundwave: bool = True,
    class_name: str = "SoundWave",
    extra_class_name: str | None = None,
    extra_export_valid_audio: bool = False,
    name_padding: int = 0,
    table_padding: int = 0,
    names_before_codec: tuple[str, ...] = (),
) -> LegacyFixture:
    names = [
        "/Script/CoreUObject",
        "Class",
        class_name,
        *names_before_codec,
        codec_name or codec,
    ]
    if extra_class_name is not None:
        names.append(extra_class_name)
    name_data = b"".join(
        struct.pack("<i", len(raw) + 1) + raw + b"\0" + bytes(4)
        for raw in (name.encode() for name in names)
    )
    name_offset = 96 + name_padding
    import_offset = name_offset + len(name_data) + table_padding
    import_count = 1 + (extra_class_name is not None)
    export_count = soundwave_exports + (extra_class_name is not None)
    export_offset = import_offset + import_stride * import_count
    depends_offset = export_offset + export_stride * export_count
    header_size = depends_offset
    summary = struct.pack("<Iiii", TAG, legacy_version, 0, 517)
    if legacy_version <= -8:
        summary += struct.pack("<i", ue5_version)
    summary += struct.pack("<i", 0)
    has_saved_hash = legacy_version <= -9 and (ue5_version == 0 or ue5_version >= 1016)
    if has_saved_hash:
        summary += bytes(20) + struct.pack("<i", header_size)
    summary += struct.pack("<i", 0)
    if not has_saved_hash:
        summary += struct.pack("<i", header_size)
    summary += (
        struct.pack("<i", 0)
        + struct.pack("<I", 0x80000000)
        + struct.pack("<ii", len(names), name_offset)
    )
    if soft_object_paths:
        summary += struct.pack("<ii", 0, 0)
    summary += struct.pack(
        "<7i",
        0,
        0,
        export_count,
        export_offset,
        import_count,
        import_offset,
        depends_offset,
    )
    if len(summary) > name_offset:
        raise ValueError("legacy fixture summary is too large")
    summary += bytes(name_offset - len(summary))
    import_record = struct.pack("<7i", 0, 0, 1, 0, 0, 2, 0) + bytes(import_stride - 28)
    if extra_class_name is not None:
        import_record += struct.pack(
            "<7i", 0, 0, 1, 0, 0, names.index(extra_class_name), 0
        ) + bytes(import_stride - 28)
    export_record = bytearray(export_stride * export_count)
    for index in range(soundwave_exports):
        struct.pack_into(
            "<i", export_record, index * export_stride, -1 if holds_soundwave else 0
        )
    if extra_class_name is not None:
        struct.pack_into("<i", export_record, soundwave_exports * export_stride, -2)
    rel = 0
    body: bytes
    if codec == "OGG":
        prefix = struct.pack("<ii", 1, 1) + struct.pack(
            "<ii", names.index(codec_name or codec), 0
        )
        p = len(prefix) - 8
        bulk = struct.pack(
            "<Iiiq", 0x48, len(payload), len(payload), header_size + p + 28
        )
        body = prefix + bulk + payload + bytes(16)
    else:
        prefix = (
            struct.pack("<i", 1)
            + bytes(16)
            + struct.pack("<i", len(external) + 1)
            + struct.pack("<ii", names.index(codec_name or codec), 0)
        )
        chunks = (payload, *external)
        sizes = audio_sizes or tuple(len(chunk) for chunk in chunks)
        if len(sizes) != len(chunks):
            raise ValueError("audio_sizes must match the audio chunks")
        uexp_length = (
            len(prefix)
            + sum(
                24 + (len(chunk) if index == 0 else 0) + 8
                for index, chunk in enumerate(chunks)
            )
            + 4
        )
        records = bytearray()
        external_offset = 0
        for index, (chunk, audio_size) in enumerate(zip(chunks, sizes, strict=True)):
            flags = 0x40 if index == 0 else 0x501
            disk = len(chunk) + (inline_disk_delta if index == 0 else 0)
            offset = (
                header_size + len(prefix) + len(records) + 24 + inline_offset_delta
                if index == 0
                else external_offset - header_size - uexp_length + 4
            )
            records.extend(struct.pack("<iIiiq", 1, flags, len(chunk), disk, offset))
            if index == 0:
                records.extend(chunk)
            records.extend(struct.pack("<ii", len(chunk), len(chunk)))
            if index:
                external_offset += len(chunk)
        body = prefix + records
        if audio_sizes is not None:
            records = bytearray(body)
            at = len(prefix)
            for index, (chunk, audio_size) in enumerate(
                zip(chunks, sizes, strict=True)
            ):
                struct.pack_into(
                    "<i",
                    records,
                    at + 28 + (len(chunk) if index == 0 else 0),
                    audio_size,
                )
                at += 24 + (len(chunk) if index == 0 else 0) + 8
            body = bytes(records)
        if inline_disk_delta:
            records = bytearray(body)
            struct.pack_into(
                "<i", records, len(prefix) + 12, len(payload) + inline_disk_delta
            )
            body = bytes(records)
    for index in range(soundwave_exports):
        struct.pack_into(
            "<qq",
            export_record,
            index * export_stride + 28,
            len(body),
            header_size + rel,
        )
    if extra_class_name is not None and not extra_export_valid_audio:
        extra_body = b"not cooked audio"
        struct.pack_into(
            "<qq",
            export_record,
            soundwave_exports * export_stride + 28,
            len(extra_body),
            header_size + len(body),
        )
        body += extra_body
    elif extra_class_name is not None:
        struct.pack_into(
            "<qq",
            export_record,
            soundwave_exports * export_stride + 28,
            len(body),
            header_size + rel,
        )
    uasset = summary + name_data + bytes(table_padding) + import_record + export_record
    assert len(uasset) == header_size
    return LegacyFixture(
        uasset, body + struct.pack("<I", TAG), b"".join(external) or None
    )


def ue4_opus_stream(
    packets: tuple[bytes, ...], sample_count: int, channels: int = 1
) -> bytes:
    return (
        b"UE4OPUS\0"
        + struct.pack("<HI BH", 48000, sample_count, channels, len(packets))
        + b"".join(struct.pack("<H", len(packet)) + packet for packet in packets)
    )
