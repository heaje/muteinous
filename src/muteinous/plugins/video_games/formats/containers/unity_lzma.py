"""Lazy, bounded decoding for Unity's headerless LZMA1 streams."""

from __future__ import annotations

import lzma
import struct
import tempfile
from collections.abc import Callable
from threading import Lock
from typing import BinaryIO, cast

from muteinous.core.temporary_space import require_temporary_space, temporary_writes
from muteinous.plugins.video_games.formats.errors import (
    MalformedFormat,
    ReadCancelled,
    UnsupportedFormat,
)

LZMA_PROPERTIES_SIZE = 5
LZMA_BLOCK_MODE = 1
DICTIONARY_LIMIT = 64 * 1024 * 1024
SPOOL_THRESHOLD = 16 * 1024 * 1024
INPUT_CHUNK = 64 * 1024
OUTPUT_CHUNK = 1024 * 1024


def _decoder(properties: bytes) -> lzma.LZMADecompressor:
    if len(properties) < LZMA_PROPERTIES_SIZE:
        raise MalformedFormat("truncated Unity LZMA properties")
    dictionary_size = struct.unpack_from("<I", properties, 1)[0]
    if dictionary_size > DICTIONARY_LIMIT:
        raise UnsupportedFormat("Unity LZMA dictionary exceeds limit")
    try:
        return lzma.LZMADecompressor(
            format=lzma.FORMAT_ALONE, memlimit=DICTIONARY_LIMIT * 2
        )
    except lzma.LZMAError as error:
        raise MalformedFormat("invalid Unity LZMA properties") from error


def decompress_info(encoded: bytes, unpacked_size: int) -> bytes:
    """Decode one declared-size Unity LZMA stream."""
    decoder = _decoder(encoded[:LZMA_PROPERTIES_SIZE])
    try:
        result = decoder.decompress(
            encoded[:LZMA_PROPERTIES_SIZE]
            + struct.pack("<Q", unpacked_size)
            + encoded[LZMA_PROPERTIES_SIZE:],
            max_length=unpacked_size + 1,
        )
    except lzma.LZMAError as error:
        raise MalformedFormat("corrupt Unity LZMA block info") from error
    if len(result) != unpacked_size:
        raise MalformedFormat("invalid Unity LZMA block info size")
    return result


class UnityLzmaStore:
    """Append-only shared spool for sequentially decoded bundle data blocks."""

    def __init__(
        self,
        blocks: tuple[tuple[int, int, int, int], ...],
        cancelled: Callable[[], bool] | None,
    ) -> None:
        self.blocks = blocks
        self.lzma_blocks = tuple(
            (index, block)
            for index, block in enumerate(blocks)
            if block[3] == LZMA_BLOCK_MODE
        )
        self.block_offsets = [0] * len(blocks)
        self.order_by_index = [-1] * len(blocks)
        total = 0
        for order, (index, block) in enumerate(self.lzma_blocks):
            self.block_offsets[index] = total
            self.order_by_index[index] = order
            total += block[2]
        self.cancelled = cancelled
        self.lock = Lock()
        self.spool: BinaryIO | None = None
        self.decoded_total = 0
        self.current = 0
        self.decoder: lzma.LZMADecompressor | None = None
        self.properties = b""
        self.started = False
        self.consumed = 0
        self.produced = 0
        self.failure: Exception | None = None

    def _step(self, source: BinaryIO) -> None:
        _, (offset, compressed, unpacked, _) = self.lzma_blocks[self.current]
        if self.cancelled is not None and self.cancelled():
            raise ReadCancelled("Unity bundle reading cancelled")
        try:
            if self.decoder is None:
                source.seek(offset)
                properties = source.read(LZMA_PROPERTIES_SIZE)
                if len(properties) != LZMA_PROPERTIES_SIZE:
                    raise MalformedFormat("truncated Unity LZMA block properties")
                self.decoder = _decoder(properties)
                self.properties = properties
                self.consumed = LZMA_PROPERTIES_SIZE
            if self.decoder.needs_input:
                remaining_compressed = compressed - self.consumed
                if remaining_compressed <= 0:
                    raise MalformedFormat("truncated Unity LZMA data block")
                source.seek(offset + self.consumed)
                raw = source.read(min(INPUT_CHUNK, remaining_compressed))
                if not raw:
                    raise MalformedFormat("truncated Unity LZMA data block")
                self.consumed += len(raw)
                input_data = (
                    self.properties + struct.pack("<Q", unpacked) + raw
                    if not self.started
                    else raw
                )
                self.started = True
            else:
                input_data = b""
            output = self.decoder.decompress(
                input_data, max_length=min(OUTPUT_CHUNK, unpacked - self.produced)
            )
            if self.decoder.eof and self.produced + len(output) < unpacked:
                raise MalformedFormat("early end of Unity LZMA data block")
            if output:
                assert self.spool is not None
                self.spool.seek(self.decoded_total + self.produced)
                self.spool.write(output)
                self.produced += len(output)
            if self.produced == unpacked:
                self.decoded_total += unpacked
                self.current += 1
                self.decoder = None
                self.consumed = self.produced = 0
                self.started = False
        except ReadCancelled:
            raise
        except (MalformedFormat, UnsupportedFormat, OSError, lzma.LZMAError) as error:
            failure = (
                MalformedFormat("corrupt Unity LZMA data block")
                if isinstance(error, lzma.LZMAError)
                else error
            )
            self.failure = failure
            raise failure

    def read(self, index: int, offset: int, count: int, source: BinaryIO) -> bytes:
        order = self.order_by_index[index]
        if order < 0:
            raise MalformedFormat("Unity LZMA store received a non-LZMA block")
        _, block = self.lzma_blocks[order]
        unpacked = block[2]
        if offset < 0 or count < 0 or offset + count > unpacked:
            raise MalformedFormat("Unity LZMA block read exceeds block")
        target = self.block_offsets[index] + offset + count
        with self.lock:
            if self.spool is None:
                self.spool = cast(
                    BinaryIO,
                    tempfile.SpooledTemporaryFile(max_size=SPOOL_THRESHOLD),
                )
            written = self.decoded_total + self.produced
            if target > SPOOL_THRESHOLD and target > written:
                require_temporary_space(
                    target - (written if written > SPOOL_THRESHOLD else 0)
                )
            with temporary_writes():
                while self.decoded_total + self.produced < target:
                    if self.failure is not None:
                        raise self.failure.with_traceback(None)
                    if self.current >= len(self.blocks):
                        raise MalformedFormat("truncated Unity LZMA data")
                    self._step(source)
                if (
                    self.failure is not None
                    and target > self.decoded_total + self.produced
                ):
                    raise self.failure.with_traceback(None)
                start = self.block_offsets[index] + offset
                assert self.spool is not None
                self.spool.seek(start)
                data = self.spool.read(count)
                if len(data) != count:
                    raise MalformedFormat("truncated Unity LZMA spool")
                return data

    def close(self) -> None:
        with self.lock:
            if self.spool is not None:
                with temporary_writes():
                    self.spool.close()
                self.spool = None
            self.decoded_total = self.current = self.consumed = self.produced = 0
            self.decoder = None
            self.properties = b""
            self.started = False
            self.failure = None
