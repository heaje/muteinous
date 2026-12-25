"""Contract tests for PyAV-backed uncompressed WAV reading."""

import io
import struct

import pytest

from muteinous.core.audio.pcm import BLOCK_FRAMES, PCMFormat, Representation
from muteinous.plugins.video_games.formats.audio.wav import WAVReader
from muteinous.plugins.video_games.formats.errors import (
    MalformedFormat,
    ReadCancelled,
    UnsupportedFormat,
)

pytestmark = pytest.mark.portable
PCM_GUID = struct.pack("<I", 1) + b"\x00\x00\x10\x00\x80\x00\x00\xaa\x00\x38\x9b\x71"


def chunk(name: bytes, data: bytes, pad: bool = True) -> bytes:
    return (
        name
        + struct.pack("<I", len(data))
        + data
        + (b"\0" if pad and len(data) & 1 else b"")
    )


def wav(
    data: bytes,
    *,
    tag: int = 1,
    channels: int = 1,
    bits: int = 16,
    block_align: int | None = None,
    fmt_extra: bytes = b"",
    after: bytes = b"",
    extensible: bool = False,
    mask: int = 0,
    riff_adjust: int = 0,
) -> bytes:
    align = block_align or channels * (bits // 8)
    fmt = struct.pack(
        "<HHIIHH",
        0xFFFE if extensible else tag,
        channels,
        8000,
        8000 * align,
        align,
        bits,
    )
    if extensible:
        fmt += struct.pack("<HHI", 22, bits, mask) + PCM_GUID
    else:
        fmt += fmt_extra
    body = b"WAVE" + chunk(b"fmt ", fmt) + chunk(b"data", data) + after
    return b"RIFF" + struct.pack("<I", len(body) + riff_adjust) + body


@pytest.mark.parametrize(
    ("bits", "data", "rep", "label"),
    [
        (8, b"\x00\x7f\xff", "u8", "u8"),
        (16, struct.pack("<hhh", -32768, 1234, 32767), "s16", "s16le"),
        (24, bytes.fromhex("000080 563412 ffff7f"), "s24", "s24le"),
        (32, struct.pack("<iii", -123, 0, 456789), "s32", "s32le"),
        (32, struct.pack("<fff", -1.25, 0.5, 3.0), "f32", "f32le"),
    ],
)
def test_exact_samples(bits: int, data: bytes, rep: Representation, label: str) -> None:
    raw = wav(data, bits=bits, tag=3 if rep == "f32" else 1)
    reader = WAVReader(io.BytesIO(raw), len(raw))
    assert reader.info == PCMFormat(8000, 1, rep, 3)
    assert reader.native_encoding == f"wav-pcm-{label}"
    assert b"".join(reader.blocks()) == data


def test_extensible_encoding_and_channel_mask() -> None:
    data = struct.pack("<hhhh", 1, 2, 3, 4)
    raw = wav(data, channels=2, extensible=True, mask=3)
    reader = WAVReader(io.BytesIO(raw), len(raw))
    assert reader.info == PCMFormat(8000, 2, "s16", 2, 3)
    assert reader.native_encoding == "wav-extensible-pcm-s16le"
    assert b"".join(reader.blocks()) == data


@pytest.mark.parametrize("riff_adjust", [0, 1])
def test_pyav_reads_block_align_one_and_nonzero_fmt_extension_exactly(
    riff_adjust: int,
) -> None:
    samples = [((index * 7919) % 65536) - 32768 for index in range(5000)]
    data = struct.pack("<" + "h" * len(samples), *samples)
    raw = wav(data, block_align=1, fmt_extra=b"\x02\x00xx", riff_adjust=riff_adjust)
    reader = WAVReader(io.BytesIO(raw), len(raw))
    assert reader.info.frames == len(samples)
    assert b"".join(reader.blocks()) == data


def test_pyav_reads_odd_whole_frame_payload_with_data_pad_byte_exactly() -> None:
    data = struct.pack("<hhh", -20000, 123, 30000) + b"\0"
    raw = wav(data)
    reader = WAVReader(io.BytesIO(raw), len(raw))
    assert reader.info.frames == 3
    assert b"".join(reader.blocks()) == data[:6]


def test_quirk_unpadded_odd_final_chunk_and_riff_size_one_large() -> None:
    payload = b"\x10\x20\x30"
    raw = wav(payload, bits=8)
    # An odd data body has no final pad, but RIFF size counts the absent byte.
    body = raw[8:]
    data_start = raw.index(b"data")
    raw = raw[:data_start] + b"data" + struct.pack("<I", len(payload)) + payload
    raw = raw[:4] + struct.pack("<I", len(body) + 1) + raw[8:]
    reader = WAVReader(io.BytesIO(raw), len(raw))
    assert b"".join(reader.blocks()) == payload


def test_trailing_chunk_is_not_audio() -> None:
    audio = struct.pack("<hh", 41, -9)
    raw = wav(audio, after=chunk(b"JUNK", struct.pack("<hhhh", 2, 3, 4, 5)))
    reader = WAVReader(io.BytesIO(raw), len(raw))
    assert b"".join(reader.blocks()) == audio


def test_cut_short_data_is_accepted() -> None:
    raw = wav(struct.pack("<hhh", 10, 20, 30))[:-2]
    raw = raw[:4] + struct.pack("<I", len(raw) - 8) + raw[8:]
    reader = WAVReader(io.BytesIO(raw), len(raw))
    assert reader.info.frames == 2
    assert b"".join(reader.blocks()) == struct.pack("<hh", 10, 20)


@pytest.mark.parametrize("after", [b"", chunk(b"LIST", b"trailing chunk")])
def test_zero_length_data_stays_empty(after: bytes) -> None:
    raw = wav(b"", after=after)
    reader = WAVReader(io.BytesIO(raw), len(raw))
    assert reader.info.frames == 0
    assert list(reader.blocks()) == []


def test_unknown_fmt_tag_without_codec_context_is_unsupported() -> None:
    raw = wav(b"", tag=0xFF01, channels=255, bits=16)
    with pytest.raises(UnsupportedFormat):
        WAVReader(io.BytesIO(raw), len(raw))


def test_bounded_source_reads_and_pcm_blocks() -> None:
    class BoundedStream(io.BytesIO):
        def read(self, size: int | None = -1, /) -> bytes:
            assert size is not None and 0 <= size <= 64 * 1024
            return super().read(size)

    raw = wav(bytes((BLOCK_FRAMES + 7) * 2))
    reader = WAVReader(BoundedStream(raw), len(raw))
    blocks = list(reader.blocks())
    assert all(len(block) <= BLOCK_FRAMES * reader.info.frame_bytes for block in blocks)
    assert sum(map(len, blocks)) == (BLOCK_FRAMES + 7) * 2


def test_observe_receives_every_source_byte_once_in_order() -> None:
    values = [((index * 7919) % 65536) - 32768 for index in range(60000)]
    raw = wav(struct.pack("<" + "h" * len(values), *values))
    observed = bytearray()
    WAVReader(io.BytesIO(raw), len(raw), observe=observed.extend)
    assert observed == raw


def test_cancellation_at_open_and_during_blocks() -> None:
    raw = wav(bytes((BLOCK_FRAMES + 1) * 2))
    with pytest.raises(ReadCancelled):
        WAVReader(io.BytesIO(raw), len(raw), cancelled=lambda: True)
    cancelled = False
    reader = WAVReader(io.BytesIO(raw), len(raw), cancelled=lambda: cancelled)
    blocks = reader.blocks()
    next(blocks)
    cancelled = True
    with pytest.raises(ReadCancelled):
        next(blocks)


def test_unsupported_codec_and_non_riff() -> None:
    with pytest.raises(UnsupportedFormat):
        WAVReader(io.BytesIO(wav(b"\0\0", tag=0x11)), len(wav(b"\0\0", tag=0x11)))
    with pytest.raises(UnsupportedFormat):
        WAVReader(io.BytesIO(b"RIFX" + bytes(20)), 24)
    with pytest.raises(MalformedFormat):
        WAVReader(io.BytesIO(b"NOPE" + bytes(20)), 24)


def test_source_oserror_propagates() -> None:
    class Broken(io.BytesIO):
        def read(self, size: int | None = -1, /) -> bytes:
            raise OSError("source failure")

    with pytest.raises(OSError, match="source failure"):
        WAVReader(Broken(b""), 10)


def test_short_source_is_malformed() -> None:
    with pytest.raises(MalformedFormat):
        WAVReader(io.BytesIO(b"RIFF"), 12)


def test_wav_format_recognition_and_registration() -> None:
    from muteinous.plugins.video_games.formats.audio.ast import AST_FORMAT
    from muteinous.plugins.video_games.formats.audio.supported import AUDIO_FORMATS
    from muteinous.plugins.video_games.formats.audio.wav import WAV_FORMAT

    assert ".wav" in WAV_FORMAT.suffixes
    assert WAV_FORMAT.matches_head(b"RIFF" + bytes(4) + b"WAVE")
    assert not WAV_FORMAT.matches_head(b"RIFX" + bytes(4) + b"WAVE")
    assert not WAV_FORMAT.matches_head(b"RIFF" + bytes(4) + b"NOPE")
    assert not WAV_FORMAT.matches_head(b"RIFF")
    assert WAV_FORMAT in AUDIO_FORMATS
    assert AUDIO_FORMATS.index(WAV_FORMAT) > AUDIO_FORMATS.index(AST_FORMAT)
