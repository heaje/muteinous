"""Reader for streamed Bink Audio in cooked Unreal SoundWave exports."""

from __future__ import annotations

import struct
from collections.abc import Callable, Iterator
from typing import BinaryIO

from muteinous.core.audio.pcm import BLOCK_FRAMES, PCMFormat, checked_blocks
from muteinous.plugins.video_games.formats.audio.decode import (
    create_decoder,
    decode_packet,
    interleaved,
)
from muteinous.plugins.video_games.formats.errors import (
    DecodeFailed,
    MalformedFormat,
    ReadCancelled,
    UnsupportedFormat,
)


class BinkaReader:
    def __init__(
        self,
        stream: BinaryIO,
        size: int,
        *,
        cancelled: Callable[[], bool] | None = None,
    ) -> None:
        self.stream = stream
        self.size = size
        self.cancelled = cancelled
        if size < 28:
            raise MalformedFormat("truncated Bink Audio header")
        header = stream.read(28)
        if len(header) != 28 or header[:4] != b"ABEU":
            raise MalformedFormat("invalid Bink Audio header")
        version, channels, reserved = struct.unpack_from("<BBH", header, 4)
        self.rate, self.samples = struct.unpack_from("<II", header, 8)
        self.channels = channels
        (
            self.max_packet,
            flags,
            self.total_size,
            self.seek_count,
            self.frames_per_entry,
        ) = struct.unpack_from("<HHIHH", header, 16)
        if version != 1 or flags != 1 or reserved:
            raise UnsupportedFormat("unsupported Bink Audio header version or flags")
        if channels not in (1, 2):
            raise UnsupportedFormat("Bink Audio supports mono or stereo only")
        if (
            not self.rate
            or self.rate >= 1 << 31
            or not self.samples
            or not self.max_packet
        ):
            raise MalformedFormat("invalid Bink Audio header values")
        if self.total_size < 28 + self.seek_count * 2:
            raise MalformedFormat("invalid Bink Audio total size")
        if self.seek_count and not self.frames_per_entry:
            raise MalformedFormat("invalid Bink Audio seek table")
        self.header_seek_bytes = self.seek_count * 2
        if len(stream.read(self.header_seek_bytes)) != self.header_seek_bytes:
            raise MalformedFormat("truncated Bink Audio seek table")
        self._data_start = stream.tell()

    @property
    def info(self) -> PCMFormat:
        return PCMFormat(self.rate, self.channels, "f32", self.samples)

    @property
    def loop(self) -> tuple[int, int] | None:
        return None

    @property
    def native_encoding(self) -> str:
        return "binka"

    def _decoded_blocks(self) -> Iterator[bytes]:
        self.stream.seek(self._data_start)
        decoder = create_decoder("binkaudio_dct", b"2", self.rate, self.channels)
        frame_bytes = self.channels * 4
        total_decoded = 0
        emitted = 0
        accounted = 28 + self.header_seek_bytes
        seek_entries = 0

        def emit(packet: bytes | None) -> Iterator[bytes]:
            nonlocal total_decoded, emitted
            for frame in decode_packet(decoder, packet):
                if (
                    frame.sample_rate != self.rate
                    or frame.layout.nb_channels != self.channels
                ):
                    raise DecodeFailed("Bink Audio decoder output format mismatch")
                raw = interleaved(frame)
                if len(raw) != frame.samples * frame_bytes:
                    raise DecodeFailed("Bink Audio decoder output length mismatch")
                total_decoded += frame.samples
                available = min(total_decoded, self.samples) - emitted
                if available <= 0:
                    continue
                data = raw[: available * frame_bytes]
                emitted += available
                for offset in range(0, len(data), BLOCK_FRAMES * frame_bytes):
                    yield data[offset : offset + BLOCK_FRAMES * frame_bytes]

        while self.stream.tell() < self.size:
            if self.cancelled is not None and self.cancelled():
                raise ReadCancelled("Bink Audio decode cancelled")
            marker = self.stream.read(2)
            if not marker:
                break
            if marker == b"SE":
                rest = self.stream.read(13)
                if len(rest) != 13 or rest[:2] != b"EK":
                    raise MalformedFormat("truncated Bink Audio seek block")
                count = struct.unpack_from("<i", rest, 9)[0]
                if count <= 0 or count > (self.size - self.stream.tell()) // 2:
                    raise MalformedFormat("invalid Bink Audio seek block")
                entries = self.stream.read(count * 2)
                if len(entries) != count * 2:
                    raise MalformedFormat("truncated Bink Audio seek entries")
                seek_entries += count
                continue
            if marker != b"\x99\x99":
                raise MalformedFormat("invalid Bink Audio block marker")
            size_bytes = self.stream.read(2)
            if len(size_bytes) != 2:
                raise MalformedFormat("truncated Bink Audio block size")
            block_size = struct.unpack("<H", size_bytes)[0]
            block_header = 4
            if block_size == 0xFFFF:
                extra = self.stream.read(4)
                if len(extra) != 4:
                    raise MalformedFormat("truncated extended Bink Audio block")
                block_size, _block_samples = struct.unpack("<HH", extra)
                block_header = 8
            if (
                block_size == 0
                or block_size > self.max_packet
                or block_size > self.size - self.stream.tell()
            ):
                raise MalformedFormat("invalid Bink Audio block size")
            payload = self.stream.read(block_size)
            if len(payload) != block_size:
                raise MalformedFormat("truncated Bink Audio block")
            accounted += block_header + block_size
            yield from emit(struct.pack("<I", block_size) + payload)
        yield from emit(None)
        accounted += seek_entries * 2
        if accounted != self.total_size:
            raise MalformedFormat("Bink Audio total size mismatch")
        allowance = 480 if self.rate < 22_050 else 960 if self.rate < 44_100 else 1920
        if total_decoded < self.samples or total_decoded - self.samples >= allowance:
            raise DecodeFailed(
                "decoded Bink Audio frame count is inconsistent "
                f"({total_decoded} for {self.samples})"
            )

    def blocks(self) -> Iterator[bytes]:
        return checked_blocks(self.info, self._decoded_blocks())

    def close(self) -> None:
        """The caller owns the source stream."""
