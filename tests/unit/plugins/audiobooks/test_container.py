from __future__ import annotations

from fractions import Fraction
from io import BytesIO

import pytest

from muteinous.plugins.audiobooks import container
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


def test_extracts_all_six_eligible_metadata_keys_and_excludes_others() -> None:
    source = make_mp4(metadata=metadata_atoms(all_eligible=True))
    record = extract_metadata(BytesIO(source), len(source))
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
            extract_metadata(BytesIO(source), len(source))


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
        extract_metadata(ReadGuard(source), len(source))


def test_chapter_text_track_without_udta_is_refused_but_no_track_is_valid() -> None:
    source = make_mp4(chapters=True, chapter_chpl=False)
    with pytest.raises(UnsupportedFormat, match="representations are incomplete"):
        extract_metadata(BytesIO(source), len(source))

    source_without_chapter_track = make_mp4()
    records = extract_metadata(
        BytesIO(source_without_chapter_track), len(source_without_chapter_track)
    )
    assert records.chapters == ()


def test_disagreeing_chapter_representations_are_refused() -> None:
    source = make_mp4(chapters=True).replace(b"One", b"Bad", 1)
    with pytest.raises(UnsupportedFormat, match="disagree"):
        extract_metadata(BytesIO(source), len(source))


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
