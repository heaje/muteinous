from __future__ import annotations

import pytest

from muteinous.plugins.video_games.formats.containers.lzo import decompress
from muteinous.plugins.video_games.formats.errors import MalformedFormat

END = b"\x11\x00\x00"


@pytest.mark.parametrize(
    ("encoded", "expected"),
    [
        (b"\x15abcd" + END, b"abcd"),
        (b"\x00\x01" + b"x" * 19 + END, b"x" * 19),
        (b"\x15abcd\x40\x00" + END, b"abcdddd"),
        (b"\x15abcd\x80\x00" + END, b"abcdddddd"),
        (b"\x15abcd\x20\x01\x00\x00" + END, b"abcd" + b"d" * 34),
        (b"\x00\x01" + b"x" * 19 + b"\x20\x01\x00\x00" + END, b"x" * 53),
        (b"\x00\x01" + b"x" * 19 + b"\x40\x00" + END, b"x" * 22),
        (b"\x00\x01" + b"x" * 19 + b"\x80\x00" + END, b"x" * 24),
    ],
)
def test_lzo_instruction_classes(encoded: bytes, expected: bytes) -> None:
    assert decompress(encoded, len(expected)) == expected


@pytest.mark.parametrize(
    ("encoded", "expected"),
    [
        (b"", 0),
        (b"\x16abc", 4),
        (b"\x15abcd", 4),
        (b"\x15abcd" + END + b"x", 4),
        (b"\x15abcd" + END, 5),
        (b"\x15abcd\x40\xff" + END, 7),
        (b"\x00" + b"\0" * 32, 4),
        (b"\x15abcd\x10\x00\x00" + END, 7),
    ],
)
def test_lzo_refuses_invalid_streams(encoded: bytes, expected: int) -> None:
    with pytest.raises(MalformedFormat):
        decompress(encoded, expected)
