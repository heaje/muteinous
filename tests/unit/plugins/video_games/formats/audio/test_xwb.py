"""Synthetic XACT wave-bank listing and reader tests."""

import io
import struct
from collections.abc import Callable
from typing import Any

import numpy as np
import pytest

from muteinous.core.audio.pcm import PCMFormat
from muteinous.plugins.video_games.formats.audio.base import (
    AudioReader,
    Sound,
    SoundListing,
)
from muteinous.plugins.video_games.formats.audio.xwb import (
    XWB_FORMAT,
    XWBSound,
)
from muteinous.plugins.video_games.formats.errors import (
    DecodeFailed,
    MalformedFormat,
    ReadCancelled,
    UnsupportedFormat,
)
from tests.support.xwb import make_xwb

pytestmark = pytest.mark.portable


def _listing(raw: bytes) -> SoundListing:
    listing_func = XWB_FORMAT.sounds
    assert listing_func is not None
    return listing_func(io.BytesIO(raw), len(raw))


def _read(
    sound: Sound,
    data: bytes,
    *,
    cancelled: Callable[[], bool] | None = None,
) -> tuple[AudioReader, bytes]:
    with XWB_FORMAT.read_sound(io.BytesIO(data), sound, cancelled=cancelled) as reader:
        return reader, b"".join(reader.blocks())


@pytest.mark.parametrize("bits", [8, 16])
def test_pcm_bank_round_trip(bits: int) -> None:
    samples = (
        np.array([0, 20, 128, 200, 255], dtype=np.uint8)
        if bits == 8
        else np.array([-32000, -100, 0, 1234, 32000], dtype="<i2")
    )
    raw = samples.tobytes()
    sound = _listing(make_xwb(raw, bits=bits)).sounds[0]
    assert sound.data_location is None
    reader, decoded = _read(sound, raw)
    assert reader.native_encoding == ("xwb-pcm-u8" if bits == 8 else "xwb-pcm-s16le")
    assert decoded == raw


def test_ms_adpcm_real_reader_round_trip() -> None:
    block = b"\x00" + struct.pack("<Hhh", 16, 1000, 0) + bytes(15)
    sound = _listing(make_xwb(block, codec_tag=2, bits=0, duration=32)).sounds[0]
    reader, decoded = _read(sound, block)
    assert reader.info.frames == 32
    assert reader.native_encoding == "xwb-ms-adpcm"
    samples = np.frombuffer(decoded, dtype="<i2")
    assert len(samples) == 32
    assert np.max(np.abs(samples)) > 100


def test_ms_adpcm_large_mono_block_decodes_full_entry() -> None:
    block = b"\x00" + struct.pack("<Hhh", 16, 1000, 0) + bytes(63)
    bank = make_xwb(
        block * 2,
        codec_tag=2,
        bits=0,
        align_field=48,
        duration=256,
    )
    sound = _listing(bank).sounds[0]
    assert isinstance(sound, XWBSound)
    assert sound.block_align == 70
    assert sound.samples_per_block == 128
    reader, decoded = _read(sound, bank[sound.offset : sound.offset + sound.size])
    assert reader.info == PCMFormat(8000, 1, "s16", 256)
    assert len(decoded) == 256 * 2


def test_minimum_temporary_tracks_only_pcm_wav_spooling() -> None:
    size = 4 * 1024 * 1024 + 2
    pcm_bank = make_xwb(bytes(size))
    adpcm_bank = make_xwb(bytes(size), codec_tag=2, bits=0)
    minimum = XWB_FORMAT.minimum_temporary
    assert minimum is not None
    assert minimum(io.BytesIO(pcm_bank), len(pcm_bank)) == size
    assert minimum(io.BytesIO(adpcm_bank), len(adpcm_bank)) == 0


def test_xma_problem_does_not_hide_other_entries() -> None:
    listing = _listing(make_xwb([b"\x01\x00", b"\x00\x00"], codec_tag=[0, 1]))
    assert [sound.key for sound in listing.sounds] == ["0"]
    assert [problem.key for problem in listing.problems] == ["1"]
    assert isinstance(listing.problems[0].error, UnsupportedFormat)


def test_compact_offsets_with_alignment_and_deviation() -> None:
    bank = make_xwb(
        [b"abc", b"12345"],
        compact=True,
        alignment=16,
        deviations=[13, 11],
    )
    listing = _listing(bank)
    assert [(sound.offset, sound.size) for sound in listing.sounds] == [
        (listing.sounds[0].offset, 3),
        (listing.sounds[0].offset + 16, 5),
    ]


def test_truncated_wave_segment_reports_only_cut_off_entry() -> None:
    bank = make_xwb([b"\x01\x00", b"\x02\x00"])
    listing = _listing(bank[:-1])
    assert [sound.key for sound in listing.sounds] == ["0"]
    assert [problem.key for problem in listing.problems] == ["1"]
    assert isinstance(listing.problems[0].error, MalformedFormat)


def test_big_endian_bank_is_reported_unsupported() -> None:
    with pytest.raises(UnsupportedFormat, match="Big-endian"):
        _listing(b"DNBW" + struct.pack("<I", 45) + bytes(64))


def test_early_tool_version_pcm_round_trip() -> None:
    data = np.array([-12, 0, 123, 456], dtype="<i2").tobytes()
    bank = make_xwb(data, tool=41)
    sound = _listing(bank).sounds[0]
    reader, decoded = _read(sound, data)
    assert decoded == data
    assert reader.native_encoding == "xwb-pcm-s16le"


def test_early_tool_version_xwma_is_unsupported() -> None:
    listing = _listing(
        make_xwb(bytes(929), tool=41, codec_tag=3, rate=44100, align_field=0)
    )
    assert not listing.sounds
    assert isinstance(listing.problems[0].error, UnsupportedFormat)


def test_tool_version_three_is_unsupported() -> None:
    with pytest.raises(UnsupportedFormat, match="tool version"):
        _listing(make_xwb(b"\x00\x00", tool=3))


def test_truncated_entry_table_reports_missing_index() -> None:
    bank = bytearray(make_xwb(b"\x01\x00"))
    struct.pack_into("<I", bank, 56, 2)
    listing = _listing(bytes(bank))
    assert [sound.key for sound in listing.sounds] == ["0"]
    assert [problem.key for problem in listing.problems] == ["1"]


def test_compact_truncated_table_reports_entries_without_unpack_error() -> None:
    bank = bytearray(make_xwb(b"abc", compact=True))
    struct.pack_into("<I", bank, 56, 2)
    listing = _listing(bytes(bank))
    assert not listing.sounds
    assert [problem.key for problem in listing.problems] == ["0", "1"]
    assert all(
        isinstance(problem.error, MalformedFormat) for problem in listing.problems
    )


@pytest.mark.parametrize("packed", [0, 8000 << 5])
def test_xwb_zero_channels_or_rate_is_malformed(packed: int) -> None:
    bank = bytearray(make_xwb(b"\x00\x00"))
    # Entry codec word is in the one-entry metadata segment.
    struct.pack_into("<I", bank, 12 + 40 + 96 + 4, packed)
    listing = _listing(bytes(bank))
    assert not listing.sounds
    assert isinstance(listing.problems[0].error, MalformedFormat)


def test_entry_count_above_bank_limit_is_unsupported() -> None:
    from muteinous.plugins.video_games.formats.audio.staged import MAX_BANK_SOUNDS

    bank = bytearray(make_xwb(b"\x00\x00"))
    struct.pack_into("<I", bank, 56, MAX_BANK_SOUNDS + 1)
    with pytest.raises(UnsupportedFormat, match="entry count"):
        _listing(bytes(bank))


class _FakeFrame:
    def __init__(self, values: list[float]):
        self.samples = len(values)
        self.format = type("Format", (), {"name": "fltp", "is_planar": True})()
        self._values = np.array([values], dtype=np.float32)

    def to_ndarray(self) -> np.ndarray:
        return self._values


class _FakeContainer:
    def __init__(self, frames: list[_FakeFrame], codec: str, sound: XWBSound):
        self.streams = type(
            "Streams",
            (),
            {
                "audio": [
                    type(
                        "Audio",
                        (),
                        {
                            "codec_context": type(
                                "Context",
                                (),
                                {
                                    "name": codec,
                                    "sample_rate": sound.rate,
                                    "channels": sound.channels,
                                    "block_align": sound.block_align,
                                    "extradata": b"setup",
                                },
                            )(),
                        },
                    )()
                ]
            },
        )()
        self.frames = frames

    def decode(self, _stream: Any) -> list[_FakeFrame]:
        return self.frames

    def close(self) -> None:
        pass


def _xwma_sound(expected: int = 3, size: int = 929) -> XWBSound:
    return XWBSound(
        key="0",
        offset=0,
        size=size,
        codec="wmav2",
        channels=1,
        rate=44100,
        block_align=929,
        byte_rate=12000,
        samples_per_block=0,
        expected_frames=expected,
    )


def test_xwma_standin_trims_to_expected_float_frames(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    frames = [_FakeFrame([0.1, 0.2, 0.3, 0.4, 0.5])]
    sound = _xwma_sound(expected=3)
    monkeypatch.setattr(
        "muteinous.plugins.video_games.formats.audio.xwb.av.open",
        lambda *_args, **_kwargs: _FakeContainer(frames, "wmav2", sound),
    )
    reader, decoded = _read(sound, bytes(sound.size))
    assert reader.info == PCMFormat(44100, 1, "f32", 3)
    assert len(decoded) == 12
    assert np.frombuffer(decoded, dtype="<f4").tolist() == pytest.approx(
        [0.1, 0.2, 0.3]
    )


def test_xwma_standin_fewer_frames_than_expected(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    frames = [_FakeFrame([0.1, 0.2])]
    sound = _xwma_sound(expected=8)
    monkeypatch.setattr(
        "muteinous.plugins.video_games.formats.audio.xwb.av.open",
        lambda *_args, **_kwargs: _FakeContainer(frames, "wmav2", sound),
    )
    reader, decoded = _read(sound, bytes(sound.size))
    assert reader.info.frames == 2
    assert len(decoded) == 8


def test_xwma_standin_zero_frames_is_unsupported(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sound = _xwma_sound()
    monkeypatch.setattr(
        "muteinous.plugins.video_games.formats.audio.xwb.av.open",
        lambda *_args, **_kwargs: _FakeContainer([], "wmav2", sound),
    )
    with pytest.raises(DecodeFailed, match="no frames"):
        _read(sound, bytes(sound.size))


def test_xwma_partial_packet_and_count_cancellation() -> None:
    sound = _xwma_sound(size=928)
    with pytest.raises(MalformedFormat, match="whole packets"):
        _read(sound, bytes(sound.size))
    sound = _xwma_sound()
    with pytest.raises(ReadCancelled):
        _read(sound, bytes(sound.size), cancelled=lambda: True)


@pytest.mark.parametrize(("channels", "align"), [(1, 929), (2, 1487)])
def test_real_pyav_wmav2_decode_and_duration_trim(channels: int, align: int) -> None:
    packets = bytes([3]) + bytes(align - 1)
    packets += (bytes([2]) + bytes(align - 1)) * 3
    bank = make_xwb(
        packets,
        codec_tag=3,
        bits=0,
        rate=44100,
        channels=channels,
        align_field=0 if channels == 1 else 1,
        duration=101,
    )
    sound = _listing(bank).sounds[0]
    reader, decoded = _read(sound, packets)
    assert reader.info.frames == 101
    assert reader.info.representation == "f32"
    assert reader.native_encoding == "xwb-wmav2"
    assert len(decoded) == 101 * channels * 4
    assert np.array_equal(np.frombuffer(decoded, dtype="<f4"), np.zeros(101 * channels))


def test_real_pyav_compact_wmav2_frame_count_from_seek_table() -> None:
    align = 929
    packets = bytes([3]) + bytes(align - 1)
    packets += (bytes([2]) + bytes(align - 1)) * 3
    bank = make_xwb(
        packets,
        compact=True,
        alignment=1,
        codec_tag=3,
        bits=0,
        rate=44100,
        channels=1,
        seek_tables=[[28672]],
    )
    sound = _listing(bank).sounds[0]
    assert isinstance(sound, XWBSound)
    reader, decoded = _read(sound, packets)
    assert reader.info.frames == 14336
    assert reader.info.representation == "f32"
    assert reader.native_encoding == "xwb-wmav2"
    assert len(decoded) == 14336 * 4
    assert np.array_equal(np.frombuffer(decoded, dtype="<f4"), np.zeros(14336))


def test_real_pyav_wmapro_reaches_decoder_setup() -> None:
    align = 1487
    data = bytes(align)
    bank = make_xwb(
        data,
        codec_tag=3,
        bits=1,
        rate=44100,
        channels=2,
        align_field=1,
    )
    sound = _listing(bank).sounds[0]
    with pytest.raises(DecodeFailed):
        _read(sound, data)
