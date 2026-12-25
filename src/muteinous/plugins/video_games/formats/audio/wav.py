"""Bounded, read-only standalone PCM WAV decoding (Issue #79, D03/D16/D132)."""

import struct
from collections.abc import Callable, Iterator
from typing import BinaryIO

from muteinous.core.audio.pcm import (
    BLOCK_FRAMES,
    PCMFormat,
    Representation,
    checked_blocks,
)
from muteinous.plugins.video_games.formats.audio.base import AudioFormat, AudioReader
from muteinous.plugins.video_games.formats.errors import (
    MalformedFormat,
    ReadCancelled,
    UnsupportedFormat,
)

READ_WINDOW = 64 * 1024
_PCM_GUID = struct.pack("<I", 1) + b"\x00\x00\x10\x00\x80\x00\x00\xaa\x00\x38\x9b\x71"
_REPRESENTATIONS: dict[int, Representation] = {
    8: "u8",
    16: "s16",
    24: "s24",
    32: "s32",
}


class WAVReader:
    """Read a RIFF/WAVE stream sequentially, observing its raw bytes in order."""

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
        header = self._read(12)
        magic, riff_size, form = struct.unpack("<4sI4s", header)
        if magic in (b"RIFX", b"RF64"):
            raise UnsupportedFormat("Only little-endian RIFF WAV is supported")
        if magic != b"RIFF":
            raise MalformedFormat("Invalid RIFF signature")
        if form != b"WAVE":
            raise MalformedFormat("Invalid WAVE form")
        if riff_size + 8 != size:
            raise MalformedFormat("RIFF extent differs from source size")

        fmt: tuple[int, Representation, int, int, int, int] | None = None
        while True:
            if self._position() + 8 > size:
                raise MalformedFormat("Missing data chunk")
            chunk_id, chunk_size = struct.unpack("<4sI", self._read(8))
            self._check_chunk_extent(chunk_size)
            if chunk_id == b"fmt ":
                if fmt is not None:
                    raise MalformedFormat("Duplicate fmt chunk")
                fmt = self._parse_fmt(chunk_size)
                self._consume_pad(chunk_size)
            elif chunk_id == b"data":
                if fmt is None:
                    raise MalformedFormat("Data chunk precedes fmt chunk")
                frame_bytes, representation, rate, channels, mask, tag = fmt
                remainder = chunk_size % frame_bytes
                if remainder and not (chunk_size % 2 == 0 and remainder == 1):
                    raise MalformedFormat("Data size is not frame-aligned")
                self._data_size = chunk_size
                self._data_extra_pad = remainder
                self._data_remaining = chunk_size - remainder
                self._frame_bytes = frame_bytes
                self._info = PCMFormat(
                    rate,
                    channels,
                    representation,
                    (chunk_size - remainder) // frame_bytes,
                    mask,
                )
                rep = {
                    "u8": "u8",
                    "s16": "s16le",
                    "s24": "s24le",
                    "s32": "s32le",
                }[representation]
                self._native_encoding = (
                    f"wav-pcm-{rep}" if tag == 1 else f"wav-extensible-pcm-{rep}"
                )
                break
            else:
                self._skip(chunk_size)
                self._consume_pad(chunk_size)

    @property
    def info(self) -> PCMFormat:
        return self._info

    @property
    def loop(self) -> tuple[int, int] | None:
        return None

    @property
    def native_encoding(self) -> str:
        return self._native_encoding

    def _check(self) -> None:
        if self._cancelled is not None and self._cancelled():
            raise ReadCancelled("WAV decoding cancelled")

    def _read(self, count: int) -> bytes:
        self._check()
        data = self._stream.read(count)
        self._check()
        if len(data) != count:
            raise MalformedFormat("Truncated WAV structure")
        if self._observe is not None:
            self._observe(data)
        return data

    def _position(self) -> int:
        return self._stream.tell()

    def _check_chunk_extent(self, chunk_size: int) -> None:
        body_end = self._position() + chunk_size
        # Odd chunks at EOF may omit padding (producer variant); otherwise _consume_pad reads it.
        if body_end > self._size:
            raise MalformedFormat("WAV chunk exceeds source size")

    def _skip(self, count: int) -> None:
        while count:
            size = min(count, READ_WINDOW)
            self._read(size)
            count -= size

    def _consume_pad(self, chunk_size: int) -> None:
        if chunk_size & 1 and self._position() < self._size:
            self._read(1)

    def _parse_fmt(
        self, chunk_size: int
    ) -> tuple[int, Representation, int, int, int, int]:
        if chunk_size < 16:
            raise MalformedFormat("fmt chunk is too small")
        body = self._read(16)
        tag, channels, rate, byte_rate, block_align, bits = struct.unpack_from(
            "<HHIIHH", body
        )
        if channels == 0 or rate == 0:
            raise MalformedFormat("WAV channels and rate must be nonzero")
        if tag == 1:
            if chunk_size not in (16, 18):
                raise MalformedFormat("Invalid PCM fmt size")
            if chunk_size == 18 and struct.unpack("<H", self._read(2))[0] != 0:
                raise MalformedFormat("Nonzero PCM fmt extension")
            mask = 0
        elif tag == 0xFFFE:
            if chunk_size != 40:
                raise MalformedFormat("Invalid extensible fmt size")
            extension = self._read(24)
            cb_size = struct.unpack_from("<H", extension)[0]
            if cb_size != 22:
                raise MalformedFormat("Invalid extensible fmt size")
            valid_bits, mask = struct.unpack_from("<HI", extension, 2)
            if extension[8:24] != _PCM_GUID:
                raise UnsupportedFormat("Extensible subformat is not PCM")
            if valid_bits != bits:
                raise UnsupportedFormat("Valid bits differ from container bits")
            if mask and (mask > 0x3FFFF or mask.bit_count() != channels):
                raise UnsupportedFormat("Unsupported channel mask")
        else:
            raise UnsupportedFormat("WAV encoding is not integer PCM")

        if channels > 32:
            raise UnsupportedFormat("WAV channel count exceeds 32")
        representation = _REPRESENTATIONS.get(bits)
        if representation is None:
            raise UnsupportedFormat("Unsupported WAV PCM bit depth")
        frame_bytes = channels * (bits // 8)
        if block_align != frame_bytes:
            raise MalformedFormat("WAV block alignment is inconsistent")
        if byte_rate != rate * block_align:
            raise MalformedFormat("WAV byte rate is inconsistent")
        return frame_bytes, representation, rate, channels, mask, tag

    def _native_blocks(self) -> Iterator[bytes]:
        remaining = self._data_remaining
        while remaining:
            frames = min(remaining // self._frame_bytes, BLOCK_FRAMES)
            block = self._read(frames * self._frame_bytes)
            remaining -= len(block)
            yield block
        if self._data_extra_pad:
            if self._read(self._data_extra_pad) != b"\0":
                raise MalformedFormat("Nonzero producer padding byte in data chunk")
        self._consume_pad(self._data_size)
        while self._position() < self._size:
            if self._size - self._position() < 8:
                raise MalformedFormat("Incomplete trailing WAV chunk header")
            chunk_id, chunk_size = struct.unpack("<4sI", self._read(8))
            self._check_chunk_extent(chunk_size)
            if chunk_id in (b"fmt ", b"data"):
                raise MalformedFormat("Duplicate fmt or data chunk")
            self._skip(chunk_size)
            self._consume_pad(chunk_size)
        self._check()
        if self._position() != self._size:
            raise MalformedFormat("Unexpected trailing WAV data")

    def blocks(self) -> Iterator[bytes]:
        """Yield bounded PCM blocks and validate the entire native stream."""
        return checked_blocks(self.info, self._native_blocks())


def _matches_wav_head(head: bytes) -> bool:
    return len(head) >= 12 and head[:4] == b"RIFF" and head[8:12] == b"WAVE"


def _open_wav(
    stream: BinaryIO,
    size: int,
    *,
    observe: Callable[[bytes], None] | None = None,
    cancelled: Callable[[], bool] | None = None,
) -> AudioReader:
    """Route established compressed WAVE layouts; leave all others to WAVReader."""
    try:
        if cancelled is not None and cancelled():
            raise ReadCancelled("WAV decoding cancelled")
        position = 12
        while position + 8 <= size:
            if cancelled is not None and cancelled():
                raise ReadCancelled("WAV decoding cancelled")
            stream.seek(position)
            header = stream.read(8)
            if len(header) != 8:
                break
            chunk_size = struct.unpack_from("<I", header, 4)[0]
            if position + 8 + chunk_size > size:
                break
            if header[:4] == b"fmt ":
                if not 16 <= chunk_size <= 4096:
                    break
                body = stream.read(chunk_size)
                if len(body) != chunk_size:
                    break
                tag = struct.unpack_from("<H", body)[0]
                standard = (
                    (tag == 2 and chunk_size >= 50)
                    or (tag == 0x11 and chunk_size == 20)
                    or (tag == 0x55 and chunk_size == 30)
                ) or (
                    tag == 0xFFFE
                    and chunk_size == 52
                    and body[24:40] == bytes.fromhex("d242e147ba368d4d88fc61654f8c836c")
                )
                if standard:
                    from muteinous.plugins.video_games.formats.audio.wav_compressed import (
                        WAVCompressedReader,
                    )

                    stream.seek(0)
                    return WAVCompressedReader(
                        stream, size, observe=observe, cancelled=cancelled
                    )
                break
            if header[:4] == b"data":
                break
            position += 8 + chunk_size + (chunk_size & 1)
    except OSError:
        pass
    finally:
        stream.seek(0)
    return WAVReader(stream, size, observe=observe, cancelled=cancelled)


WAV_FORMAT = AudioFormat(
    id="wav",
    suffixes=frozenset({".wav"}),
    head_size=12,
    matches_head=_matches_wav_head,
    open=_open_wav,
)
