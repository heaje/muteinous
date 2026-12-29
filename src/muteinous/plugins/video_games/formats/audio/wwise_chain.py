"""Back-to-back complete Wwise RIFF stream indexing."""

from __future__ import annotations

import struct
from collections.abc import Callable
from typing import BinaryIO

from muteinous.core.audio.limits import DEFAULT_LIMITS, AudioLimits
from muteinous.infrastructure.tools.vgmstream import VgmstreamDecoder
from muteinous.plugins.video_games.formats.audio.base import (
    AudioFormat,
    Sound,
    SoundListing,
)
from muteinous.plugins.video_games.formats.audio.containers import (
    _minimum_listed_sound,
)
from muteinous.plugins.video_games.formats.audio.staged import MAX_BANK_SOUNDS
from muteinous.plugins.video_games.formats.audio.wem import WEMReader, _matches_wem
from muteinous.plugins.video_games.formats.errors import (
    MalformedFormat,
    ReadCancelled,
    UnsupportedFormat,
)


def _next_stream(stream: BinaryIO, offset: int, size: int) -> tuple[int, int]:
    if size - offset < 12:
        raise MalformedFormat("Truncated Wwise RIFF stream header")
    stream.seek(offset)
    header = stream.read(12)
    if len(header) != 12:
        raise MalformedFormat("Truncated Wwise RIFF stream header")
    magic, riff_size, form = struct.unpack("<4sI4s", header)
    if magic == b"RIFX":
        raise UnsupportedFormat("Big-endian console Wwise media is unsupported")
    if magic != b"RIFF" or form != b"WAVE":
        raise MalformedFormat("Invalid concatenated Wwise RIFF/WAVE stream")
    if riff_size < 4:
        raise MalformedFormat("Wwise RIFF stream is too small")
    end = offset + 8 + riff_size
    if end > size:
        raise MalformedFormat("Truncated Wwise RIFF stream")
    return end, riff_size


def _matches_chain(stream: BinaryIO, head: bytes) -> bool:
    if not _matches_wem(head) or head[:4] != b"RIFF":
        return False
    try:
        stream.seek(0, 2)
        size = stream.tell()
        _end, riff_size = _next_stream(stream, 0, size)
        next_offset = 8 + riff_size
        if riff_size & 1 and next_offset < size:
            stream.seek(next_offset)
            if stream.read(1) == b"\0":
                next_offset += 1
        if next_offset >= size:
            return False
        _next_stream(stream, next_offset, size)
    except MalformedFormat, UnsupportedFormat:
        return False
    return True


def list_wwise_chain(
    stream: BinaryIO, size: int, *, cancelled: Callable[[], bool] | None = None
) -> SoundListing:
    sounds: list[Sound] = []
    offset = 0
    while offset < size:
        if cancelled is not None and cancelled():
            raise ReadCancelled("Wwise chain listing cancelled")
        if len(sounds) >= MAX_BANK_SOUNDS:
            raise UnsupportedFormat("sound count exceeds supported limit")
        end, riff_size = _next_stream(stream, offset, size)
        sounds.append(Sound(str(len(sounds)), offset, end - offset))
        next_offset = end
        if riff_size & 1 and end < size:
            stream.seek(end)
            if stream.read(1) == b"\0":
                next_offset += 1
        offset = next_offset
    if offset != size or not sounds:
        raise MalformedFormat("Wwise streams do not fill the source")
    return SoundListing(tuple(sounds))


def wwise_chain_format(
    decoder: Callable[[], VgmstreamDecoder] | None = None,
    limits: AudioLimits = DEFAULT_LIMITS,
) -> AudioFormat:
    return AudioFormat(
        id="wwise-chain",
        suffixes=frozenset({".afc"}),
        head_size=40,
        matches_head=lambda _head: False,
        open=lambda stream, size, **kwargs: WEMReader(
            stream, size, decoder=decoder, max_bytes=limits.max_sound_bytes, **kwargs
        ),
        decoder="vgmstream-r2168",
        sounds=list_wwise_chain,
        minimum_temporary=lambda stream, size, **kwargs: _minimum_listed_sound(
            list_wwise_chain,
            stream,
            size,
            max_bytes=limits.max_sound_bytes,
            cancelled=kwargs.get("cancelled"),
        ),
        matches_stream=_matches_chain,
    )
