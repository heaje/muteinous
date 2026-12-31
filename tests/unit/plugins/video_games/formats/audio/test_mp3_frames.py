"""Portable bit-level MP3 frame contracts using generated audio only."""

from fractions import Fraction

import av
import numpy as np
import pytest

from muteinous.plugins.video_games.formats.audio.mp3_frames import (
    parse_frames,
    split_frames,
    transplant,
)
from muteinous.plugins.video_games.formats.errors import UnsupportedFormat

pytestmark = pytest.mark.portable


def _encode(
    *, silence: bool = False, bitrate: int = 128000, reservoir: bool = True
) -> bytes:
    rate, channels = 44100, 2
    encoder = av.CodecContext.create("libmp3lame", "w")
    encoder.sample_rate = rate
    encoder.layout = "stereo"
    encoder.format = "fltp"
    encoder.bit_rate = bitrate
    encoder.options = {"reservoir": "1" if reservoir else "0"}
    encoder.open()
    packets = []
    rng = np.random.default_rng(455)
    for index in range(60):
        values = (
            np.zeros((channels, 1152), dtype=np.float32)
            if silence
            else (rng.standard_normal((channels, 1152)) * 0.16).astype(np.float32)
        )
        if not silence:
            values *= 0.5 + (index % 7) / 10
        frame = av.AudioFrame.from_ndarray(values, format="fltp", layout="stereo")
        frame.sample_rate = rate
        frame.pts = index * 1152
        frame.time_base = Fraction(1, rate)
        packets.extend(encoder.encode(frame))
    packets.extend(encoder.encode(None))
    return b"".join(bytes(packet) for packet in packets)


def test_parse_and_split_frames_track_main_data_stream() -> None:
    raw = _encode()
    frames = parse_frames(raw, 0, len(raw), skip_first=False)
    assert len(frames) > 50
    assert any(frame.begin > 0 for frame in frames)
    assert split_frames(raw) == [
        raw[frame.offset : frame.offset + frame.size] for frame in frames
    ]
    assert frames[0].stream_start == 0
    for previous, frame in zip(frames, frames[1:]):
        assert frame.stream_start == previous.stream_start + previous.area_size
    for frame in frames:
        assert frame.begin <= frame.stream_start
        assert (
            frame.stream_start - frame.begin + frame.data_size
            <= frame.stream_start + frame.area_size
        )


def test_transplant_changes_only_reported_ranges_and_keeps_length() -> None:
    raw = _encode()
    original_frames = parse_frames(raw, 0, len(raw), skip_first=False)
    silence = split_frames(_encode(silence=True, reservoir=False))
    first, count = 15, 3
    output = bytearray(raw)
    ranges = transplant(output, original_frames, first, silence[:count])
    assert len(output) == len(raw)
    changed = {index for index, (a, b) in enumerate(zip(raw, output)) if a != b}
    reported = {index for lo, hi in ranges for index in range(lo, hi)}
    assert changed <= reported
    assert all(
        output[index] == raw[index]
        for index in range(len(raw))
        if index not in reported
    )
    assert ranges == sorted(ranges)


def test_unfittable_replacement_is_atomic() -> None:
    raw = _encode(bitrate=64000)
    frames = parse_frames(raw, 0, len(raw), skip_first=False)
    loud = split_frames(_encode(bitrate=320000, reservoir=False))
    output = bytearray(raw)
    before = output[:]
    with pytest.raises(UnsupportedFormat):
        transplant(output, frames, 15, loud[15:19])
    assert output == before
