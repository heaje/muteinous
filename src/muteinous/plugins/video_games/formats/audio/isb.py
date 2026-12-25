"""ISACT RIFF bank descriptor and staging."""

from __future__ import annotations

import struct
from collections.abc import Callable
from typing import BinaryIO

from muteinous.infrastructure.tools.vgmstream import VgmstreamDecoder
from muteinous.plugins.video_games.formats.audio.base import (
    AudioFormat,
    AudioReader,
    Sound,
    SoundListing,
    StageBank,
)
from muteinous.plugins.video_games.formats.audio.staged import StagedVgmstreamBank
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


def _no_plain_reader(
    stream: BinaryIO,
    size: int,
    *,
    observe: Callable[[bytes], None] | None = None,
    cancelled: Callable[[], bool] | None = None,
) -> AudioReader:
    raise UnsupportedFormat("bank formats do not have a whole-file reader")


def isb_format(
    decoder: Callable[[], VgmstreamDecoder] | None = None,
) -> AudioFormat:
    def stage(
        stream: BinaryIO,
        size: int,
        *,
        cancelled: Callable[[], bool] | None = None,
    ) -> StagedVgmstreamBank:
        return StagedVgmstreamBank(
            stream,
            size,
            ".isb",
            "isb",
            decoder,
            None,
            cancelled,
        )

    stage_bank: StageBank = stage
    return AudioFormat(
        "isb",
        frozenset({".isb"}),
        12,
        lambda head: len(head) >= 12 and head[:4] == b"RIFF" and head[8:12] == b"isbf",
        _no_plain_reader,
        "vgmstream-r2168",
        _listing,
        stage=stage_bank,
    )
