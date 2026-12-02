"""Small generated MP4 atoms used by native audiobook contract tests."""

from __future__ import annotations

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
) -> bytes:
    config = descriptor(5, bytes(((2 << 3) | 4, 0x10)))  # AAC-LC, 44.1 kHz, mono
    decoder = descriptor(4, bytes((0x40, 0x15)) + bytes(11) + config)
    es = descriptor(3, struct.pack(">HB", 1, 0) + decoder)
    esds = full(b"esds", es)
    entry = (
        bytes(6)
        + struct.pack(">H", 1)
        + bytes(8)
        + struct.pack(">HHHHI", channels, 16, 0, 0, rate << 16)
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
    second_text: bool = False,
    codec: bytes = b"mp4a",
    encrypted_entry: bool = False,
    second_audio: bool = False,
    video: bool = False,
    overlapping_samples: bool = False,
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
    chapter_samples = tuple(
        len(title).to_bytes(2, "big") + title + trailer for title in (b"One", b"Two")
    )
    chapter_sample_sizes = (len(chapter_samples[0]), len(chapter_samples[1]))
    chapter_data = b"".join(chapter_samples) if chapters else b""
    media = media_bytes + chapter_data
    provisional = build_moov(
        rate,
        channels,
        metadata,
        extra_moov,
        chapters=chapters,
        chapter_sample_sizes=chapter_sample_sizes,
        mvhd_payload=mvhd_payload,
        audio_mdhd_payload=audio_mdhd_payload,
        chapter_mdhd_payload=chapter_mdhd_payload,
        chapter_tkhd_payload=chapter_tkhd_payload,
        chapter_chpl=chapter_chpl,
        second_text=second_text,
        codec=codec,
        encrypted_entry=encrypted_entry,
        second_audio=second_audio,
        video=video,
        overlapping_samples=overlapping_samples,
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
            mvhd_payload=mvhd_payload,
            audio_mdhd_payload=audio_mdhd_payload,
            chapter_mdhd_payload=chapter_mdhd_payload,
            chapter_tkhd_payload=chapter_tkhd_payload,
            chapter_chpl=chapter_chpl,
            second_text=second_text,
            codec=codec,
            encrypted_entry=encrypted_entry,
            second_audio=second_audio,
            video=video,
            overlapping_samples=overlapping_samples,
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
        mvhd_payload=mvhd_payload,
        audio_mdhd_payload=audio_mdhd_payload,
        chapter_mdhd_payload=chapter_mdhd_payload,
        chapter_tkhd_payload=chapter_tkhd_payload,
        chapter_chpl=chapter_chpl,
        second_text=second_text,
        codec=codec,
        encrypted_entry=encrypted_entry,
        second_audio=second_audio,
        video=video,
        overlapping_samples=overlapping_samples,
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
    chapter_sample_sizes: tuple[int, int] = (5, 5),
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
) -> bytes:
    track = audio_track(
        rate,
        channels,
        chunk_offset=offset,
        codec=codec,
        encrypted_entry=encrypted_entry,
        chapter_reference=chapters,
        mdhd_payload=audio_mdhd_payload,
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
        )
        if second_text:
            other_tracks += chapter_track(chapter_offset, chapter_sample_sizes)
        chpl = box(
            b"chpl",
            bytes((1, 0, 0, 0, 0, 0, 0, 0, 2))
            + (0).to_bytes(8, "big")
            + bytes((3,))
            + b"One"
            + (10_000_000).to_bytes(8, "big")
            + bytes((3,))
            + b"Two",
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
    sample_sizes: tuple[int, int] = (5, 5),
    *,
    mdhd_payload: bytes | None = None,
    tkhd_payload: bytes | None = None,
) -> bytes:
    entry = box(b"text", bytes(16))
    stsd = full(b"stsd", struct.pack(">I", 1) + entry)
    stts = table(b"stts", struct.pack(">IIII", 1, 1, 1, 1), 2)
    stsc = table(b"stsc", struct.pack(">III", 1, 2, 1), 1)
    stsz = box(
        b"stsz",
        bytes(4) + struct.pack(">II", 0, 2) + struct.pack(">II", *sample_sizes),
    )
    stco = table(b"stco", struct.pack(">I", offset), 1)
    stbl = box(b"stbl", stsd + stts + stsc + stsz + stco)
    mdhd = full(
        b"mdhd",
        mdhd_payload
        if mdhd_payload is not None
        else struct.pack(">IIIIHH", 0, 0, 1, 2, 0, 0),
    )
    hdlr = full(b"hdlr", bytes(4) + b"text" + bytes(12))
    mdia = box(b"mdia", mdhd + hdlr + box(b"minf", stbl))
    tkhd = full(
        b"tkhd",
        tkhd_payload
        if tkhd_payload is not None
        else struct.pack(">IIIII", 0, 0, 2, 0, 0) + bytes(24),
    )
    return box(b"trak", tkhd + mdia)


def text_item(kind: bytes, text: str, *, data_type: int = 1) -> bytes:
    return box(
        kind, box(b"data", struct.pack(">II", data_type, 0) + text.encode("utf-8"))
    )


def metadata_atoms(
    *, duplicate: bool = False, cover: bool = False, all_eligible: bool = False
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
        values += box(
            b"covr",
            box(b"data", struct.pack(">II", 13, 0) + b"cover bytes"),
        )
    return box(b"udta", box(b"meta", bytes(4) + box(b"ilst", values)))
