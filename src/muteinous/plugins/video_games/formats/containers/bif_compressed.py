"""Lazy, bounded decompression for the two compressed Infinity Engine BIFs."""

from __future__ import annotations

import struct
import tempfile
import threading
import zlib
from collections.abc import Callable
from contextlib import contextmanager
from typing import BinaryIO, Iterator, cast

from muteinous.core.audio.limits import describe_limit
from muteinous.core.temporary_space import require_temporary_space, temporary_writes
from muteinous.plugins.video_games.formats.errors import (
    MalformedFormat,
    ReadCancelled,
    UnsupportedFormat,
)

SINGLE_STREAM_SIGNATURE = b"BIF V1.0"
BLOCK_STREAM_SIGNATURE = b"BIFCV1.0"
COMPRESSED_SIGNATURES = (SINGLE_STREAM_SIGNATURE, BLOCK_STREAM_SIGNATURE)
SPOOL_LIMIT = 8 * 1024 * 1024
IO_SIZE = 64 * 1024


class DecompressedBIF:
    """A lazy decompressed archive with independent seekable read views."""

    def __init__(
        self,
        source: BinaryIO,
        source_size: int,
        max_bytes: int,
        cancelled: Callable[[], bool] | None = None,
    ) -> None:
        self.source = source
        self.source_size = source_size
        self.cancelled = cancelled
        self.lock = threading.RLock()
        self.produced = 0
        self.closed = False
        if source_size < 12:
            raise MalformedFormat("Truncated compressed BIF header")
        source.seek(0)
        signature = source.read(8)
        if len(signature) != 8 or signature not in COMPRESSED_SIGNATURES:
            raise MalformedFormat("Unknown compressed BIF signature")
        if signature == SINGLE_STREAM_SIGNATURE:
            prefix = source.read(4)
            if len(prefix) != 4:
                raise MalformedFormat("Truncated compressed BIF header")
            name_length = struct.unpack("<I", prefix)[0]
            if name_length > source_size - 20:
                raise MalformedFormat("Compressed BIF name exceeds archive size")
            source.seek(12 + name_length)
            tail = source.read(8)
            if len(tail) != 8:
                raise MalformedFormat("Truncated compressed BIF header")
            self.size, self.compressed_size = struct.unpack("<II", tail)
            self.data_position = 20 + name_length
            self.block_mode = False
            if self.compressed_size > source_size - self.data_position:
                raise MalformedFormat("Compressed BIF stream exceeds archive size")
        else:
            raw = source.read(4)
            if len(raw) != 4:
                raise MalformedFormat("Truncated compressed BIF header")
            self.size = struct.unpack("<I", raw)[0]
            self.data_position = 12
            self.block_mode = True
            self.compressed_size = 0
        if self.size > max_bytes:
            raise UnsupportedFormat(
                f"Compressed BIF exceeds the {describe_limit(max_bytes)} limit"
            )
        self.spool = tempfile.SpooledTemporaryFile(max_size=SPOOL_LIMIT)
        self.finished = self.size == 0

    def _check_cancelled(self) -> None:
        if self.cancelled is not None and self.cancelled():
            raise ReadCancelled("Compressed BIF read cancelled")

    def _stream(self, expected: int, bound: int) -> int:
        decoder = zlib.decompressobj()
        made = 0
        remaining_input = bound
        pending = b""
        while not decoder.eof:
            self._check_cancelled()
            if not pending and remaining_input:
                amount = min(IO_SIZE, remaining_input)
                self.source.seek(self.data_position)
                pending = self.source.read(amount)
                if not pending:
                    raise MalformedFormat("Truncated compressed BIF stream")
                self.data_position += len(pending)
                remaining_input -= len(pending)
            try:
                output = decoder.decompress(pending, min(IO_SIZE, expected - made + 1))
            except zlib.error as error:
                raise MalformedFormat("Invalid compressed BIF stream") from error
            pending = decoder.unconsumed_tail
            if output:
                made += len(output)
                if made > expected or self.produced + len(output) > self.size:
                    raise MalformedFormat("Compressed BIF exceeds declared size")
                with temporary_writes():
                    self.spool.seek(self.produced)
                    self.spool.write(output)
                self.produced += len(output)
            if not pending and remaining_input == 0 and not decoder.eof:
                raise MalformedFormat("Incomplete compressed BIF stream")
            if decoder.unused_data:
                raise MalformedFormat("Compressed BIF stream has excess data")
        if made != expected:
            raise MalformedFormat("Compressed BIF stream size mismatch")
        if remaining_input:
            raise MalformedFormat("Compressed BIF stream size mismatch")
        return bound - remaining_input

    def _inflate_step(self) -> None:
        if not self.block_mode:
            self._stream(self.size, self.compressed_size)
            self.finished = True
            return
        if self.produced == self.size:
            self.finished = True
            return
        if self.source_size - self.data_position < 8:
            raise MalformedFormat("Truncated compressed BIF block header")
        self.source.seek(self.data_position)
        raw = self.source.read(8)
        if len(raw) != 8:
            raise MalformedFormat("Truncated compressed BIF block header")
        output_size, compressed_size = struct.unpack("<II", raw)
        self.data_position += 8
        if output_size == 0 or output_size > self.size - self.produced:
            raise MalformedFormat("Compressed BIF block size mismatch")
        if compressed_size > self.source_size - self.data_position:
            raise MalformedFormat("Compressed BIF block exceeds archive size")
        self._stream(output_size, compressed_size)
        if self.produced == self.size:
            self.finished = True

    def _ensure(self, end: int) -> None:
        with self.lock:
            while self.produced < end and not self.finished:
                self._inflate_step()

    def finish(self) -> None:
        if self.size > SPOOL_LIMIT:
            require_temporary_space(self.size)
        self._ensure(self.size)
        if self.produced != self.size:
            raise MalformedFormat("Compressed BIF size mismatch")

    def view(self) -> BinaryIO:
        return cast(BinaryIO, _BIFView(self))

    def close(self) -> None:
        with self.lock:
            if not self.closed:
                self.closed = True
                self.spool.close()


class _BIFView:
    def __init__(self, archive: DecompressedBIF) -> None:
        self.archive = archive
        self.position = 0

    def tell(self) -> int:
        return self.position

    def seek(self, offset: int, whence: int = 0) -> int:
        target = (
            offset
            if whence == 0
            else self.position + offset
            if whence == 1
            else self.archive.size + offset
        )
        if whence not in (0, 1, 2) or target < 0:
            raise ValueError("invalid seek")
        self.position = target
        return target

    def read(self, size: int = -1) -> bytes:
        if self.archive.closed:
            raise ValueError("I/O operation on closed BIF")
        end = (
            self.archive.size
            if size < 0
            else min(self.archive.size, self.position + size)
        )
        self.archive._ensure(end)
        with self.archive.lock:
            self.archive.spool.seek(self.position)
            data = self.archive.spool.read(max(0, end - self.position))
        self.position += len(data)
        return data


@contextmanager
def bif_data_view(
    source: BinaryIO,
    source_size: int,
    max_bytes: int,
    *,
    cancelled: Callable[[], bool] | None = None,
) -> Iterator[tuple[BinaryIO, int]]:
    """Yield a plain or lazily decompressed BIF view and its logical size."""
    source.seek(0)
    signature = source.read(8)
    source.seek(0)
    if signature not in COMPRESSED_SIGNATURES:
        yield source, source_size
        return
    archive = DecompressedBIF(source, source_size, max_bytes, cancelled)
    try:
        yield archive.view(), archive.size
    finally:
        archive.close()
