"""Recognition-only Ogg identification tests."""

import io

import pytest

from muteinous.plugins.video_games.formats.audio.ogg import OGG_FORMAT
from muteinous.plugins.video_games.formats.errors import UnsupportedFormat


def page(packet: bytes, *, flags: int = 2) -> bytes:
    return (
        b"OggS"
        + bytes((0, flags))
        + bytes(12)
        + bytes(8)
        + bytes((1, len(packet)))
        + packet
    )


@pytest.mark.parametrize("packet", [b"\x01vorbis", b"OpusHead"])
def test_recognizes_only_bos_identification_packets(packet: bytes) -> None:
    data = page(packet)
    assert OGG_FORMAT.matches_head(data)
    with pytest.raises(UnsupportedFormat, match="cannot be decoded yet"):
        OGG_FORMAT.open(io.BytesIO(data), len(data))


def test_rejects_non_bos_and_other_ogg_packets() -> None:
    assert not OGG_FORMAT.matches_head(page(b"\x01vorbis", flags=0))
    assert not OGG_FORMAT.matches_head(page(b"other!!"))
    assert not OGG_FORMAT.matches_head(b"OggS")


def test_requires_complete_segment_table_and_identification_packet() -> None:
    data = page(b"\x01vorbis")
    assert not OGG_FORMAT.matches_head(data[:27])
    assert not OGG_FORMAT.matches_head(data[:-1])
