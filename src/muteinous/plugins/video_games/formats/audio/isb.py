"""ISACT RIFF bank descriptor and staging."""

from __future__ import annotations

import struct
from collections.abc import Callable
from typing import BinaryIO

from muteinous.core.audio.limits import DEFAULT_LIMITS, AudioLimits
from muteinous.infrastructure.tools.vgmstream import VgmstreamDecoder
from muteinous.plugins.video_games.formats.audio.base import (
    AudioFormat,
    OpenVolume,
    Sound,
    SoundListing,
)
from muteinous.plugins.video_games.formats.audio.staged import (
    bank_stage,
    decoder_instance,
    refuse_whole_bank_reader,
)
from muteinous.plugins.video_games.formats.errors import (
    MalformedFormat,
    UnsupportedFormat,
)


def _listing(stream: BinaryIO, size: int, **kwargs: object) -> SoundListing:
    if size < 12:
        raise MalformedFormat("truncated ISACT header")
    stream.seek(0)
    header = stream.read(12)
    if header[:4] != b"RIFF" or header[8:12] != b"isbf":
        raise UnsupportedFormat("not an ISACT bank")
    if struct.unpack_from("<I", header, 4)[0] + 8 != size:
        raise MalformedFormat("invalid ISACT RIFF size")
    return SoundListing((Sound("0", 0, size),))


def isb_format(
    decoder: Callable[[], VgmstreamDecoder] | None = None,
    limits: AudioLimits = DEFAULT_LIMITS,
) -> AudioFormat:
    stage_bank = bank_stage(".isb", "isb", decoder, limits.max_bank_bytes)

    def minimum_temporary(
        stream: BinaryIO,
        size: int,
        *,
        cancelled: Callable[[], bool] | None = None,
        volumes: OpenVolume | None = None,
    ) -> int:
        if size > limits.max_bank_bytes:
            return 0
        _listing(stream, size)
        decoder_instance(decoder)
        return size

    return AudioFormat(
        "isb",
        frozenset({".isb"}),
        12,
        lambda head: len(head) >= 12 and head[:4] == b"RIFF" and head[8:12] == b"isbf",
        refuse_whole_bank_reader,
        "vgmstream-r2168",
        _listing,
        stage=stage_bank,
        minimum_temporary=minimum_temporary,
    )
