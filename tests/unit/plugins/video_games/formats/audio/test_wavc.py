"""WAVC structure and FFmpeg-backed ACM reader contracts."""

import io
import struct

import pytest

from muteinous.plugins.video_games.formats.audio.wavc import WAVC_FORMAT, WAVCReader
from muteinous.plugins.video_games.formats.errors import (
    MalformedFormat,
    ReadCancelled,
    UnsupportedFormat,
)


class BitWriter:
    def __init__(self) -> None:
        self.bits: list[int] = []

    def put(self, value: int, width: int) -> None:
        self.bits.extend((value >> index) & 1 for index in range(width))

    def bytes(self) -> bytes:
        output = bytearray((len(self.bits) + 7) // 8)
        for index, bit in enumerate(self.bits):
            output[index // 8] |= bit << (index % 8)
        return bytes(output)


def fixture(*, level: int = 7, rows: int = 16, channels: int = 1) -> bytes:
    values = rows * (1 << level)
    bits = BitWriter()
    bits.put(0, 4)
    bits.put(1, 16)
    for _ in range(1 << level):
        bits.put(0, 5)
    acm = (
        b"\x97\x28\x03\x01"
        + struct.pack("<IHHH", values, channels, 8000, (rows << 4) | level)
        + bits.bytes()
    )
    header = struct.pack(
        "<4s4sIIIHHHH",
        b"WAVC",
        b"V1.0",
        values * 2,
        len(acm),
        28,
        channels,
        16,
        8000,
        0,
    )
    return header + acm


def test_registration_and_expected_samples() -> None:
    source = fixture(channels=2)
    reader = WAVCReader(io.BytesIO(source), len(source))
    blocks = list(reader.blocks())
    assert WAVC_FORMAT.id == "wavc"
    assert WAVC_FORMAT.open is WAVCReader
    assert reader.native_encoding == "wavc-acm"
    assert reader.info.representation == "s16"
    assert struct.unpack("<4h", b"".join(blocks)[:8]) == (0, 0, 0, 0)
    assert sum(len(block) for block in blocks) == reader.info.frames * 4


def test_observe_receives_exact_source_bytes_once() -> None:
    source = fixture()
    observed: list[bytes] = []
    reader = WAVCReader(io.BytesIO(source), len(source), observe=observed.append)
    list(reader.blocks())
    assert b"".join(observed) == source


@pytest.mark.parametrize("removed", [8, 12])
def test_truncated_payload_with_consistent_lengths_is_refused(removed: int) -> None:
    source = fixture()
    truncated = bytearray(source[:-removed])
    struct.pack_into("<I", truncated, 12, len(truncated) - 28)
    with pytest.raises(MalformedFormat):
        list(WAVCReader(io.BytesIO(truncated), len(truncated)).blocks())


def test_header_refusals_and_cancellation() -> None:
    valid = fixture()
    for offset, value in ((4, b"V0.9"), (22, struct.pack("<H", 8))):
        damaged = bytearray(valid)
        damaged[offset : offset + len(value)] = value
        with pytest.raises((MalformedFormat, UnsupportedFormat)):
            WAVCReader(io.BytesIO(damaged), len(damaged))
    damaged = bytearray(valid)
    struct.pack_into("<H", damaged, 40, 0)
    with pytest.raises(MalformedFormat):
        WAVCReader(io.BytesIO(damaged), len(damaged))
    with pytest.raises(ReadCancelled):
        list(WAVCReader(io.BytesIO(valid), len(valid), cancelled=lambda: True).blocks())


def test_zero_sentinel_enables_short_payload_decode() -> None:
    source = fixture()
    # The valid bitstream's 103 bytes are short of the ACM block's value count.
    reader = WAVCReader(io.BytesIO(source), len(source))
    assert b"".join(reader.blocks())


def test_large_acm_block_is_split_into_bounded_pcm_blocks() -> None:
    source = fixture(level=10, rows=64)
    reader = WAVCReader(io.BytesIO(source), len(source))
    blocks = list(reader.blocks())
    assert sum(len(block) for block in blocks) == reader.info.frames * 2
    assert all(0 < len(block) <= 4096 * reader.info.frame_bytes for block in blocks)
