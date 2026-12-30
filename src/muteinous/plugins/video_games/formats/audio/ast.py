"""Bounded, read-only AST PCM16 decoding (Issue #53, D03/D16/D132)."""

import hashlib
import struct
from collections.abc import Callable, Iterator
from typing import BinaryIO

from muteinous.core.audio.pcm import BLOCK_FRAMES, PCMFormat, checked_blocks
from muteinous.infrastructure.sources.fingerprints import UnstableSourceError
from muteinous.plugins.video_games.formats.audio.base import AudioFormat
from muteinous.plugins.video_games.formats.audio.reading import read_exact
from muteinous.plugins.video_games.formats.errors import (
    MalformedFormat,
    ReadCancelled,
    UnsupportedFormat,
)

AST_SUFFIX = ".ast"
AST_SIGNATURE = b"STRM"
AST_PCM16_ENCODING = "ast-pcm-s16be-planar"


class ASTReader:
    """Single-pass PCM reader over a caller-owned, seekable original handle.

    Native planes are accessed in bounded windows, not allocated according to
    the declared native block width. An optional observer receives every raw
    byte in file order. The second plane is reread for that observer and its
    digest is compared with the exact bytes used for decoding.
    """

    def __init__(
        self,
        stream: BinaryIO,
        size: int,
        *,
        observe: Callable[[bytes], None] | None = None,
        cancelled: Callable[[], bool] | None = None,
    ) -> None:
        self._stream = stream
        self._size = size
        self._observe = observe
        self._cancelled = cancelled
        head = self._read(min(len(AST_SIGNATURE), self._size))
        if head != AST_SIGNATURE:
            raise UnsupportedFormat("not an AST audio stream: no STRM signature")
        header = head + self._read(64 - len(head))
        (
            _,
            body,
            codec,
            bits,
            channels,
            flag,
            rate,
            frames,
            start,
            end,
            first,
        ) = struct.unpack_from(">4sI4H5I", header)
        if body != size - 64:
            raise MalformedFormat("STRM length differs from source size")
        if (codec, bits, channels) != (1, 16, 2):
            raise UnsupportedFormat("Only stereo signed PCM16 AST is supported")
        if header[36:] != bytes(4) + b"\x7f" + bytes(23):
            raise UnsupportedFormat("Unverified STRM extension")
        if not rate or not frames or not first or first % 2 or first > frames * 2:
            raise MalformedFormat("Invalid STRM rate, frames or block width")
        if flag == 0xFFFF:
            if not 0 <= start < end <= frames:
                raise MalformedFormat("Invalid loop boundaries")
            loop: tuple[int, int] | None = (start, end)
        elif flag == 0:
            if start != 0 or end != frames:
                raise UnsupportedFormat("Unverified non-looping metadata")
            loop = None
        else:
            raise UnsupportedFormat("Unverified loop flag")
        self._info = PCMFormat(rate, 2, "s16", frames, 3)
        self._loop = loop
        self._first = first
        self._record(header)

    @property
    def info(self) -> PCMFormat:
        return self._info

    @property
    def loop(self) -> tuple[int, int] | None:
        return self._loop

    @property
    def native_encoding(self) -> str:
        return AST_PCM16_ENCODING

    def _check(self) -> None:
        if self._cancelled is not None and self._cancelled():
            raise ReadCancelled("AST decoding cancelled")

    def _read(self, count: int) -> bytes:
        return read_exact(
            self._stream, count, "Truncated AST structure", check=self._check
        )

    def _record(self, data: bytes) -> None:
        if self._observe is not None:
            self._observe(data)

    def _native_blocks(self) -> Iterator[bytes]:
        remaining = self.info.frames
        while remaining:
            header = self._read(32)
            tag, width = struct.unpack_from(">4sI", header)
            if tag != b"BLCK" or not width or width % 2:
                raise MalformedFormat("Invalid BLCK header")
            if any(header[8:]):
                raise UnsupportedFormat("Unverified BLCK extension")
            frames = width // 2
            if frames != min(remaining, self._first // 2):
                raise MalformedFormat("Inconsistent native block partition")
            payload = self._stream.tell()
            if payload + 2 * width > self._size:
                raise MalformedFormat("Truncated BLCK payload")
            self._record(header)
            right_digest = hashlib.sha256()
            for offset in range(0, width, 2 * BLOCK_FRAMES):
                count = min(2 * BLOCK_FRAMES, width - offset)
                self._stream.seek(payload + offset)
                left = self._read(count)
                self._record(left)
                self._stream.seek(payload + width + offset)
                right = self._read(count)
                right_digest.update(right)
                pcm = bytearray(2 * count)
                pcm[0::4], pcm[1::4] = left[1::2], left[0::2]
                pcm[2::4], pcm[3::4] = right[1::2], right[0::2]
                yield bytes(pcm)
            if self._observe is not None:
                self._stream.seek(payload + width)
                observed = hashlib.sha256()
                for offset in range(0, width, 2 * BLOCK_FRAMES):
                    data = self._read(min(2 * BLOCK_FRAMES, width - offset))
                    observed.update(data)
                    self._record(data)
                if observed.digest() != right_digest.digest():
                    raise UnstableSourceError("AST channel changed during decoding")
            self._stream.seek(payload + 2 * width)
            remaining -= frames
        self._check()
        if self._stream.tell() != self._size:
            raise MalformedFormat("Unexpected trailing AST data")

    def blocks(self) -> Iterator[bytes]:
        """Exhaust the stream before accepting the metadata or fingerprint."""
        return checked_blocks(self.info, self._native_blocks())

    def close(self) -> None:
        """The caller owns the source stream."""


def _matches_ast_head(head: bytes) -> bool:
    return head.startswith(AST_SIGNATURE)


AST_FORMAT = AudioFormat(
    id="ast",
    suffixes=frozenset({AST_SUFFIX}),
    head_size=len(AST_SIGNATURE),
    matches_head=_matches_ast_head,
    open=ASTReader,
)
