"""Content-based search for SEAD banks in CRAF archives.

Nothing of the archive's own structure is used beyond its magic.
"""

from __future__ import annotations

import re
import struct
import zlib
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from typing import BinaryIO

from muteinous.plugins.video_games.formats.errors import MalformedFormat, ReadCancelled

MAGIC = b"CRAF"
BANK_MAGICS = (b"sabf", b"mabf")
BANK_HEADER_SIZE = 16
SEARCH_BLOCK = 1024 * 1024
PROBE_INPUT = 1024
IO_SIZE = 64 * 1024
CHUNK_HEADER_SIZE = 8
_ZLIB_HEADER = re.compile(rb"\x78[\x01\x5e\x9c\xda]")


@dataclass(frozen=True, slots=True)
class Candidate:
    offset: int
    compressed: bool
    declared: int


def check_cancelled(cancelled: Callable[[], bool] | None) -> None:
    if cancelled is not None and cancelled():
        raise ReadCancelled("CRAF read cancelled")


def _declared(header: bytes) -> int | None:
    if len(header) < BANK_HEADER_SIZE or header[:4] not in BANK_MAGICS:
        return None
    return int(struct.unpack_from("<I", header, 12)[0])


def _probe(data: bytes) -> int | None:
    try:
        header = zlib.decompressobj().decompress(data, BANK_HEADER_SIZE)
    except zlib.error:
        return None
    return _declared(header)


class BankSearch:
    """Candidates in offset order; skip_to() passes over an accepted bank."""

    def __init__(
        self,
        source: BinaryIO,
        size: int,
        cancelled: Callable[[], bool] | None = None,
    ) -> None:
        self.source = source
        self.size = size
        self.cancelled = cancelled
        self.position = len(MAGIC)

    def skip_to(self, offset: int) -> None:
        self.position = max(self.position, offset)

    def __iter__(self) -> Iterator[Candidate]:
        while self.position < self.size:
            check_cancelled(self.cancelled)
            start = self.position
            self.source.seek(start)
            data = self.source.read(min(SEARCH_BLOCK + PROBE_INPUT, self.size - start))
            if not data:
                raise MalformedFormat("truncated CRAF archive")
            limit = min(SEARCH_BLOCK, len(data))
            found = [
                (match.start(), True)
                for match in _ZLIB_HEADER.finditer(data, 0, limit + 1)
            ]
            for magic in BANK_MAGICS:
                end = limit + len(magic) - 1
                at = data.find(magic, 0, end)
                while at >= 0:
                    found.append((at, False))
                    at = data.find(magic, at + 1, end)
            for relative, compressed in sorted(found):
                offset = start + relative
                if offset < self.position:
                    continue
                check_cancelled(self.cancelled)
                declared = (
                    _probe(data[relative : relative + PROBE_INPUT])
                    if compressed
                    else _declared(data[relative : relative + BANK_HEADER_SIZE])
                )
                if declared is not None:
                    yield Candidate(offset, compressed, declared)
            self.position = max(self.position, start + limit)


def _inflate_stream(
    source: BinaryIO,
    position: int,
    bound: int,
    remaining: int,
    write: Callable[[bytes], object],
    cancelled: Callable[[], bool] | None,
) -> tuple[int, int]:
    """Inflate one stream within source positions [position, bound)."""
    decoder = zlib.decompressobj()
    produced = 0
    pending = b""
    while not decoder.eof:
        check_cancelled(cancelled)
        if not pending:
            source.seek(position)
            pending = source.read(max(0, min(IO_SIZE, bound - position)))
            position += len(pending)
        try:
            output = decoder.decompress(pending, min(IO_SIZE, remaining - produced + 1))
        except zlib.error as error:
            raise MalformedFormat("invalid or incomplete CRAF bank") from error
        if not output and not pending and not decoder.eof:
            raise MalformedFormat("incomplete CRAF bank")
        pending = decoder.unconsumed_tail
        produced += len(output)
        if produced > remaining:
            raise MalformedFormat("CRAF bank exceeds its declared size")
        write(output)
    return position - len(decoder.unused_data), produced


def inflate_bank(
    source: BinaryIO,
    offset: int,
    bound: int,
    declared: int,
    write: Callable[[bytes], object],
    *,
    base: int = 0,
    cancelled: Callable[[], bool] | None = None,
) -> int:
    """Inflate streams, aligning later chunks relative to the archive.

    offset and bound are source positions. base is the archive position of
    source position zero; each following stream starts after four-byte
    alignment and an uninterpreted eight-byte chunk header.
    """
    total = 0
    position = offset
    while True:
        end, produced = _inflate_stream(
            source, position, bound, declared - total, write, cancelled
        )
        total += produced
        if total == declared:
            return end
        if not produced:
            raise MalformedFormat("incomplete CRAF bank")
        position = ((base + end + 3) & ~3) - base + CHUNK_HEADER_SIZE
