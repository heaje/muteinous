"""MP3 framing and recognition contracts."""

import io
import struct
from fractions import Fraction
from typing import Any

import av
import numpy as np
import pytest

from muteinous.plugins.video_games.formats.audio import mp3
from muteinous.plugins.video_games.formats.audio.mp3 import (
    MP3_FORMAT,
    inspect_mp3,
    mp3_blocks,
)
from muteinous.plugins.video_games.formats.errors import (
    MalformedFormat,
    ReadCancelled,
    UnsupportedFormat,
)

pytestmark = pytest.mark.portable


def header(
    *, version: int = 3, bitrate: int = 9, rate: int = 0, mode: int = 0
) -> bytes:
    return (
        0xFFE00000
        | (version << 19)
        | (1 << 17)
        | (1 << 16)
        | (bitrate << 12)
        | (rate << 10)
        | (mode << 6)
    ).to_bytes(4, "big")


def frame(
    *, version: int = 3, bitrate: int = 9, rate_index: int = 0, mode: int = 0
) -> bytes:
    raw = header(version=version, bitrate=bitrate, rate=rate_index, mode=mode)
    rate = (44100, 48000, 32000)[(int.from_bytes(raw, "big") >> 10) & 3]
    if version == 2:
        rate //= 2
    elif version == 0:
        rate //= 4
    if rate_index:
        rate = (44100, 48000, 32000)[rate_index]
        if version == 2:
            rate //= 2
        elif version == 0:
            rate //= 4
    bitrates = (
        (0, 32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320)
        if version == 3
        else (0, 8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160)
    )
    size = (144 if version == 3 else 72) * bitrates[bitrate] * 1000 // rate
    return raw + bytes(size - 4)


def split_frames(data: bytes) -> list[bytes]:
    offset = data.find(b"\xff\xfb")
    frames = []
    while offset + 4 <= len(data):
        raw = data[offset : offset + 4]
        value = int.from_bytes(raw, "big")
        if value >> 21 != 0x7FF or ((value >> 17) & 3) != 1:
            break
        version = (value >> 19) & 3
        bitrate = (value >> 12) & 15
        rate_index = (value >> 10) & 3
        rates = (44100, 48000, 32000)
        rate = rates[rate_index] // (1 if version == 3 else 2 if version == 2 else 4)
        bitrates = (
            (0, 32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320)
            if version == 3
            else (0, 8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160)
        )
        size = (144 if version == 3 else 72) * bitrates[bitrate] * 1000 // rate + (
            (value >> 9) & 1
        )
        frames.append(data[offset : offset + size])
        offset += size
        while offset < len(data) and data[offset] == 0:
            offset += 1
        if offset + 4 > len(data) or data[offset : offset + 3] == b"TAG":
            break
    return frames


def test_recognition_requires_consecutive_compatible_layer_three_headers() -> None:
    data = frame() * 2
    assert MP3_FORMAT.matches_head(data)
    assert not MP3_FORMAT.matches_head(data[:4])
    assert not MP3_FORMAT.matches_head(b"\xff\xfb" + bytes(100))
    assert not MP3_FORMAT.matches_head(b"RIFF" + data)
    assert not MP3_FORMAT.matches_head(frame() + frame(version=2))


def test_inspection_counts_exact_frames_and_rejects_truncation() -> None:
    data = frame() * 3
    layout = inspect_mp3(io.BytesIO(data).read, len(data))
    assert layout.rate == 44100
    assert layout.channels == 2
    assert layout.frames == 3 * 1152
    with pytest.raises(MalformedFormat):
        inspect_mp3(io.BytesIO(data[:-1]).read, len(data) - 1)


def test_inspection_and_blocks_accept_trailing_zero_padding() -> None:
    encoded_data, _ = encoded(44100, 1, 5000)
    packets = split_frames(encoded_data)
    data = b"".join(packets) + bytes(23)
    layout = inspect_mp3(io.BytesIO(data).read, len(data))
    assert layout.frames == 5000
    decoded = b"".join(mp3_blocks(io.BytesIO(data).read, len(data), layout))
    assert len(decoded) == layout.frames * 4


def test_inspection_refuses_free_format_and_stream_changes() -> None:
    free = header(bitrate=0) + bytes(100)
    with pytest.raises(UnsupportedFormat):
        inspect_mp3(io.BytesIO(free).read, len(free))
    data = frame() + frame(version=2)
    with pytest.raises(UnsupportedFormat):
        inspect_mp3(io.BytesIO(data).read, len(data))
    for changed in (frame(mode=3), frame(rate_index=1)):
        data = frame() + changed
        with pytest.raises(UnsupportedFormat):
            inspect_mp3(io.BytesIO(data).read, len(data))


def encoded(rate: int, channels: int, frames: int) -> tuple[bytes, np.ndarray]:
    layout = "mono" if channels == 1 else "stereo"
    source = np.arange(frames * channels, dtype=np.int16).reshape(1, -1)
    output = io.BytesIO()
    container = av.open(output, mode="w", format="mp3")
    stream: Any = container.add_stream("libmp3lame", rate=rate)
    stream.codec_context.layout = layout
    audio = av.AudioFrame.from_ndarray(source, format="s16", layout=layout)
    audio.sample_rate = rate
    audio.pts = 0
    audio.time_base = Fraction(1, rate)
    for packet in stream.encode(audio):
        container.mux(packet)
    for packet in stream.encode(None):
        container.mux(packet)
    container.close()
    data = output.getvalue()
    decoded: Any = av.open(io.BytesIO(data))
    reference = np.concatenate(
        [frame.to_ndarray().T.reshape(-1) for frame in decoded.decode(audio=0)]
    ).astype("<f4")
    return data, reference


@pytest.mark.parametrize(
    ("rate", "channels", "frames"),
    [
        (44100, 1, 1),
        (44100, 2, 5000),
        (48000, 2, 1),
        (32000, 1, 10000),
        (22050, 1, 5000),
        (22050, 2, 10000),
        (8000, 1, 5000),
        (8000, 2, 10000),
    ],
)
def test_gapless_reader_matches_container_decode(
    rate: int, channels: int, frames: int
) -> None:
    data, reference = encoded(rate, channels, frames)
    reader = MP3_FORMAT.open(io.BytesIO(data), len(data))
    result = np.frombuffer(b"".join(reader.blocks()), dtype="<f4")
    np.testing.assert_array_equal(result, reference)
    if rate in (32000, 44100, 48000):
        assert reader.info.frames == frames
    else:
        assert reader.info.frames == len(reference) // channels


def test_reader_observes_complete_file_once_and_reads_trailers() -> None:
    audio, _ = encoded(44100, 1, 5000)
    data = b"ID3\x04\x00\x00\x00\x00\x00\x00" + audio + b"\0\0"
    observed: list[bytes] = []
    reader = MP3_FORMAT.open(io.BytesIO(data), len(data), observe=observed.append)
    assert b"".join(observed) == data
    assert reader.info.frames == 5000


@pytest.mark.parametrize("header_present", [False, True])
def test_reader_accepts_apev2_trailer(header_present: bool) -> None:
    audio, _ = encoded(44100, 1, 5000)
    body = b"item-value"
    tag_size = len(body) + 32
    descriptor = b"APETAGEX" + struct.pack("<IIII", 2000, tag_size, 1, 0) + bytes(8)
    header = descriptor if header_present else b""
    data = audio + header + body + descriptor + b"\0\0"
    observed: list[bytes] = []
    reader = MP3_FORMAT.open(io.BytesIO(data), len(data), observe=observed.append)
    assert reader.info.frames == 5000
    assert b"".join(observed) == data


def test_large_valid_apev2_is_unsupported_but_truncation_is_malformed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    audio, _ = encoded(44100, 1, 5000)
    monkeypatch.setattr(mp3, "MAX_APEV2_TRAILER_BYTES", 40)
    body = b"item-value"
    tag_size = len(body) + 32
    descriptor = b"APETAGEX" + struct.pack("<IIII", 2000, tag_size, 1, 0) + bytes(8)
    oversized = audio + descriptor + body + descriptor
    with pytest.raises(UnsupportedFormat, match="APEv2 trailer"):
        MP3_FORMAT.open(io.BytesIO(oversized), len(oversized))
    truncated = audio + descriptor + body[:-1] + descriptor
    with pytest.raises(MalformedFormat):
        MP3_FORMAT.open(io.BytesIO(truncated), len(truncated))


@pytest.mark.parametrize("header_present", [False, True])
def test_apev2_followed_by_id3v1_trailers(header_present: bool) -> None:
    audio, _ = encoded(44100, 1, 5000)
    body = b"item-value"
    tag_size = len(body) + 32
    descriptor = b"APETAGEX" + struct.pack("<IIII", 2000, tag_size, 1, 0) + bytes(8)
    ape = (descriptor if header_present else b"") + body + descriptor
    tags = b"TAG+" + bytes(223) + b"TAG" + bytes(125)
    data = audio + ape + tags
    observed: list[bytes] = []
    reader = MP3_FORMAT.open(io.BytesIO(data), len(data), observe=observed.append)
    assert reader.info.frames == 5000
    assert b"".join(observed) == data


def test_junk_after_recognized_trailer_is_malformed() -> None:
    audio, _ = encoded(44100, 1, 5000)
    data = audio + b"TAG" + bytes(125) + b"junk"
    with pytest.raises(MalformedFormat):
        MP3_FORMAT.open(io.BytesIO(data), len(data))


def test_large_unrecognized_trailer_is_rejected_without_scanning_it() -> None:
    class CountingStream(io.BytesIO):
        bytes_read = 0

        def read(self, size: int | None = -1) -> bytes:
            data = super().read(size)
            self.bytes_read += len(data)
            return data

    data = frame() * 2 + b"x" * (16 * 1024 * 1024 + 1)
    stream = CountingStream(data)
    with pytest.raises(MalformedFormat, match="Unexpected bytes"):
        MP3_FORMAT.open(stream, len(data))
    assert stream.bytes_read < 256 * 1024


def test_reader_skips_more_than_one_window_of_leading_zero_padding() -> None:
    audio, expected = encoded(44100, 1, 5000)
    padded = bytes(64 * 1024 + 1) + audio

    reader = MP3_FORMAT.open(io.BytesIO(padded), len(padded))
    result = np.frombuffer(b"".join(reader.blocks()), dtype="<f4")

    np.testing.assert_array_equal(result, expected)


def test_recognition_handles_id3_and_rejects_other_audio_signatures() -> None:
    data = b"ID3\x04\x00\x00\x00\x00\x00\x00" + frame() * 2
    assert MP3_FORMAT.matches_head(data[: MP3_FORMAT.head_size])
    long_tag = b"ID3\x04\x00\x00\x00\x00\x10\x00" + bytes(1600)
    assert not MP3_FORMAT.matches_head(long_tag[: MP3_FORMAT.head_size])
    assert not MP3_FORMAT.matches_head(b"\xff\xf1\x50\x80" + bytes(40))
    assert not MP3_FORMAT.matches_head(b"\xff\xfe" + bytes(50))


def test_truncated_id3_tag_is_malformed() -> None:
    data = b"ID3\x04\x00\x00\x00\x00\x00\x20" + bytes(4)
    with pytest.raises(MalformedFormat):
        MP3_FORMAT.open(io.BytesIO(data), len(data))


@pytest.mark.parametrize("cut", [1, 3, 5])
def test_decoder_accepts_stream_starting_after_reservoir_history(cut: int) -> None:
    data, _ = encoded(44100, 1, 12000)
    packets = split_frames(data)
    segment = b"".join(packets[cut:])
    reader = MP3_FORMAT.open(io.BytesIO(segment), len(segment))
    assert reader.info.frames == len(packets[cut:]) * 1152
    assert len(b"".join(reader.blocks())) == reader.info.frames * 4


def test_vbri_frame_is_skipped() -> None:
    first = bytearray(frame())
    first[36:40] = b"VBRI"
    layout = inspect_mp3(
        io.BytesIO(bytes(first) + frame() * 2).read, len(first) + 2 * len(frame())
    )
    assert layout.frames == 2 * 1152


def test_vbr_without_info_frame_uses_each_audio_frame() -> None:
    first = frame(bitrate=9)
    second = frame(bitrate=10)
    layout = inspect_mp3(io.BytesIO(first + second).read, len(first + second))
    assert layout.frames == 2 * 1152


def test_lame_extension_with_zero_delay_still_trims_padding() -> None:
    info = bytearray(frame())
    info[36:40] = b"Info"
    info[40:44] = (0).to_bytes(4, "big")
    info[44:48] = b"Lavf"
    info[65:68] = b"\x00\x02\x58"
    data = bytes(info) + frame()
    layout = inspect_mp3(io.BytesIO(data).read, len(data))
    assert layout.frames == 1152 - 529 - (600 - 529)


def test_xing_frame_count_rejects_boundary_truncation() -> None:
    info = bytearray(frame())
    info[36:40] = b"Xing"
    info[40:44] = (1).to_bytes(4, "big")
    info[44:48] = (2).to_bytes(4, "big")
    data = bytes(info) + frame()
    with pytest.raises(MalformedFormat, match="frame count"):
        inspect_mp3(io.BytesIO(data).read, len(data))


def test_corrupt_layer_header_and_cancellation_are_rejected() -> None:
    invalid = bytearray(frame())
    invalid[1] |= 0x04
    with pytest.raises(UnsupportedFormat):
        inspect_mp3(io.BytesIO(bytes(invalid)).read, len(invalid))

    audio, _ = encoded(44100, 1, 5000)
    with pytest.raises(ReadCancelled):
        MP3_FORMAT.open(io.BytesIO(audio), len(audio), cancelled=lambda: True)
    cancelled = [False]
    reader = MP3_FORMAT.open(
        io.BytesIO(audio), len(audio), cancelled=lambda: cancelled[0]
    )
    cancelled[0] = True
    with pytest.raises(ReadCancelled):
        list(reader.blocks())


def test_id3v1_tag_plus_and_padding_combinations_are_observed() -> None:
    audio, _ = encoded(44100, 1, 5000)
    tag_plus = b"TAG+" + bytes(223)
    tag = b"TAG" + bytes(125)
    data = (
        b"ID3\x04\x00\x10\x00\x00\x00\x00"
        + b"3DI\x04\x00\x10\x00\x00\x00\x00"
        + b"\0"
        + audio
    )
    data += tag_plus + tag + b"\0\0"
    observed: list[bytes] = []
    reader = MP3_FORMAT.open(io.BytesIO(data), len(data), observe=observed.append)
    assert reader.info.frames == 5000
    assert b"".join(observed) == data
