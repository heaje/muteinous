"""Bounded MPEG Layer III reader (iTunSMPB is not interpreted).

MPEG-2/2.5 files with FFmpeg's Lavf tag can retain 529 samples because the
tag's encoded delay is 47 rather than libmp3lame's 576-sample delay.
"""

import struct
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from typing import BinaryIO

from muteinous.core.audio.pcm import BLOCK_FRAMES, PCMFormat, checked_blocks
from muteinous.plugins.video_games.formats.audio.base import AudioFormat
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

_BITRATES = {
    1: (0, 32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320),
    2: (0, 8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160),
}
_RATES = (44100, 48000, 32000)
_READ_WINDOW = 64 * 1024
MP3_DECODER_DELAY = 529
MPEG1_SAMPLES_PER_FRAME = 1152
MPEG2_SAMPLES_PER_FRAME = 576
MAX_APEV2_TRAILER_BYTES = 16 * 1024 * 1024
ID3V2_HEADER_SIZE = 10
ID3V2_FOOTER_SIZE = 10
ID3V24_FOOTER_FLAG = 0x10
ID3V1_SIZE = 128
ID3V1_TAG_PLUS_SIZE = 227
APEV2_HEADER_FOOTER_SIZE = 32
XING_TOC_SIZE = 100
LAME_DELAY_FIELD_OFFSET = 21
VBRI_OFFSET = 36
MP3_HEAD_SIZE = 1450


@dataclass(frozen=True, slots=True)
class _Header:
    version: int
    rate: int
    channels: int
    samples: int
    size: int


@dataclass(frozen=True, slots=True)
class MP3Layout:
    rate: int
    channels: int
    frames: int
    _version: int
    _audio_frames: int
    _delay: int = 0
    _skip_first: bool = False
    _gapless: bool = False


def _header(data: bytes) -> _Header | None:
    if len(data) < 4:
        return None
    value = int.from_bytes(data[:4], "big")
    if value >> 21 != 0x7FF:
        return None
    version_bits = (value >> 19) & 3
    layer = (value >> 17) & 3
    bitrate_index = (value >> 12) & 15
    rate_index = (value >> 10) & 3
    if version_bits == 1 or layer == 0 or rate_index == 3:
        return None
    if layer != 1:
        raise UnsupportedFormat("Only MPEG Layer III is supported")
    if bitrate_index == 0:
        raise UnsupportedFormat("Free-format MP3 is unsupported")
    if bitrate_index == 15:
        return None
    version = {3: 1, 2: 2, 0: 25}[version_bits]
    rate = _RATES[rate_index] // (1 if version == 1 else 2 if version == 2 else 4)
    channels = 1 if (value >> 6) & 3 == 3 else 2
    bitrate = _BITRATES[1 if version == 1 else 2][bitrate_index] * 1000
    samples = MPEG1_SAMPLES_PER_FRAME if version == 1 else MPEG2_SAMPLES_PER_FRAME
    size = samples // 8 * bitrate // rate + ((value >> 9) & 1)
    return _Header(
        version,
        rate,
        channels,
        samples,
        size,
    )


def _matches_mp3_head(head: bytes) -> bool:
    pos = 0
    while pos < len(head):
        if head[pos : pos + 3] == b"ID3":
            if len(head) - pos < ID3V2_HEADER_SIZE:
                return False
            size_bytes = head[pos + 6 : pos + 10]
            if any(byte & 0x80 for byte in size_bytes):
                return False
            end = (
                pos
                + ID3V2_HEADER_SIZE
                + sum(byte << shift for byte, shift in zip(size_bytes, (21, 14, 7, 0)))
            )
            if head[pos + 3] not in (2, 3, 4) or head[pos + 4] == 0xFF:
                return False
            if head[pos + 3] == 4 and head[pos + 5] & ID3V24_FOOTER_FLAG:
                if len(head) < end + ID3V2_FOOTER_SIZE or head[end : end + 3] != b"3DI":
                    return False
                if (
                    head[end + 3 : end + ID3V2_FOOTER_SIZE]
                    != head[pos + 3 : pos + ID3V2_HEADER_SIZE]
                ):
                    return False
                end += ID3V2_FOOTER_SIZE
            if end >= len(head):
                return False
            pos = end
        elif head[pos] == 0:
            pos += 1
        else:
            try:
                first = _header(head[pos : pos + 4])
            except UnsupportedFormat:
                return False
            if first is None or len(head) < pos + first.size + 4:
                return False
            try:
                second = _header(head[pos + first.size : pos + first.size + 4])
            except UnsupportedFormat:
                return False
            return bool(
                second
                and (first.version, first.rate, first.channels)
                == (second.version, second.rate, second.channels)
            )
    return False


def inspect_mp3(read: Callable[[int], bytes], length: int) -> MP3Layout:
    """Inspect a bounded, frame-only range; iTunSMPB is intentionally ignored."""
    if length <= 0:
        raise MalformedFormat("MP3 has no audio frames")
    offset = 0
    first: _Header | None = None
    count = 0
    delay = padding = 0
    skip = False
    gapless = False
    xing_count: int | None = None
    while offset < length:
        head_size = min(4, length - offset)
        raw = read(head_size)
        if len(raw) != head_size:
            raise MalformedFormat("Truncated MP3 frame header")
        if raw == bytes(head_size):
            _consume_zero_tail(read, length - offset - head_size)
            offset = length
            break
        if head_size != 4:
            raise MalformedFormat("Truncated MP3 frame header")
        header = _header(raw)
        if header is None:
            raise MalformedFormat("Invalid MP3 frame header")
        if first is None:
            first = header
        elif (header.version, header.rate, header.channels) != (
            first.version,
            first.rate,
            first.channels,
        ):
            raise UnsupportedFormat("MP3 stream changes version, rate, or channels")
        if header.size < 4 or offset + header.size > length:
            raise MalformedFormat("Truncated MP3 frame")
        rest = read(header.size - 4)
        if len(rest) != header.size - 4:
            raise MalformedFormat("Truncated MP3 frame")
        frame = raw + rest
        if count == 0:
            side_information_size = (
                17
                if header.version == 1 and header.channels == 1
                else 32
                if header.version == 1
                else 9
                if header.channels == 1
                else 17
            )
            xoff = 4 + side_information_size
            if frame[xoff : xoff + 4] in (b"Xing", b"Info"):
                skip = True
                if xoff + 8 > len(frame):
                    raise MalformedFormat("Truncated Xing header")
                flags = struct.unpack_from(">I", frame, xoff + 4)[0]
                cursor = xoff + 8
                if flags & 1:
                    if cursor + 4 > len(frame):
                        raise MalformedFormat("Truncated Xing frame count")
                    xing_count = struct.unpack_from(">I", frame, cursor)[0]
                if flags & 1:
                    cursor += 4
                if flags & 2:
                    cursor += 4
                if flags & 4:
                    cursor += XING_TOC_SIZE
                if flags & 8:
                    cursor += 4
                if cursor > len(frame):
                    raise MalformedFormat("Truncated Xing metadata")
                if frame[cursor : cursor + 4] in (b"LAME", b"Lavf", b"Lavc"):
                    packed = frame[
                        cursor + LAME_DELAY_FIELD_OFFSET : cursor
                        + LAME_DELAY_FIELD_OFFSET
                        + 3
                    ]
                    if len(packed) == 3:
                        delay = (packed[0] << 4) | (packed[1] >> 4)
                        padding = ((packed[1] & 15) << 8) | packed[2]
                        gapless = True
            elif frame[VBRI_OFFSET : VBRI_OFFSET + 4] == b"VBRI":
                skip = True
        count += 1
        offset += header.size
    if first is None or count == int(skip):
        raise MalformedFormat("MP3 has no audio frames")
    if xing_count is not None and xing_count != count - 1:
        raise MalformedFormat("Xing frame count differs from the MP3 stream")
    trim_start = delay + MP3_DECODER_DELAY if gapless else 0
    trim_end = max(padding - MP3_DECODER_DELAY, 0) if gapless else 0
    total = (count - int(skip)) * first.samples - trim_start - trim_end
    if total < 0:
        raise MalformedFormat("MP3 gapless trimming exceeds decoded length")
    return MP3Layout(
        first.rate,
        first.channels,
        total,
        first.version,
        count - int(skip),
        delay if gapless else 0,
        skip,
        gapless,
    )


def _consume_zero_tail(read: Callable[[int], bytes], remaining: int) -> None:
    while remaining:
        amount = min(remaining, _READ_WINDOW)
        data = read(amount)
        if len(data) != amount or any(data):
            raise MalformedFormat("Unexpected bytes after MP3 frame run")
        remaining -= amount


def mp3_blocks(
    read: Callable[[int], bytes], length: int, layout: MP3Layout
) -> Iterator[bytes]:
    """Decode one whole Layer III frame per packet and emit exact bounded PCM."""
    decoder = create_decoder("mp3float", b"", layout.rate, layout.channels)
    remaining = length
    produced = 0
    emitted = 0
    trim_start = layout._delay + MP3_DECODER_DELAY if layout._gapless else 0
    packet_index = 0
    pending = bytearray()
    block_bytes = BLOCK_FRAMES * layout.channels * 4
    while remaining:
        header_size = min(4, remaining)
        header_bytes = read(header_size)
        if len(header_bytes) != header_size:
            raise MalformedFormat("Truncated MP3 frame header")
        if header_bytes == bytes(header_size):
            _consume_zero_tail(read, remaining - header_size)
            remaining = 0
            break
        if header_size != 4:
            raise MalformedFormat("Truncated MP3 frame header")
        header = _header(header_bytes)
        if header is None or header.size > remaining:
            raise MalformedFormat("Invalid or truncated MP3 frame")
        frame = header_bytes + read(header.size - 4)
        if len(frame) != header.size:
            raise MalformedFormat("Truncated MP3 frame")
        remaining -= header.size
        if layout._skip_first and packet_index == 0:
            packet_index += 1
            continue
        packet_index += 1
        for decoded in decode_packet(decoder, frame):
            raw = interleaved(decoded)
            frames = len(raw) // (layout.channels * 4)
            if frames != header.samples:
                raise MalformedFormat(
                    "MP3 packet decoded to an unexpected sample count"
                )
            lo = min(frames, max(0, trim_start - produced))
            hi = min(frames, max(lo, trim_start + layout.frames - produced))
            if lo < hi:
                pending.extend(raw[lo * layout.channels * 4 : hi * layout.channels * 4])
            produced += frames
            while len(pending) >= block_bytes:
                yield bytes(pending[:block_bytes])
                del pending[:block_bytes]
            emitted += hi - lo
    for decoded in decode_packet(decoder, None):
        if len(interleaved(decoded)) != 0:
            raise MalformedFormat("MP3 decoder emitted samples while flushing")
    if (
        produced
        != layout._audio_frames
        * (MPEG1_SAMPLES_PER_FRAME if layout._version == 1 else MPEG2_SAMPLES_PER_FRAME)
        or emitted != layout.frames
    ):
        raise MalformedFormat(
            "MP3 decoder output differs from the inspected frame count"
        )
    if pending:
        yield bytes(pending)


class MP3Reader:
    """Read MP3 framing without invoking FFmpeg's container reader."""

    def __init__(
        self,
        stream: BinaryIO,
        size: int,
        *,
        observe: Callable[[bytes], None] | None = None,
        cancelled: Callable[[], bool] | None = None,
    ) -> None:
        self._stream, self._size, self._observe, self._cancelled = (
            stream,
            size,
            observe,
            cancelled,
        )
        self._start, self._end = self._boundaries()
        stream.seek(0)
        self._consume_observed(self._start)
        self._layout = inspect_mp3(self._read_observed, self._end - self._start)
        self._consume_observed(size - self._end)
        self._info = PCMFormat(
            self._layout.rate, self._layout.channels, "f32", self._layout.frames
        )

    def _check(self) -> None:
        if self._cancelled is not None and self._cancelled():
            raise ReadCancelled("MP3 reading cancelled")

    def _read_observed(self, n: int) -> bytes:
        self._check()
        data = self._stream.read(n)
        self._check()
        if len(data) != n:
            raise MalformedFormat("Truncated MP3 source")
        if self._observe is not None:
            self._observe(data)
        return data

    def _consume_observed(self, count: int) -> None:
        while count:
            amount = min(count, _READ_WINDOW)
            self._read_observed(amount)
            count -= amount

    def _boundaries(self) -> tuple[int, int]:
        start = self._leading_end()
        position = start
        first: _Header | None = None
        while position < self._size:
            amount = min(4, self._size - position)
            raw = self._read_at(position, amount)
            if amount < 4:
                if not any(raw):
                    break
                raise MalformedFormat("Truncated MP3 frame header")
            header = _header(raw)
            if header is None:
                break
            if first is None:
                first = header
            elif (header.version, header.rate, header.channels) != (
                first.version,
                first.rate,
                first.channels,
            ):
                raise UnsupportedFormat("MP3 stream changes version, rate, or channels")
            if position + header.size > self._size:
                raise MalformedFormat("Truncated MP3 frame")
            position += header.size
        if first is None:
            raise MalformedFormat("MP3 has no audio frames")
        frame_end = position
        self._skip_trailers(position)
        return start, frame_end

    def _leading_end(self) -> int:
        position = 0
        while position < self._size:
            window = self._read_at(position, min(_READ_WINDOW, self._size - position))
            if not window:
                return position
            nonzero = next((index for index, byte in enumerate(window) if byte), None)
            if nonzero is None:
                position += len(window)
                continue
            position += nonzero
            head = self._read_at(
                position, min(ID3V2_HEADER_SIZE, self._size - position)
            )
            if head[:3] != b"ID3":
                return position
            if len(head) < ID3V2_HEADER_SIZE:
                raise MalformedFormat("Truncated ID3v2 header")
            if head[3] not in (2, 3, 4) or head[4] == 0xFF:
                raise MalformedFormat("Unsupported ID3v2 version")
            if any(byte & 0x80 for byte in head[6:10]):
                raise MalformedFormat("Invalid ID3 syncsafe size")
            body = sum(byte << shift for byte, shift in zip(head[6:10], (21, 14, 7, 0)))
            footer_size = (
                ID3V2_FOOTER_SIZE
                if head[3] == 4 and head[5] & ID3V24_FOOTER_FLAG
                else 0
            )
            tag_end = position + ID3V2_HEADER_SIZE + body
            if tag_end + footer_size > self._size:
                raise MalformedFormat("ID3v2 tag exceeds source size")
            if footer_size:
                footer = self._read_at(tag_end, ID3V2_FOOTER_SIZE)
                if footer[:3] != b"3DI" or footer[3:10] != head[3:10]:
                    raise MalformedFormat("Invalid ID3v2.4 footer")
            position = tag_end + footer_size
        return position

    def _skip_trailers(self, position: int) -> None:
        while position < self._size:
            remaining = self._size - position
            window = self._read_at(position, min(_READ_WINDOW, remaining))
            if window[0] == 0:
                if self._zero_suffix(position):
                    return
                raise MalformedFormat("Unexpected nonzero bytes after MP3 padding")
            if window.startswith(b"TAG+"):
                if remaining < ID3V1_TAG_PLUS_SIZE:
                    raise MalformedFormat("Truncated ID3v1 TAG+ block")
                position += ID3V1_TAG_PLUS_SIZE
            elif window.startswith(b"TAG"):
                if remaining < ID3V1_SIZE:
                    raise MalformedFormat("Truncated ID3v1 tag")
                position += ID3V1_SIZE
            elif window.startswith(b"APETAGEX"):
                header = self._read_at(position, APEV2_HEADER_FOOTER_SIZE)
                if len(header) != APEV2_HEADER_FOOTER_SIZE:
                    raise MalformedFormat("Truncated APEv2 header")
                tag_size = struct.unpack_from("<I", header, 12)[0]
                if tag_size > MAX_APEV2_TRAILER_BYTES:
                    raise MalformedFormat("APEv2 trailer exceeds 16 MiB")
                extent = APEV2_HEADER_FOOTER_SIZE + tag_size
                if tag_size < APEV2_HEADER_FOOTER_SIZE or extent > remaining:
                    raise MalformedFormat("Invalid APEv2 header size")
                position += extent
            else:
                if remaining > MAX_APEV2_TRAILER_BYTES:
                    raise MalformedFormat("Unexpected bytes after MP3 frames")
                footer_end = self._headerless_ape_end(position, self._size)
                if footer_end is None:
                    raise MalformedFormat("Unexpected bytes after MP3 frames")
                position = footer_end

    def _headerless_ape_end(self, start: int, end: int) -> int | None:
        carry = b""
        position = start
        while position < end:
            amount = min(_READ_WINDOW, end - position)
            data = carry + self._read_at(position, amount)
            base = position - len(carry)
            index = data.find(b"APETAGEX")
            while index >= 0:
                candidate = base + index
                if candidate + APEV2_HEADER_FOOTER_SIZE <= end:
                    footer = self._read_at(candidate, APEV2_HEADER_FOOTER_SIZE)
                    size = struct.unpack_from("<I", footer, 12)[0]
                    footer_end = candidate + APEV2_HEADER_FOOTER_SIZE
                    if footer[:8] == b"APETAGEX" and size == footer_end - start:
                        return footer_end
                index = data.find(b"APETAGEX", index + 1)
            carry = data[-(len(b"APETAGEX") - 1) :]
            position += amount
        return None

    def _read_at(self, position: int, count: int) -> bytes:
        self._check()
        self._stream.seek(position)
        data = self._stream.read(count)
        self._check()
        if len(data) != count:
            raise MalformedFormat("Truncated MP3 source")
        return data

    def _zero_suffix(self, position: int) -> bool:
        while position < self._size:
            data = self._read_at(position, min(_READ_WINDOW, self._size - position))
            if any(data):
                return False
            position += len(data)
        return True

    @property
    def info(self) -> PCMFormat:
        return self._info

    @property
    def loop(self) -> tuple[int, int] | None:
        return None

    @property
    def native_encoding(self) -> str:
        return "mp3"

    def blocks(self) -> Iterator[bytes]:
        self._stream.seek(self._start)
        yield from checked_blocks(
            self.info,
            mp3_blocks(self._read_unobserved, self._end - self._start, self._layout),
        )

    def _read_unobserved(self, n: int) -> bytes:
        self._check()
        data = self._stream.read(n)
        self._check()
        if len(data) != n:
            raise MalformedFormat("Truncated MP3 source")
        return data


MP3_FORMAT = AudioFormat(
    "mp3", frozenset({".mp3"}), MP3_HEAD_SIZE, _matches_mp3_head, MP3Reader
)
