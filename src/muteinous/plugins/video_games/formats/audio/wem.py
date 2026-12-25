"""Bounded Wwise media inspection and vgmstream-backed PCM reading."""

from __future__ import annotations

import struct
import tempfile
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import BinaryIO

from muteinous.core.audio.pcm import BLOCK_FRAMES, PCMFormat, checked_blocks
from muteinous.infrastructure.tools import ToolCancelled, ToolError, ToolUnavailable
from muteinous.infrastructure.tools.vgmstream import VgmstreamDecoder
from muteinous.plugins.video_games.formats.audio.base import AudioFormat
from muteinous.plugins.video_games.formats.errors import (
    DecoderUnavailable,
    IncompleteMedia,
    MalformedFormat,
    ReadCancelled,
    UnsupportedFormat,
)

MAX_WEM_BYTES = 512 * 1024 * 1024
_CODECS = {
    1: "pcm",
    0xFFFE: "pcm",
    2: "adpcm",
    0x69: "adpcm",
    0x161: "xwma",
    0x162: "xwma",
    0x165: "xma2",
    0x166: "xma2",
    0xAAC0: "aac",
    0xFFF0: "dsp",
    0xFFFB: "hevag",
    0xFFFC: "atrac9",
    0xFFFF: "vorbis",
    0x3039: "opus-nx",
    0x3040: "opus",
    0x3041: "opus-wem",
    0x8311: "ptadpcm",
}


def _check(cancelled: Callable[[], bool] | None) -> None:
    if cancelled is not None and cancelled():
        raise ReadCancelled("Wwise decoding cancelled")


def inspect_wem(
    stream: BinaryIO, size: int, *, cancelled: Callable[[], bool] | None = None
) -> tuple[str, int, int]:
    """Validate Wwise chunk extents without reading the audio payload."""
    if size > MAX_WEM_BYTES:
        raise UnsupportedFormat("Wwise media exceeds the 512 MiB limit")
    if size < 12:
        raise MalformedFormat("Truncated Wwise RIFF header")
    stream.seek(0)
    header = stream.read(12)
    if len(header) != 12:
        raise MalformedFormat("Truncated Wwise RIFF header")
    magic, _, form = struct.unpack("<4sI4s", header)
    if magic == b"RIFX":
        raise UnsupportedFormat("Big-endian console Wwise media is unsupported")
    if magic != b"RIFF":
        raise UnsupportedFormat("Wwise media is not RIFF audio")
    if form not in (b"WAVE", b"XWMA"):
        raise MalformedFormat("Invalid Wwise RIFF/WAVE form")
    position = 12
    fmt: tuple[str, int, int] | None = None
    data_seen = False
    xma_chunk = False
    count = 0
    while position < size:
        _check(cancelled)
        if size - position < 8:
            stream.seek(position)
            tail = stream.read(size - position)
            if any(tail):
                raise MalformedFormat("Nonzero trailing Wwise bytes")
            break
        stream.seek(position)
        chunk_header = stream.read(8)
        if len(chunk_header) != 8:
            raise MalformedFormat("Truncated Wwise chunk header")
        chunk, length = struct.unpack("<4sI", chunk_header)
        body = position + 8
        end = body + length
        if end > size:
            if chunk == b"data":
                raise IncompleteMedia("Wwise audio data is truncated")
            raise MalformedFormat("Wwise chunk exceeds source size")
        count += 1
        if count > 100_000:
            raise MalformedFormat("Too many Wwise chunks")
        if chunk == b"XMA2":
            xma_chunk = True
        if chunk == b"fmt ":
            if fmt is not None:
                raise MalformedFormat("Duplicate Wwise fmt chunk")
            if length < 16:
                raise MalformedFormat("Wwise fmt chunk is too small")
            raw = stream.read(16)
            tag, channels, rate = struct.unpack_from("<HHI", raw)
            if not 1 <= channels <= 32 or rate <= 0:
                raise MalformedFormat("Invalid Wwise channel count or sample rate")
            codec = _CODECS.get(tag)
            if codec is None:
                raise UnsupportedFormat(f"Unsupported Wwise codec tag 0x{tag:04x}")
            fmt = (codec, channels, rate)
        elif chunk == b"data":
            if data_seen:
                raise MalformedFormat("Duplicate Wwise data chunk")
            if length == 0:
                raise MalformedFormat("Empty Wwise audio data")
            data_seen = True
        position = end
    if fmt is None:
        if xma_chunk:
            raise UnsupportedFormat("Wwise XMA2 chunk lacks a supported fmt chunk")
        raise MalformedFormat("Missing Wwise fmt chunk")
    if not data_seen:
        raise MalformedFormat("Missing Wwise data chunk")
    return fmt


def _matches_wem(head: bytes) -> bool:
    if len(head) < 40 or head[:4] not in (b"RIFF", b"RIFX"):
        return False
    if head[8:12] not in (b"WAVE", b"XWMA") or head[12:16] != b"fmt ":
        return False
    size = struct.unpack_from("<I", head, 16)[0]
    tag = struct.unpack_from("<H", head, 20)[0]
    return (
        tag in {0xFFFF, 0x3039, 0x3040, 0x3041, 0x8311, 0xFFF0, 0xFFFB, 0xFFFC, 0xAAC0}
        or (tag == 0xFFFE and size == 0x18)
        or (tag == 1 and size == 0x18)
        or (tag == 2 and size in {0x14, 0x18, 0x28})
        or (tag == 0x69 and size in {0x18, 0x28})
    )


class WEMReader:
    """Stage private media, decode it, and retain only bounded PCM blocks."""

    def __init__(
        self,
        stream: BinaryIO,
        size: int,
        *,
        observe: Callable[[bytes], None] | None = None,
        cancelled: Callable[[], bool] | None = None,
        decoder: Callable[[], VgmstreamDecoder] | None = None,
    ) -> None:
        if size > MAX_WEM_BYTES:
            raise UnsupportedFormat("Wwise media exceeds the 512 MiB limit")
        temporary = tempfile.TemporaryFile()
        try:
            with tempfile.TemporaryDirectory() as directory:
                source = Path(directory) / "media.wem"
                stream.seek(0)
                remaining = size
                with source.open("wb") as staged:
                    while remaining:
                        _check(cancelled)
                        block = stream.read(min(64 * 1024, remaining))
                        if not block:
                            raise MalformedFormat("Short Wwise source")
                        staged.write(block)
                        if observe is not None:
                            observe(block)
                        remaining -= len(block)
                    if stream.read(1):
                        raise MalformedFormat("Long Wwise source")
                with source.open("rb") as staged_input:
                    codec, channels, _rate = inspect_wem(
                        staged_input, size, cancelled=cancelled
                    )
                if decoder is None:
                    raise DecoderUnavailable(
                        "vgmstream r2168 is not set up; it is downloaded only after approval; Windows x64 only"
                    )
                try:
                    tool = decoder()
                except ToolUnavailable as error:
                    raise DecoderUnavailable(str(error)) from error
                try:
                    decoded = tool.decode(source, Path(directory), cancelled=cancelled)
                except ToolCancelled as error:
                    raise ReadCancelled(str(error)) from error
                except ToolUnavailable as error:
                    raise DecoderUnavailable(str(error)) from error
                except ToolError as error:
                    raise MalformedFormat(str(error)) from error
                if "Wwise" not in decoded.source_format:
                    raise UnsupportedFormat("vgmstream did not identify Wwise media")
                self._info = decoded.pcm
                if self._info.channels != channels:
                    raise MalformedFormat(
                        "Decoded Wwise channel count differs from header"
                    )
                # Use the decoder's PCM rate; vgmstream r2168 reports 48 kHz for Wwise Opus
                # regardless of the header rate, so comparing the two would reject valid output.
                self._loop = decoded.loop
                self._encoding = f"wwise-{codec}"
                self._cancelled = cancelled
                with decoded.path.open("rb") as wav:
                    wav.seek(decoded.data_offset)
                    remaining = self._info.frames * self._info.frame_bytes
                    while remaining:
                        block = wav.read(min(64 * 1024, remaining))
                        if not block:
                            raise MalformedFormat("Truncated decoded PCM")
                        temporary.write(block)
                        remaining -= len(block)
            temporary.seek(0)
        except BaseException:
            temporary.close()
            raise
        self._pcm = temporary

    @property
    def info(self) -> PCMFormat:
        return self._info

    @property
    def loop(self) -> tuple[int, int] | None:
        return self._loop

    @property
    def native_encoding(self) -> str:
        return self._encoding

    def blocks(self) -> Iterator[bytes]:
        def read_blocks() -> Iterator[bytes]:
            remaining = self.info.frames
            while remaining:
                _check(self._cancelled)
                count = min(BLOCK_FRAMES, remaining) * self.info.frame_bytes
                block = self._pcm.read(count)
                if len(block) != count:
                    raise MalformedFormat("Truncated decoded PCM")
                remaining -= count // self.info.frame_bytes
                yield block

        return checked_blocks(self.info, read_blocks())


def wem_format(
    decoder: Callable[[], VgmstreamDecoder] | None = None,
) -> AudioFormat:
    """Build the Wwise descriptor and bind its optional approved decoder."""
    return AudioFormat(
        id="wem",
        suffixes=frozenset({".wem"}),
        head_size=40,
        matches_head=_matches_wem,
        open=lambda stream, size, **kwargs: WEMReader(
            stream, size, decoder=decoder, **kwargs
        ),
        decoder="vgmstream-r2168",
    )
