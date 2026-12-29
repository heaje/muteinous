"""Headerless aligned clips of bare Opus packets."""

import struct
from collections.abc import Callable, Iterator
from typing import BinaryIO

from muteinous.core.audio.pcm import BLOCK_FRAMES, PCMFormat, checked_blocks
from muteinous.plugins.video_games.formats.audio.base import (
    AudioFormat,
    Sound,
    SoundListing,
)
from muteinous.plugins.video_games.formats.audio.decode import (
    create_decoder,
    decode_packet,
    interleaved,
)
from muteinous.plugins.video_games.formats.errors import (
    MalformedFormat,
    ReadCancelled,
    UnsupportedFormat,
)

ALIGNMENT = 128
MIN_PACKET_BYTES = 2
MAX_PACKET_BYTES = 1276
MIN_PACKETS = 8
MAX_PACKETS = 400_000
MAX_CLIPS = 100_000
HEAD_SIZE = MIN_PACKETS * (2 + MAX_PACKET_BYTES)
_WINDOW = 64 * 1024


def _check(cancelled: Callable[[], bool] | None) -> None:
    if cancelled is not None and cancelled():
        raise ReadCancelled("Opus packet read cancelled")


class _Window:
    def __init__(self, stream: BinaryIO, size: int) -> None:
        self.stream, self.size = stream, size
        self.start, self.data = -1, b""

    def get(self, offset: int, count: int) -> bytes:
        if offset < 0 or count < 0 or offset + count > self.size:
            return b""
        if not (self.start <= offset and offset + count <= self.start + len(self.data)):
            self.start = offset
            self.stream.seek(offset)
            self.data = self.stream.read(min(_WINDOW, self.size - offset))
        return self.data[offset - self.start : offset - self.start + count]


def _packet_rule(length: int, packet: bytes, toc: int | None) -> bool:
    return (
        MIN_PACKET_BYTES <= abs(length) <= MAX_PACKET_BYTES
        and len(packet) == abs(length)
        and packet[0] & 3 == 0
        and (toc is None or packet[0] == toc)
    )


def _attempt(
    window: _Window, start: int, cancelled: Callable[[], bool] | None
) -> tuple[bool, int, int | None, int, int]:
    pos, count, toc = start, 0, None
    while pos < window.size and count < MAX_PACKETS:
        _check(cancelled)
        raw = window.get(pos, 2)
        if len(raw) != 2:
            break
        length = struct.unpack("<h", raw)[0]
        packet = window.get(pos + 2, abs(length))
        if not _packet_rule(length, packet, toc):
            break
        if toc is None:
            toc = packet[0]
        count += 1
        pos += 2 + abs(length)
        if length < 0:
            padding_end = min(
                (pos + ALIGNMENT - 1) // ALIGNMENT * ALIGNMENT, window.size
            )
            if any(window.get(pos, padding_end - pos)):
                return False, pos, toc, count, pos
            return count >= MIN_PACKETS, pos, toc, count, padding_end
    return False, pos, toc, count, pos


def _matches_head(head: bytes) -> bool:
    pos, count, toc, first_packet = 0, 0, None, None
    varied = False
    while pos < len(head):
        if len(head) - pos < 2:
            break
        length = struct.unpack_from("<h", head, pos)[0]
        if not MIN_PACKET_BYTES <= abs(length) <= MAX_PACKET_BYTES:
            return False
        end = pos + 2 + abs(length)
        if end > len(head):
            break
        packet = head[pos + 2 : end]
        if not _packet_rule(length, packet, toc):
            return False
        if first_packet is None:
            first_packet = packet
        elif packet != first_packet:
            varied = True
        toc = packet[0] if toc is None else toc
        count += 1
        pos = end
        if length < 0:
            padding_end = min(
                (pos + ALIGNMENT - 1) // ALIGNMENT * ALIGNMENT, len(head)
            )
            return count >= MIN_PACKETS and not any(head[pos:padding_end])
    return len(head) >= HEAD_SIZE and count >= MIN_PACKETS and varied


def _listing(
    stream: BinaryIO, size: int, *, cancelled: Callable[[], bool] | None = None
) -> SoundListing:
    window = _Window(stream, size)
    found, end, _, count, stopped = _attempt(window, 0, cancelled)
    if not found:
        return SoundListing(())
    sounds = [Sound("0", 0, end)]
    pos = (end + ALIGNMENT - 1) // ALIGNMENT * ALIGNMENT
    while pos < size:
        _check(cancelled)
        found, end, _, count, stopped = _attempt(window, pos, cancelled)
        if found:
            sounds.append(Sound(str(pos), pos, end - pos))
            if len(sounds) > MAX_CLIPS:
                raise UnsupportedFormat("Too many Opus packet clips")
            pos = (end + ALIGNMENT - 1) // ALIGNMENT * ALIGNMENT
        elif count >= MIN_PACKETS:
            pos = max(
                pos + ALIGNMENT, (stopped + ALIGNMENT - 1) // ALIGNMENT * ALIGNMENT
            )
        else:
            pos += ALIGNMENT
    return SoundListing(tuple(sounds))


def _samples_per_frame(toc: int) -> int:
    config = toc >> 3
    if config < 12:
        return (480, 960, 1920, 2880)[config % 4]
    if config < 16:
        return (480, 960)[config % 2]
    return (120, 240, 480, 960)[config % 4]


class OpusPacketsReader:
    def __init__(
        self,
        stream: BinaryIO,
        size: int,
        *,
        observe: Callable[[bytes], None] | None = None,
        cancelled: Callable[[], bool] | None = None,
    ) -> None:
        self.stream, self.size, self.cancelled = stream, size, cancelled
        self._toc = None
        self._count = 0
        terminated = False
        pos = 0
        while pos < size and self._count < MAX_PACKETS:
            _check(cancelled)
            stream.seek(pos)
            raw = stream.read(2)
            if len(raw) != 2:
                raise MalformedFormat("Truncated Opus packet length")
            length = struct.unpack("<h", raw)[0]
            packet = stream.read(abs(length))
            if observe is not None:
                observe(raw)
                observe(packet)
            if not _packet_rule(length, packet, self._toc):
                raise MalformedFormat("Invalid Opus packet")
            self._toc = packet[0] if self._toc is None else self._toc
            self._count += 1
            pos += 2 + abs(length)
            if length < 0:
                terminated = True
                break
        if pos != size or not terminated or self._count < MIN_PACKETS:
            raise MalformedFormat("Invalid Opus clip")
        assert self._toc is not None
        channels = 2 if self._toc & 4 else 1
        self.info = PCMFormat(
            48000, channels, "f32", self._count * _samples_per_frame(self._toc)
        )

    @property
    def loop(self) -> None:
        return None

    @property
    def native_encoding(self) -> str:
        return "opus"

    def blocks(self) -> Iterator[bytes]:
        channels = self.info.channels
        extradata = (
            b"OpusHead"
            + bytes((1, channels))
            + bytes(2)
            + struct.pack("<IhB", 48000, 0, 0)
        )
        decoder = create_decoder("opus", extradata, 48000, channels)

        def decoded() -> Iterator[bytes]:
            pos = 0
            while pos < self.size:
                _check(self.cancelled)
                self.stream.seek(pos)
                length = struct.unpack("<h", self.stream.read(2))[0]
                packet = self.stream.read(abs(length))
                pos += 2 + abs(length)
                for frame in decode_packet(decoder, packet):
                    yield interleaved(frame)
            for frame in decode_packet(decoder, None):
                yield interleaved(frame)

        def bounded() -> Iterator[bytes]:
            frames = 0
            for data in decoded():
                frames += len(data) // self.info.frame_bytes
                if frames > self.info.frames:
                    raise MalformedFormat(
                        "Decoded Opus frame count differs from packet count"
                    )
                for offset in range(0, len(data), BLOCK_FRAMES * self.info.frame_bytes):
                    yield data[offset : offset + BLOCK_FRAMES * self.info.frame_bytes]
            if frames != self.info.frames:
                raise MalformedFormat(
                    "Decoded Opus frame count differs from packet count"
                )

        try:
            yield from checked_blocks(self.info, bounded())
        except ValueError as error:
            raise MalformedFormat("Invalid decoded Opus PCM block") from error

    def close(self) -> None:
        """The caller owns the stream."""


def _open(
    stream: BinaryIO,
    size: int,
    *,
    observe: Callable[[bytes], None] | None = None,
    cancelled: Callable[[], bool] | None = None,
) -> OpusPacketsReader:
    return OpusPacketsReader(stream, size, observe=observe, cancelled=cancelled)


OPUS_PACKETS_FORMAT = AudioFormat(
    "opus-packets", frozenset(), HEAD_SIZE, _matches_head, _open, sounds=_listing
)
