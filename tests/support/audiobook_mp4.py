"""Small generated MP4 atoms used by native audiobook contract tests."""

from __future__ import annotations

import base64
import struct


def box(kind: bytes, payload: bytes) -> bytes:
    return struct.pack(">I4s", len(payload) + 8, kind) + payload


def full(kind: bytes, payload: bytes, version: int = 0) -> bytes:
    return box(kind, bytes((version, 0, 0, 0)) + payload)


def table(kind: bytes, rows: bytes, count: int) -> bytes:
    return box(kind, bytes(4) + struct.pack(">I", count) + rows)


def descriptor(kind: int, body: bytes) -> bytes:
    length = len(body)
    encoded = (
        bytes((length,))
        if length < 128
        else bytes((0x80 | (length >> 7), length & 0x7F))
    )
    return bytes((kind,)) + encoded + body


def audio_specific_config(rate: int, channels: int, *, extension: bytes = b"") -> bytes:
    """Build a supported AAC-LC AudioSpecificConfig used by fixtures."""
    rates = (
        96000,
        88200,
        64000,
        48000,
        44100,
        32000,
        24000,
        22050,
        16000,
        12000,
        11025,
        8000,
        7350,
    )
    try:
        frequency_index = rates.index(rate)
    except ValueError as error:
        raise ValueError(f"unsupported fixture sampling rate: {rate}") from error
    if not 0 <= channels <= 15:
        raise ValueError(f"invalid fixture channel configuration: {channels}")
    bits = (2 << 11) | (frequency_index << 7) | (channels << 3)
    return bits.to_bytes(2, "big") + extension


def audio_track(
    rate: int = 44100,
    channels: int = 1,
    *,
    codec: bytes = b"mp4a",
    encrypted_entry: bool = False,
    track_id: int = 1,
    sample_sizes: tuple[int, ...] = (1, 1, 1),
    durations: tuple[int, ...] = (1024, 1024, 800),
    chunk_offset: int | None = None,
    media: bool = True,
    handler: bytes | None = None,
    edit_frames: int = 1824,
    edit_time: int = 1024,
    chapter_reference: bool = False,
    mdhd_payload: bytes | None = None,
    asc: bytes | None = None,
    sample_entry_rate: int | None = None,
    sample_entry_channels: int | None = None,
    sample_entry_version: int = 0,
) -> bytes:
    config = descriptor(
        5, asc if asc is not None else audio_specific_config(rate, channels)
    )
    decoder = descriptor(4, bytes((0x40, 0x15)) + bytes(11) + config)
    es = descriptor(3, struct.pack(">HB", 1, 0) + decoder)
    esds = full(b"esds", es)
    entry = (
        bytes(6)
        + struct.pack(">H", 1)
        + struct.pack(">H", sample_entry_version)
        + bytes(6)
        + struct.pack(
            ">HHHHI",
            channels if sample_entry_channels is None else sample_entry_channels,
            16,
            0,
            0,
            (rate if sample_entry_rate is None else sample_entry_rate) << 16,
        )
        + esds
    )
    sample_kind = b"enca" if encrypted_entry else codec
    if encrypted_entry:
        entry += box(b"sinf", box(b"frma", b"mp4a"))
    if codec == b"text":
        entry = bytes(6) + struct.pack(">H", 1) + bytes(8)
    stsd = full(b"stsd", struct.pack(">I", 1) + box(sample_kind, entry))
    stts = table(
        b"stts", b"".join(struct.pack(">II", 1, n) for n in durations), len(durations)
    )
    stsc = table(b"stsc", struct.pack(">III", 1, len(sample_sizes), 1), 1)
    stsz = box(
        b"stsz",
        bytes(4)
        + struct.pack(">II", 0, len(sample_sizes))
        + b"".join(struct.pack(">I", n) for n in sample_sizes),
    )
    stco = table(b"stco", struct.pack(">I", chunk_offset or 0), 1)
    stbl = box(b"stbl", stsd + stts + stsc + stsz + stco)
    minf = box(b"minf", stbl)
    handler = handler or (b"soun" if media else b"text")
    mdhd = full(
        b"mdhd",
        mdhd_payload
        if mdhd_payload is not None
        else struct.pack(">IIIIHH", 0, 0, rate, sum(durations), 0, 0),
    )
    hdlr = full(b"hdlr", bytes(4) + handler + bytes(12))
    mdia = box(b"mdia", mdhd + hdlr + minf)
    tkhd = full(
        b"tkhd",
        struct.pack(">IIIII", 0, 0, track_id, 0, 0) + bytes(8) + bytes(8) + bytes(8),
    )
    elst = full(b"elst", struct.pack(">IIihh", 1, edit_frames, edit_time, 1, 0))
    edts = box(b"edts", elst)
    tref = (
        box(b"tref", box(b"chap", struct.pack(">I", 2))) if chapter_reference else b""
    )
    return box(b"trak", tkhd + edts + tref + mdia)


def make_mp4(
    *,
    rate: int = 44100,
    channels: int = 1,
    layout_name: str = "moov-last",
    metadata: bytes = b"",
    extra_moov: bytes = b"",
    media_bytes: bytes = b"abc",
    chapters: bool = False,
    chapter_encd: bool = True,
    chapter_trailer: bytes | None = None,
    mvhd_payload: bytes | None = None,
    audio_mdhd_payload: bytes | None = None,
    chapter_mdhd_payload: bytes | None = None,
    chapter_tkhd_payload: bytes | None = None,
    chapter_chpl: bool = True,
    chapter_starts_ms: tuple[int, ...] = (0, 20),
    chapter_sample_count: int = 2,
    chapter_edts: bytes | None = None,
    second_text: bool = False,
    codec: bytes = b"mp4a",
    encrypted_entry: bool = False,
    second_audio: bool = False,
    video: bool = False,
    overlapping_samples: bool = False,
    asc: bytes | None = None,
    sample_entry_rate: int | None = None,
    sample_entry_channels: int | None = None,
    sample_entry_version: int = 0,
) -> bytes:
    ftyp = box(b"ftyp", b"M4A " + bytes(4) + b"M4A ")
    free = box(b"free", b"")
    # The final moov is independent of the media offset; compute stco after sizing.
    trailer = (
        chapter_trailer
        if chapter_trailer is not None
        else box(b"encd", struct.pack(">I", 0x00000100))
        if chapter_encd
        else b""
    )
    titles = (b"One", b"Two") + tuple(
        f"Extra {i}".encode() for i in range(2, chapter_sample_count)
    )
    chapter_samples = tuple(
        len(title).to_bytes(2, "big") + title + trailer for title in titles
    )
    chapter_sample_sizes = tuple(map(len, chapter_samples))
    chapter_data = b"".join(chapter_samples) if chapters else b""
    media = media_bytes + chapter_data
    provisional = build_moov(
        rate,
        channels,
        metadata,
        extra_moov,
        chapters=chapters,
        chapter_sample_sizes=chapter_sample_sizes,
        chapter_sample_count=chapter_sample_count,
        mvhd_payload=mvhd_payload,
        audio_mdhd_payload=audio_mdhd_payload,
        chapter_mdhd_payload=chapter_mdhd_payload,
        chapter_tkhd_payload=chapter_tkhd_payload,
        chapter_chpl=chapter_chpl,
        chapter_starts_ms=chapter_starts_ms,
        chapter_edts=chapter_edts,
        second_text=second_text,
        codec=codec,
        encrypted_entry=encrypted_entry,
        second_audio=second_audio,
        video=video,
        overlapping_samples=overlapping_samples,
        asc=asc,
        sample_entry_rate=sample_entry_rate,
        sample_entry_channels=sample_entry_channels,
        sample_entry_version=sample_entry_version,
    )
    if layout_name == "moov-last":
        offset = len(ftyp) + len(free) + 8
        moov = build_moov(
            rate,
            channels,
            metadata,
            extra_moov,
            offset,
            chapters=chapters,
            chapter_offset=offset + (0 if overlapping_samples else len(media_bytes)),
            chapter_sample_sizes=chapter_sample_sizes,
            chapter_sample_count=chapter_sample_count,
            mvhd_payload=mvhd_payload,
            audio_mdhd_payload=audio_mdhd_payload,
            chapter_mdhd_payload=chapter_mdhd_payload,
            chapter_tkhd_payload=chapter_tkhd_payload,
            chapter_chpl=chapter_chpl,
            chapter_starts_ms=chapter_starts_ms,
            chapter_edts=chapter_edts,
            second_text=second_text,
            codec=codec,
            encrypted_entry=encrypted_entry,
            second_audio=second_audio,
            video=video,
            overlapping_samples=overlapping_samples,
            asc=asc,
            sample_entry_rate=sample_entry_rate,
            sample_entry_channels=sample_entry_channels,
            sample_entry_version=sample_entry_version,
        )
        return ftyp + free + box(b"mdat", media) + moov
    offset = len(ftyp) + len(provisional) + len(free) + 8
    moov = build_moov(
        rate,
        channels,
        metadata,
        extra_moov,
        offset,
        chapters=chapters,
        chapter_offset=offset + (0 if overlapping_samples else len(media_bytes)),
        chapter_sample_sizes=chapter_sample_sizes,
        chapter_sample_count=chapter_sample_count,
        mvhd_payload=mvhd_payload,
        audio_mdhd_payload=audio_mdhd_payload,
        chapter_mdhd_payload=chapter_mdhd_payload,
        chapter_tkhd_payload=chapter_tkhd_payload,
        chapter_chpl=chapter_chpl,
        chapter_starts_ms=chapter_starts_ms,
        chapter_edts=chapter_edts,
        second_text=second_text,
        codec=codec,
        encrypted_entry=encrypted_entry,
        second_audio=second_audio,
        video=video,
        overlapping_samples=overlapping_samples,
        asc=asc,
        sample_entry_rate=sample_entry_rate,
        sample_entry_channels=sample_entry_channels,
        sample_entry_version=sample_entry_version,
    )
    return ftyp + moov + free + box(b"mdat", media)


def build_moov(
    rate: int,
    channels: int,
    metadata: bytes,
    extra: bytes,
    offset: int = 0,
    *,
    chapters: bool = False,
    chapter_offset: int = 0,
    chapter_sample_sizes: tuple[int, ...] = (5, 5),
    chapter_sample_count: int = 2,
    chapter_starts_ms: tuple[int, ...] = (0, 20),
    chapter_edts: bytes | None = None,
    mvhd_payload: bytes | None = None,
    audio_mdhd_payload: bytes | None = None,
    chapter_mdhd_payload: bytes | None = None,
    chapter_tkhd_payload: bytes | None = None,
    chapter_chpl: bool = True,
    second_text: bool = False,
    codec: bytes = b"mp4a",
    encrypted_entry: bool = False,
    second_audio: bool = False,
    video: bool = False,
    overlapping_samples: bool = False,
    asc: bytes | None = None,
    sample_entry_rate: int | None = None,
    sample_entry_channels: int | None = None,
    sample_entry_version: int = 0,
) -> bytes:
    track = audio_track(
        rate,
        channels,
        chunk_offset=offset,
        codec=codec,
        encrypted_entry=encrypted_entry,
        chapter_reference=chapters,
        mdhd_payload=audio_mdhd_payload,
        asc=asc,
        sample_entry_rate=sample_entry_rate,
        sample_entry_channels=sample_entry_channels,
        sample_entry_version=sample_entry_version,
    )
    # Replace computed 0 stco only; the source's one-chunk table begins at fixed offset.
    stco = box(b"stco", bytes(4) + struct.pack(">II", 1, offset))
    # audio_track emits the same fixed-size stco, and offset does not affect moov size.
    track = track.replace(box(b"stco", bytes(4) + struct.pack(">II", 1, 0)), stco)
    other_tracks = b""
    if chapters:
        other_tracks = chapter_track(
            chapter_offset,
            chapter_sample_sizes,
            mdhd_payload=chapter_mdhd_payload,
            tkhd_payload=chapter_tkhd_payload,
            starts_ms=tuple(chapter_starts_ms)
            + tuple(
                range(
                    (chapter_starts_ms[-1] + 1) if chapter_starts_ms else 0,
                    (
                        chapter_starts_ms[-1]
                        + chapter_sample_count
                        - len(chapter_starts_ms)
                        + 1
                    )
                    if chapter_starts_ms
                    else chapter_sample_count,
                )
            ),
            edts=chapter_edts,
        )
        if second_text:
            other_tracks += chapter_track(chapter_offset, chapter_sample_sizes)
        chpl = box(
            b"chpl",
            bytes((1, 0, 0, 0, 0, 0, 0, 0, len(chapter_starts_ms)))
            + b"".join(
                ticks.to_bytes(8, "big") + bytes((len(title),)) + title
                for ticks, title in zip(
                    (start * 10_000 for start in chapter_starts_ms),
                    (b"One", b"Two"),
                )
            ),
        )
        if chapter_chpl:
            extra += box(b"udta", chpl)
    if second_audio:
        other_tracks += audio_track(rate, channels, track_id=3, chunk_offset=offset)
    if video:
        other_tracks += audio_track(
            rate,
            channels,
            track_id=4,
            chunk_offset=offset,
            media=False,
            handler=b"vide",
        )
    mvhd = full(
        b"mvhd",
        mvhd_payload
        if mvhd_payload is not None
        else struct.pack(">IIII", 0, 0, rate, 1824) + bytes(80),
    )
    # Native metadata and chapter fixtures share the container's single udta.
    sources = (extra, metadata)
    udta_payload = bytearray()
    other_metadata = bytearray()
    for source in sources:
        offset = 0
        while offset < len(source):
            size, kind = struct.unpack_from(">I4s", source, offset)
            payload = source[offset + 8 : offset + size]
            if kind == b"udta":
                udta_payload.extend(payload)
            else:
                other_metadata.extend(source[offset : offset + size])
            offset += size
    udta = box(b"udta", bytes(udta_payload)) if udta_payload else b""
    return box(b"moov", mvhd + track + other_tracks + udta + bytes(other_metadata))


def chapter_track(
    offset: int,
    sample_sizes: tuple[int, ...] = (5, 5),
    *,
    mdhd_payload: bytes | None = None,
    tkhd_payload: bytes | None = None,
    starts_ms: tuple[int, ...] = (0, 20),
    edts: bytes | None = None,
) -> bytes:
    entry = box(b"text", bytes(16))
    stsd = full(b"stsd", struct.pack(">I", 1) + entry)
    sample_count = len(sample_sizes)
    deltas = tuple(
        starts_ms[i + 1] - start for i, start in enumerate(starts_ms[:-1])
    ) + (1,)
    stts = (
        table(b"stts", struct.pack(">II", sample_count, 1), 1)
        if sample_count > 2
        else table(
            b"stts",
            b"".join(struct.pack(">II", 1, duration) for duration in deltas),
            len(deltas),
        )
    )
    stsc = table(b"stsc", struct.pack(">III", 1, sample_count, 1), 1)
    stsz = box(
        b"stsz",
        bytes(4)
        + struct.pack(">II", 1 if sample_count > 2 else 0, sample_count)
        + (
            b""
            if sample_count > 2
            else b"".join(struct.pack(">I", size) for size in sample_sizes)
        ),
    )
    stco = table(b"stco", struct.pack(">I", offset), 1)
    stbl = box(b"stbl", stsd + stts + stsc + stsz + stco)
    mdhd = full(
        b"mdhd",
        mdhd_payload
        if mdhd_payload is not None
        else struct.pack(">IIIIHH", 0, 0, 1000, sum(deltas), 0, 0),
    )
    hdlr = full(b"hdlr", bytes(4) + b"text" + bytes(12))
    mdia = box(b"mdia", mdhd + hdlr + box(b"minf", stbl))
    tkhd = full(
        b"tkhd",
        tkhd_payload
        if tkhd_payload is not None
        else struct.pack(">IIIII", 0, 0, 2, 0, 0) + bytes(24),
    )
    return box(b"trak", tkhd + (edts or b"") + mdia)


def text_item(kind: bytes, text: str, *, data_type: int = 1) -> bytes:
    return box(
        kind, box(b"data", struct.pack(">II", data_type, 0) + text.encode("utf-8"))
    )


def metadata_atoms(
    *,
    duplicate: bool = False,
    cover: bool = False,
    cover_atoms: tuple[bytes, ...] | None = None,
    all_eligible: bool = False,
) -> bytes:
    values = text_item(b"\xa9nam", "cafe\u0301  \U0001d11e") + text_item(
        b"\xa9alb", "not eligible"
    )
    if all_eligible:
        text = "cafe\u0301  \U0001d11e"
        values += text_item(b"desc", text) + text_item(b"ldes", text)
        values += text_item(b"\xa9cmt", text)
        values += box(
            b"----",
            box(b"mean", bytes(4) + b"com.apple.iTunes")
            + box(b"name", bytes(4) + b"SERIES")
            + box(b"data", struct.pack(">II", 1, 0) + text.encode("utf-8")),
        )
        values += box(
            b"----",
            box(b"mean", bytes(4) + b"com.apple.iTunes")
            + box(b"name", bytes(4) + b"SUBTITLE")
            + box(b"data", struct.pack(">II", 1, 0) + text.encode("utf-8")),
        )
        values += text_item(b"\xa9xyz", "not eligible")
    if duplicate:
        values += text_item(b"\xa9nam", "duplicate")
    if cover:
        jpeg = base64.b64decode(
            "/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDAP////////////////////////////"
            "//////////////////////////2wBDAf////////////////////////////"
            "//////////////////////////wAARCAABAAEDASIAAhEBAxEB/8QAFQABAQ"
            "AAAAAAAAAAAAAAAAAAAAb/xAAUEAEAAAAAAAAAAAAAAAAAAAAA/9oADAMBAAI"
            "QAxAAAAH/xAAUEAEAAAAAAAAAAAAAAAAAAAAA/9oACAEBAAE/AIH/xAAUEQE"
            "AAAAAAAAAAAAAAAAAAAAA/9oACAEDAQE/AKf/xAAUEQEAAAAAAAAAAAAAAAA"
            "AAAAA/9oACAECAQE/AKf/xAAUEAEAAAAAAAAAAAAAAAAAAAAA/9oADAMBAAIR"
            "AxEAPwCP/9k="
        )
        values += box(b"covr", box(b"data", struct.pack(">II", 13, 0) + jpeg))
    if cover_atoms:
        values += b"".join(box(b"covr", atom_payload) for atom_payload in cover_atoms)
    return box(b"udta", box(b"meta", bytes(4) + box(b"ilst", values)))
