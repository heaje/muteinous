"""Portable synthetic evidence for compressed-WAVE decoding."""

import io
import struct
from typing import Any

import av
import numpy as np
import pytest

from muteinous.core.audio.pcm import BLOCK_FRAMES, PCMFormat
from muteinous.plugins.video_games.formats.audio.wav import WAV_FORMAT, WAVReader
from muteinous.plugins.video_games.formats.audio.wav_compressed import (
    WAVCompressedReader,
)
from muteinous.plugins.video_games.formats.errors import (
    MalformedFormat,
    ReadCancelled,
    UnsupportedFormat,
)

pytestmark = pytest.mark.portable


def _chunks(raw: bytes) -> dict[bytes, tuple[int, int, int]]:
    result = {}
    position = 12
    while position + 8 <= len(raw):
        name, size = struct.unpack_from("<4sI", raw, position)
        result[name] = position, size, position + 8
        position += 8 + size + (size & 1)
    return result


def _chunk(name: bytes, body: bytes) -> bytes:
    return (
        name + struct.pack("<I", len(body)) + body + (b"\0" if len(body) & 1 else b"")
    )


def _update_chunk(raw: bytes, name: bytes, body: bytes) -> bytes:
    position, size, payload = _chunks(raw)[name]
    updated = (
        raw[: position + 4]
        + struct.pack("<I", len(body))
        + body
        + raw[payload + size :]
    )
    return updated[:4] + struct.pack("<I", len(updated) - 8) + updated[8:]


def _encoded(codec: str, channels: int, *, samples: int = 10_000) -> bytes:
    output = io.BytesIO()
    container: Any = av.open(output, "w", format="wav")
    stream: Any = container.add_stream(codec, rate=8000)
    stream.codec_context.layout = "mono" if channels == 1 else "stereo"
    values = np.arange(samples * channels, dtype=np.int16).reshape(channels, samples)
    frame = av.AudioFrame.from_ndarray(
        values, format="s16p", layout=stream.codec_context.layout.name
    )
    frame.sample_rate = 8000
    for packet in stream.encode(frame):
        container.mux(packet)
    for packet in stream.encode(None):
        container.mux(packet)
    container.close()
    return output.getvalue()


def _encoded_mp3(channels: int, rate: int) -> bytes:
    output = io.BytesIO()
    container: Any = av.open(output, "w", format="wav")
    stream: Any = container.add_stream("libmp3lame", rate=rate)
    stream.codec_context.layout = "mono" if channels == 1 else "stereo"
    values = np.linspace(-0.8, 0.8, rate // 2 * channels, dtype=np.float32)
    reshaped_values = values.reshape(channels, -1)
    frame = av.AudioFrame.from_ndarray(
        reshaped_values, format="fltp", layout=stream.codec_context.layout.name
    )
    frame.sample_rate = rate
    for packet in stream.encode(frame):
        container.mux(packet)
    for packet in stream.encode(None):
        container.mux(packet)
    container.close()
    return output.getvalue()


def _decoded(raw: bytes) -> bytes:
    container: Any = av.open(io.BytesIO(raw))
    frames = list(container.decode(audio=0))
    return b"".join(
        frame.to_ndarray().T.reshape(-1).astype("<i2", copy=False).tobytes()
        for frame in frames
    )


def _decoded_f32(raw: bytes) -> bytes:
    container: Any = av.open(io.BytesIO(raw))
    return b"".join(
        frame.to_ndarray().T.reshape(-1).astype("<f4", copy=False).tobytes()
        for frame in container.decode(audio=0)
    )


@pytest.mark.parametrize(
    ("codec", "tag"),
    [("adpcm_ms", 2), ("adpcm_ima_wav", 0x11)],
)
@pytest.mark.parametrize("channels", [1, 2])
def test_encoder_output_matches_whole_container_decode(
    codec: str, tag: int, channels: int
) -> None:
    raw = _encoded(codec, channels)
    chunks = _chunks(raw)
    _, fmt_size, fmt_data = chunks[b"fmt "]
    fmt = raw[fmt_data : fmt_data + fmt_size]
    fact = struct.unpack_from("<I", raw, chunks[b"fact"][2])[0]
    align = struct.unpack_from("<H", fmt, 12)[0]
    samples_per_block = struct.unpack_from("<H", fmt, 18)[0]
    assert samples_per_block > 0
    assert chunks[b"data"][1] // align > 1
    assert fact > BLOCK_FRAMES
    reader = WAV_FORMAT.open(io.BytesIO(raw), len(raw))
    assert isinstance(reader, WAVCompressedReader)
    assert reader.info == PCMFormat(8000, channels, "s16", fact)
    assert b"".join(reader.blocks()) == _decoded(raw)[: fact * channels * 2]

    no_fact = raw[: chunks[b"fact"][0]] + raw[chunks[b"fact"][0] + 12 :]
    no_fact = no_fact[:4] + struct.pack("<I", len(no_fact) - 8) + no_fact[8:]
    reader = WAV_FORMAT.open(io.BytesIO(no_fact), len(no_fact))
    assert reader.info.frames == chunks[b"data"][1] // align * samples_per_block
    assert len(b"".join(reader.blocks())) == reader.info.frames * channels * 2

    trimmed = fact - 10
    trimmed_raw = _update_chunk(raw, b"fact", struct.pack("<I", trimmed))
    reader = WAV_FORMAT.open(io.BytesIO(trimmed_raw), len(trimmed_raw))
    assert reader.info.frames == trimmed
    assert b"".join(reader.blocks()) == _decoded(raw)[: trimmed * channels * 2]

    oversized = _update_chunk(raw, b"fact", struct.pack("<I", fact + samples_per_block))
    with pytest.raises(MalformedFormat):
        WAV_FORMAT.open(io.BytesIO(oversized), len(oversized))
    short_by_block = _update_chunk(
        raw, b"fact", struct.pack("<I", fact - samples_per_block)
    )
    with pytest.raises(MalformedFormat):
        WAV_FORMAT.open(io.BytesIO(short_by_block), len(short_by_block))

    observed = bytearray()
    observed_reader = WAV_FORMAT.open(
        io.BytesIO(raw), len(raw), observe=observed.extend
    )
    assert observed == raw
    assert len(b"".join(observed_reader.blocks())) == fact * channels * 2
    assert observed == raw


@pytest.mark.parametrize(
    ("codec", "tag", "header_bytes"),
    [("adpcm_ms", 2, 7), ("adpcm_ima_wav", 0x11, 4)],
)
@pytest.mark.parametrize("channels", [1, 2])
def test_short_final_packet_sample_capacity_matches_ffmpeg(
    codec: str, tag: int, header_bytes: int, channels: int
) -> None:
    raw = _encoded(codec, channels)
    chunks = _chunks(raw)
    fmt_size = chunks[b"fmt "][1]
    fmt_start = chunks[b"fmt "][2]
    fmt = raw[fmt_start : fmt_start + fmt_size]
    data_pos, data_size, data_start = chunks[b"data"]
    align = struct.unpack_from("<H", fmt, 12)[0]
    samples_per_block = struct.unpack_from("<H", fmt, 18)[0]
    remainder = header_bytes * channels + 4 * channels
    payload = raw[
        data_start : data_start + (data_size // align - 1) * align + remainder
    ]
    _, fact_size, _ = chunks[b"fact"]
    fact_frames = (
        (data_size // align - 1) * samples_per_block
        + (2 if tag == 2 else 1)
        + (remainder - header_bytes * channels) * 2 // channels
    )
    short_raw = raw[: data_pos + 4] + struct.pack("<I", len(payload)) + payload
    short_raw += raw[data_start + data_size :]
    short_raw = short_raw[:4] + struct.pack("<I", len(short_raw) - 8) + short_raw[8:]
    if fact_size == 4:
        short_raw = _update_chunk(short_raw, b"fact", struct.pack("<I", fact_frames))
    reader = WAV_FORMAT.open(io.BytesIO(short_raw), len(short_raw))
    assert reader.info.frames == fact_frames
    assert len(b"".join(reader.blocks())) == fact_frames * channels * 2


def test_adpcm_invalid_headers_and_cancellation() -> None:
    raw = _encoded("adpcm_ima_wav", 1)
    chunk = _chunks(raw)[b"data"]
    corrupted = bytearray(raw)
    corrupted[chunk[2] + 2] = 89
    with pytest.raises(MalformedFormat):
        list(WAV_FORMAT.open(io.BytesIO(corrupted), len(corrupted)).blocks())
    ms = _encoded("adpcm_ms", 1)
    ms_data = _chunks(ms)[b"data"]
    bad_predictor = bytearray(ms)
    bad_predictor[ms_data[2]] = 7
    with pytest.raises(MalformedFormat):
        list(WAV_FORMAT.open(io.BytesIO(bad_predictor), len(bad_predictor)).blocks())
    cancelled = False
    reader = WAV_FORMAT.open(io.BytesIO(raw), len(raw), cancelled=lambda: cancelled)
    blocks = reader.blocks()
    next(blocks)
    cancelled = True
    with pytest.raises(ReadCancelled):
        next(blocks)

    fmt = _chunks(ms)[b"fmt "]
    nonstandard = bytearray(ms)
    nonstandard[fmt[2] + 22] ^= 1
    with pytest.raises(UnsupportedFormat):
        WAV_FORMAT.open(io.BytesIO(nonstandard), len(nonstandard))


@pytest.mark.parametrize("codec", ["adpcm_ms", "adpcm_ima_wav"])
def test_adpcm_blocks_cancellation(codec: str) -> None:
    raw = _encoded(codec, 1)
    cancelled = False
    reader = WAV_FORMAT.open(io.BytesIO(raw), len(raw), cancelled=lambda: cancelled)
    blocks = reader.blocks()
    next(blocks)
    cancelled = True
    with pytest.raises(ReadCancelled):
        next(blocks)


def test_unknown_wav_encoding_keeps_existing_reader() -> None:
    fmt = struct.pack("<HHIIHH", 1, 1, 8000, 8000, 1, 8)
    body = b"WAVE" + _chunk(b"fmt ", fmt) + _chunk(b"data", b"\x80")
    raw = b"RIFF" + struct.pack("<I", len(body)) + body
    assert isinstance(WAV_FORMAT.open(io.BytesIO(raw), len(raw)), WAVReader)


@pytest.mark.parametrize("rate", [44100, 22050])
@pytest.mark.parametrize("channels", [1, 2])
def test_mp3_in_wav_matches_whole_container(rate: int, channels: int) -> None:
    raw = _encoded_mp3(channels, rate)
    expected = _decoded_f32(raw)
    reader = WAV_FORMAT.open(io.BytesIO(raw), len(raw))
    assert isinstance(reader, WAVCompressedReader)
    assert reader.info.rate == rate
    assert reader.info.channels == channels
    assert reader.info.representation == "f32"
    assert b"".join(reader.blocks()) == expected


def test_mp3_wav_fmt_mismatch_and_truncation_are_refused() -> None:
    raw = _encoded_mp3(1, 44100)
    fmt = _chunks(raw)[b"fmt "]
    changed = bytearray(raw)
    struct.pack_into("<I", changed, fmt[2] + 4, 22050)
    with pytest.raises(MalformedFormat):
        WAV_FORMAT.open(io.BytesIO(changed), len(changed))
    data_pos, data_size, data_start = _chunks(raw)[b"data"]
    truncated = raw[: data_pos + 4] + struct.pack("<I", data_size - 1)
    truncated += raw[data_start : data_start + data_size - 1]
    truncated += raw[data_start + data_size :]
    truncated = truncated[:4] + struct.pack("<I", len(truncated) - 8) + truncated[8:]
    with pytest.raises((MalformedFormat, UnsupportedFormat)):
        WAV_FORMAT.open(io.BytesIO(truncated), len(truncated))


def _atrac9_wav(
    config: bytes,
    channels: int,
    align: int,
    payload: bytes,
    frames: int,
    delay: int,
    fact_size: int,
) -> bytes:
    rate = 48000
    fmt = struct.pack("<HHIIHHH", 0xFFFE, channels, rate, rate * align, align, 0, 34)
    samples_per_block = 256 * (1 << ((config[3] >> 3) & 3))
    fmt += struct.pack("<HI", samples_per_block, 0)
    fmt += bytes.fromhex("d242e147ba368d4d88fc61654f8c836c")
    fmt += struct.pack("<I", 0) + config + struct.pack("<I", 0)
    fact = (
        struct.pack("<II", frames, delay)
        if fact_size == 8
        else struct.pack("<III", frames, 0, delay)
    )
    body = (
        b"WAVE"
        + _chunk(b"fmt ", fmt)
        + _chunk(b"fact", fact)
        + _chunk(b"data", payload)
    )
    return b"RIFF" + struct.pack("<I", len(body)) + body


def _atrac9_reference(raw: bytes) -> bytes:
    container: Any = av.open(io.BytesIO(raw))
    return b"".join(
        frame.to_ndarray().T.reshape(-1).astype("<f4", copy=False).tobytes()
        for frame in container.decode(audio=0)
    )


def _atrac9_config(channel_config: int, frame_bytes: int, sf_index: int) -> bytes:
    bits = (
        f"{0xFE:08b}{7:04b}{channel_config:03b}0{frame_bytes - 1:011b}{sf_index:02b}000"
    )
    return int(bits, 2).to_bytes(4, "big")


_ATRAC9_M = bytes.fromhex("81e1c447fd7ed8ddd2ed96e8")
_ATRAC9_S = bytes.fromhex("000cd35101d47d6e5d2243889a8afb6433e326ca1ed26344102a")


@pytest.mark.parametrize(
    ("channel_config", "channels", "frame_bytes", "sf_index", "superframe"),
    [
        (1, 2, 32, 0, _ATRAC9_M + _ATRAC9_M + bytes(8)),
        (2, 2, 34, 2, _ATRAC9_S * 4 + bytes(32)),
        (5, 4, 60, 0, _ATRAC9_S * 2 + bytes(8)),
        (3, 6, 76, 0, _ATRAC9_S + _ATRAC9_M + bytes(4) + _ATRAC9_S + bytes(8)),
    ],
)
def test_atrac9_positive_decode_standard_layouts(
    channel_config: int,
    channels: int,
    frame_bytes: int,
    sf_index: int,
    superframe: bytes,
) -> None:
    """Proves ATRAC9 plumbing and counts, not sample correctness."""
    samples = 256 * (1 << sf_index)
    config = _atrac9_config(channel_config, frame_bytes, sf_index)
    raw = _atrac9_wav(
        config, channels, len(superframe), superframe, samples - 37, 37, 12
    )
    reference = _atrac9_reference(raw)
    reader = WAV_FORMAT.open(io.BytesIO(raw), len(raw))
    assert isinstance(reader, WAVCompressedReader)
    assert reader.info == PCMFormat(48000, channels, "f32", samples - 37)
    assert reader.native_encoding == "wav-atrac9"
    output = b"".join(reader.blocks())
    pcm_frame_bytes = channels * 4
    assert len(output) == (samples - 37) * pcm_frame_bytes
    assert output == reference[37 * pcm_frame_bytes : samples * pcm_frame_bytes]


def test_atrac9_rejects_alignment_mismatch_and_adpcm_multichannel() -> None:
    config = _atrac9_config(1, 32, 0)
    superframe = _ATRAC9_M + _ATRAC9_M + bytes(8)
    bad_align = _atrac9_wav(config, 2, 31, superframe, 256, 0, 8)
    with pytest.raises(MalformedFormat):
        WAV_FORMAT.open(io.BytesIO(bad_align), len(bad_align))

    for codec in ("adpcm_ms", "adpcm_ima_wav"):
        raw = _encoded(codec, 2)
        fmt = _chunks(raw)[b"fmt "]
        multichannel = bytearray(raw)
        struct.pack_into("<H", multichannel, fmt[2] + 2, 4)
        with pytest.raises(UnsupportedFormat):
            WAV_FORMAT.open(io.BytesIO(multichannel), len(multichannel))


def test_atrac9_decoder_config_words() -> None:
    assert _atrac9_config(1, 32, 0) == bytes.fromhex("fe7203e0")
    assert _atrac9_config(2, 34, 2) == bytes.fromhex("fe740430")
    assert _atrac9_config(5, 60, 0) == bytes.fromhex("fe7a0760")
    assert _atrac9_config(3, 76, 0) == bytes.fromhex("fe760960")
