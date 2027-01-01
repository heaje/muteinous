"""ISACT RIFF bank descriptor and staging."""

from __future__ import annotations

import struct
from collections.abc import Callable, Iterator
from itertools import count
from typing import BinaryIO

from muteinous.core.audio.limits import DEFAULT_LIMITS, AudioLimits
from muteinous.infrastructure.tools.vgmstream import VgmstreamDecoder
from muteinous.plugins.video_games.formats.audio.base import (
    AudioFormat,
    OpenVolume,
    Sound,
    SoundListing,
)
from muteinous.plugins.video_games.formats.audio.reading import read_exact, read_within
from muteinous.plugins.video_games.formats.audio.staged import (
    bank_stage,
    decoder_instance,
    refuse_whole_bank_reader,
)
from muteinous.plugins.video_games.formats.errors import (
    MalformedFormat,
    ReadCancelled,
    UnsupportedFormat,
)

_MAX_CHUNKS = 100_000


def _check_cancelled(cancelled: Callable[[], bool] | None) -> None:
    if cancelled is not None and cancelled():
        raise ReadCancelled("ISACT read cancelled")


def _may_hold_sound(
    stream: BinaryIO,
    start: int,
    end: int,
    chunks: Iterator[int],
    cancelled: Callable[[], bool] | None,
    *,
    in_folder: bool = False,
) -> bool:
    """Follow vgmstream r2168 src/meta/isb.c.

    Samples are LIST/samp at top level or inside one LIST/fldr; chunks are not
    padded. Doubtful structure may hold a sound so the decoder still reports
    the fault.
    """
    _check_cancelled(cancelled)
    position = start
    while position < end:
        _check_cancelled(cancelled)
        if end - position < 8:
            return True
        tag, length = struct.unpack(
            "<4sI",
            read_within(
                stream,
                position,
                8,
                end,
                outside="ISACT chunk exceeds bank",
                truncated="truncated ISACT chunk header",
            ),
        )
        if next(chunks) >= _MAX_CHUNKS or length > end - position - 8:
            return True
        body = position + 8
        chunk_end = body + length
        if tag == b"LIST":
            if length < 4:
                return True
            kind = read_exact(
                stream,
                4,
                "truncated ISACT LIST type",
                offset=body,
                check=lambda: _check_cancelled(cancelled),
            )
            if kind == b"samp":
                return True
            if kind == b"fldr":
                if in_folder or _may_hold_sound(
                    stream, body + 4, chunk_end, chunks, cancelled, in_folder=True
                ):
                    return True
        position = chunk_end
    return False


def _listing(
    stream: BinaryIO,
    size: int,
    *,
    cancelled: Callable[[], bool] | None = None,
) -> SoundListing:
    if size < 12:
        raise MalformedFormat("truncated ISACT header")
    stream.seek(0)
    header = stream.read(12)
    if header[:4] != b"RIFF" or header[8:12] != b"isbf":
        raise UnsupportedFormat("not an ISACT bank")
    if struct.unpack_from("<I", header, 4)[0] + 8 != size:
        raise MalformedFormat("invalid ISACT RIFF size")

    return (
        SoundListing((Sound("0", 0, size),))
        if _may_hold_sound(stream, 12, size, count(), cancelled)
        else SoundListing(())
    )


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
        _listing(stream, size, cancelled=cancelled)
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
