"""Bounded reader for media indexes in Wwise sound banks."""

from __future__ import annotations

import struct
from dataclasses import dataclass
from typing import BinaryIO, Callable

from muteinous.plugins.video_games.formats.audio.reading import read_exact
from muteinous.plugins.video_games.formats.errors import (
    MalformedFormat,
    ReadCancelled,
    UnsupportedFormat,
)

_MAX_CHUNKS = 4096
_MAX_MEDIA = 1_000_000


@dataclass(frozen=True, slots=True)
class BankMedia:
    """A media entry and its absolute position in the bank stream."""

    media_id: int
    offset: int
    size: int


def read_bank(
    stream: BinaryIO,
    offset: int,
    size: int,
    *,
    cancelled: Callable[[], bool] | None = None,
) -> tuple[BankMedia, ...]:
    """List indexed media in a bounded bank region, without reading DATA bytes."""
    if offset < 0 or size < 0:
        raise MalformedFormat("negative bank region")

    def check_cancelled() -> None:
        if cancelled is not None and cancelled():
            raise ReadCancelled("bank read cancelled")

    def read_at(at: int, count: int) -> bytes:
        check_cancelled()
        return read_exact(stream, count, "truncated bank", offset=at)

    try:
        stream.seek(0, 2)
        stream_length = stream.tell()
        if offset > stream_length or size > stream_length - offset:
            raise MalformedFormat("bank region extends past stream")
        end = offset + size
        if size < 8 or read_at(offset, 4) != b"BKHD":
            raise MalformedFormat("bank must start with BKHD")

        first_size = struct.unpack("<I", read_at(offset + 4, 4))[0]
        if first_size < 8:
            if struct.unpack(">I", struct.pack("<I", first_size))[0] >= 8:
                raise UnsupportedFormat("big-endian bank")
            raise MalformedFormat("short BKHD chunk")
        if first_size > size - 8:
            be_size = struct.unpack(">I", struct.pack("<I", first_size))[0]
            if be_size <= size - 8 and be_size >= 8:
                raise UnsupportedFormat("big-endian bank")
            raise MalformedFormat("truncated BKHD chunk")
        version_bytes = read_at(offset + 8, 4)
        version = struct.unpack("<I", version_bytes)[0]
        if version > 0xFFFF and struct.unpack(">I", version_bytes)[0] <= 0xFFFF:
            raise UnsupportedFormat("big-endian bank")
        if version <= 26:
            raise UnsupportedFormat("legacy bank version")

        didx_seen = False
        data_seen = False
        didx: list[tuple[int, int, int]] = []
        data_body = 0
        data_size = 0
        position = offset
        chunk_count = 0
        while position < end:
            check_cancelled()
            chunk_count += 1
            if end - position < 8:
                raise MalformedFormat("trailing or truncated bank chunk")
            header = read_at(position, 8)
            tag, chunk_size = header[:4], struct.unpack("<I", header[4:])[0]
            body = position + 8
            if chunk_size > end - body:
                raise MalformedFormat("truncated bank chunk")
            next_position = body + chunk_size
            if position == offset:
                if tag != b"BKHD" or chunk_size < 8:
                    raise MalformedFormat("invalid first bank chunk")
            elif tag == b"BKHD":
                raise MalformedFormat("duplicate BKHD chunk")
            if chunk_count > _MAX_CHUNKS:
                raise UnsupportedFormat(
                    "Wwise bank chunk count exceeds supported limit"
                )
            if tag == b"DIDX":
                if didx_seen:
                    raise MalformedFormat("duplicate DIDX chunk")
                didx_seen = True
                if chunk_size % 12:
                    raise MalformedFormat("invalid DIDX size")
                count = chunk_size // 12
                if count > _MAX_MEDIA:
                    raise UnsupportedFormat(
                        "Wwise bank media count exceeds supported limit"
                    )
                raw = read_at(body, chunk_size) if chunk_size else b""
                didx = [struct.unpack_from("<III", raw, i * 12) for i in range(count)]
            elif tag == b"DATA":
                if data_seen:
                    raise MalformedFormat("duplicate DATA chunk")
                data_seen = True
                data_body = body
                data_size = chunk_size
            position = next_position

        if position != end:
            raise MalformedFormat("bank chunks do not tile region")
        if not didx_seen:
            return ()
        ids: set[int] = set()
        result: list[BankMedia] = []
        if didx and not data_seen:
            raise MalformedFormat("DIDX entries have no DATA chunk")
        for media_id, relative, media_size in didx:
            check_cancelled()
            if media_id in ids:
                raise MalformedFormat("duplicate media id")
            ids.add(media_id)
            if relative > data_size or media_size > data_size - relative:
                raise MalformedFormat("media entry lies outside DATA")
            if media_size:
                result.append(BankMedia(media_id, data_body + relative, media_size))
        return tuple(result)
    except MalformedFormat, UnsupportedFormat, ReadCancelled:
        raise
    except (OSError, ValueError, TypeError, struct.error, OverflowError) as exc:
        raise MalformedFormat("invalid bank stream") from exc
