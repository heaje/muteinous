from __future__ import annotations

import struct
import zlib
from fractions import Fraction
from io import BytesIO

import pytest

from muteinous.plugins.audiobooks import container
from muteinous.plugins.audiobooks.container import (
    Metadata,
    extract_metadata,
    qualify,
)
from muteinous.plugins.video_games.formats.errors import (
    MalformedFormat,
    UnsupportedFormat,
)
from tests.support.audiobook_mp4 import (
    audio_specific_config,
    box,
    make_mp4,
    metadata_atoms,
)


def metadata_for(source: bytes) -> Metadata:
    stream = BytesIO(source)
    profile = qualify(stream, len(source))
    return extract_metadata(stream, len(source), profile)


def png_1x1() -> bytes:
    def chunk(kind: bytes, payload: bytes) -> bytes:
        return (
            struct.pack(">I", len(payload))
            + kind
            + payload
            + struct.pack(">I", zlib.crc32(kind + payload) & 0xFFFFFFFF)
        )

    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(b"\x00\xff\x00\x00"))
        + chunk(b"IEND", b"")
    )


def cover_data(type_flag: int, payload: bytes) -> bytes:
    return box(b"data", struct.pack(">II", type_flag, 0) + payload)


def full_elst(
    version: int,
    media_time: int,
    integer: int,
    fraction: int,
    *,
    duration: int = 1000,
    entries: tuple[tuple[int, int, int, int], ...] | None = None,
) -> bytes:
    records = entries or ((duration, media_time, integer, fraction),)
    fmt = ">Qqhh" if version == 1 else ">Iihh"
    body = struct.pack(">I", len(records)) + b"".join(
        struct.pack(fmt, *entry) for entry in records
    )
    return box(b"elst", bytes((version, 0, 0, 0)) + body)


@pytest.mark.portable
@pytest.mark.parametrize(
    ("rate", "channels"),
    [(44100, 1), (44100, 2), (48000, 1), (48000, 2)],
)
@pytest.mark.parametrize("layout_name", ["moov-last", "moov-first"])
def test_qualifies_supported_aac_profiles_without_changing_source(
    rate: int, channels: int, layout_name: str
) -> None:
    source = make_mp4(rate=rate, channels=channels, layout_name=layout_name)
    stream = BytesIO(source)
    stream.seek(3)
    profile = qualify(stream, len(source))
    assert (
        profile.rate,
        profile.channels,
        profile.presentation_frames,
        profile.packet_count,
    ) == (rate, channels, 1824, 3)
    assert stream.tell() == 3
    assert stream.getvalue() == source


@pytest.mark.portable
@pytest.mark.parametrize(
    ("rate", "channels", "expected"),
    [
        (44100, 1, b"\x12\x08"),
        (44100, 2, b"\x12\x10"),
        (48000, 1, b"\x11\x88"),
        (48000, 2, b"\x11\x90"),
    ],
)
def test_audio_specific_config_encodes_supported_profiles(
    rate: int, channels: int, expected: bytes
) -> None:
    assert audio_specific_config(rate, channels) == expected
    source = make_mp4(rate=rate, channels=channels, asc=expected)
    profile = qualify(BytesIO(source), len(source))
    assert (profile.rate, profile.channels) == (rate, channels)


@pytest.mark.portable
def test_qualifies_ffmpeg_aac_lc_backward_compatible_extension() -> None:
    asc = audio_specific_config(44100, 1, extension=b"\x56\xe5\x00")
    source = make_mp4(rate=44100, channels=1, asc=asc)
    profile = qualify(BytesIO(source), len(source))
    assert (profile.rate, profile.channels) == (44100, 1)


@pytest.mark.portable
@pytest.mark.parametrize(("asc_channels", "entry_channels"), [(1, 2), (2, 1)])
def test_sample_entry_channelcount_is_advisory(
    asc_channels: int, entry_channels: int
) -> None:
    source = make_mp4(channels=asc_channels, sample_entry_channels=entry_channels)
    profile = qualify(BytesIO(source), len(source))
    assert profile.channels == asc_channels


@pytest.mark.portable
@pytest.mark.parametrize(
    ("kwargs", "message"),
    [
        (
            {"rate": 48000, "sample_entry_rate": 48000, "asc": b"\x12\x08"},
            "sample-entry rate disagrees",
        ),
        (
            {"audio_mdhd_payload": struct.pack(">IIIIHH", 0, 0, 48000, 2848, 0, 0)},
            "media timescale disagrees",
        ),
    ],
    ids=("sample-rate", "media-timescale"),
)
def test_refuses_contradictory_aac_rate_declarations(
    kwargs: dict[str, object], message: str
) -> None:
    source = make_mp4(**kwargs)  # type: ignore[arg-type]
    with pytest.raises(MalformedFormat, match=message):
        qualify(BytesIO(source), len(source))


@pytest.mark.parametrize(
    ("kwargs", "message"),
    [
        (
            {
                "rate": 16000,
                "sample_entry_rate": 16000,
                "audio_mdhd_payload": struct.pack(">IIIIHH", 0, 0, 16000, 2848, 0, 0),
                "mvhd_payload": struct.pack(">IIII", 0, 0, 16000, 1824) + bytes(80),
                "asc": b"\x14\x10",
            },
            "sampling frequency",
        ),
        ({"asc": b"\x2a\x08"}, "AAC-LC"),
        ({"asc": b"\xfa\x08"}, "AAC-LC"),
        ({"asc": b"\x17\x88"}, "sampling frequency"),
        ({"asc": b"\x12\x00"}, "channel configuration"),
        ({"asc": b"\x12\x18"}, "channel configuration"),
        ({"asc": b"\x12\x0c"}, "GASpecificConfig"),
        ({"asc": b"\x12\x0a"}, "GASpecificConfig"),
        ({"asc": b"\x12\x09"}, "GASpecificConfig"),
        ({"asc": b"\x12\x08\x56\xe5\x80"}, "AudioSpecificConfig extension"),
        ({"asc": b"\x12\x08\x56\xc5\x00"}, "AudioSpecificConfig extension"),
        ({"asc": b"\x12\x08\x56\xe5\x01"}, "AudioSpecificConfig extension"),
        ({"asc": b"\x12\x08\x56\xe5"}, "AudioSpecificConfig length"),
        ({"asc": b"\x12\x08\x56"}, "AudioSpecificConfig length"),
        ({"sample_entry_version": 1}, "sample-entry version"),
    ],
    ids=(
        "16k-stereo",
        "he-aac",
        "aot-escape",
        "explicit-frequency",
        "pce",
        "unsupported-configuration",
        "frame-length-flag",
        "depends-on-core-coder",
        "extension-flag",
        "sbr-present",
        "different-extension-type",
        "nonzero-extension-padding",
        "truncated-extension",
        "odd-length-extension",
        "sample-entry-version",
    ),
)
@pytest.mark.portable
def test_refuses_unsupported_aac_specific_configs(
    kwargs: dict[str, object], message: str
) -> None:
    source = make_mp4(**kwargs)  # type: ignore[arg-type]
    with pytest.raises(UnsupportedFormat, match=message):
        qualify(BytesIO(source), len(source))


def test_extracts_only_exact_eligible_utf8_metadata() -> None:
    source = make_mp4(metadata=metadata_atoms())
    record = metadata_for(source)
    assert [(field.native_key, field.text) for field in record.fields] == [
        ("©nam", "cafe\u0301  \U0001d11e")
    ]
    assert record.chapters == ()
    assert record.artwork == ()


def test_extracts_all_six_eligible_metadata_keys_and_excludes_others() -> None:
    source = make_mp4(metadata=metadata_atoms(all_eligible=True))
    record = metadata_for(source)
    expected = "cafe\u0301  \U0001d11e"
    assert [(field.native_key, field.text) for field in record.fields] == [
        ("©nam", expected),
        ("desc", expected),
        ("ldes", expected),
        ("©cmt", expected),
        ("----:com.apple.iTunes:SERIES", expected),
        ("----:com.apple.iTunes:SUBTITLE", expected),
    ]


def test_artwork_is_returned_as_an_offset_record_not_text() -> None:
    source = make_mp4(metadata=metadata_atoms(cover=True))
    record = metadata_for(source)
    assert len(record.artwork) == 1
    artwork = record.artwork[0]
    payload = source[artwork.offset : artwork.offset + artwork.byte_length]
    assert artwork.type_flag == 13
    assert payload.startswith(b"\xff\xd8\xff")
    assert artwork.byte_length == len(payload)
    assert all("cover" not in field.text for field in record.fields)


@pytest.mark.parametrize(
    ("flag", "payload"),
    [(14, png_1x1()), (13, bytes.fromhex("ffd8ffe0"))],
)
def test_supported_artwork_representation_keeps_exact_payload_offset(
    flag: int, payload: bytes
) -> None:
    source = make_mp4(metadata=metadata_atoms(cover_atoms=(cover_data(flag, payload),)))
    artwork = metadata_for(source).artwork[0]
    assert (artwork.type_flag, artwork.byte_length) == (flag, len(payload))
    assert source[artwork.offset : artwork.offset + artwork.byte_length] == payload


@pytest.mark.parametrize(
    ("atom_payload", "error", "message"),
    [
        (cover_data(13, b""), MalformedFormat, "empty artwork"),
        (cover_data(27, b"\xff\xd8\xff"), UnsupportedFormat, "artwork type"),
        (cover_data(14, b"\xff\xd8\xff"), MalformedFormat, "signature"),
        (cover_data(13, png_1x1()), MalformedFormat, "signature"),
        (box(b"free", b""), MalformedFormat, "no data atom"),
        (
            cover_data(13, b"\xff\xd8\xff") + cover_data(13, b"\xff\xd8\xff"),
            UnsupportedFormat,
            "artwork cardinality",
        ),
    ],
)
def test_refuses_invalid_artwork_payloads(
    atom_payload: bytes, error: type[Exception], message: str
) -> None:
    source = make_mp4(metadata=metadata_atoms(cover_atoms=(atom_payload,)))
    with pytest.raises(error, match=message):
        metadata_for(source)


def test_multiple_covr_items_are_refused() -> None:
    source = make_mp4(
        metadata=metadata_atoms(
            cover_atoms=(
                cover_data(13, b"\xff\xd8\xff"),
                cover_data(13, b"\xff\xd8\xff"),
            )
        )
    )
    with pytest.raises(UnsupportedFormat, match="artwork cardinality"):
        metadata_for(source)


def test_duplicate_eligible_metadata_is_refused() -> None:
    source = make_mp4(metadata=metadata_atoms(duplicate=True))
    with pytest.raises(MalformedFormat, match="duplicate eligible"):
        metadata_for(source)


def test_chpl_and_text_track_chapters_are_reconciled() -> None:
    source = make_mp4(chapters=True)
    records = metadata_for(source)
    assert [
        (chapter.index, chapter.title, chapter.start) for chapter in records.chapters
    ] == [
        (0, "One", Fraction(0)),
        (1, "Two", Fraction(1, 50)),
    ]
    qualify(BytesIO(source), len(source))


def test_chapter_positions_are_qualified_against_audio_presentation() -> None:
    source = make_mp4(chapters=True, chapter_starts_ms=(0, 1000))
    with pytest.raises(UnsupportedFormat, match="chapter start exceeds audio"):
        metadata_for(source)


@pytest.mark.parametrize(
    "edts",
    [
        box(b"edts", full_elst(0, -1, 1, 0)),
        box(b"edts", full_elst(0, 1, 1, 0)),
        box(
            b"edts",
            full_elst(0, 0, 1, 0, entries=((1000, 0, 1, 0), (1000, 0, 1, 0))),
        ),
        box(b"edts", full_elst(0, 0, 2, 0)),
    ],
    ids=("empty-edit", "nonzero-media-time", "multiple-entries", "non-unit-rate"),
)
def test_unsupported_chapter_track_edit_lists_are_refused(edts: bytes) -> None:
    source = make_mp4(chapters=True, chapter_edts=edts)
    with pytest.raises(UnsupportedFormat, match="chapter edit list"):
        metadata_for(source)


@pytest.mark.parametrize("version", [0, 1])
def test_accepts_identity_chapter_edit_list_and_no_edit_list(version: int) -> None:
    edts = box(b"edts", full_elst(version, 0, 1, 0))
    for chapter_edts in (None, edts):
        records = metadata_for(make_mp4(chapters=True, chapter_edts=chapter_edts))
        assert [(item.title, item.start) for item in records.chapters] == [
            ("One", Fraction(0)),
            ("Two", Fraction(1, 50)),
        ]


@pytest.mark.parametrize("version", [0, 1])
def test_chapter_edit_list_duration_covers_chapter_starts(version: int) -> None:
    # make_mp4 uses the audio rate (44100) as its movie timescale.
    short_edit = box(b"edts", full_elst(version, 0, 1, 0, duration=441))
    with pytest.raises(UnsupportedFormat, match="chapter edit list"):
        metadata_for(make_mp4(chapters=True, chapter_edts=short_edit))

    exact_edit = box(b"edts", full_elst(version, 0, 1, 0, duration=882))
    records = metadata_for(make_mp4(chapters=True, chapter_edts=exact_edit))
    assert [chapter.start for chapter in records.chapters] == [
        Fraction(0),
        Fraction(1, 50),
    ]


def test_chapter_text_without_encd_trailer_remains_supported() -> None:
    source = make_mp4(chapters=True, chapter_encd=False)
    records = metadata_for(source)
    assert [(chapter.title, chapter.start) for chapter in records.chapters] == [
        ("One", Fraction(0)),
        ("Two", Fraction(1, 50)),
    ]


def test_unknown_chapter_text_trailer_is_refused() -> None:
    source = make_mp4(chapters=True, chapter_trailer=b"unknown")
    with pytest.raises(UnsupportedFormat, match="chapter text sample trailer"):
        metadata_for(source)


def test_non_utf8_chapter_text_encd_value_is_refused() -> None:
    trailer = box(b"encd", (0x00000101).to_bytes(4, "big"))
    source = make_mp4(chapters=True, chapter_trailer=trailer)
    with pytest.raises(UnsupportedFormat, match="chapter text encoding"):
        metadata_for(source)


def test_chapter_text_length_cannot_exceed_sample() -> None:
    source = make_mp4(chapters=True).replace(b"\x00\x03One", b"\x00\xffOne", 1)
    with pytest.raises(MalformedFormat, match="chapter text length prefix"):
        metadata_for(source)


@pytest.mark.parametrize(
    ("kwargs", "operation"),
    [
        ({"mvhd_payload": b""}, "qualify"),
        ({"audio_mdhd_payload": b""}, "qualify"),
        ({"chapters": True, "chapter_tkhd_payload": b""}, "metadata"),
        ({"chapters": True, "chapter_mdhd_payload": b""}, "metadata"),
    ],
    ids=("mvhd", "mdhd", "tkhd", "chapter-mdhd"),
)
def test_truncated_time_and_track_header_bodies_are_malformed(
    kwargs: dict[str, object], operation: str
) -> None:
    source = make_mp4(**kwargs)  # type: ignore[arg-type]
    with pytest.raises(MalformedFormat):
        if operation == "qualify":
            qualify(BytesIO(source), len(source))
        else:
            metadata_for(source)


def test_oversized_chapter_sample_is_rejected_before_sample_read() -> None:
    trailer = bytes(0xFFFF + 13)
    source = make_mp4(chapters=True, chapter_trailer=trailer)
    mdat_start = source.index(b"mdat") + 4
    chapter_start = mdat_start + 3

    class ReadGuard(BytesIO):
        def read(self, size: int | None = -1) -> bytes:
            if self.tell() == chapter_start:
                raise AssertionError("oversized chapter sample was read")
            return super().read(size)

    with pytest.raises(MalformedFormat, match="sample size"):
        stream = ReadGuard(source)
        profile = qualify(stream, len(source))
        extract_metadata(stream, len(source), profile)


def test_chapter_count_mismatch_is_refused_before_sample_body_reads() -> None:
    source = make_mp4(chapters=True, chapter_sample_count=3)
    mdat_start = source.index(b"mdat") + 4
    chapter_sample_starts = {mdat_start + 3, mdat_start + 20, mdat_start + 37}

    class ReadRecorder(BytesIO):
        read_starts: list[int]

        def __init__(self, payload: bytes) -> None:
            super().__init__(payload)
            self.read_starts = []

        def read(self, size: int | None = -1) -> bytes:
            self.read_starts.append(self.tell())
            return super().read(size)

    stream = ReadRecorder(source)
    profile = qualify(stream, len(source))
    stream.read_starts.clear()
    with pytest.raises(UnsupportedFormat, match="chpl and chapter text track disagree"):
        extract_metadata(stream, len(source), profile)
    assert not chapter_sample_starts.intersection(stream.read_starts)


def test_chapter_sample_table_limit_rejects_256_but_allows_255() -> None:
    source_256 = make_mp4(chapters=True, chapter_sample_count=256)
    with pytest.raises(UnsupportedFormat, match="stsz exceeds entry limit"):
        qualify(BytesIO(source_256), len(source_256))

    source_255 = make_mp4(chapters=True, chapter_sample_count=255)
    qualify(BytesIO(source_255), len(source_255))


def test_chapter_text_track_without_udta_is_refused_but_no_track_is_valid() -> None:
    source = make_mp4(chapters=True, chapter_chpl=False)
    with pytest.raises(UnsupportedFormat, match="representations are incomplete"):
        metadata_for(source)

    source_without_chapter_track = make_mp4()
    records = metadata_for(source_without_chapter_track)
    assert records.chapters == ()


def test_disagreeing_chapter_representations_are_refused() -> None:
    source = make_mp4(chapters=True).replace(b"One", b"Bad", 1)
    with pytest.raises(UnsupportedFormat, match="disagree"):
        metadata_for(source)


def test_multiple_chapter_text_tracks_are_refused_before_extent_expansion(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source = make_mp4(chapters=True, second_text=True)

    def unexpected_extent_expansion(*args: object, **kwargs: object) -> object:
        raise AssertionError("sample extents must not be expanded")

    monkeypatch.setattr(container, "_sample_tables", unexpected_extent_expansion)
    with pytest.raises(UnsupportedFormat, match="multiple chapter text tracks"):
        qualify(BytesIO(source), len(source))


@pytest.mark.parametrize(
    "source",
    [
        make_mp4(extra_moov=box(b"mvex", b"")),
        make_mp4(codec=b"enca"),
        make_mp4(codec=b"alac"),
        make_mp4(second_audio=True),
        make_mp4(video=True),
    ],
)
def test_refuses_unsupported_track_and_codec_structures(source: bytes) -> None:
    with pytest.raises(UnsupportedFormat):
        qualify(BytesIO(source), len(source))


def test_refuses_overlapping_sample_extents() -> None:
    source = make_mp4(chapters=True, overlapping_samples=True)
    with pytest.raises(MalformedFormat, match="overlap"):
        qualify(BytesIO(source), len(source))


def test_refuses_moov_above_documented_limit() -> None:
    source = make_mp4(extra_moov=box(b"free", b"x" * (16 * 1024 * 1024)))
    with pytest.raises(UnsupportedFormat, match="16 MiB"):
        qualify(BytesIO(source), len(source))


@pytest.mark.parametrize(
    ("source", "exception"),
    [
        (make_mp4()[:-1], MalformedFormat),
        (b"RIFF" + bytes(100), MalformedFormat),
    ],
)
def test_refuses_truncated_or_non_mp4_input(
    source: bytes, exception: type[Exception]
) -> None:
    with pytest.raises(exception):
        qualify(BytesIO(source), len(source))
