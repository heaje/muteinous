"""Contract tests for fixed-frame HCA silence edits."""

from __future__ import annotations

import io
from typing import Any, cast

import av
import numpy as np
import pytest

from muteinous.core.audio.pcm import CensorSpan, PCMFormat, span_frames
from muteinous.core.filtering.audio_edits import AudioInstruction
from muteinous.core.filtering.settings import AudioStyle
from muteinous.models.segment import SegmentKey
from muteinous.plugins.video_games.formats.audio.hca import (
    crc16,
    parse_hca_header,
    silence_hca,
)
from muteinous.plugins.video_games.formats.errors import UnsupportedFormat
from tests.support.hca import hca_stream

pytestmark = pytest.mark.portable


def _instruction(
    info: PCMFormat,
    cuts: tuple[CensorSpan, ...],
    style: AudioStyle = AudioStyle.SILENCE,
) -> AudioInstruction:
    return AudioInstruction(
        SegmentKey("synthetic", "sample"), style, 0.0, "cosine", cuts
    )


def _decode(header: bytes, frames: bytes, channels: int) -> np.ndarray:
    container = cast(
        av.container.InputContainer,
        av.open(io.BytesIO(header + frames), format="hca"),
    )
    with container:
        return np.concatenate(
            [frame.to_ndarray() for frame in container.decode(audio=0)], axis=1
        ).reshape(channels, -1)


@pytest.mark.parametrize("channels", [1, 2])
@pytest.mark.parametrize("position", ["start", "middle", "end"])
def test_silences_requested_samples_and_preserves_outside(
    channels: int, position: str
) -> None:
    header, frames = hca_stream(channels)
    info = PCMFormat(48000, channels, "f32", 8192)
    ranges = {
        "start": (0.0, 0.004),
        "middle": (0.070, 0.074),
        "end": (0.165, 8192 / 48000),
    }
    cuts = (
        CensorSpan(
            ranges[position][0],
            ranges[position][0],
            ranges[position][1],
            ranges[position][1],
        ),
    )
    output = silence_hca(header, frames, _instruction(info, cuts), info)
    assert len(output) == len(frames)
    original_pcm, output_pcm = (
        _decode(header, frames, channels),
        _decode(header, output, channels),
    )
    lo, hi = span_frames(info, cuts)[0]
    assert np.all(output_pcm[:, lo:hi] == 0)
    assert np.any(original_pcm != 0)
    parsed = parse_hca_header(header)
    first = max(0, (lo - 128) // 1024)
    last = min(parsed.frame_count - 1, (hi - 1) // 1024)
    assert np.array_equal(
        original_pcm[:, : first * 1024], output_pcm[:, : first * 1024]
    )
    tail = min(info.frames, (last + 1) * 1024 + 128)
    assert np.array_equal(original_pcm[:, tail:], output_pcm[:, tail:])


def test_two_separated_spans_verify_as_one_union() -> None:
    header, frames = hca_stream()
    info = PCMFormat(48000, 1, "f32", 8192)
    cuts = (
        CensorSpan(0.020, 0.020, 0.024, 0.024),
        CensorSpan(0.120, 0.120, 0.124, 0.124),
    )
    result = silence_hca(header, frames, _instruction(info, cuts), info)
    decoded = _decode(header, result, 1)
    for lo, hi in span_frames(info, cuts):
        assert np.all(decoded[:, lo:hi] == 0)


@pytest.mark.parametrize(
    ("options", "error"),
    [
        ({"version": 0x0300}, UnsupportedFormat),
        ({"cipher": 1}, UnsupportedFormat),
        ({"variable": True}, UnsupportedFormat),
    ],
)
def test_unsupported_hca_features_refuse(
    options: dict[str, Any], error: type[Exception]
) -> None:
    header, _ = hca_stream(**options)
    with pytest.raises(error):
        parse_hca_header(header)


def test_crc_pcm_and_style_refusals() -> None:
    header, frames = hca_stream()
    info = PCMFormat(48000, 1, "f32", 8192)
    cut = (CensorSpan(0.02, 0.02, 0.024, 0.024),)
    with pytest.raises(UnsupportedFormat):
        silence_hca(header, frames, _instruction(info, cut, AudioStyle.BEEP), info)
    with pytest.raises(UnsupportedFormat):
        silence_hca(
            header, frames, _instruction(info, cut), PCMFormat(44100, 1, "f32", 8192)
        )
    broken = bytearray(frames)
    broken[10] ^= 1
    with pytest.raises(UnsupportedFormat):
        silence_hca(header, bytes(broken), _instruction(info, cut), info)
    assert crc16(header) == 0
