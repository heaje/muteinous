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


@pytest.mark.parametrize(
    ("packet_count", "sample_count"),
    ((1, 500), (2, 500), (2, 1500)),
)
def test_reader_matches_independent_decode_after_lead_in(
    packet_count: int, sample_count: int
) -> None:
    import av

    packets = encode_opus_packets(4, chirp=True)[:packet_count]
    decoder = av.CodecContext.create("libopus", "r")
    decoder.extradata = (
        b"OpusHead"
        + bytes((1, 1))
        + b"\0\0"
        + (48000).to_bytes(4, "little")
        + b"\0\0\0"
    )
    decoder.sample_rate = 48000
    decoder.layout = "mono"
    decoded = b"".join(
        frame.to_ndarray().astype("<i2", copy=False).reshape(-1).tobytes()
        for packet in packets
        for frame in decoder.decode(av.Packet(packet))
    )
    skip = first_opus_packet_frames(packets[0]) // 8
    expected = decoded[skip * 2 : sample_count * 2]
    assert any(expected)

    stream = ue4_opus_stream(packets, sample_count)
    reader = UE4OpusReader(io.BytesIO(stream), len(stream))
    actual = b"".join(reader.blocks())

    assert actual == expected


def test_reader_checks_packet_framing_and_cancellation() -> None:
    packets = encode_opus_packets()
    stream = ue4_opus_stream(packets, 4800)
    with pytest.raises(ReadCancelled):
        UE4OpusReader(io.BytesIO(stream), len(stream), cancelled=lambda: True)
    with pytest.raises(MalformedFormat):
        UE4OpusReader(io.BytesIO(stream[:-1]), len(stream) - 1)
