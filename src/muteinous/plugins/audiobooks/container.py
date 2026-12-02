"""Bounded native MP4/M4B inspection for the approved AAC-LC profile.

Only 32-bit boxes are supported. ``moov`` is capped at 16 MiB, and each
expanded sample table is capped at 1,000,000 entries. At most one audio track
and one chapter text track are accepted. Media payloads are never read for
audio qualification; chapter text samples are individually read from their
validated mdat extents.
"""

from __future__ import annotations

import struct
from dataclasses import dataclass
from fractions import Fraction
from typing import BinaryIO

from muteinous.plugins.video_games.formats.errors import (
    MalformedFormat,
    UnsupportedFormat,
)

MOOV_LIMIT = 16 * 1024 * 1024
ENTRY_LIMIT = 1_000_000
CHAPTER_LIMIT = 255
BLOCK_SIZE = 64 * 1024
Box = tuple[bytes, bytes, int]
_TEXT_KEYS = {b"\xa9nam": "©nam", b"desc": "desc", b"ldes": "ldes", b"\xa9cmt": "©cmt"}
_FREEFORM_KEYS = {
    ("com.apple.iTunes", "SERIES"): "----:com.apple.iTunes:SERIES",
    ("com.apple.iTunes", "SUBTITLE"): "----:com.apple.iTunes:SUBTITLE",
}


@dataclass(frozen=True)
class Layout:
    """Absolute positions and sizes of the supported top-level boxes."""

    boxes: tuple[tuple[bytes, int, int], ...]
    mdat_start: int
    mdat_end: int
    moov_start: int
    moov_size: int


@dataclass(frozen=True)
class Profile:
    rate: int
    channels: int
    presentation_frames: int
    packet_count: int
    layout: Layout


@dataclass(frozen=True)
class Chapter:
    index: int
    title: str
    start: Fraction


@dataclass(frozen=True)
class Artwork:
    type_flag: int
    byte_length: int
    offset: int


@dataclass(frozen=True)
class MetadataField:
    native_key: str
    text: str


@dataclass(frozen=True)
class Metadata:
    fields: tuple[MetadataField, ...]
    chapters: tuple[Chapter, ...]
    artwork: tuple[Artwork, ...]


@dataclass(frozen=True)
class _AACProfile:
    rate: int
    channels: int


def _read_exact(stream: BinaryIO, amount: int) -> bytes:
    chunks = bytearray()
    while len(chunks) < amount:
        block = stream.read(min(amount - len(chunks), BLOCK_SIZE))
        if not block:
            raise MalformedFormat("truncated MP4 data")
        chunks.extend(block)
    return bytes(chunks)


def _box_list(data: bytes, *, base: int = 0) -> list[tuple[bytes, bytes, int]]:
    result: list[tuple[bytes, bytes, int]] = []
    offset = 0
    while offset < len(data):
        if len(data) - offset < 8:
            raise MalformedFormat("truncated MP4 box header")
        size, kind = struct.unpack_from(">I4s", data, offset)
        if size < 8 or offset + size > len(data):
            raise MalformedFormat("invalid or truncated MP4 box")
        result.append((kind, data[offset + 8 : offset + size], base + offset))
        offset += size
    return result


def _one(boxes: list[Box], kind: bytes, *, required: bool = True) -> Box | None:
    found = [entry for entry in boxes if entry[0] == kind]
    if len(found) > 1 or (required and not found):
        raise MalformedFormat(f"invalid {kind!r} box multiplicity")
    return found[0] if found else None


def _children(data: bytes, kind: bytes, *, required: bool = True) -> Box | None:
    return _one(_box_list(data), kind, required=required)


def _full(data: bytes, kind: bytes) -> tuple[int, int, bytes]:
    entry = _children(data, kind)
    if entry is None:
        raise MalformedFormat(f"missing {kind!r} full box")
    payload = entry[1]
    if len(payload) < 4:
        raise MalformedFormat(f"short {kind!r} full box")
    return payload[0], int.from_bytes(payload[1:4], "big"), payload[4:]


def inspect_layout(stream: BinaryIO, size: int) -> tuple[Layout, bytes]:
    """Validate the entire outer layout and return the bounded moov bytes."""
    if size < 32:
        raise MalformedFormat("file is too short for supported MP4 layout")
    entries: list[tuple[bytes, int, int]] = []
    offset = 0
    while offset < size:
        if offset + 8 > size:
            raise MalformedFormat("truncated top-level box header")
        stream.seek(offset)
        box_size, kind = struct.unpack(">I4s", _read_exact(stream, 8))
        if box_size < 8 or offset + box_size > size:
            raise MalformedFormat("top-level box is truncated or out of range")
        entries.append((kind, offset, box_size))
        if len(entries) > 4:
            raise UnsupportedFormat("unsupported top-level MP4 layout")
        offset += box_size
    kinds = [entry[0] for entry in entries]
    if kinds not in (
        [b"ftyp", b"free", b"mdat", b"moov"],
        [b"ftyp", b"moov", b"free", b"mdat"],
    ):
        raise UnsupportedFormat("unsupported top-level MP4 layout")
    mdat = next(entry for entry in entries if entry[0] == b"mdat")
    moov = next(entry for entry in entries if entry[0] == b"moov")
    if moov[2] > MOOV_LIMIT:
        raise UnsupportedFormat("moov exceeds the 16 MiB limit")
    stream.seek(moov[1] + 8)
    payload = _read_exact(stream, moov[2] - 8)
    layout = Layout(tuple(entries), mdat[1] + 8, mdat[1] + mdat[2], moov[1], moov[2])
    return layout, payload


def _sample_tables(
    stbl: bytes,
    layout: Layout,
    *,
    want_extents: bool = True,
    limit: int = ENTRY_LIMIT,
) -> tuple[list[int], int, list[tuple[int, int]]]:
    boxes = _box_list(stbl)
    stts = _one(boxes, b"stts")
    stsc = _one(boxes, b"stsc")
    stsz = _one(boxes, b"stsz")
    stco = _one(boxes, b"stco")
    if any(item is None for item in (stts, stsc, stsz, stco)):
        raise MalformedFormat("required sample table missing")
    if stts is None or stsc is None or stsz is None or stco is None:
        raise MalformedFormat("required sample table missing")

    def entries(payload: bytes, row_size: int) -> list[tuple[int, ...]]:
        if len(payload) < 8 or payload[:4] != bytes(4):
            raise MalformedFormat("invalid sample table header")
        count = struct.unpack_from(">I", payload, 4)[0]
        if count > limit or len(payload) != 8 + count * row_size:
            raise UnsupportedFormat("sample table exceeds entry limit or is malformed")
        return list(
            struct.iter_unpack(
                ">" + {4: "I", 8: "II", 12: "III"}[row_size], payload[8:]
            )
        )

    timing = entries(stts[1], 8)
    mapping = entries(stsc[1], 12)
    chunks = entries(stco[1], 4)
    sizes_data = stsz[1]
    if len(sizes_data) < 12 or sizes_data[:4] != bytes(4):
        raise MalformedFormat("invalid stsz")
    constant, count = struct.unpack_from(">II", sizes_data, 4)
    if count > limit or len(sizes_data) != 12 + (0 if constant else count * 4):
        raise UnsupportedFormat("stsz exceeds entry limit or is malformed")
    if not count or not chunks or not mapping or not timing:
        raise MalformedFormat("empty audio sample table")
    if sum(n for n, _ in timing) != count:
        raise MalformedFormat("stts and stsz sample counts differ")
    if (
        mapping[0][0] != 1
        or any(
            first < 1 or first > len(chunks) or per < 1 or desc != 1
            for first, per, desc in mapping
        )
        or any(a[0] >= b[0] for a, b in zip(mapping, mapping[1:]))
    ):
        raise UnsupportedFormat("unsupported stsc mapping")
    if (
        sum(
            (next_first - first) * per
            for (first, per, _), next_first in zip(
                mapping, [row[0] for row in mapping[1:]] + [len(chunks) + 1]
            )
        )
        != count
    ):
        raise MalformedFormat("stsc and stsz sample counts differ")
    durations = [duration for amount, duration in timing for _ in range(amount)]
    if not want_extents:
        return durations, count, []
    extents: list[tuple[int, int]] = []
    sample_index = run = 0
    for chunk_index, (chunk_offset,) in enumerate(chunks, 1):
        if run + 1 < len(mapping) and mapping[run + 1][0] == chunk_index:
            run += 1
        current = chunk_offset
        for _ in range(mapping[run][1]):
            sample_size = (
                constant
                or struct.unpack_from(">I", sizes_data, 12 + 4 * sample_index)[0]
            )
            if (
                sample_size <= 0
                or current < layout.mdat_start
                or current + sample_size > layout.mdat_end
            ):
                raise MalformedFormat("sample extent lies outside mdat")
            extents.append((current, sample_size))
            current += sample_size
            sample_index += 1
    if sample_index != count:
        raise MalformedFormat("chunk table does not account for every sample")
    return durations, count, extents


def _descriptor(data: bytes, offset: int = 0) -> tuple[int, bytes, int]:
    if offset >= len(data):
        raise MalformedFormat("truncated esds descriptor")
    tag, offset = data[offset], offset + 1
    length = 0
    for _ in range(4):
        if offset >= len(data):
            raise MalformedFormat("truncated esds descriptor length")
        byte = data[offset]
        offset += 1
        length = (length << 7) | (byte & 0x7F)
        if not byte & 0x80:
            break
    else:
        raise MalformedFormat("invalid esds descriptor length")
    end = offset + length
    if end > len(data):
        raise MalformedFormat("esds descriptor exceeds box")
    return tag, data[offset:end], end


def _aac_profile(esds: bytes) -> _AACProfile:
    if len(esds) < 4:
        raise MalformedFormat("short esds")
    data = esds[4:]
    cursor = 0
    while cursor < len(data):
        tag, value, end = _descriptor(data, cursor)
        if tag == 3:
            if len(value) < 3:
                raise MalformedFormat("short ES descriptor")
            flags = value[2]
            pos = 3 + (2 if flags & 0x80 else 0) + (1 if flags & 0x40 else 0)
            if flags & 0x40:
                if pos >= len(value):
                    raise MalformedFormat("short ES URL")
                pos += value[pos] + 1
            if flags & 0x20:
                pos += 2
            while pos < len(value):
                child, body, pos = _descriptor(value, pos)
                if child == 4:
                    child_pos = 13
                    while child_pos < len(body):
                        config, body_value, child_pos = _descriptor(body, child_pos)
                        if config == 5:
                            return _parse_asc(body_value)
        cursor = end
    raise UnsupportedFormat("AAC AudioSpecificConfig is missing")


def _parse_asc(data: bytes) -> _AACProfile:
    if len(data) == 5:
        # FFmpeg's extension explicitly signals AAC-LC with SBR absent.
        if data[2:] != b"\x56\xe5\x00":
            raise UnsupportedFormat("unsupported AAC AudioSpecificConfig extension")
    elif len(data) != 2:
        raise UnsupportedFormat("unsupported AAC AudioSpecificConfig length")
    bits = int.from_bytes(data[:2], "big")
    object_type = bits >> 11
    frequency_index = (bits >> 7) & 0xF
    channel_configuration = (bits >> 3) & 0xF
    frame_length_flag = (bits >> 2) & 1
    depends_on_core_coder = (bits >> 1) & 1
    extension_flag = bits & 1
    if object_type != 2:
        raise UnsupportedFormat("audio is not AAC-LC")
    rates = {3: 48000, 4: 44100}
    if frequency_index not in rates:
        raise UnsupportedFormat("unsupported AAC sampling frequency")
    channels = {1: 1, 2: 2}
    if channel_configuration not in channels:
        raise UnsupportedFormat("unsupported AAC channel configuration")
    if frame_length_flag or depends_on_core_coder or extension_flag:
        raise UnsupportedFormat("unsupported AAC-LC GASpecificConfig")
    return _AACProfile(rates[frequency_index], channels[channel_configuration])


def _handler(mdia: bytes) -> bytes:
    payload = _full(mdia, b"hdlr")[2]
    if len(payload) < 8:
        raise MalformedFormat("short handler")
    return payload[4:8]


def qualify(stream: BinaryIO, size: int) -> Profile:
    """Qualify a stream without changing its current position."""
    position = stream.tell()
    try:
        return _qualify(stream, size)
    finally:
        stream.seek(position)


def _qualify(stream: BinaryIO, size: int) -> Profile:
    """Qualify a supported audio profile using only native MP4 tables."""
    layout, moov_data = inspect_layout(stream, size)
    moov_boxes = _box_list(moov_data)
    if any(kind in (b"mvex", b"pssh", b"moof") for kind, _, _ in moov_boxes):
        raise UnsupportedFormat("fragmented or protected MP4 is unsupported")
    mvhd = _children(moov_data, b"mvhd")
    if mvhd is None or not mvhd[1]:
        raise MalformedFormat("invalid mvhd")
    mv_version = mvhd[1][0]
    movie_scale_offset = 20 if mv_version == 1 else 12
    if mv_version not in (0, 1) or len(mvhd[1]) < movie_scale_offset + 4:
        raise MalformedFormat("invalid mvhd")
    movie_scale = struct.unpack_from(">I", mvhd[1], movie_scale_offset)[0]
    if movie_scale == 0:
        raise MalformedFormat("zero movie timescale")
    tracks = [payload for kind, payload, _ in moov_boxes if kind == b"trak"]
    audio: list[tuple[bytes, bytes, bytes, _AACProfile, int]] = []
    text_track_count = 0
    for track in tracks:
        mdia = _children(track, b"mdia")
        if mdia is None:
            raise MalformedFormat("missing track mdia")
        handler = _handler(mdia[1])
        if handler == b"vide":
            raise UnsupportedFormat("video tracks are unsupported")
        if handler == b"soun":
            minf = _children(mdia[1], b"minf")
            if minf is None:
                raise MalformedFormat("missing audio minf")
            stbl = _children(minf[1], b"stbl")
            if stbl is None:
                raise MalformedFormat("missing audio stbl")
            stsd = _full(stbl[1], b"stsd")[2]
            if len(stsd) < 4 or struct.unpack_from(">I", stsd)[0] != 1:
                raise UnsupportedFormat("audio must have one sample description")
            desc = _box_list(stsd[4:])
            if len(desc) != 1 or desc[0][0] != b"mp4a":
                raise UnsupportedFormat("audio must use an unprotected mp4a entry")
            entry = desc[0][1]
            if len(entry) < 28:
                raise MalformedFormat("short mp4a sample entry")
            if struct.unpack_from(">H", entry, 8)[0] != 0:
                raise UnsupportedFormat("unsupported mp4a sample-entry version")
            child_boxes = _box_list(entry[28:])
            if any(kind in (b"sinf", b"enca", b"encv") for kind, _, _ in child_boxes):
                raise UnsupportedFormat("encrypted sample entry")
            # The mp4a sample-entry channelcount is advisory; ASC is authoritative.
            declared_rate = struct.unpack_from(">I", entry, 24)[0] >> 16
            esds = _children(entry[28:], b"esds")
            if esds is None:
                raise MalformedFormat("missing AAC esds")
            profile = _aac_profile(esds[1])
            audio.append((track, mdia[1], stbl[1], profile, declared_rate))
        elif handler == b"text":
            # The separately validated QuickTime chapter track is permitted.
            text_track_count += 1
            if text_track_count > 1:
                raise UnsupportedFormat("multiple chapter text tracks are unsupported")
            minf = _children(mdia[1], b"minf")
            if minf is None:
                raise MalformedFormat("missing chapter minf")
            stbl = _children(minf[1], b"stbl")
            if stbl is None:
                raise MalformedFormat("missing chapter stbl")
            stsd = _full(stbl[1], b"stsd")[2]
            desc = _box_list(stsd[4:]) if len(stsd) >= 4 else []
            if len(desc) != 1 or desc[0][0] != b"text":
                raise UnsupportedFormat("unsupported chapter text sample entry")
        else:
            raise UnsupportedFormat("unsupported non-audio track")
    if len(audio) != 1:
        raise UnsupportedFormat("exactly one audio track is required")
    all_extents: list[tuple[int, int]] = []
    for track_payload in tracks:
        mdia_box = _children(track_payload, b"mdia")
        if mdia_box is None:
            raise MalformedFormat("missing track mdia")
        handler = _handler(mdia_box[1])
        if handler == b"text":
            minf_box = _children(mdia_box[1], b"minf")
            if minf_box is None:
                raise MalformedFormat("missing chapter minf")
            stbl_box = _children(minf_box[1], b"stbl")
            if stbl_box is None:
                raise MalformedFormat("missing chapter stbl")
            _, _, text_extents = _sample_tables(
                stbl_box[1], layout, limit=CHAPTER_LIMIT
            )
            all_extents.extend(text_extents)
    (
        audio_track_data,
        audio_mdia,
        audio_stbl,
        profile,
        declared_rate,
    ) = audio[0]
    mdhd = _children(audio_mdia, b"mdhd")
    if mdhd is None or not mdhd[1]:
        raise MalformedFormat("invalid mdhd")
    version = mdhd[1][0]
    scale_offset = 20 if version == 1 else 12
    if version not in (0, 1) or len(mdhd[1]) < scale_offset + 4:
        raise MalformedFormat("invalid mdhd")
    media_scale = struct.unpack_from(">I", mdhd[1], scale_offset)[0]
    if not media_scale:
        raise MalformedFormat("zero media timescale")
    durations, count, extents = _sample_tables(audio_stbl, layout)
    all_extents.extend(extents)
    ordered = sorted(all_extents)
    if any(a + size_a > b for (a, size_a), (b, _) in zip(ordered, ordered[1:])):
        raise MalformedFormat("sample extents overlap")
    if declared_rate not in (44100, 48000):
        raise UnsupportedFormat("unsupported AAC sample-entry rate")
    if media_scale not in (44100, 48000):
        raise UnsupportedFormat("unsupported AAC media timescale")
    if declared_rate != profile.rate:
        raise MalformedFormat(
            "AAC sample-entry rate disagrees with AudioSpecificConfig"
        )
    if media_scale != profile.rate:
        raise MalformedFormat("AAC media timescale disagrees with AudioSpecificConfig")
    rate, channels = profile.rate, profile.channels
    if any(value != 1024 for value in durations[:-1]) or not 0 < durations[-1] <= 1024:
        raise UnsupportedFormat("unsupported AAC packet durations")
    edits = _children(audio_track_data, b"edts")
    if edits is None:
        raise MalformedFormat("missing audio edit list")
    elst = _full(edits[1], b"elst")
    eversion, _, body = elst
    width = 20 if eversion == 1 else 12
    if eversion not in (0, 1) or len(body) < 4:
        raise MalformedFormat("invalid elst")
    edit_count = struct.unpack_from(">I", body)[0]
    if edit_count != 1 or len(body) != 4 + width:
        raise UnsupportedFormat("exactly one edit-list entry is required")
    if eversion == 1:
        movie_duration, media_time, integer, fraction = struct.unpack_from(
            ">Qqhh", body, 4
        )
    else:
        movie_duration, media_time, integer, fraction = struct.unpack_from(
            ">Iihh", body, 4
        )
    frame_num = movie_duration * rate
    if media_time != 1024 or (integer, fraction) != (1, 0) or frame_num % movie_scale:
        raise UnsupportedFormat("unsupported edit-list timeline")
    presentation = frame_num // movie_scale
    total = sum(durations)
    if not total - 1024 - 1023 < presentation <= total - 1024:
        raise UnsupportedFormat("ambiguous AAC presentation duration")
    return Profile(rate, channels, presentation, count, layout)


def _metadata(
    moov: bytes, stream: BinaryIO, layout: Layout, profile: Profile
) -> Metadata:
    udta = _children(moov, b"udta", required=False)
    fields: list[MetadataField] = []
    artwork: list[Artwork] = []
    chapters: tuple[Chapter, ...] = ()
    uboxes = _box_list(udta[1], base=udta[2] + 8) if udta else []
    meta = _one(uboxes, b"meta", required=False)
    if meta:
        if len(meta[1]) < 4 or meta[1][:4] != bytes(4):
            raise UnsupportedFormat("unsupported meta full-box version")
        ilst = _one(_box_list(meta[1][4:], base=meta[2] + 12), b"ilst", required=False)
        if ilst:
            seen: set[str] = set()
            items = _box_list(ilst[1], base=ilst[2] + 8)
            if sum(kind == b"covr" for kind, _, _ in items) > 1:
                raise UnsupportedFormat("unsupported artwork cardinality")
            for kind, item_payload, item_offset in items:
                key = _TEXT_KEYS.get(kind)
                item_boxes = _box_list(item_payload, base=item_offset + 8)
                if kind == b"----":
                    mean = _one(item_boxes, b"mean")
                    name = _one(item_boxes, b"name")
                    if mean is None or name is None:
                        raise MalformedFormat("freeform metadata key is incomplete")
                    if len(mean[1]) < 4 or len(name[1]) < 4:
                        raise MalformedFormat("short freeform metadata key")
                    try:
                        pair = (
                            mean[1][4:].decode("utf-8"),
                            name[1][4:].decode("utf-8"),
                        )
                    except UnicodeDecodeError as error:
                        raise MalformedFormat(
                            "invalid freeform key encoding"
                        ) from error
                    key = _FREEFORM_KEYS.get(pair)
                if kind == b"covr":
                    data_atoms = [entry for entry in item_boxes if entry[0] == b"data"]
                    if not data_atoms:
                        raise MalformedFormat("cover has no data atom")
                    if len(data_atoms) != 1:
                        raise UnsupportedFormat("unsupported artwork cardinality")
                    _, data, absolute = data_atoms[0]
                    if len(data) < 8:
                        raise MalformedFormat("short artwork data atom")
                    type_flag = int.from_bytes(data[:4], "big")
                    payload = data[8:]
                    if not payload:
                        raise MalformedFormat("empty artwork payload")
                    if type_flag not in (13, 14):
                        raise UnsupportedFormat("unsupported artwork type")
                    signature = (
                        b"\x89PNG\r\n\x1a\n" if type_flag == 14 else b"\xff\xd8\xff"
                    )
                    # Signature inspection identifies the declared representation only.
                    if not payload.startswith(signature):
                        raise MalformedFormat("artwork signature disagrees with type")
                    artwork.append(
                        Artwork(
                            type_flag,
                            len(payload),
                            layout.moov_start + 8 + absolute + 16,
                        )
                    )
                    continue
                if key is None:
                    continue
                data_atoms = [entry for entry in item_boxes if entry[0] == b"data"]
                if len(data_atoms) != 1 or len(data_atoms[0][1]) < 8:
                    raise UnsupportedFormat(
                        "eligible metadata must have one UTF-8 data atom"
                    )
                data = data_atoms[0][1]
                if int.from_bytes(data[:4], "big") != 1:
                    raise UnsupportedFormat("eligible metadata data type is not UTF-8")
                if key in seen:
                    raise MalformedFormat(f"duplicate eligible metadata key {key}")
                try:
                    text = data[8:].decode("utf-8")
                except UnicodeDecodeError as error:
                    raise MalformedFormat("invalid UTF-8 metadata text") from error
                fields.append(MetadataField(key, text))
                seen.add(key)
    chapters = _chapter_records(moov, stream, layout, profile)
    return Metadata(tuple(fields), chapters, tuple(artwork))


def _chapter_records(
    moov: bytes, stream: BinaryIO, layout: Layout, profile: Profile
) -> tuple[Chapter, ...]:
    # Chapter timelines must be represented by both chpl and a QuickTime text track.
    udta = _children(moov, b"udta", required=False)
    chpl_payload = None
    if udta:
        entry = _one(_box_list(udta[1]), b"chpl", required=False)
        chpl_payload = entry[1] if entry else None
    tracks = [payload for kind, payload, _ in _box_list(moov) if kind == b"trak"]
    audio_track = None
    text_tracks = []
    for track in tracks:
        mdia = _children(track, b"mdia")
        if mdia is None:
            raise MalformedFormat("missing track mdia")
        handler = _handler(mdia[1])
        if handler == b"soun":
            audio_track = track
        elif handler == b"text":
            text_tracks.append(track)
    linked = []
    if audio_track:
        tref = _children(audio_track, b"tref", required=False)
        if tref:
            linked = [
                payload for kind, payload, _ in _box_list(tref[1]) if kind == b"chap"
            ]
    if not chpl_payload and not text_tracks:
        return ()
    if not chpl_payload or len(text_tracks) != 1 or len(linked) != 1:
        raise UnsupportedFormat("chapter representations are incomplete or ambiguous")
    chpl = chpl_payload
    if len(chpl) < 9 or chpl[0] != 1:
        raise UnsupportedFormat("unsupported chpl version")
    count = chpl[8]
    pos = 9
    native: list[tuple[Fraction, str]] = []
    for _ in range(count):
        if pos + 9 > len(chpl):
            raise MalformedFormat("truncated chpl entry")
        ticks = int.from_bytes(chpl[pos : pos + 8], "big")
        length = chpl[pos + 8]
        pos += 9
        if pos + length > len(chpl):
            raise MalformedFormat("truncated chpl title")
        try:
            title = chpl[pos : pos + length].decode("utf-8")
        except UnicodeDecodeError as error:
            raise MalformedFormat("invalid chpl UTF-8 title") from error
        pos += length
        native.append((Fraction(ticks, 10_000_000), title))
    if pos != len(chpl):
        raise MalformedFormat("trailing chpl data")
    track = text_tracks[0]
    chapter_edts = _children(track, b"edts", required=False)
    chapter_edit_duration = None
    if chapter_edts is not None:
        version, _, edit_body = _full(chapter_edts[1], b"elst")
        width = 20 if version == 1 else 12
        if version not in (0, 1) or len(edit_body) < 4:
            raise MalformedFormat("invalid chapter elst")
        entry_count = struct.unpack_from(">I", edit_body)[0]
        if entry_count != 1 or len(edit_body) != 4 + width:
            raise UnsupportedFormat("unsupported chapter edit list")
        if version == 1:
            chapter_edit_duration, media_time, integer, fraction = struct.unpack_from(
                ">Qqhh", edit_body, 4
            )
        else:
            chapter_edit_duration, media_time, integer, fraction = struct.unpack_from(
                ">Iihh", edit_body, 4
            )
        if media_time != 0 or (integer, fraction) != (1, 0):
            raise UnsupportedFormat("unsupported chapter edit list")
    tkhd = _children(track, b"tkhd")
    if tkhd is None:
        raise MalformedFormat("missing chapter tkhd")
    tkbody = _full(track, b"tkhd")[2]
    if not tkhd[1]:
        raise MalformedFormat("short chapter tkhd")
    track_id_offset = 16 if tkhd[1][0] == 1 else 8
    if len(tkbody) < track_id_offset + 4:
        raise MalformedFormat("short chapter tkhd track id")
    track_id = struct.unpack_from(">I", tkbody, track_id_offset)[0]
    if len(linked[0]) % 4 or struct.unpack(
        ">" + "I" * (len(linked[0]) // 4), linked[0]
    ) != (track_id,):
        raise UnsupportedFormat("chapter text track is not referenced by audio")
    mdia = _children(track, b"mdia")
    if mdia is None:
        raise MalformedFormat("missing chapter mdia")
    mdhd = _children(mdia[1], b"mdhd")
    if mdhd is None or not mdhd[1]:
        raise MalformedFormat("invalid chapter mdhd")
    body = _full(mdia[1], b"mdhd")[2]
    offset = 16 if mdhd[1][0] == 1 else 8
    if len(body) < offset + 4:
        raise MalformedFormat("short chapter mdhd timescale")
    timescale = struct.unpack_from(">I", body, offset)[0]
    if timescale == 0:
        raise MalformedFormat("zero chapter timescale")
    minf = _children(mdia[1], b"minf")
    if minf is None:
        raise MalformedFormat("missing chapter minf")
    stbl = _children(minf[1], b"stbl")
    if stbl is None:
        raise MalformedFormat("missing chapter stbl")
    stsd = _full(stbl[1], b"stsd")[2]
    descriptions = _box_list(stsd[4:]) if len(stsd) >= 4 else []
    if len(descriptions) != 1 or descriptions[0][0] != b"text":
        raise UnsupportedFormat("unsupported chapter text sample entry")
    times, count_samples, extents = _sample_tables(stbl[1], layout, limit=CHAPTER_LIMIT)
    if count_samples != len(extents):
        raise MalformedFormat("invalid chapter sample table")
    starts: list[Fraction] = []
    clock = 0
    for duration in times:
        starts.append(Fraction(clock, timescale))
        clock += duration
    if count_samples != len(native) or [start for start, _ in native] != starts:
        raise UnsupportedFormat("chpl and chapter text track disagree")
    if chapter_edit_duration is not None:
        mvhd = _children(moov, b"mvhd")
        if mvhd is None or not mvhd[1]:
            raise MalformedFormat("invalid mvhd")
        movie_version = mvhd[1][0]
        movie_scale_offset = 20 if movie_version == 1 else 12
        if movie_version not in (0, 1) or len(mvhd[1]) < movie_scale_offset + 4:
            raise MalformedFormat("invalid mvhd")
        movie_scale = struct.unpack_from(">I", mvhd[1], movie_scale_offset)[0]
        if movie_scale == 0:
            raise MalformedFormat("zero movie timescale")
        edit_duration = Fraction(chapter_edit_duration, movie_scale)
        if any(start > edit_duration for start in starts):
            raise UnsupportedFormat("unsupported chapter edit list")
    presentation_duration = Fraction(profile.presentation_frames, profile.rate)
    if any(start > presentation_duration for start, _ in native):
        raise UnsupportedFormat("chapter start exceeds audio presentation duration")
    text_records: list[tuple[Fraction, str]] = []
    for (sample_offset, sample_size), start in zip(extents, starts):
        if sample_size < 2 or sample_size > 2 + 0xFFFF + 12:
            raise MalformedFormat("chapter text sample size is out of bounds")
        stream.seek(sample_offset)
        sample = _read_exact(stream, sample_size)
        text_size = int.from_bytes(sample[:2], "big")
        if text_size > sample_size - 2:
            raise MalformedFormat("invalid chapter text length prefix")
        text_end = 2 + text_size
        trailer = sample[text_end:]
        if trailer:
            if len(trailer) != 12:
                raise UnsupportedFormat("unsupported chapter text sample trailer")
            atom_size, atom_type = struct.unpack_from(">I4s", trailer)
            if atom_size != 12 or atom_type != b"encd":
                raise UnsupportedFormat("unsupported chapter text sample trailer")
            if int.from_bytes(trailer[8:12], "big") != 0x00000100:
                raise UnsupportedFormat("unsupported chapter text encoding")
        try:
            title = sample[2:text_end].decode("utf-8")
        except UnicodeDecodeError as error:
            raise MalformedFormat("invalid chapter text UTF-8") from error
        text_records.append((start, title))
    if native != text_records:
        raise UnsupportedFormat("chpl and chapter text track disagree")
    return tuple(Chapter(i, title, start) for i, (start, title) in enumerate(native))


def extract_metadata(stream: BinaryIO, size: int, profile: Profile) -> Metadata:
    """Extract only eligible native fields and validated chapter/artwork records."""
    position = stream.tell()
    try:
        layout, moov = inspect_layout(stream, size)
        return _metadata(moov, stream, layout, profile)
    finally:
        stream.seek(position)
