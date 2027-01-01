"""Native readers for Microsoft XACT wave-bank entries."""

from __future__ import annotations

import struct
from collections.abc import Callable, Iterator
from contextlib import closing, contextmanager
from dataclasses import dataclass
from typing import Any, BinaryIO, cast

import av

from muteinous.core.audio.limits import DEFAULT_LIMITS, AudioLimits, describe_limit
from muteinous.core.audio.pcm import BLOCK_FRAMES, PCMFormat, checked_blocks
from muteinous.core.filtering.audio_edits import AudioInstruction
from muteinous.plugins.video_games.formats.audio.base import (
    AudioFormat,
    AudioReader,
    Sound,
    SoundListing,
    SoundProblem,
)
from muteinous.plugins.video_games.formats.audio.decode import interleaved
from muteinous.plugins.video_games.formats.audio.wav import WAV_FORMAT
from muteinous.plugins.video_games.formats.containers.xwb import read_xwb
from muteinous.plugins.video_games.formats.errors import (
    DecodeFailed,
    MalformedFormat,
    ReadCancelled,
    UnsupportedFormat,
)

_BYTE_RATES = (12000, 24000, 4000, 6000, 8000, 20000, 2500)
_BLOCK_ALIGNS = (
    929,
    1487,
    1280,
    2230,
    8917,
    8192,
    4459,
    5945,
    2304,
    1536,
    1485,
    1008,
    2731,
    4096,
    6827,
    5462,
    1280,
)
_COEFFICIENTS = (
    (256, 0),
    (512, -256),
    (0, 0),
    (192, 64),
    (240, 0),
    (460, -208),
    (392, -232),
)
_WAV_SPOOL_LIMIT = 4 * 1024 * 1024


@dataclass(frozen=True, slots=True)
class XWBSound(Sound):
    codec: str = ""
    channels: int = 0
    rate: int = 0
    block_align: int = 0
    byte_rate: int = 0
    samples_per_block: int = 0
    expected_frames: int = 0


@dataclass(frozen=True, slots=True)
class EntryPatch:
    offset: int
    size: int
    sound: XWBSound
    pcm: PCMFormat
    instruction: AudioInstruction


def _parse_format(packed: int, tool: int) -> tuple[str, int, int, int, int, int]:
    tag, channels = packed & 3, (packed >> 2) & 7
    rate, align_field, bits = (
        (packed >> 5) & 0x3FFFF,
        (packed >> 23) & 0xFF,
        packed >> 31,
    )
    if not channels or not rate:
        raise MalformedFormat("XWB codec has zero channels or sample rate")
    if tag == 0:
        bytes_per_sample = 1 if not bits else 2
        return (
            "pcm-u8" if not bits else "pcm-s16le",
            channels,
            rate,
            channels * bytes_per_sample,
            rate * channels * bytes_per_sample,
            0,
        )
    if tag == 1:
        raise UnsupportedFormat("XMA/XMA2 XWB entries are unsupported")
    if tag == 2:
        if channels not in (1, 2):
            raise UnsupportedFormat("XWB MS ADPCM supports mono or stereo only")
        align = (align_field + 22) * channels
        samples = align * 2 // channels - 12
        if samples <= 0:
            raise MalformedFormat("Invalid XWB MS ADPCM block alignment")
        return "ms-adpcm", channels, rate, align, rate * align // samples, samples
    if tag == 3:
        if tool <= 41:
            raise UnsupportedFormat("xWMA is invalid in this XWB tool version")
        byte_index, align_index = align_field >> 5, align_field & 31
        if byte_index >= len(_BYTE_RATES) or align_index >= len(_BLOCK_ALIGNS):
            raise UnsupportedFormat("Invalid XWB xWMA byte-rate or block-align index")
        codec = "wmapro" if bits else "wmav2"
        return (
            codec,
            channels,
            rate,
            _BLOCK_ALIGNS[align_index],
            _BYTE_RATES[byte_index],
            0,
        )
    raise UnsupportedFormat(f"Unknown XWB codec tag {tag}")


class _Joined:
    """Seekable virtual stream joining a generated WAV header and source bytes."""

    def __init__(self, source: BinaryIO, header: bytes, data_size: int):
        self.source, self.header, self.data_size = source, header, data_size
        self.position = 0

    def tell(self) -> int:
        return self.position

    def seek(self, offset: int, whence: int = 0) -> int:
        total = len(self.header) + self.data_size
        target = (
            offset
            if whence == 0
            else self.position + offset
            if whence == 1
            else total + offset
        )
        self.position = max(0, min(target, total))
        return self.position

    def read(self, count: int = -1) -> bytes:
        total = len(self.header) + self.data_size
        if count < 0:
            count = total - self.position
        count = min(count, total - self.position)
        out = bytearray()
        if self.position < len(self.header):
            n = min(count, len(self.header) - self.position)
            out.extend(self.header[self.position : self.position + n])
            self.position += n
            count -= n
        if count:
            source_offset = self.position - len(self.header)
            self.source.seek(source_offset)
            data = self.source.read(count)
            out.extend(data)
            self.position += len(data)
        return bytes(out)


def _riff(
    fmt: bytes, data_size: int, *, form: bytes = b"WAVE", fact: int | None = None
) -> bytes:
    body = form + b"fmt " + struct.pack("<I", len(fmt)) + fmt
    if fact is not None:
        body += b"fact" + struct.pack("<II", 4, fact)
    body += b"data" + struct.pack("<I", data_size)
    return b"RIFF" + struct.pack("<I", len(body) + data_size) + body


def _xwma_header(sound: XWBSound) -> bytes:
    tag = 0x162 if sound.codec == "wmapro" else 0x161
    fmt = struct.pack(
        "<HHIIHHH",
        tag,
        sound.channels,
        sound.rate,
        sound.byte_rate,
        sound.block_align,
        16,
        0,
    )
    return _riff(fmt, sound.size, form=b"XWMA")


def wave_header(sound: XWBSound) -> bytes:
    """Return the RIFF/WAVE header used to decode an XWB entry."""
    fact = None
    if sound.codec == "pcm-u8":
        wave_fmt = struct.pack(
            "<HHIIHH",
            1,
            sound.channels,
            sound.rate,
            sound.byte_rate,
            sound.block_align,
            8,
        )
    elif sound.codec == "pcm-s16le":
        wave_fmt = struct.pack(
            "<HHIIHH",
            1,
            sound.channels,
            sound.rate,
            sound.byte_rate,
            sound.block_align,
            16,
        )
    elif sound.codec == "ms-adpcm":
        ext = struct.pack("<HH", sound.samples_per_block, 7) + b"".join(
            struct.pack("<hh", *pair) for pair in _COEFFICIENTS
        )
        wave_fmt = (
            struct.pack(
                "<HHIIHHH",
                2,
                sound.channels,
                sound.rate,
                sound.byte_rate,
                sound.block_align,
                4,
                len(ext),
            )
            + ext
        )
        duration = sound.expected_frames
        if duration:
            full, remainder = divmod(sound.size, sound.block_align)
            decodable = full * sound.samples_per_block
            if remainder >= 7 * sound.channels:
                decodable += 2 + (
                    (remainder - 7 * sound.channels) * 2 // sound.channels
                )
            if duration <= decodable and decodable - duration < sound.samples_per_block:
                fact = duration
    else:
        raise UnsupportedFormat(f"Unsupported XWB codec {sound.codec}")
    return _riff(wave_fmt, sound.size, fact=fact)


def _open_xwma(joined: _Joined, sound: XWBSound) -> tuple[Any, Any]:
    try:
        container = av.open(joined, format="xwma")
        if not container.streams.audio:
            container.close()
            raise DecodeFailed("Audio decoder returned no XWB xWMA audio stream")
        audio_stream = container.streams.audio[0]
        context = audio_stream.codec_context
        if (
            context.name != sound.codec
            or context.sample_rate != sound.rate
            or context.channels != sound.channels
            or context.block_align != sound.block_align
            or not context.extradata
        ):
            container.close()
            raise DecodeFailed("XWB xWMA decoder setup disagrees with bank")
        return container, audio_stream
    except MalformedFormat, UnsupportedFormat:
        raise
    except (av.error.FFmpegError, ValueError, IndexError) as error:
        raise DecodeFailed("Audio decoder refused the XWB xWMA setup") from error


class _XWMAReader:
    def __init__(
        self,
        source: BinaryIO,
        sound: XWBSound,
        *,
        cancelled: Callable[[], bool] | None,
    ):
        if not sound.size or sound.size % sound.block_align:
            raise MalformedFormat("XWB xWMA data is not whole packets")
        self.source, self.sound, self.cancelled = source, sound, cancelled
        self.loop = None
        self.native_encoding = "xwb-" + sound.codec
        self.header = _xwma_header(sound)
        decoded = self._count_frames()
        if decoded == 0:
            raise DecodeFailed("XWB xWMA decoder produced no frames")
        frames = (
            min(decoded, sound.expected_frames) if sound.expected_frames else decoded
        )
        self.info = PCMFormat(sound.rate, sound.channels, "f32", frames)

    def _check(self) -> None:
        if self.cancelled is not None and self.cancelled():
            raise ReadCancelled("XWB decoding cancelled")

    def _count_frames(self) -> int:
        self._check()
        joined = _Joined(self.source, self.header, self.sound.size)
        container, audio_stream = _open_xwma(joined, self.sound)
        frames = 0
        try:
            for frame in cast(Any, container).decode(audio_stream):
                self._check()
                frames += frame.samples
            return frames
        except ReadCancelled:
            raise
        except av.error.FFmpegError as error:
            raise DecodeFailed(
                "Audio decoder could not decode an XWB xWMA packet"
            ) from error
        finally:
            container.close()

    def _decoded(self) -> Iterator[bytes]:
        self._check()
        joined = _Joined(self.source, self.header, self.sound.size)
        container, audio_stream = _open_xwma(joined, self.sound)
        emitted = 0
        try:
            for frame in cast(Any, container).decode(audio_stream):
                self._check()
                data = interleaved(frame)
                if frame.format.name not in ("flt", "fltp"):
                    raise DecodeFailed("XWB xWMA decoder did not produce float PCM")
                count = len(data) // self.info.frame_bytes
                take = min(count, self.info.frames - emitted)
                output_size = take * self.info.frame_bytes
                for offset in range(
                    0, output_size, BLOCK_FRAMES * self.info.frame_bytes
                ):
                    yield data[
                        offset : min(
                            output_size,
                            offset + BLOCK_FRAMES * self.info.frame_bytes,
                        )
                    ]
                emitted += take
                if emitted >= self.info.frames:
                    break
            if emitted != self.info.frames:
                raise DecodeFailed("XWB xWMA decoded fewer frames than expected")
        except MalformedFormat, ReadCancelled:
            raise
        except av.error.FFmpegError as error:
            raise DecodeFailed(
                "Audio decoder could not decode an XWB xWMA packet"
            ) from error
        finally:
            container.close()

    def blocks(self) -> Iterator[bytes]:
        return checked_blocks(self.info, self._decoded())

    def close(self) -> None:
        pass


class _PrefixedReader:
    def __init__(self, reader: AudioReader, encoding: str):
        self._reader = reader
        self._encoding = encoding

    @property
    def info(self) -> PCMFormat:
        return self._reader.info

    @property
    def loop(self) -> tuple[int, int] | None:
        return self._reader.loop

    @property
    def native_encoding(self) -> str:
        return self._encoding

    def blocks(self) -> Iterator[bytes]:
        return self._reader.blocks()

    def close(self) -> None:
        self._reader.close()


def _seek_frames(decoded_bytes: int | None, channels: int) -> int:
    return decoded_bytes // (2 * channels) if decoded_bytes is not None else 0


def xwb_format(limits: AudioLimits = DEFAULT_LIMITS) -> AudioFormat:
    def listing(
        stream: BinaryIO,
        size: int,
        *,
        cancelled: Callable[[], bool] | None = None,
    ) -> SoundListing:
        bank = read_xwb(stream, size, cancelled=cancelled)
        sounds: list[Sound] = []
        problems: list[SoundProblem] = []
        physical_wave = max(0, min(bank.wave_length, size - bank.wave_offset))
        for entry in bank.entries:
            if cancelled is not None and cancelled():
                raise ReadCancelled("XWB listing cancelled")
            key = str(entry.index)
            try:
                codec, channels, rate, align, byte_rate, samples = _parse_format(
                    entry.format, bank.tool_version
                )
                if entry.length <= 0:
                    raise MalformedFormat("XWB entry has zero or invalid length")
                if (
                    entry.offset < 0
                    or entry.offset > bank.wave_length
                    or entry.length > bank.wave_length - entry.offset
                    or entry.offset > physical_wave
                    or entry.length > physical_wave - entry.offset
                ):
                    raise MalformedFormat("XWB entry exceeds available wave data")
                if entry.length > limits.max_sound_bytes:
                    raise UnsupportedFormat(
                        f"XWB entry exceeds the {describe_limit(limits.max_sound_bytes)} limit"
                    )
                expected = entry.duration
                if not expected and codec in ("wmav2", "wmapro"):
                    expected = _seek_frames(bank.seeks[entry.index], channels)
                sounds.append(
                    XWBSound(
                        str(key),
                        bank.wave_offset + entry.offset,
                        entry.length,
                        data_location=None,
                        codec=codec,
                        channels=channels,
                        rate=rate,
                        block_align=align,
                        byte_rate=byte_rate,
                        samples_per_block=samples,
                        expected_frames=expected,
                    )
                )
            except (MalformedFormat, UnsupportedFormat) as error:
                problems.append(SoundProblem(key, error))
        for index in range(len(bank.entries), bank.entry_count):
            problems.append(
                SoundProblem(
                    str(index), MalformedFormat("XWB entry table is truncated")
                )
            )
        return SoundListing(tuple(sounds), tuple(problems))

    @contextmanager
    def open_sound(
        source: BinaryIO, sound: Sound, *, cancelled: Callable[[], bool] | None = None
    ) -> Iterator[AudioReader]:
        if not isinstance(sound, XWBSound):
            raise MalformedFormat("XWB sound metadata is unavailable")
        source.seek(0)
        if sound.codec in ("wmav2", "wmapro"):
            reader: AudioReader = _XWMAReader(source, sound, cancelled=cancelled)
        else:
            header = wave_header(sound)
            joined = _Joined(source, header, sound.size)
            wav_reader = WAV_FORMAT.open(
                cast(BinaryIO, joined),
                len(header) + sound.size,
                cancelled=cancelled,
            )
            reader = _PrefixedReader(
                wav_reader, "xwb-" + wav_reader.native_encoding.removeprefix("wav-")
            )
        with closing(reader):
            yield reader

    def refuse(*_args: object, **_kwargs: object) -> AudioReader:
        raise UnsupportedFormat("XWB banks must be opened as individual wave entries")

    def minimum_temporary(
        stream: BinaryIO,
        size: int,
        *,
        cancelled: Callable[[], bool] | None = None,
        volumes: Any = None,
    ) -> int:
        result = listing(stream, size, cancelled=cancelled)
        return max(
            (
                sound.size
                for sound in result.sounds
                if isinstance(sound, XWBSound)
                and sound.codec.startswith("pcm-")
                and sound.size > _WAV_SPOOL_LIMIT
            ),
            default=0,
        )

    return AudioFormat(
        "xwb",
        frozenset({".xwb"}),
        4,
        lambda head: head[:4] in (b"WBND", b"DNBW"),
        refuse,
        decoder=None,
        sounds=listing,
        open_sound=open_sound,
        minimum_temporary=minimum_temporary,
    )


XWB_FORMAT = xwb_format()
