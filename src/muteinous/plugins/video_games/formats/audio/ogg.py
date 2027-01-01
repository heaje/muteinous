"""Bounded Ogg Vorbis and Opus decoding."""

import struct
import zlib
from collections.abc import Callable, Iterator
from typing import Any, BinaryIO

from muteinous.core.audio.pcm import BLOCK_FRAMES, PCMFormat, checked_blocks
from muteinous.plugins.video_games.formats.audio.base import AudioFormat
from muteinous.plugins.video_games.formats.audio.decode import (
    create_decoder,
    decode_packet,
    interleaved,
)
from muteinous.plugins.video_games.formats.audio.reading import read_exact
from muteinous.plugins.video_games.formats.errors import (
    DecodeFailed,
    MalformedFormat,
    ReadCancelled,
    UnsupportedFormat,
)

_REVERSE = bytes.maketrans(
    bytes(range(256)),
    bytes(int(f"{value:08b}"[::-1], 2) for value in range(256)),
)
_MAX_PACKET = 16 * 1024 * 1024


def ogg_checksum(data: bytes) -> int:
    """Return the Ogg CRC checksum for a page with its checksum field zeroed."""
    checksum = zlib.crc32(data.translate(_REVERSE), 0xFFFFFFFF) ^ 0xFFFFFFFF
    return int(f"{checksum:032b}"[::-1], 2)


def _matches_ogg_head(head: bytes) -> bool:
    if len(head) < 27 or head[:4] != b"OggS" or head[4] != 0 or not head[5] & 2:
        return False
    count = head[26]
    payload_start = 27 + count
    if len(head) < payload_start:
        return False
    segments = head[27:payload_start]
    packet_size = 0
    for length in segments:
        packet_size += length
        if length != 255:
            break
    if packet_size < 7 or len(head) < payload_start + 7:
        return False
    packet = head[payload_start : payload_start + 8]
    return packet.startswith(b"\x01vorbis") or packet.startswith(b"OpusHead")


class OGGReader:
    """Validate Ogg framing once, then decode bounded PCM blocks on demand."""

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
        self._serial: int | None = None
        self._sequence: int | None = None
        (
            final_granule,
            codec,
            rate,
            channels,
            pre_skip,
            headers,
            largest_packet_output,
        ) = self._inspect()
        if final_granule is None:
            raise MalformedFormat("Ogg stream has no final granule position")
        frames = final_granule - pre_skip
        if frames < 0:
            raise MalformedFormat("Ogg final granule precedes Opus pre-skip")
        self._expected = frames
        self._codec = codec
        self._headers = headers
        self._pre_skip = pre_skip
        self._largest_packet_output = largest_packet_output
        self._info = PCMFormat(rate, channels, "f32", frames)

    @property
    def info(self) -> PCMFormat:
        return self._info

    @property
    def loop(self) -> tuple[int, int] | None:
        return None

    @property
    def native_encoding(self) -> str:
        return self._codec

    def _check(self) -> None:
        if self._cancelled is not None and self._cancelled():
            raise ReadCancelled("Ogg decoding cancelled")

    def _read(self, count: int, *, observe: bool = True) -> bytes:
        data = read_exact(self._stream, count, "Truncated Ogg page", check=self._check)
        self._position += count
        if observe and self._observe is not None:
            self._observe(data)
        return data

    def _page(self, *, observe: bool = True) -> tuple[int, int, int, int, bytes, bytes]:
        header = self._read(27, observe=observe)
        if header[:4] != b"OggS" or header[4] != 0:
            raise MalformedFormat("Invalid Ogg page header")
        flags = header[5]
        granule = struct.unpack_from("<Q", header, 6)[0]
        serial, sequence, expected_crc = struct.unpack_from("<III", header, 14)
        count = header[26]
        lacing = self._read(count, observe=observe)
        payload_size = sum(lacing)
        payload = self._read(payload_size, observe=observe)
        page = bytearray(header + lacing + payload)
        page[22:26] = bytes(4)
        checksum = ogg_checksum(bytes(page))
        if checksum != expected_crc:
            raise MalformedFormat("Invalid Ogg page checksum")
        return flags, granule, serial, sequence, lacing, payload

    def _packets(self, *, observe: bool = False) -> Iterator[tuple[bytes, int, int]]:
        self._stream.seek(0)
        self._position = 0
        packet = bytearray()
        first = True
        expected_sequence: int | None = None
        serial_expected: int | None = None
        eos = False
        while self._position < self._size:
            flags, granule, serial, sequence, lacing, payload = self._page(
                observe=observe
            )
            if serial_expected is None:
                serial_expected = serial
                expected_sequence = sequence
            if serial != serial_expected:
                raise UnsupportedFormat(
                    "Chained or multiplexed Ogg streams are unsupported"
                )
            if sequence != expected_sequence:
                raise MalformedFormat("Nonconsecutive Ogg page sequence")
            expected_sequence = (sequence + 1) & 0xFFFFFFFF
            if first:
                if not flags & 2 or flags & 1:
                    raise MalformedFormat("Invalid first Ogg page flags")
            elif flags & 2:
                raise UnsupportedFormat("Chained Ogg streams are unsupported")
            if bool(flags & 1) != bool(packet):
                raise MalformedFormat("Inconsistent Ogg continued-packet flag")
            offset = 0
            completed: list[bytes] = []
            for length in lacing:
                if len(packet) + length > _MAX_PACKET:
                    raise UnsupportedFormat("Ogg packet exceeds 16 MiB limit")
                packet.extend(payload[offset : offset + length])
                offset += length
                if length < 255:
                    completed.append(bytes(packet))
                    packet.clear()
            for index, complete in enumerate(completed):
                packet_granule = granule if index == len(completed) - 1 else -1
                yield complete, packet_granule, flags
            first = False
            if flags & 4:
                if self._position != self._size:
                    raise MalformedFormat("Ogg EOS page does not end at source size")
                eos = True
            elif self._position == self._size:
                raise MalformedFormat("Ogg stream is missing its EOS page")
        if not eos or packet:
            raise MalformedFormat("Ogg stream ends with an incomplete packet")

    def _inspect(
        self,
    ) -> tuple[int | None, str, int, int, int, tuple[bytes, ...], int]:
        headers: list[bytes] = []
        final_granule: int | None = None
        codec: str | None = None
        rate = channels = pre_skip = 0
        largest_packet_output = 5760
        for packet, granule, flags in self._packets(observe=True):
            required = 3 if codec == "vorbis" else 2 if codec == "opus" else 1
            if len(headers) < required:
                headers.append(packet)
                if len(headers) == 1:
                    if packet.startswith(b"\x01vorbis") and len(packet) == 30:
                        codec = "vorbis"
                        channels = packet[11]
                        rate = struct.unpack_from("<I", packet, 12)[0]
                        blocks = packet[28]
                        largest_packet_output = 1 << (blocks >> 4)
                        if (
                            not packet[29] & 1
                            or not 6 <= (blocks & 15) <= (blocks >> 4) <= 13
                        ):
                            raise MalformedFormat(
                                "Invalid Vorbis identification header"
                            )
                    elif packet.startswith(b"OpusHead") and len(packet) >= 19:
                        if packet[8] != 1:
                            raise UnsupportedFormat("Unsupported OpusHead version")
                        codec = "opus"
                        channels = packet[9]
                        pre_skip = struct.unpack_from("<H", packet, 10)[0]
                        rate = 48000
                        if packet[18] != 0:
                            raise UnsupportedFormat(
                                "Only Opus mapping family 0 is supported"
                            )
                    else:
                        raise UnsupportedFormat("Ogg codec is not Vorbis or Opus")
                    if channels not in (1, 2):
                        raise UnsupportedFormat(
                            "Only mono or stereo Ogg audio is supported"
                        )
                    if not rate or rate >= 1 << 31:
                        raise MalformedFormat("Invalid Ogg sample rate")
                elif codec == "opus" and len(headers) == 2:
                    if not packet.startswith(b"OpusTags"):
                        raise MalformedFormat("Invalid OpusTags header")
                elif codec == "vorbis" and len(headers) == 2:
                    if not packet.startswith(b"\x03vorbis"):
                        raise MalformedFormat("Invalid Vorbis comment header")
                elif codec == "vorbis" and len(headers) == 3:
                    if not packet.startswith(b"\x05vorbis"):
                        raise MalformedFormat("Invalid Vorbis setup header")
            if flags & 4:
                final_granule = None if granule == 0xFFFFFFFFFFFFFFFF else granule
        if codec is None or (codec == "vorbis" and len(headers) != 3):
            raise MalformedFormat("Ogg stream is missing codec headers")
        if codec == "opus" and len(headers) != 2:
            raise MalformedFormat("Invalid Opus header sequence")
        return (
            final_granule,
            codec,
            rate,
            channels,
            pre_skip,
            tuple(headers),
            largest_packet_output,
        )

    def _decoded_blocks(self) -> Iterator[bytes]:
        headers = self._headers
        if self._codec == "vorbis":
            h1, h2, h3 = headers
            extradata = (
                b"\x02"
                + b"\xff" * (len(h1) // 255)
                + bytes((len(h1) % 255,))
                + b"\xff" * (len(h2) // 255)
                + bytes((len(h2) % 255,))
                + h1
                + h2
                + h3
            )
            audio_start = 3
            decoder_name = "vorbis"
        else:
            extradata = headers[0]
            audio_start = 2
            decoder_name = "libopus"
        decoder = create_decoder(
            decoder_name, extradata, self.info.rate, self.info.channels
        )
        if self._codec == "opus":
            # libopus is the reference decoder; FFmpeg's opus decoder can burst
            # after DTX (#394). Request float because libopus defaults to s16.
            decoder.options = {"request_sample_fmt": "flt"}
        total_decoded = 0
        emitted = 0
        self._stream.seek(0)

        def decoded_frames() -> Iterator[Any]:
            for index, (packet, _, _) in enumerate(self._packets()):
                if index >= audio_start:
                    yield from decode_packet(decoder, packet)
            yield from decode_packet(decoder, None)

        for frame in decoded_frames():
            data = interleaved(frame)
            frame_count = len(data) // self.info.frame_bytes
            total_decoded += frame_count
            available = min(total_decoded, self._expected) - emitted
            if available <= 0:
                continue
            data = data[: available * self.info.frame_bytes]
            emitted += available
            for offset in range(0, len(data), BLOCK_FRAMES * self.info.frame_bytes):
                yield data[offset : offset + BLOCK_FRAMES * self.info.frame_bytes]
        if total_decoded < self._expected:
            raise DecodeFailed(
                "Ogg decoder output is shorter than final granule "
                f"({total_decoded} < {self._expected})"
            )
        if total_decoded - self._expected >= self._largest_packet_output:
            raise DecodeFailed("Ogg decoder output exceeds final granule")

    def blocks(self) -> Iterator[bytes]:
        return checked_blocks(self.info, self._decoded_blocks())

    def close(self) -> None:
        """The caller owns the source stream."""


def _open_ogg(
    stream: BinaryIO,
    size: int,
    *,
    observe: Callable[[bytes], None] | None = None,
    cancelled: Callable[[], bool] | None = None,
) -> OGGReader:
    return OGGReader(stream, size, observe=observe, cancelled=cancelled)


OGG_FORMAT = AudioFormat(
    id="ogg",
    suffixes=frozenset({".ogg", ".opus"}),
    head_size=290,
    matches_head=_matches_ogg_head,
    open=_open_ogg,
)
