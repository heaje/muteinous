"""Synthetic byte-level evidence for the bounded PCM WAV reader."""

import io
import struct

import pytest

from muteinous.core.audio.pcm import BLOCK_FRAMES, PCMFormat, Representation
from muteinous.plugins.video_games.formats.audio.ast import AST_FORMAT
from muteinous.plugins.video_games.formats.audio.supported import AUDIO_FORMATS
from muteinous.plugins.video_games.formats.audio.wav import (
    READ_WINDOW,
    WAV_FORMAT,
    WAVReader,
)
from muteinous.plugins.video_games.formats.errors import (
    MalformedFormat,
    ReadCancelled,
    UnsupportedFormat,
)

pytestmark = pytest.mark.portable
PCM_GUID = struct.pack("<I", 1) + b"\x00\x00\x10\x00\x80\x00\x00\xaa\x00\x38\x9b\x71"


def chunk(name: bytes, body: bytes, *, pad: bool = True) -> bytes:
    return (
        name
        + struct.pack("<I", len(body))
        + body
        + (b"\0" if pad and len(body) & 1 else b"")
    )


def fixture(
    *,
    tag: int = 1,
    channels: int = 1,
    rate: int = 8000,
    bits: int = 8,
    mask: int = 0,
    guid: bytes = PCM_GUID,
    valid_bits: int | None = None,
    cb_size: int = 22,
    extra_fmt: bytes = b"",
    before: tuple[bytes, ...] = (),
    middle: tuple[bytes, ...] = (),
    after: tuple[bytes, ...] = (),
    data: bytes = b"\x01\x02\x03",
    data_pad: bool = True,
    block_align: int | None = None,
    byte_rate: int | None = None,
    include_data: bool = True,
) -> bytes:
    align = channels * ((bits + 7) // 8)
    if block_align is not None:
        align = block_align
    if tag == 1:
        fmt_body = struct.pack(
            "<HHIIHH",
            tag,
            channels,
            rate,
            rate * align if byte_rate is None else byte_rate,
            align,
            bits,
        )
        fmt_body += extra_fmt
    else:
        fmt_body = (
            struct.pack(
                "<HHIIHHH",
                tag,
                channels,
                rate,
                rate * align if byte_rate is None else byte_rate,
                align,
                bits,
                cb_size,
            )
            + struct.pack("<HI", bits if valid_bits is None else valid_bits, mask)
            + guid
        )
    body = b"WAVE" + b"".join(before) + chunk(b"fmt ", fmt_body) + b"".join(middle)
    if include_data:
        body += chunk(b"data", data, pad=data_pad)
    body += b"".join(after)
    return b"RIFF" + struct.pack("<I", len(body)) + body


@pytest.mark.parametrize(
    ("bits", "representation", "rep_label"),
    [(8, "u8", "u8"), (16, "s16", "s16le"), (24, "s24", "s24le"), (32, "s32", "s32le")],
)
@pytest.mark.parametrize("channels", [1, 2])
@pytest.mark.parametrize(("tag", "mask"), [(1, 0), (0xFFFE, 0), (0xFFFE, 3)])
def test_exact_pcm_and_observation(
    bits: int,
    representation: Representation,
    rep_label: str,
    channels: int,
    tag: int,
    mask: int,
) -> None:
    if mask and channels == 1:
        mask = 1
    frame_bytes = channels * bits // 8
    samples = bytes(range(1, frame_bytes * 3 + 1))
    raw = fixture(tag=tag, channels=channels, bits=bits, mask=mask, data=samples)
    observed = bytearray()
    reader = WAVReader(io.BytesIO(raw), len(raw), observe=observed.extend)
    assert reader.info == PCMFormat(
        8000, channels, representation, 3, mask if tag != 1 else 0
    )
    assert reader.loop is None
    assert reader.native_encoding == (
        f"wav-pcm-{rep_label}" if tag == 1 else f"wav-extensible-pcm-{rep_label}"
    )
    assert b"".join(reader.blocks()) == samples
    assert observed == raw


def test_unknown_chunks_odd_chunks_data_padding_and_observation() -> None:
    raw = fixture(
        before=(chunk(b"JUNK", b"x"),),
        middle=(chunk(b"LIST", b"odd"), chunk(b"cue ", b"y")),
        after=(chunk(b"fact", b"z"),),
        data=b"\x01\x02\x03",
    )
    observed = bytearray()
    reader = WAVReader(io.BytesIO(raw), len(raw), observe=observed.extend)
    assert b"".join(reader.blocks()) == b"\x01\x02\x03"
    assert observed == raw


class BoundedStream(io.BytesIO):
    def __init__(self, data: bytes, frame_bytes: int):
        super().__init__(data)
        self.limit = max(READ_WINDOW, BLOCK_FRAMES * frame_bytes)

    def read(self, size: int | None = -1, /) -> bytes:
        assert size is not None and 0 <= size <= self.limit
        return super().read(size)


def test_large_data_and_unknown_chunk_are_read_bounded() -> None:
    frames = BLOCK_FRAMES + 7
    raw = fixture(
        before=(chunk(b"JUNK", bytes(READ_WINDOW * 2 + 5)),),
        data=bytes(frames),
    )
    reader = WAVReader(BoundedStream(raw, 1), len(raw))
    blocks = list(reader.blocks())
    assert b"".join(blocks) == bytes(frames)
    assert all(0 < len(block) <= BLOCK_FRAMES for block in blocks)


def test_zero_frame_data() -> None:
    raw = fixture(data=b"")
    reader = WAVReader(io.BytesIO(raw), len(raw))
    assert reader.info.frames == 0
    assert list(reader.blocks()) == []


def test_pcm_fmt_extension_with_zero_cb_size_is_valid() -> None:
    raw = fixture(extra_fmt=b"\x00\x00", data=b"\x01")
    reader = WAVReader(io.BytesIO(raw), len(raw))
    assert b"".join(reader.blocks()) == b"\x01"


def test_final_odd_data_without_pad_is_accepted() -> None:
    raw = fixture(data=b"\x01", data_pad=False)
    observed = bytearray()
    reader = WAVReader(io.BytesIO(raw), len(raw), observe=observed.extend)
    assert reader.info.frames == 1
    assert b"".join(reader.blocks()) == b"\x01"
    assert observed == raw


def test_final_odd_unknown_chunk_without_pad_is_accepted() -> None:
    raw = fixture(
        data=b"\x01\x02",
        after=(chunk(b"LIST", b"odd", pad=False),),
    )
    observed = bytearray()
    reader = WAVReader(io.BytesIO(raw), len(raw), observe=observed.extend)
    assert b"".join(reader.blocks()) == b"\x01\x02"
    assert observed == raw


def test_odd_data_without_pad_before_another_chunk_is_malformed() -> None:
    raw = fixture(
        data=b"\x01",
        data_pad=False,
        after=(chunk(b"LIST", b"tail"),),
    )
    reader = WAVReader(io.BytesIO(raw), len(raw))
    with pytest.raises(MalformedFormat):
        list(reader.blocks())


def test_data_size_includes_zero_producer_padding_byte() -> None:
    samples = bytes(range(9))
    raw = fixture(
        bits=24,
        data=samples + b"\0",
        after=(chunk(b"LIST", b"tail"),),
    )
    observed = bytearray()
    reader = WAVReader(io.BytesIO(raw), len(raw), observe=observed.extend)
    assert reader.info == PCMFormat(8000, 1, "s24", 3)
    assert b"".join(reader.blocks()) == samples
    assert observed == raw


@pytest.mark.parametrize(
    ("raw", "error"),
    [
        (b"RIFX" + bytes(100), UnsupportedFormat),
        (b"RF64" + bytes(100), UnsupportedFormat),
        (b"NOPE" + bytes(100), MalformedFormat),
        (fixture()[:8] + b"NOPE" + fixture()[12:], MalformedFormat),
        (
            fixture()[:4] + struct.pack("<I", len(fixture()) - 9) + fixture()[8:],
            MalformedFormat,
        ),
        (fixture(bits=16, data=b"\x01\x02\x03"), MalformedFormat),
        (fixture(bits=24, data=b"\x01\x02\x03\x04\x05"), MalformedFormat),
        (
            fixture(
                bits=24, data=bytes(range(9)) + b"\x01", after=(chunk(b"LIST", b"x"),)
            ),
            MalformedFormat,
        ),
        (fixture(after=(b"JUNK" + struct.pack("<I", 100) + b"x",)), MalformedFormat),
        (
            b"RIFF"
            + struct.pack("<I", 4 + len(chunk(b"data", b"x")))
            + b"WAVE"
            + chunk(b"data", b"x")
            + chunk(b"fmt ", struct.pack("<HHIIHH", 1, 1, 8, 8, 1, 8)),
            MalformedFormat,
        ),
        (
            fixture(before=(chunk(b"fmt ", struct.pack("<HHIIHH", 1, 1, 8, 8, 1, 8)),)),
            MalformedFormat,
        ),
        (
            fixture(middle=(chunk(b"fmt ", struct.pack("<HHIIHH", 1, 1, 8, 8, 1, 8)),)),
            MalformedFormat,
        ),
        (
            fixture(after=(chunk(b"data", b""),)),
            MalformedFormat,
        ),
        (
            b"RIFF"
            + struct.pack(
                "<I", 4 + len(chunk(b"fmt ", b"x")) + len(chunk(b"data", b""))
            )
            + b"WAVE"
            + chunk(b"fmt ", b"x")
            + chunk(b"data", b""),
            MalformedFormat,
        ),
        (fixture(tag=1, extra_fmt=b"\x01\x00"), MalformedFormat),
        (fixture(tag=1, extra_fmt=b"\x00"), MalformedFormat),
        (fixture(tag=1, extra_fmt=b"\x00\x00x"), MalformedFormat),
        (fixture(include_data=False), MalformedFormat),
        (fixture(tag=1, channels=2, bits=16, data=b"\x01"), MalformedFormat),
        (fixture(tag=1, bits=16, block_align=1, data=b"\x01"), MalformedFormat),
        (fixture(tag=1, byte_rate=123), MalformedFormat),
        (fixture(channels=0), MalformedFormat),
        (fixture(rate=0), MalformedFormat),
        (fixture(tag=0x11), UnsupportedFormat),
        (fixture(tag=3), UnsupportedFormat),
        (fixture(bits=12), UnsupportedFormat),
        (fixture(channels=33, bits=8, data=bytes(33)), UnsupportedFormat),
        (fixture(tag=0xFFFE, guid=bytes(16)), UnsupportedFormat),
        (fixture(tag=0xFFFE, bits=16, valid_bits=15), UnsupportedFormat),
        (fixture(tag=0xFFFE, cb_size=21), MalformedFormat),
        (fixture(tag=0xFFFE, channels=2, mask=1), UnsupportedFormat),
        (fixture(tag=0xFFFE, mask=0x40000), UnsupportedFormat),
    ],
)
def test_rejects_invalid_wav(raw: bytes, error: type[ValueError]) -> None:
    with pytest.raises(error):
        reader = WAVReader(io.BytesIO(raw), len(raw))
        list(reader.blocks())


@pytest.mark.parametrize("cut", [1, 12, 20, 40, 46, 50])
def test_truncated_stream(cut: int) -> None:
    raw = fixture(after=(chunk(b"JUNK", b"tail"),))
    raw = raw[:cut]
    if cut >= 8:
        raw = raw[:4] + struct.pack("<I", len(raw) - 8) + raw[8:]
    with pytest.raises(MalformedFormat):
        reader = WAVReader(io.BytesIO(raw), len(raw))
        list(reader.blocks())


def test_cancellation_between_data_blocks() -> None:
    raw = fixture(data=bytes(BLOCK_FRAMES + 1))
    cancelled = False
    reader = WAVReader(io.BytesIO(raw), len(raw), cancelled=lambda: cancelled)
    blocks = reader.blocks()
    next(blocks)
    cancelled = True
    with pytest.raises(ReadCancelled):
        next(blocks)


def test_wav_format_recognition_and_registration() -> None:
    assert ".wav" in WAV_FORMAT.suffixes
    assert WAV_FORMAT.matches_head(b"RIFF" + bytes(4) + b"WAVE")
    assert not WAV_FORMAT.matches_head(b"RIFX" + bytes(4) + b"WAVE")
    assert not WAV_FORMAT.matches_head(b"RIFF" + bytes(4) + b"NOPE")
    assert not WAV_FORMAT.matches_head(b"RIFF")
    assert WAV_FORMAT in AUDIO_FORMATS
    assert AUDIO_FORMATS.index(WAV_FORMAT) > AUDIO_FORMATS.index(AST_FORMAT)
