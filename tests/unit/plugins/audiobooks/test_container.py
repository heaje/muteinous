from __future__ import annotations

from fractions import Fraction
from io import BytesIO

import pytest

from muteinous.plugins.audiobooks.container import (
    extract_metadata,
    qualify,
)
from muteinous.plugins.video_games.formats.errors import (
    MalformedFormat,
    UnsupportedFormat,
)
from tests.support.audiobook_mp4 import box, make_mp4, metadata_atoms


@pytest.mark.portable
@pytest.mark.parametrize(("rate", "channels"), [(44100, 1), (48000, 2)])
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


def test_extracts_only_exact_eligible_utf8_metadata() -> None:
    source = make_mp4(metadata=metadata_atoms())
    record = extract_metadata(BytesIO(source), len(source))
    assert [(field.native_key, field.text) for field in record.fields] == [
        ("©nam", "cafe\u0301  \U0001d11e")
    ]
    assert record.chapters == ()
    assert record.artwork == ()


def test_artwork_is_returned_as_an_offset_record_not_text() -> None:
    source = make_mp4(metadata=metadata_atoms(cover=True))
    record = extract_metadata(BytesIO(source), len(source))
    assert len(record.artwork) == 1
    artwork = record.artwork[0]
    assert (artwork.type_flag, artwork.byte_length) == (13, 11)
    assert (
        source[artwork.offset : artwork.offset + artwork.byte_length] == b"cover bytes"
    )
    assert all("cover" not in field.text for field in record.fields)


def test_duplicate_eligible_metadata_is_refused() -> None:
    source = make_mp4(metadata=metadata_atoms(duplicate=True))
    with pytest.raises(MalformedFormat, match="duplicate eligible"):
        extract_metadata(BytesIO(source), len(source))


def test_chpl_and_text_track_chapters_are_reconciled() -> None:
    source = make_mp4(chapters=True)
    records = extract_metadata(BytesIO(source), len(source))
    assert [
        (chapter.index, chapter.title, chapter.start) for chapter in records.chapters
    ] == [
        (0, "One", Fraction(0)),
        (1, "Two", Fraction(1)),
    ]
    qualify(BytesIO(source), len(source))


def test_chapter_text_without_encd_trailer_remains_supported() -> None:
    source = make_mp4(chapters=True, chapter_encd=False)
    records = extract_metadata(BytesIO(source), len(source))
    assert [(chapter.title, chapter.start) for chapter in records.chapters] == [
        ("One", Fraction(0)),
        ("Two", Fraction(1)),
    ]


def test_unknown_chapter_text_trailer_is_refused() -> None:
    source = make_mp4(chapters=True, chapter_trailer=b"unknown")
    with pytest.raises(UnsupportedFormat, match="chapter text sample trailer"):
        extract_metadata(BytesIO(source), len(source))


def test_non_utf8_chapter_text_encd_value_is_refused() -> None:
    trailer = box(b"encd", (0x00000101).to_bytes(4, "big"))
    source = make_mp4(chapters=True, chapter_trailer=trailer)
    with pytest.raises(UnsupportedFormat, match="chapter text encoding"):
        extract_metadata(BytesIO(source), len(source))


def test_chapter_text_length_cannot_exceed_sample() -> None:
    source = make_mp4(chapters=True).replace(b"\x00\x03One", b"\x00\xffOne", 1)
    with pytest.raises(MalformedFormat, match="chapter text length prefix"):
        extract_metadata(BytesIO(source), len(source))


def test_disagreeing_chapter_representations_are_refused() -> None:
    source = make_mp4(chapters=True).replace(b"One", b"Bad", 1)
    with pytest.raises(UnsupportedFormat, match="disagree"):
        extract_metadata(BytesIO(source), len(source))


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
