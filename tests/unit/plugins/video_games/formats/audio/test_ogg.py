"""Ogg page framing and reader contract tests."""

import io
import struct
import zlib
from fractions import Fraction
from typing import Any

import av
import numpy as np
import pytest

from muteinous.plugins.video_games.formats.audio import ogg
from muteinous.plugins.video_games.formats.audio.ogg import OGG_FORMAT
from muteinous.plugins.video_games.formats.errors import (
    DecodeFailed,
    MalformedFormat,
    ReadCancelled,
    UnsupportedFormat,
)


def checksum(data: bytes) -> int:
    reverse = bytes.maketrans(
        bytes(range(256)), bytes(int(f"{n:08b}"[::-1], 2) for n in range(256))
    )
    value = zlib.crc32(data.translate(reverse), 0xFFFFFFFF) ^ 0xFFFFFFFF
    return int(f"{value:032b}"[::-1], 2)


def vorbis_id(channels: int = 1) -> bytes:
    return (
        b"\x01vorbis"
        + bytes(4)
        + bytes((channels,))
        + struct.pack("<I", 48000)
        + bytes(12)
        + bytes((0x66, 1))
    )


def encoded_ogg(codec: str, frames: int = 48000) -> bytes:
    output = io.BytesIO()
    container = av.open(output, mode="w", format="ogg")
    stream: Any = container.add_stream(codec, rate=48000)
    channels = 2 if codec == "vorbis" else 1
    layout = "stereo" if channels == 2 else "mono"
    stream.codec_context.layout = layout
    if codec == "vorbis":
        stream.codec_context.options = {"strict": "experimental"}
    frame = av.AudioFrame.from_ndarray(
        np.full((1, frames * channels), 2500, dtype=np.int16),
        format="s16",
        layout=layout,
    )
    frame.sample_rate = 48000
    frame.pts = 0
    frame.time_base = Fraction(1, 48000)
    for packet in stream.encode(frame):
        container.mux(packet)
    for packet in stream.encode(None):
        container.mux(packet)
    container.close()
    return output.getvalue()


def encoded_dtx_ogg() -> bytes:
    output = io.BytesIO()
    container = av.open(output, mode="w", format="ogg")
    stream: Any = container.add_stream("libopus", rate=48000)
    stream.codec_context.layout = "mono"
    stream.codec_context.bit_rate = 12000
    stream.codec_context.options = {
        "application": "voip",
        "cutoff": "8000",
        "frame_duration": "20",
        "dtx": "1",
    }
    time = np.arange(48000 * 4, dtype=np.float64) / 48000
    fundamental = 110 + 40 * np.sin(2 * np.pi * 1.3 * time)
    phase = 2 * np.pi * np.cumsum(fundamental) / 48000
    signal = np.zeros(len(time), dtype=np.float64)
    for harmonic in range(1, 60):
        signal += 0.1 * np.sin(harmonic * phase) / harmonic
    signal *= np.sin(2 * np.pi * 3.1 * time) > -0.2
    signal[::7000] += 0.6
    signal[48000:96000] = 0
    for start in range(0, len(signal), 960):
        frame = av.AudioFrame.from_ndarray(
            signal[start : start + 960].astype(np.float32)[None, :],
            format="flt",
            layout="mono",
        )
        frame.sample_rate = 48000
        frame.pts = start
        frame.time_base = Fraction(1, 48000)
        for packet in stream.encode(frame):
            container.mux(packet)
    for packet in stream.encode(None):
        container.mux(packet)
    container.close()
    return output.getvalue()


def page_ranges(data: bytes) -> list[tuple[int, int]]:
    ranges = []
    offset = 0
    while offset < len(data):
        segments = data[offset + 26]
        table_end = offset + 27 + segments
        end = table_end + sum(data[offset + 27 : table_end])
        ranges.append((offset, end))
        offset = end
    return ranges


def change_final_granule(data: bytes, granule: int) -> bytes:
    result = bytearray(data)
    offset, end = page_ranges(data)[-1]
    assert end == len(data)
    struct.pack_into("<Q", result, offset + 6, granule)
    result[offset + 22 : offset + 26] = bytes(4)
    struct.pack_into("<I", result, offset + 22, checksum(bytes(result[offset:end])))
    return bytes(result)


def change_vorbis_rate(data: bytes, rate: int) -> bytes:
    result = bytearray(data)
    offset, end = page_ranges(data)[0]
    packet_start = offset + 27 + result[offset + 26]
    struct.pack_into("<I", result, packet_start + 12, rate)
    result[offset + 22 : offset + 26] = bytes(4)
    struct.pack_into("<I", result, offset + 22, checksum(bytes(result[offset:end])))
    return bytes(result)


def page(
    packet: bytes,
    *,
    flags: int = 2,
    sequence: int = 0,
    serial: int = 1,
    granule: int = 0,
) -> bytes:
    if len(packet) > 255:
        raise ValueError("test packet too large")
    raw = (
        b"OggS"
        + bytes((0, flags))
        + struct.pack("<QII", granule, serial, sequence)
        + bytes(4)
        + bytes((1, len(packet)))
        + packet
    )
    return raw[:22] + struct.pack("<I", checksum(raw)) + raw[26:]


@pytest.mark.parametrize("packet", [b"\x01vorbis", b"OpusHead"])
def test_recognizes_only_bos_identification_packets(packet: bytes) -> None:
    assert OGG_FORMAT.matches_head(page(packet))


def test_rejects_non_bos_and_other_ogg_packets() -> None:
    assert not OGG_FORMAT.matches_head(page(b"\x01vorbis", flags=0))
    assert not OGG_FORMAT.matches_head(page(b"other!!"))
    assert not OGG_FORMAT.matches_head(b"OggS")


def test_open_rejects_bad_crc_and_truncated_page() -> None:
    data = page(b"\x01vorbis")
    flipped = data[:-1] + bytes((data[-1] ^ 1,))
    with pytest.raises(MalformedFormat, match="checksum"):
        OGG_FORMAT.open(io.BytesIO(flipped), len(flipped))
    with pytest.raises(MalformedFormat, match="Truncated"):
        OGG_FORMAT.open(io.BytesIO(data[:-1]), len(data) - 1)


def test_open_rejects_missing_eos_and_bad_codec_headers() -> None:
    data = page(vorbis_id(), flags=2)
    with pytest.raises(MalformedFormat):
        OGG_FORMAT.open(io.BytesIO(data), len(data))


def test_oversized_unterminated_eos_packet_is_malformed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(ogg, "_MAX_PACKET", 8)
    payload = bytes(510)
    raw = (
        b"OggS"
        + bytes((0, 6))
        + struct.pack("<QII", 0, 1, 0)
        + bytes(4)
        + bytes((2, 255, 255))
        + payload
    )
    data = raw[:22] + struct.pack("<I", checksum(raw)) + raw[26:]
    with pytest.raises(MalformedFormat, match="packet exceeds"):
        OGG_FORMAT.open(io.BytesIO(data), len(data))


def test_open_refuses_multichannel_vorbis() -> None:
    data = page(vorbis_id(channels=3), flags=6)
    with pytest.raises(UnsupportedFormat, match="mono or stereo"):
        OGG_FORMAT.open(io.BytesIO(data), len(data))


def test_open_rejects_vorbis_rate_outside_signed_decoder_range() -> None:
    data = change_vorbis_rate(encoded_ogg("vorbis"), 0x80000000)
    with pytest.raises(MalformedFormat, match="sample rate"):
        OGG_FORMAT.open(io.BytesIO(data), len(data))


def test_open_observes_each_byte_and_honors_cancellation() -> None:
    packet = vorbis_id()
    data = page(packet, flags=6)
    observed: list[bytes] = []
    with pytest.raises(MalformedFormat):
        OGG_FORMAT.open(io.BytesIO(data), len(data), observe=observed.append)
    assert b"".join(observed) == data

    def cancelled() -> bool:
        return True

    with pytest.raises(ReadCancelled):
        OGG_FORMAT.open(io.BytesIO(data), len(data), cancelled=cancelled)


def test_rejects_multiplexed_serials() -> None:
    first = page(vorbis_id(), flags=2, sequence=0)
    second = page(b"next", flags=4, sequence=1, serial=2)
    data = first + second
    with pytest.raises(UnsupportedFormat, match="multiplexed"):
        OGG_FORMAT.open(io.BytesIO(data), len(data))


@pytest.mark.parametrize(
    ("codec", "encoding"), [("libopus", "opus"), ("vorbis", "vorbis")]
)
def test_decodes_encoded_audio_with_exact_length_and_signal(
    codec: str, encoding: str
) -> None:
    data = encoded_ogg(codec)
    reader = OGG_FORMAT.open(io.BytesIO(data), len(data))
    blocks = list(reader.blocks())
    pcm = b"".join(blocks)
    assert reader.native_encoding == encoding
    assert reader.info.representation == "f32"
    assert sum(len(block) for block in blocks) == (
        reader.info.frames * reader.info.frame_bytes
    )
    samples = np.frombuffer(pcm, dtype="<f4")
    assert len(samples) == reader.info.frames * reader.info.channels
    assert float(np.sqrt(np.mean(samples**2))) > 0.01


def test_opus_dtx_resume_has_no_decode_burst() -> None:
    data = encoded_dtx_ogg()
    reader = OGG_FORMAT.open(io.BytesIO(data), len(data))
    samples = np.frombuffer(b"".join(reader.blocks()), dtype="<f4")
    resumed = samples[2 * 48000 : 2 * 48000 + 2400]
    assert float(np.max(np.abs(resumed))) < 0.8


def test_rejects_lowered_final_granule_after_counting_all_decoded_frames() -> None:
    data = encoded_ogg("libopus", frames=48000)
    final_granule = struct.unpack_from("<Q", data, page_ranges(data)[-1][0] + 6)[0]
    damaged = change_final_granule(data, final_granule - 12000)
    malformed = OGG_FORMAT.open(io.BytesIO(damaged), len(damaged))
    with pytest.raises(DecodeFailed, match="exceeds final granule"):
        list(malformed.blocks())


def test_rejects_encoded_stream_missing_last_page() -> None:
    data = encoded_ogg("libopus")
    truncated = data[: page_ranges(data)[-1][0]]
    with pytest.raises(MalformedFormat):
        OGG_FORMAT.open(io.BytesIO(truncated), len(truncated))
