"""FSB and FMOD bank indexing."""

from __future__ import annotations

import struct
from collections.abc import Callable
from functools import partial
from typing import BinaryIO

from muteinous.core.audio.limits import DEFAULT_LIMITS, AudioLimits, describe_limit
from muteinous.infrastructure.tools.vgmstream import VgmstreamDecoder
from muteinous.plugins.video_games.formats.audio.base import (
    AudioFormat,
    OpenVolume,
    Sound,
    SoundListing,
    SoundProblem,
)
from muteinous.plugins.video_games.formats.audio.reading import read_within
from muteinous.plugins.video_games.formats.audio.staged import (
    MAX_BANK_SOUNDS,
    bank_stage,
    decoder_instance,
    refuse_whole_bank_reader,
)
from muteinous.plugins.video_games.formats.errors import (
    MalformedFormat,
    ReadCancelled,
    UnsupportedFormat,
)

_MAX_BANKS = 100_000
_MAX_CHUNKS = 100_000


def _minimum_bank(
    listing_function: Callable[..., SoundListing],
    decoder: Callable[[], VgmstreamDecoder] | None,
    stream: BinaryIO,
    size: int,
    *,
    max_bytes: int,
    cancelled: Callable[[], bool] | None = None,
    volumes: OpenVolume | None = None,
) -> int:
    decoder_instance(decoder)
    listing = listing_function(stream, size, cancelled=cancelled)
    try:
        return max(
            (
                sound.size
                for sound in listing.sounds
                if sound.size <= max_bytes
                and 0 <= sound.offset <= size
                and sound.size <= size - sound.offset
            ),
            default=0,
        )
    finally:
        if listing.release is not None:
            listing.release()


def _check(cancelled: Callable[[], bool] | None) -> None:
    if cancelled is not None and cancelled():
        raise ReadCancelled("bank listing cancelled")


def _read(stream: BinaryIO, offset: int, count: int, size: int) -> bytes:
    return read_within(
        stream,
        offset,
        count,
        size,
        outside="bank structure exceeds source size",
        truncated="truncated bank structure",
    )


def _skip_zeros(
    stream: BinaryIO, start: int, end: int, cancelled: Callable[[], bool] | None
) -> tuple[int, bool]:
    position = start
    while position < end:
        _check(cancelled)
        block = _read(stream, position, min(64 * 1024, end - position), end)
        for index, byte in enumerate(block):
            if byte:
                return position + index, position + index - start <= 256
        position += len(block)
    return end, True


def fsb_size(
    stream: BinaryIO,
    offset: int,
    end: int,
    cancelled: Callable[[], bool] | None,
    *,
    max_bytes: int,
) -> tuple[int, int]:
    _check(cancelled)
    magic = _read(stream, offset, 4, end)
    if magic not in (b"FSB1", b"FSB2", b"FSB3", b"FSB4", b"FSB5"):
        raise MalformedFormat("invalid FSB bank magic")
    if magic == b"FSB5":
        prefix = _read(stream, offset, 0x18, end)
        version, count, headers, names, data = struct.unpack_from("<5I", prefix, 4)
        if version not in (0, 1):
            raise MalformedFormat("unsupported FSB5 version")
        header_size = 0x40 if version == 0 else 0x3C
        _read(stream, offset, header_size, end)
        total = header_size + headers + names + data
    else:
        header_size = {
            b"FSB1": 0x10,
            b"FSB2": 0x10,
            b"FSB3": 0x18,
            b"FSB4": 0x30,
        }[magic]
        header = _read(stream, offset, header_size, end)
        if magic == b"FSB1":
            count, data = struct.unpack_from("<II", header, 4)
            total = header_size + 0x40 * count + data
        else:
            count, headers, data = struct.unpack_from("<3I", header, 4)
            total = header_size + headers + data
            if magic in (b"FSB3", b"FSB4"):
                flags = struct.unpack_from("<I", header, 0x14)[0]
                if flags & 4:
                    raise UnsupportedFormat(
                        "encrypted FSB sample data is not supported"
                    )
    if count > MAX_BANK_SOUNDS:
        raise UnsupportedFormat("FSB sample count exceeds supported limit")
    if total > end - offset:
        raise MalformedFormat("truncated FSB bank")
    if total > max_bytes:
        raise UnsupportedFormat(f"bank exceeds the {describe_limit(max_bytes)} limit")
    return total, count


def _fsb_chain(
    stream: BinaryIO,
    start: int,
    end: int,
    cancelled: Callable[[], bool] | None,
    *,
    strict_first: bool,
    max_bytes: int,
) -> tuple[list[tuple[int, int]], list[Exception]]:
    banks: list[tuple[int, int]] = []
    problems: list[Exception] = []
    position = start
    first = True
    while position < end:
        _check(cancelled)
        trimmed, within_limit = _skip_zeros(stream, position, end, cancelled)
        if trimmed == end:
            break
        if trimmed != position:
            if not within_limit:
                problems.append(
                    UnsupportedFormat(
                        "data after the FSB5 banks is not read"
                        if not banks
                        else "data after the FSB bank is not read"
                    )
                )
                break
            position = trimmed
        try:
            length, count = fsb_size(
                stream, position, end, cancelled, max_bytes=max_bytes
            )
        except (MalformedFormat, UnsupportedFormat) as error:
            if strict_first and first:
                raise
            problems.append(
                UnsupportedFormat("data after the FSB5 banks is not read")
                if banks
                else error
            )
            break
        first = False
        if count:
            banks.append((position, length))
            if len(banks) > _MAX_BANKS:
                raise UnsupportedFormat("too many FSB banks")
        position += length
    return banks, problems


def _fsb_listing(
    stream: BinaryIO,
    size: int,
    *,
    cancelled: Callable[[], bool] | None = None,
    max_bytes: int,
) -> SoundListing:
    magic = _read(stream, 0, 4, size)
    if magic == b"FSB5":
        banks, errors = _fsb_chain(
            stream, 0, size, cancelled, strict_first=True, max_bytes=max_bytes
        )
    else:
        length, count = fsb_size(stream, 0, size, cancelled, max_bytes=max_bytes)
        banks = [(0, length)] if count else []
        errors = []
        trailing, _ = _skip_zeros(stream, length, size, cancelled)
        if trailing < size:
            errors.append(UnsupportedFormat("data after the FSB bank is not read"))
    sounds = tuple(
        Sound(str(index), offset, length)
        for index, (offset, length) in enumerate(banks)
    )
    problems = tuple(
        SoundProblem(f"skipped{index}", error) for index, error in enumerate(errors)
    )
    return SoundListing(sounds, problems)


def _fmod_listing(
    stream: BinaryIO,
    size: int,
    *,
    cancelled: Callable[[], bool] | None = None,
    max_bytes: int,
) -> SoundListing:
    if (
        size < 12
        or _read(stream, 0, 4, size) != b"RIFF"
        or _read(stream, 8, 4, size) != b"FEV "
    ):
        raise UnsupportedFormat("not an FMOD bank")
    riff_end = struct.unpack("<I", _read(stream, 4, 4, size))[0] + 8
    if not 12 <= riff_end <= size:
        raise MalformedFormat("invalid FMOD RIFF size")
    position = 12
    chunks = 0
    sounds: list[Sound] = []
    problems: list[SoundProblem] = []
    while position < riff_end:
        _check(cancelled)
        chunks += 1
        if chunks > _MAX_CHUNKS or riff_end - position < 8:
            raise MalformedFormat("invalid or excessive FMOD chunks")
        tag, length = struct.unpack("<4sI", _read(stream, position, 8, riff_end))
        body = position + 8
        chunk_end = body + length
        next_position = chunk_end + (length & 1)
        if next_position > riff_end:
            raise MalformedFormat("FMOD RIFF chunk exceeds file")
        if tag == b"SND ":
            payload, padding_ok = _skip_zeros(stream, body, chunk_end, cancelled)
            if (
                payload == chunk_end
                or chunk_end - payload < 4
                or not padding_ok
                or _read(stream, payload, 4, chunk_end) != b"FSB5"
            ):
                problems.append(
                    SoundProblem(
                        f"skipped{len(problems)}",
                        UnsupportedFormat(
                            "SND data is not FSB5 (encrypted or unsupported)"
                        ),
                    )
                )
            else:
                banks, errors = _fsb_chain(
                    stream,
                    payload,
                    chunk_end,
                    cancelled,
                    strict_first=False,
                    max_bytes=max_bytes,
                )
                for offset, bank_size in banks:
                    sounds.append(Sound(str(len(sounds)), offset, bank_size))
                problems.extend(
                    SoundProblem(f"skipped{len(problems) + index}", error)
                    for index, error in enumerate(errors)
                )
        position = next_position
    return SoundListing(tuple(sounds), tuple(problems))


def fsb_format(
    decoder: Callable[[], VgmstreamDecoder] | None = None,
    limits: AudioLimits = DEFAULT_LIMITS,
) -> AudioFormat:
    listing = partial(_fsb_listing, max_bytes=limits.max_bank_bytes)
    stage_bank = bank_stage(".fsb", "fsb", decoder, limits.max_bank_bytes)
    return AudioFormat(
        "fsb",
        frozenset({".fsb"}),
        4,
        lambda head: head.startswith((b"FSB1", b"FSB2", b"FSB3", b"FSB4", b"FSB5")),
        refuse_whole_bank_reader,
        "vgmstream-r2168",
        listing,
        stage=stage_bank,
        minimum_temporary=lambda stream, size, **kwargs: _minimum_bank(
            listing,
            decoder,
            stream,
            size,
            max_bytes=limits.max_bank_bytes,
            cancelled=kwargs.get("cancelled"),
        ),
    )


def fmod_format(
    decoder: Callable[[], VgmstreamDecoder] | None = None,
    limits: AudioLimits = DEFAULT_LIMITS,
) -> AudioFormat:
    listing = partial(_fmod_listing, max_bytes=limits.max_bank_bytes)
    stage_bank = bank_stage(".fsb", "fmod", decoder, limits.max_bank_bytes)
    return AudioFormat(
        "fmod",
        frozenset({".bank"}),
        12,
        lambda head: len(head) >= 12 and head[:4] == b"RIFF" and head[8:12] == b"FEV ",
        refuse_whole_bank_reader,
        "vgmstream-r2168",
        listing,
        stage=stage_bank,
        minimum_temporary=lambda stream, size, **kwargs: _minimum_bank(
            listing,
            decoder,
            stream,
            size,
            max_bytes=limits.max_bank_bytes,
            cancelled=kwargs.get("cancelled"),
        ),
    )
