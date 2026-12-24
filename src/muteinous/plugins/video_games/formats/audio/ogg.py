"""Recognition-only Ogg Vorbis and Opus format."""

from collections.abc import Callable
from typing import BinaryIO

from muteinous.plugins.video_games.formats.audio.base import AudioFormat, AudioReader
from muteinous.plugins.video_games.formats.errors import UnsupportedFormat


def _matches_ogg_head(head: bytes) -> bool:
    if len(head) < 27 or head[:4] != b"OggS" or head[4] != 0 or not head[5] & 2:
        return False
    count = head[26]
    payload_start = 27 + count
    if len(head) < payload_start:
        return False
    segments = head[27:payload_start]
    packet_size = 0
    for length in segments:
        packet_size += length
        if length != 255:
            break
    if packet_size < 7 or len(head) < payload_start + 7:
        return False
    packet = head[payload_start : payload_start + 8]
    return packet.startswith(b"\x01vorbis") or packet.startswith(b"OpusHead")


def _open_ogg(
    stream: BinaryIO,
    size: int,
    *,
    observe: Callable[[bytes], None] | None = None,
    cancelled: Callable[[], bool] | None = None,
) -> AudioReader:
    del stream, size, observe, cancelled
    raise UnsupportedFormat("Ogg audio is recognised but cannot be decoded yet")


OGG_FORMAT = AudioFormat(
    id="ogg",
    suffixes=frozenset({".ogg", ".opus"}),
    head_size=290,
    matches_head=_matches_ogg_head,
    open=_open_ogg,
)
