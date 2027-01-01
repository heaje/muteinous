"""Reader for bounded UE4 streamed Opus packet framing."""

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


def _extradata(channels: int) -> bytes:
    return (
        b"OpusHead"
        + bytes((1, channels))
        + b"\0\0"
        + struct.pack("<I", 48000)
        + b"\0\0\0"
    )


class UE4OpusReader:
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
        if size < 17:
            raise MalformedFormat("invalid UE4 Opus stream size")
        if size > 128 * 1024 * 1024:
            raise UnsupportedFormat("UE4 Opus stream exceeds the size limit")
        self._start = stream.tell()
        stream.seek(0, 2)
        if stream.tell() != self._start + size:
            raise MalformedFormat("UE4 Opus stream size does not match its source")
        stream.seek(self._start)
        header = self._read_exact(17, "truncated UE4 Opus header")
        if header[:8] != b"UE4OPUS\0":
            raise MalformedFormat("invalid UE4 Opus stream")
        self.rate = struct.unpack_from("<H", header, 8)[0]
        self.samples = struct.unpack_from("<I", header, 10)[0]
        self.channels = header[14]
        self._packet_count = struct.unpack_from("<H", header, 15)[0]
        if self.rate != 48000 or self.channels not in (1, 2):
            raise UnsupportedFormat("unsupported UE4 Opus rate or channel count")
        if self._packet_count == 0:
            raise MalformedFormat("invalid UE4 Opus frame count")

        end = self._start + size
        for _ in range(self._packet_count):
            self._check("UE4 Opus reading cancelled")
            length_bytes = self._read_exact(2, "truncated UE4 Opus packet length")
            length = struct.unpack("<H", length_bytes)[0]
            if length == 0 or stream.tell() + length > end:
                raise MalformedFormat("invalid UE4 Opus packet length")
            stream.seek(length, 1)
        if stream.tell() != end:
            raise MalformedFormat("trailing UE4 Opus bytes")

        stream.seek(self._start + 17)
        first_length = struct.unpack(
            "<H", self._read_exact(2, "truncated UE4 Opus packet length")
        )[0]
        first_packet = self._read_exact(first_length, "truncated UE4 Opus packet")
        decoder = create_decoder(
            "libopus", _extradata(self.channels), 48000, self.channels
        )
        decoded = decode_packet(decoder, first_packet)
        if not decoded:
            raise DecodeFailed("UE4 Opus first packet produced no audio")
        self._first_packet_frames = sum(
            len(interleaved(frame)) // (2 * self.channels) for frame in decoded
        )
        self._skip = self._first_packet_frames // 8
        if self.samples <= self._skip:
            raise DecodeFailed("UE4 Opus sample count is too small")
        self._info = PCMFormat(
            self.rate, self.channels, "s16", self.samples - self._skip
        )

    def _read_exact(self, size: int, detail: str) -> bytes:
        data = self.stream.read(size)
        if len(data) != size:
            raise MalformedFormat(detail)
        return data

    def _check(self, detail: str = "UE4 Opus decoding cancelled") -> None:
        if self.cancelled is not None and self.cancelled():
            raise ReadCancelled(detail)

    @property
    def info(self) -> PCMFormat:
        return self._info

    @property
    def loop(self) -> tuple[int, int] | None:
        return None

    @property
    def native_encoding(self) -> str:
        return "opus"

    def _frames(self, decoder: object) -> Iterator[object]:
        self.stream.seek(self._start + 17)
        for _ in range(self._packet_count):
            self._check()
            length = struct.unpack(
                "<H", self._read_exact(2, "truncated UE4 Opus packet length")
            )[0]
            packet = self._read_exact(length, "truncated UE4 Opus packet")
            yield from decode_packet(decoder, packet)
        self._check()
        yield from decode_packet(decoder, None)

    def _decoded(self) -> Iterator[bytes]:
        decoder = create_decoder(
            "libopus", _extradata(self.channels), 48000, self.channels
        )
        total = 0
        emitted = 0
        skip = self._skip
        for frame in self._frames(decoder):
            data = interleaved(frame)
            frames = len(data) // self.info.frame_bytes
            begin = max(0, skip - total)
            end = min(frames, begin + self.info.frames - emitted)
            total += frames
            if end > begin:
                payload = data[
                    begin * self.info.frame_bytes : end * self.info.frame_bytes
                ]
                emitted += end - begin
                for pos in range(0, len(payload), BLOCK_FRAMES * self.info.frame_bytes):
                    yield payload[pos : pos + BLOCK_FRAMES * self.info.frame_bytes]
        if emitted != self.info.frames:
            raise DecodeFailed("UE4 Opus decoded sample count is inconsistent")
        if (
            total < self.samples
            or total >= self.samples + 2 * self._first_packet_frames
        ):
            raise DecodeFailed("UE4 Opus decoder output length is inconsistent")

    def blocks(self) -> Iterator[bytes]:
        return checked_blocks(self.info, self._decoded())

    def close(self) -> None:
        """The caller owns the source stream."""
