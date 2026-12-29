import io
import struct
from pathlib import Path

import pytest

from muteinous.plugins.video_games.formats.audio.acm import (
    ACMReader,
    check_acm_complete,
    parse_acm_header,
)
from muteinous.plugins.video_games.formats.audio.wavc import WAVCReader
from muteinous.plugins.video_games.formats.errors import (
    DecoderUnavailable,
    MalformedFormat,
    ReadCancelled,
)
from tests.support.wavc import (
    build_oversized_raw_acm,
    build_variable_oversized_raw_acm,
    build_wavc,
)
from tests.support.wwise import stand_in_provider


def test_raw_acm_pyav_matches_wavc() -> None:
    wrapped = build_wavc()
    raw = wrapped[28:]
    reader = ACMReader(io.BytesIO(raw), len(raw))
    assert b"".join(reader.blocks()) == b"".join(
        WAVCReader(io.BytesIO(wrapped), len(wrapped)).blocks()
    )


def test_oversized_block_falls_back_and_uses_header_channel_framing() -> None:
    raw = build_oversized_raw_acm()
    with pytest.raises(DecoderUnavailable):
        ACMReader(io.BytesIO(raw), len(raw))
    reader = ACMReader(io.BytesIO(raw), len(raw), decoder=stand_in_provider())
    assert reader.info.channels == 2
    assert reader.info.frames == 4
    assert reader.native_encoding == "acm"
    assert len(b"".join(reader.blocks())) == 16


def test_mono_header_controls_fallback_channel_framing() -> None:
    raw = build_oversized_raw_acm(channels=1)
    reader = ACMReader(io.BytesIO(raw), len(raw), decoder=stand_in_provider())
    assert reader.info.channels == 1
    assert reader.info.frames == 8


def test_truncated_stream_is_rejected_before_decoder() -> None:
    raw = build_oversized_raw_acm()[:-2]
    with pytest.raises(MalformedFormat, match="sample count"):
        ACMReader(io.BytesIO(raw), len(raw), decoder=stand_in_provider())


def test_invalid_oversized_block_is_rejected_before_decoder() -> None:
    raw = build_oversized_raw_acm(filler=1)
    with pytest.raises(MalformedFormat, match="Invalid ACM block"):
        ACMReader(io.BytesIO(raw), len(raw), decoder=stand_in_provider())


def test_variable_filler_shapes_are_checked_through_the_last_payload_bits(
    tmp_path: Path,
) -> None:
    raw = build_variable_oversized_raw_acm()
    reader = ACMReader(io.BytesIO(raw), len(raw), decoder=stand_in_provider())
    assert reader.info.frames == 80
    complete = tmp_path / "complete.acm"
    complete.write_bytes(raw)
    check_acm_complete(complete, parse_acm_header(raw[:14]), None)
    with pytest.raises(MalformedFormat, match="sample count"):
        truncated = raw[:-2]
        path = tmp_path / "truncated.acm"
        path.write_bytes(truncated)
        check_acm_complete(path, parse_acm_header(truncated[:14]), None)


def test_large_fallback_stream_is_checked_across_read_chunks(tmp_path: Path) -> None:
    raw = build_oversized_raw_acm(blocks=5000)
    complete = tmp_path / "large.acm"
    complete.write_bytes(raw)
    header = parse_acm_header(raw[:14])
    check_acm_complete(complete, header, None)
    reader = ACMReader(io.BytesIO(raw), len(raw), decoder=stand_in_provider())
    assert reader.info.frames == 20_000

    truncated = raw[:-2]
    incomplete = tmp_path / "large-truncated.acm"
    incomplete.write_bytes(truncated)
    with pytest.raises(MalformedFormat, match="sample count"):
        check_acm_complete(incomplete, header, None)


def test_truncated_regular_acm_is_refused() -> None:
    raw = build_wavc()[28:-10]
    with pytest.raises(MalformedFormat, match="sample count"):
        ACMReader(io.BytesIO(raw), len(raw), decoder=stand_in_provider())


def test_impossible_declared_sample_count_is_malformed_before_space_check() -> None:
    raw = b"\x97\x28\x03\x01" + struct.pack("<IHHH", 0xFFFFFFFF, 1, 8000, 0x71)
    with pytest.raises(MalformedFormat, match="sample count"):
        ACMReader(io.BytesIO(raw), len(raw))


def test_cancelled_read_is_refused() -> None:
    raw = build_wavc()[28:]
    with pytest.raises(ReadCancelled):
        ACMReader(io.BytesIO(raw), len(raw), cancelled=lambda: True)
