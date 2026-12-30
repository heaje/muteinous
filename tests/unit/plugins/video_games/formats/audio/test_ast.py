"""Synthetic byte-level evidence for the first native reader."""

import io
import struct

import pytest

from muteinous.core.audio.pcm import BLOCK_FRAMES, PCMFormat
from muteinous.infrastructure.sources.fingerprints import UnstableSourceError
from muteinous.plugins.video_games.formats.audio.ast import (
    AST_FORMAT,
    ASTReader,
)
from muteinous.plugins.video_games.formats.errors import (
    MalformedFormat,
    ReadCancelled,
    UnsupportedFormat,
)

pytestmark = pytest.mark.portable


def fixture(
    blocks: list[list[tuple[int, int]]],
    *,
    rate: int = 44100,
    loop: tuple[int, int] | None = None,
) -> tuple[bytes, bytes]:
    # Build native channel planes and expected interleaved samples separately.
    body = bytearray()
    expected = bytearray()
    frames = sum(map(len, blocks))
    for block in blocks:
        body += b"BLCK" + (2 * len(block)).to_bytes(4, "big") + bytes(24)
        for channel in (0, 1):
            for pair in block:
                body += pair[channel].to_bytes(2, "big", signed=True)
        for left, right in block:
            expected += struct.pack("<hh", left, right)
    start, end = loop if loop is not None else (0, frames)
    header = struct.pack(
        ">4sI4H5I",
        b"STRM",
        len(body),
        1,
        16,
        2,
        0xFFFF if loop is not None else 0,
        rate,
        frames,
        start,
        end,
        2 * len(blocks[0]),
    )
    return header + bytes(4) + b"\x7f" + bytes(23) + body, bytes(expected)


@pytest.mark.parametrize("rate", [8000, 44100, 48000])
@pytest.mark.parametrize("loop", [None, (1, 4)])
def test_exact_pcm(rate: int, loop: tuple[int, int] | None) -> None:
    raw, expected = fixture(
        [[(-32768, 32767), (0, -1), (256, -256)], [(1, 2), (-3, 4)]],
        rate=rate,
        loop=loop,
    )
    observed = bytearray()
    reader = ASTReader(io.BytesIO(raw), len(raw), observe=observed.extend)
    assert reader.info == PCMFormat(rate, 2, "s16", 5, 3)
    assert reader.loop == loop
    assert b"".join(reader.blocks()) == expected
    assert observed == raw


class BoundedStream(io.BytesIO):
    def read(self, size: int | None = -1, /) -> bytes:
        assert size is not None and 0 <= size <= 2 * BLOCK_FRAMES
        return super().read(size)


def test_native_block_larger_than_pcm_window() -> None:
    width = BLOCK_FRAMES * 3 + 1
    samples = [
        ((index * 17) % 65536 - 32768, (index * 31 + 123) % 65536 - 32768)
        for index in range(2 * width + 7)
    ]
    raw, expected = fixture(
        [samples[:width], samples[width : 2 * width], samples[2 * width :]]
    )
    observed = bytearray()
    reader = ASTReader(BoundedStream(raw), len(raw), observe=observed.extend)
    blocks = list(reader.blocks())
    assert b"".join(blocks) == expected
    assert all(0 < len(block) <= BLOCK_FRAMES * 4 for block in blocks)
    assert observed == raw


@pytest.mark.parametrize(
    ("offset", "replacement", "error"),
    [
        (0, b"NOPE", UnsupportedFormat),
        (4, b"\xff" * 4, MalformedFormat),
        (8, b"\x00\x00", UnsupportedFormat),
        (12, b"\x00\x01", UnsupportedFormat),
        (14, b"\x00\x01", UnsupportedFormat),
        (16, bytes(4), MalformedFormat),
        (20, b"\xff" * 4, MalformedFormat),
        (24, b"\x00\x00\x00\x02", MalformedFormat),
        (28, b"\x00\x00\x00\x03", MalformedFormat),
        (32, b"\x00\x00\x00\x06", MalformedFormat),
        (32, b"\xff" * 4, MalformedFormat),
        (40, b"\x01", UnsupportedFormat),
        (64, b"NOPE", MalformedFormat),
        (68, b"\xff" * 4, MalformedFormat),
        (72, b"\x01", UnsupportedFormat),
    ],
)
def test_refuses_invalid_structure(
    offset: int, replacement: bytes, error: type[ValueError]
) -> None:
    raw, _ = fixture([[(1, -2), (3, 4)]], loop=(0, 2))
    raw = raw[:offset] + replacement + raw[offset + len(replacement) :]
    with pytest.raises(error):
        reader = ASTReader(BoundedStream(raw), len(raw))
        list(reader.blocks())


@pytest.mark.parametrize("cut", [1, 35, 65, 95, 100])
def test_truncated(cut: int) -> None:
    raw, _ = fixture([[(1, -2), (3, 4)]])
    with pytest.raises(MalformedFormat):
        reader = ASTReader(io.BytesIO(raw[:cut]), len(raw))
        list(reader.blocks())


@pytest.mark.parametrize("raw", [b"", b"\r\n", b"plain text" + bytes(64)])
def test_non_ast_content_is_unsupported(raw: bytes) -> None:
    with pytest.raises(UnsupportedFormat):
        ASTReader(io.BytesIO(raw), len(raw))


@pytest.mark.parametrize("cut", [65, 100, 105, 139])
def test_internal_truncation_with_matching_outer_extent(cut: int) -> None:
    raw, _ = fixture([[(1, -2), (3, 4)], [(5, -6)]])
    raw = raw[:cut]
    raw = raw[:4] + (len(raw) - 64).to_bytes(4, "big") + raw[8:]
    with pytest.raises(MalformedFormat):
        reader = ASTReader(BoundedStream(raw), len(raw))
        list(reader.blocks())


def test_cancellation_between_windows() -> None:
    raw, _ = fixture([[(1, -2)] * (BLOCK_FRAMES + 1)])
    cancelled = False
    reader = ASTReader(io.BytesIO(raw), len(raw), cancelled=lambda: cancelled)
    blocks = reader.blocks()
    next(blocks)
    cancelled = True
    with pytest.raises(ReadCancelled):
        next(blocks)


def test_raw_fingerprint_observer_rejects_changed_second_plane() -> None:
    raw, _ = fixture([[(1, -2), (3, 4)]])

    class ChangingStream(io.BytesIO):
        def __init__(self, data: bytes) -> None:
            super().__init__(data)
            self.right_reads = 0

        def read(self, size: int | None = -1, /) -> bytes:
            if self.tell() == 100:
                self.right_reads += 1
                if self.right_reads == 2:
                    return bytes(len(super().read(size)))
            return super().read(size)

    stream = ChangingStream(raw)
    reader = ASTReader(stream, len(raw), observe=lambda data: None)
    with pytest.raises(UnstableSourceError):
        list(reader.blocks())


def test_unexpected_trailing_data() -> None:
    raw, _ = fixture([[(1, 2)]])
    raw += b"x"
    raw = raw[:4] + (len(raw) - 64).to_bytes(4, "big") + raw[8:]
    reader = ASTReader(io.BytesIO(raw), len(raw))
    with pytest.raises(MalformedFormat):
        list(reader.blocks())


def test_ast_format_recognition_and_encoding() -> None:
    assert ".ast" in AST_FORMAT.suffixes
    assert AST_FORMAT.matches_head(b"STRM" + bytes(4))
    assert not AST_FORMAT.matches_head(b"NOPE" + bytes(4))
    assert not AST_FORMAT.matches_head(b"STR")
    raw, _ = fixture([[(1, 2)]])
    reader = AST_FORMAT.open(io.BytesIO(raw), len(raw))
    assert reader.native_encoding == "ast-pcm-s16be-planar"
