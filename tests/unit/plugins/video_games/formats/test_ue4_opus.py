from __future__ import annotations

import io

import pytest

from muteinous.plugins.video_games.formats.audio.ue4_opus import UE4OpusReader
from muteinous.plugins.video_games.formats.errors import MalformedFormat, ReadCancelled
from tests.support.legacy_package import (
    encode_opus_packets,
    first_opus_packet_frames,
    ue4_opus_stream,
)


def test_reader_replays_packets_and_trims_initial_delay() -> None:
    packets = encode_opus_packets()
    stream = ue4_opus_stream(packets, 4800)
    reader = UE4OpusReader(io.BytesIO(stream), len(stream))
    frames = sum(len(block) for block in reader.blocks()) // reader.info.frame_bytes
    assert frames == 4800 - first_opus_packet_frames(packets[0]) // 8


def test_reader_checks_packet_framing_and_cancellation() -> None:
    packets = encode_opus_packets()
    stream = ue4_opus_stream(packets, 4800)
    with pytest.raises(ReadCancelled):
        UE4OpusReader(io.BytesIO(stream), len(stream), cancelled=lambda: True)
    with pytest.raises(MalformedFormat):
        UE4OpusReader(io.BytesIO(stream[:-1]), len(stream) - 1)
