"""Bounded readers for standard compressed RIFF/WAVE audio."""

import io
import struct
from collections.abc import Callable, Iterator
from typing import Any, BinaryIO, cast

import av

from muteinous.core.audio.pcm import BLOCK_FRAMES, PCMFormat, checked_blocks
from muteinous.plugins.video_games.formats.audio.decode import interleaved
from muteinous.plugins.video_games.formats.errors import (
    MalformedFormat,
    ReadCancelled,
    UnsupportedFormat,
)

_ATRAC9_GUID = bytes.fromhex("d242e147ba368d4d88fc61654f8c836c")
_MS_COEFFICIENTS = (
    (256, 0),
    (512, -256),
    (0, 0),
    (192, 64),
    (240, 0),
    (460, -208),
    (392, -232),
)
_WINDOW = 64 * 1024
_ATRAC9_FRAME_LOG2 = (6, 6, 7, 7, 7, 8, 8, 8, 6, 6, 7, 7, 7, 8, 8, 8)
_ATRAC9_RATES = (
    11025,
    12000,
    16000,
    22050,
    24000,
    32000,
    44100,
    48000,
    44100,
    48000,
    64000,
    88200,
    96000,
    128000,
    176400,
    192000,
)
_ATRAC9_CHANNELS = (1, 2, 2, 6, 8, 4)


class WAVCompressedReader:
    """Validate one WAVE stream, then decode bounded codec packets."""

    def __init__(
        self,
        stream: BinaryIO,
        size: int,
        *,
        observe: Callable[[bytes], None] | None = None,
        cancelled: Callable[[], bool] | None = None,
    ) -> None:
        self._stream, self._size = stream, size
        self._observe, self._cancelled = observe, cancelled
        self._pos = 0
        header = self._read(12)
        magic, extent, form = struct.unpack("<4sI4s", header)
        if magic != b"RIFF" or form != b"WAVE":
            raise MalformedFormat("Invalid RIFF/WAVE header")
        if extent + 8 != size:
            raise MalformedFormat("RIFF extent differs from source size")
        fmt: bytes | None = None
        fact: tuple[int, ...] | None = None
        data_pos = data_size = 0
        while self._pos < size:
            if size - self._pos < 8:
                raise MalformedFormat("Incomplete WAV chunk header")
            name, length = struct.unpack("<4sI", self._read(8))
            if self._pos + length > size:
                raise MalformedFormat("WAV chunk exceeds source size")
            if name == b"fmt ":
                if fmt is not None or data_pos:
                    raise MalformedFormat("Duplicate or late fmt chunk")
                if length > 4096:
                    raise UnsupportedFormat("Compressed WAV fmt chunk is too large")
                fmt = self._read(length)
            elif name == b"data":
                if fmt is None or data_pos:
                    raise MalformedFormat("Data precedes fmt or is duplicated")
                data_pos, data_size = self._pos, length
                self._skip(length)
            elif name == b"fact":
                if fact is not None:
                    raise MalformedFormat("Duplicate fact chunk")
                if length not in (4, 8, 12):
                    raise MalformedFormat("Invalid fact chunk size")
                fact = struct.unpack("<" + "I" * (length // 4), self._read(length))
            else:
                self._skip(length)
            if length & 1 and self._pos < size:
                self._read(1)
        if fmt is None or not data_pos:
            raise MalformedFormat("Missing fmt or data chunk")
        self._fmt = fmt
        self._tag, self._channels, self._rate, self._align, self._bits = self._fmt_base(
            fmt
        )
        self._fact = fact
        self._data_pos, self._data_size = data_pos, data_size
        self._mask = 0
        if self._tag in (2, 0x11, 0x55) and self._channels not in (1, 2):
            raise UnsupportedFormat("Only mono or stereo compressed WAV is supported")
        if self._tag == 2:
            self._parse_ms()
        elif self._tag == 0x11:
            self._parse_ima()
        elif self._tag == 0x55:
            self._parse_mp3()
        else:
            self._parse_atrac9()
        stream.seek(0)

    def _fmt_base(self, fmt: bytes) -> tuple[int, int, int, int, int]:
        if len(fmt) < 16:
            raise MalformedFormat("fmt chunk is too small")
        tag, channels, rate, _, align, bits = struct.unpack_from("<HHIIHH", fmt)
        if not channels or not rate:
            raise MalformedFormat("WAV channels and rate must be nonzero")
        return tag, channels, rate, align, bits

    def _parse_ms(self) -> None:
        if len(self._fmt) < 50 or self._bits != 4:
            raise UnsupportedFormat("Unsupported MS ADPCM fmt layout")
        cb = struct.unpack_from("<H", self._fmt, 16)[0]
        self._samples = struct.unpack_from("<H", self._fmt, 18)[0]
        count = struct.unpack_from("<H", self._fmt, 20)[0]
        if cb < 32 or count != 7 or len(self._fmt) != 18 + cb:
            raise UnsupportedFormat("Unsupported MS ADPCM coefficient table")
        coeff = tuple(
            struct.unpack_from("<hh", self._fmt, 22 + 4 * i) for i in range(7)
        )
        if coeff != _MS_COEFFICIENTS:
            raise UnsupportedFormat("Nonstandard MS ADPCM coefficient table")
        if (
            self._samples
            != (self._align - 7 * self._channels) * 2 // self._channels + 2
        ):
            raise MalformedFormat("Invalid MS ADPCM samples per block")
        self._kind = "ms"
        self._capacity = self._capacity_for_data(self._data_size, 7 * self._channels, 2)
        self._finish_info("s16", self._fact[0] if self._fact else self._capacity)

    def _parse_ima(self) -> None:
        if len(self._fmt) != 20 or self._bits != 4:
            raise UnsupportedFormat("Unsupported IMA ADPCM fmt layout")
        cb, self._samples = struct.unpack_from("<HH", self._fmt, 16)
        unit = 4 * self._channels
        if cb != 2 or self._align < unit or (self._align - unit) % unit:
            raise MalformedFormat("Invalid IMA ADPCM block alignment")
        if self._samples != (self._align - unit) * 2 // self._channels + 1:
            raise MalformedFormat("Invalid IMA ADPCM samples per block")
        self._kind = "ima"
        self._capacity = self._capacity_for_data(self._data_size, unit, 1)
        self._finish_info("s16", self._fact[0] if self._fact else self._capacity)

    def _parse_mp3(self) -> None:
        if len(self._fmt) != 30 or struct.unpack_from("<H", self._fmt, 16)[0] != 12:
            raise UnsupportedFormat("Unsupported MPEG Layer III fmt layout")
        from muteinous.plugins.video_games.formats.audio.mp3 import inspect_mp3

        self._stream.seek(self._data_pos)
        layout = inspect_mp3(lambda n: self._read(n, observe=False), self._data_size)
        if (layout.rate, layout.channels) != (self._rate, self._channels):
            raise MalformedFormat("MP3 frames disagree with WAV fmt")
        self._kind, self._layout = "mp3", layout
        self._info = PCMFormat(self._rate, self._channels, "f32", layout.frames)
        self._stream.seek(0)

    def _parse_atrac9(self) -> None:
        if len(self._fmt) != 52:
            raise UnsupportedFormat("Unsupported ATRAC9 fmt layout")
        cb = struct.unpack_from("<H", self._fmt, 16)[0]
        if cb != 34 or self._fmt[24:40] != _ATRAC9_GUID:
            raise UnsupportedFormat("Unsupported ATRAC9 subformat")
        mask = struct.unpack_from("<I", self._fmt, 20)[0]
        if mask and (mask > 0x3FFFF or mask.bit_count() != self._channels):
            raise UnsupportedFormat("Unsupported ATRAC9 channel mask")
        self._mask = mask
        self._samples = struct.unpack_from("<H", self._fmt, 18)[0]
        config = self._fmt[44:48]
        rate_index = config[1] >> 4
        block_config = (config[1] >> 1) & 7
        frame_bytes = (((config[2] << 8 | config[3]) >> 5) & 0x7FF) + 1
        superframe_index = (config[3] >> 3) & 3
        if rate_index >= len(_ATRAC9_RATES) or block_config >= len(_ATRAC9_CHANNELS):
            raise UnsupportedFormat("Unsupported ATRAC9 decoder configuration")
        expected_channels = _ATRAC9_CHANNELS[block_config]
        frames_per_superframe = 1 << superframe_index
        expected_samples = (1 << _ATRAC9_FRAME_LOG2[rate_index]) * (
            frames_per_superframe
        )
        if (
            self._rate != _ATRAC9_RATES[rate_index]
            or self._channels != expected_channels
            or self._samples != expected_samples
            or self._align != frame_bytes * frames_per_superframe
        ):
            raise MalformedFormat("ATRAC9 fmt disagrees with decoder configuration")
        if not self._samples or not self._align or self._data_size % self._align:
            raise MalformedFormat("ATRAC9 data is not whole superframes")
        if self._fact is None or len(self._fact) not in (2, 3):
            raise MalformedFormat("ATRAC9 requires fact sample count and delay")
        self._kind = "atrac9"
        self._trim_skip = self._fact[2] if len(self._fact) == 3 else self._fact[1]
        self._capacity = self._data_size // self._align * self._samples
        total = self._fact[0]
        if self._trim_skip + total > self._capacity:
            raise MalformedFormat("ATRAC9 fact exceeds decoded capacity")
        self._info = PCMFormat(self._rate, self._channels, "f32", total, self._mask)

    def _capacity_for_data(self, size: int, header: int, minimum_samples: int) -> int:
        full, rem = divmod(size, self._align)
        capacity = full * self._samples
        if rem:
            if rem < header:
                raise MalformedFormat("Compressed WAV final block is too short")
            if self._kind == "ima" and (rem - header) % (4 * self._channels):
                raise MalformedFormat("Incomplete IMA ADPCM nibble group")
            capacity += minimum_samples + (rem - header) * 2 // self._channels
        return cast(int, capacity)

    def _finish_info(self, representation: str, frames: int) -> None:
        if frames < 0 or frames > self._capacity:
            raise MalformedFormat("fact sample count exceeds compressed capacity")
        if self._capacity - frames >= self._samples:
            raise MalformedFormat("fact sample count is inconsistent with blocks")
        self._info = PCMFormat(self._rate, self._channels, representation, frames)  # type: ignore[arg-type]

    @property
    def info(self) -> PCMFormat:
        return self._info

    @property
    def loop(self) -> None:
        return None

    @property
    def native_encoding(self) -> str:
        return {
            "ms": "wav-ms-adpcm",
            "ima": "wav-ima-adpcm",
            "mp3": "wav-mp3",
            "atrac9": "wav-atrac9",
        }[self._kind]

    def _check(self) -> None:
        if self._cancelled is not None and self._cancelled():
            raise ReadCancelled("Compressed WAV decoding cancelled")

    def _read(self, count: int, *, observe: bool = True) -> bytes:
        self._check()
        data = self._stream.read(count)
        self._check()
        if len(data) != count:
            raise MalformedFormat("Truncated WAV structure")
        self._pos += count
        if observe and self._observe is not None:
            self._observe(data)
        return data

    def _skip(self, size: int) -> None:
        while size:
            n = min(size, _WINDOW)
            self._read(n)
            size -= n

    def _context(self) -> Any:
        body = self._fmt
        wave = (
            b"RIFF" + struct.pack("<I", 4 + 8 + len(body) + 8 + self._align) + b"WAVE"
        )
        wave += b"fmt " + struct.pack("<I", len(body)) + body
        wave += b"data" + struct.pack("<I", self._align) + bytes(self._align)
        try:
            container = av.open(io.BytesIO(wave), format="wav")
            context = container.streams.audio[0].codec_context
            if (
                context.sample_rate != self._rate
                or context.channels != self._channels
                or self._kind == "atrac9"
                and context.block_align != self._align
            ):
                raise MalformedFormat("WAV fmt disagrees with decoder configuration")
            self._container = container
            return context
        except (av.error.FFmpegError, IndexError) as error:
            raise MalformedFormat("Invalid compressed WAV decoder setup") from error

    def _decoded(self) -> Iterator[bytes]:
        self._check()
        if self._kind == "mp3":
            from muteinous.plugins.video_games.formats.audio.mp3 import mp3_blocks

            self._stream.seek(self._data_pos)
            yield from mp3_blocks(
                lambda n: self._read(n, observe=False), self._data_size, self._layout
            )
            return
        self._stream.seek(self._data_pos)
        decoder = self._context()
        frame_count, emitted = 0, 0
        frame_bytes = self.info.frame_bytes
        skip = getattr(self, "_trim_skip", 0)
        remaining = self._data_size
        while remaining:
            amount = min(self._align, remaining)
            packet = self._read(amount, observe=False)
            if self._kind == "ima" and any(
                packet[channel * 4 + 2] > 88 for channel in range(self._channels)
            ):
                raise MalformedFormat("Invalid IMA ADPCM step index")
            if self._kind == "ms" and any(
                predictor > 6 for predictor in packet[: self._channels]
            ):
                raise MalformedFormat("Invalid MS ADPCM predictor")
            try:
                decoded = decoder.decode(av.Packet(packet))
            except av.error.FFmpegError as error:
                raise MalformedFormat("Invalid compressed WAV packet") from error
            for frame in decoded:
                raw = interleaved(frame)
                count = len(raw) // frame_bytes
                start = max(0, skip - frame_count)
                end = min(count, skip + self.info.frames - frame_count)
                if end > start:
                    output = raw[start * frame_bytes : end * frame_bytes]
                    for offset in range(0, len(output), BLOCK_FRAMES * frame_bytes):
                        yield output[offset : offset + BLOCK_FRAMES * frame_bytes]
                    emitted += len(output) // frame_bytes
                frame_count += count
            remaining -= amount
        if emitted != self.info.frames:
            raise MalformedFormat("Decoder output differs from WAV sample count")

    def blocks(self) -> Iterator[bytes]:
        return checked_blocks(self.info, self._decoded())
