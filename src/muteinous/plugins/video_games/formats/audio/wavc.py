"""Bounded WAVC wrapper reader for libacm-decoded ACM bitstreams."""

import struct
from collections.abc import Callable, Iterator
from typing import BinaryIO

from muteinous.core.audio.pcm import PCMFormat
from muteinous.plugins.video_games.formats.audio.acm import (
    MAX_BLOCK_VALUES,
    ACMDecoder,
)
from muteinous.plugins.video_games.formats.audio.base import AudioFormat
from muteinous.plugins.video_games.formats.errors import (
    MalformedFormat,
    ReadCancelled,
    UnsupportedFormat,
)

READ_WINDOW = 64 * 1024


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
        self._decoder = ACMDecoder(
            self._read,
            acm_bytes - 14,
            level=level,
            rows=rows,
            total_values=total,
            info=self._info,
            cancelled=cancelled,
        )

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
        self._check()
        data = self._stream.read(count)
        self._check()
        if len(data) != count:
            raise MalformedFormat("Truncated WAVC/ACM source")
        self._position += count
        if self._observe is not None:
            self._observe(data)
        return data

    def blocks(self) -> Iterator[bytes]:
        return self._decoder.blocks()


def _matches_wavc_head(head: bytes) -> bool:
    return head.startswith(b"WAVC")


WAVC_FORMAT = AudioFormat(
    id="wavc",
    suffixes=frozenset({".wavc"}),
    head_size=4,
    matches_head=_matches_wavc_head,
    open=WAVCReader,
)
