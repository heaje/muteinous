"""Bounded, read-only AST PCM16 decoding (Issue #53, D03/D16/D132)."""

import hashlib
import struct
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from typing import BinaryIO

from muteinous.core.audio.pcm import BLOCK_FRAMES, PCMFormat, checked_blocks

AST_SUFFIX = ".ast"
AST_SIGNATURE = b"STRM"
AST_PCM16_ENCODING = "ast-pcm-s16be-planar"


class MalformedAST(ValueError):
    """The supported structure is invalid or incomplete."""


class UnsupportedAST(ValueError):
    """The file uses a native variant not established by available evidence."""


class ASTCancelled(RuntimeError):
    """The caller cancelled decoding; no complete result may be accepted."""


class UnstableAST(OSError):
    """A channel plane differed when read again for source fingerprinting."""


@dataclass(frozen=True, slots=True)
class ASTMetadata:
    info: PCMFormat
    loop: tuple[int, int] | None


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
        header = self._read(64)
        (
            magic,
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
        if magic != AST_SIGNATURE:
            raise MalformedAST("Invalid STRM signature")
        if body != size - 64:
            raise MalformedAST("STRM length differs from source size")
        if (codec, bits, channels) != (1, 16, 2):
            raise UnsupportedAST("Only stereo signed PCM16 AST is supported")
        if header[36:] != bytes(4) + b"\x7f" + bytes(23):
            raise UnsupportedAST("Unverified STRM extension")
        if not rate or not frames or not first or first % 2 or first > frames * 2:
            raise MalformedAST("Invalid STRM rate, frames or block width")
        if flag == 0xFFFF:
            if not 0 <= start < end <= frames:
                raise MalformedAST("Invalid loop boundaries")
            loop: tuple[int, int] | None = (start, end)
        elif flag == 0:
            if start != 0 or end != frames:
                raise UnsupportedAST("Unverified non-looping metadata")
            loop = None
        else:
            raise UnsupportedAST("Unverified loop flag")
        self.metadata = ASTMetadata(PCMFormat(rate, 2, "s16", frames, 3), loop)
        self._first = first
        self._record(header)

    @property
    def info(self) -> PCMFormat:
        return self.metadata.info

    def _check(self) -> None:
        if self._cancelled is not None and self._cancelled():
            raise ASTCancelled("AST decoding cancelled")

    def _read(self, count: int) -> bytes:
        self._check()
        data = self._stream.read(count)
        self._check()
        if len(data) != count:
            raise MalformedAST("Truncated AST structure")
        return data

    def _record(self, data: bytes) -> None:
        if self._observe is not None:
            self._observe(data)

    def _native_blocks(self) -> Iterator[bytes]:
        remaining = self.info.frames
        while remaining:
            header = self._read(32)
            tag, width = struct.unpack_from(">4sI", header)
            if tag != b"BLCK" or not width or width % 2:
                raise MalformedAST("Invalid BLCK header")
            if any(header[8:]):
                raise UnsupportedAST("Unverified BLCK extension")
            frames = width // 2
            if frames != min(remaining, self._first // 2):
                raise MalformedAST("Inconsistent native block partition")
            payload = self._stream.tell()
            if payload + 2 * width > self._size:
                raise MalformedAST("Truncated BLCK payload")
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
                    raise UnstableAST("AST channel changed during decoding")
            self._stream.seek(payload + 2 * width)
            remaining -= frames
        self._check()
        if self._stream.tell() != self._size:
            raise MalformedAST("Unexpected trailing AST data")

    def blocks(self) -> Iterator[bytes]:
        """Exhaust the stream before accepting the metadata or fingerprint."""
        return checked_blocks(self.info, self._native_blocks())
