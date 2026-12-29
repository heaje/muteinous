"""Bounded WAVC wrapper reader using FFmpeg's ACM decoder."""

import struct
from collections.abc import Callable, Iterator
from typing import BinaryIO

from muteinous.core.audio.pcm import PCMFormat, checked_blocks
from muteinous.plugins.video_games.formats.audio.acm import (
    MAX_BLOCK_VALUES,
    decode_acm,
)
from muteinous.plugins.video_games.formats.audio.base import AudioFormat
from muteinous.plugins.video_games.formats.audio.reading import read_exact
from muteinous.plugins.video_games.formats.errors import (
    MalformedFormat,
    ReadCancelled,
    UnsupportedFormat,
)


class WAVCReader:
    """Read WAVC structure and expose bounded interleaved signed PCM16 blocks."""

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
        self._position = 0
        header = self._read(28)
        magic, version, pcm_bytes, acm_bytes, offset, channels, bits, rate, _ = (
            struct.unpack("<4s4sIIIHHHH", header)
        )
        if magic != b"WAVC":
            raise MalformedFormat("Invalid WAVC signature")
        if version != b"V1.0" or offset != 28 or bits != 16:
            raise MalformedFormat("Unsupported WAVC header")
        if size < 42 or offset + acm_bytes != size:
            raise MalformedFormat("WAVC length differs from source size")
        if not channels or not rate:
            raise MalformedFormat("WAVC channels and rate must be nonzero")

        acm_header = self._read(14)
        signature, total, acm_channels, acm_rate, packed = struct.unpack(
            "<4sIHHH", acm_header
        )
        if signature != b"\x97\x28\x03\x01":
            raise MalformedFormat("Invalid ACM signature")
        if not total:
            raise MalformedFormat("ACM sample count is zero")
        if acm_channels not in (1, 2) or channels not in (1, 2):
            raise UnsupportedFormat("Only mono or stereo WAVC is supported")
        if channels != acm_channels or rate != acm_rate:
            raise UnsupportedFormat("WAVC and ACM channel or rate fields disagree")
        if total % channels:
            raise MalformedFormat("ACM sample count is not channel-aligned")
        if pcm_bytes != total * 2:
            raise MalformedFormat("WAVC decoded byte count is inconsistent")
        level, rows = packed & 0xF, packed >> 4
        if not rows:
            raise MalformedFormat("ACM block has zero rows")
        if rows * (1 << level) > MAX_BLOCK_VALUES:
            raise UnsupportedFormat("ACM block exceeds the supported size cap")
        self._info = PCMFormat(rate, channels, "s16", total // channels, 0)
        self._extradata = acm_header
        self._compressed_remaining = acm_bytes - 14
        self._total_values = total
        self._block_values = rows * (1 << level)
        self._chunk = max(1, (20 + 5 * (1 << level)) // 8 - 1)

    @property
    def info(self) -> PCMFormat:
        return self._info

    @property
    def loop(self) -> tuple[int, int] | None:
        return None

    @property
    def native_encoding(self) -> str:
        return "wavc-acm"

    def _check(self) -> None:
        if self._cancelled is not None and self._cancelled():
            raise ReadCancelled("WAVC decoding cancelled")

    def _read(self, count: int) -> bytes:
        data = read_exact(
            self._stream, count, "Truncated WAVC/ACM source", check=self._check
        )
        self._position += count
        if self._observe is not None:
            self._observe(data)
        return data

    def blocks(self) -> Iterator[bytes]:
        return checked_blocks(self._info, self._native_blocks())

    def close(self) -> None:
        """The caller owns the source stream."""

    def _native_blocks(self) -> Iterator[bytes]:
        yield from decode_acm(
            self._extradata,
            self._info,
            self._total_values,
            self._block_values,
            self._chunk,
            self._compressed_remaining,
            self._read,
            self._check,
        )


def _matches_wavc_head(head: bytes) -> bool:
    return head.startswith(b"WAVC")


WAVC_FORMAT = AudioFormat(
    id="wavc",
    suffixes=frozenset({".wavc"}),
    head_size=4,
    matches_head=_matches_wavc_head,
    open=WAVCReader,
)
