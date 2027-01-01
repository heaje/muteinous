"""PyAV-backed decoding for uncompressed RIFF/WAVE audio."""

import io
import struct
import tempfile
from collections.abc import Callable, Iterator
from typing import Any, BinaryIO, cast

import av

from muteinous.core.audio.pcm import (
    BLOCK_FRAMES,
    WAVE_SPEAKER_MASK,
    PCMFormat,
    Representation,
    checked_blocks,
)
from muteinous.core.temporary_space import require_temporary_space, temporary_writes
from muteinous.plugins.video_games.formats.audio.base import AudioFormat, AudioReader
from muteinous.plugins.video_games.formats.audio.wav_compressed import (
    ATRAC9_FMT_SIZE,
    ATRAC9_GUID,
    EXTENSIBLE_TAG,
    FMT_CHUNK_MAX_SIZE,
    IMA_ADPCM_FMT_SIZE,
    IMA_ADPCM_TAG,
    MP3_FMT_SIZE,
    MP3_TAG,
    MS_ADPCM_FMT_MIN_SIZE,
    MS_ADPCM_TAG,
    WAVCompressedReader,
)
from muteinous.plugins.video_games.formats.errors import (
    DecodeFailed,
    MalformedFormat,
    ReadCancelled,
    UnsupportedFormat,
)

_COPY_WINDOW = 64 * 1024
# WAV headers already identify the format, so avoid spending time probing streams.
_PROBE_OPTIONS = {"probesize": "32", "analyzeduration": "0"}
_CODECS: dict[str, tuple[str, str]] = {
    "pcm_u8": ("u8", "u8"),
    "pcm_s16le": ("s16", "s16le"),
    "pcm_s24le": ("s24", "s24le"),
    "pcm_s32le": ("s32", "s32le"),
    "pcm_f32le": ("f32", "f32le"),
    "pcm_f64le": ("f64", "f64le"),
}


class WAVReader:
    """Copy, fingerprint and decode uncompressed WAV with PyAV."""

    def __init__(
        self,
        stream: BinaryIO,
        size: int,
        *,
        observe: Callable[[bytes], None] | None = None,
        cancelled: Callable[[], bool] | None = None,
    ) -> None:
        self._cancelled = cancelled
        self._size = size
        if size > 4 * 1024 * 1024:
            require_temporary_space(size)
        self._copy = tempfile.SpooledTemporaryFile(max_size=4 * 1024 * 1024)
        try:
            with temporary_writes():
                remaining = size
                while remaining:
                    self._check()
                    data = stream.read(min(remaining, _COPY_WINDOW))
                    self._check()
                    if not data:
                        raise MalformedFormat("Truncated WAV source")
                    if len(data) > remaining:
                        data = data[:remaining]
                    if observe is not None:
                        observe(data)
                    self._copy.write(data)
                    remaining -= len(data)
                self._copy.seek(0)
            header = self._copy.read(12)
            if len(header) != 12:
                raise MalformedFormat("Truncated RIFF/WAVE header")
            magic, _, form = struct.unpack("<4sI4s", header)
            if magic in (b"RIFX", b"RF64"):
                raise UnsupportedFormat("Only little-endian RIFF WAV is supported")
            if magic != b"RIFF":
                raise MalformedFormat("Invalid RIFF signature")
            if form != b"WAVE":
                raise MalformedFormat("Invalid WAVE form")
            mask, extensible, empty_data = self._fmt_metadata()
            self._empty_data = (
                empty_data and struct.unpack_from("<I", header, 4)[0] + 8 == size
            )
            self._copy.seek(0)
            try:
                with av.open(
                    self._copy, mode="r", format="wav", options=_PROBE_OPTIONS
                ) as container:
                    if len(container.streams.audio) == 0:
                        raise DecodeFailed("Audio decoder returned no WAV audio stream")
                    audio_stream = container.streams.audio[0]
                    codec_context = audio_stream.codec_context
                    if codec_context is None or codec_context.name is None:
                        raise UnsupportedFormat("Unsupported WAV codec")
                    codec = codec_context.name
                    representation_info = _CODECS.get(codec)
                    if representation_info is None:
                        raise UnsupportedFormat(f"Unsupported WAV codec: {codec}")
                    representation, label = representation_info
                    rate = codec_context.sample_rate
                    channels = codec_context.channels
                    if rate is None or channels is None:
                        raise DecodeFailed(
                            "Audio decoder returned incomplete WAV audio parameters"
                        )
                    frames = (
                        0
                        if self._empty_data
                        else self._decode_count(container, audio_stream)
                    )
                    self._codec = codec
                    try:
                        self._info = PCMFormat(
                            rate,
                            channels,
                            cast(Representation, representation),
                            frames,
                            mask,
                        )
                    except ValueError as error:
                        raise UnsupportedFormat(
                            "Unsupported WAV PCM parameters"
                        ) from error
                    self._native_encoding = (
                        f"wav-extensible-pcm-{label}"
                        if extensible
                        else f"wav-pcm-{label}"
                    )
            except UnsupportedFormat, MalformedFormat:
                raise
            except (av.error.FFmpegError, IndexError, ValueError) as error:
                raise DecodeFailed(
                    "Audio decoder could not decode the WAV data"
                ) from error
        except BaseException:
            with temporary_writes():
                self._copy.close()
            raise

    def _check(self) -> None:
        if self._cancelled is not None and self._cancelled():
            raise ReadCancelled("WAV decoding cancelled")

    def close(self) -> None:
        with temporary_writes():
            self._copy.close()

    def _fmt_metadata(self) -> tuple[int, bool, bool]:
        self._copy.seek(12)
        mask = 0
        extensible = False
        empty_data = False
        while True:
            self._check()
            head = self._copy.read(8)
            if len(head) != 8:
                return mask, extensible, empty_data
            name, length = struct.unpack("<4sI", head)
            if name == b"fmt ":
                body = self._copy.read(length)
                if len(body) != length:
                    return mask, extensible, empty_data
                if (
                    len(body) >= 40
                    and struct.unpack_from("<H", body)[0] == EXTENSIBLE_TAG
                ):
                    found_mask = struct.unpack_from("<I", body, 20)[0]
                    channels = struct.unpack_from("<H", body, 2)[0]
                    mask = (
                        found_mask
                        if found_mask.bit_count() == channels
                        and found_mask <= WAVE_SPEAKER_MASK
                        else 0
                    )
                    extensible = True
                if length & 1:
                    self._copy.seek(1, io.SEEK_CUR)
            else:
                if name == b"data" and length == 0:
                    empty_data = True
                if self._copy.tell() + length > self._size:
                    return mask, extensible, empty_data
                self._copy.seek(length + (length & 1), io.SEEK_CUR)

    def _decoded(self) -> Iterator[bytes]:
        if self._empty_data:
            return
        self._check()
        self._copy.seek(0)
        try:
            with av.open(
                self._copy, mode="r", format="wav", options=_PROBE_OPTIONS
            ) as container:
                if len(container.streams.audio) == 0:
                    raise DecodeFailed("Audio decoder returned no WAV audio stream")
                stream = container.streams.audio[0]
                frame_bytes = self.info.frame_bytes
                pending = bytearray()
                emitted = 0
                for frame in cast(Any, container).decode(stream):
                    self._check()
                    raw = _native_frame(frame, self._codec)
                    pending.extend(raw)
                    while len(pending) >= frame_bytes * BLOCK_FRAMES:
                        amount = frame_bytes * BLOCK_FRAMES
                        self._check()
                        emitted += BLOCK_FRAMES
                        yield bytes(pending[:amount])
                        del pending[:amount]
                if pending:
                    self._check()
                    emitted += len(pending) // frame_bytes
                    yield bytes(pending)
                if emitted != self.info.frames:
                    raise DecodeFailed("Decoder output differs from WAV frame count")
        except MalformedFormat:
            raise
        except av.error.FFmpegError as error:
            raise DecodeFailed("Audio decoder could not decode the WAV data") from error

    def _decode_count(self, container: Any, stream: Any) -> int:
        self._check()
        count = 0
        try:
            for frame in container.decode(stream):
                self._check()
                count += frame.samples
        except av.error.FFmpegError as error:
            raise DecodeFailed("Audio decoder could not decode the WAV data") from error
        return count

    @property
    def info(self) -> PCMFormat:
        return self._info

    @property
    def loop(self) -> None:
        return None

    @property
    def native_encoding(self) -> str:
        return self._native_encoding

    def blocks(self) -> Iterator[bytes]:
        return checked_blocks(self.info, self._decoded())


def _native_frame(frame: Any, codec: str) -> bytes:
    import numpy as np

    name = frame.format.name
    dtype = {
        "u8": np.dtype("u1"),
        "s16": np.dtype("<i2"),
        "s32": np.dtype("<i4"),
        "flt": np.dtype("<f4"),
        "dbl": np.dtype("<f8"),
    }.get(name)
    if dtype is None:
        raise UnsupportedFormat(f"Unsupported decoded WAV sample format: {name}")
    values = frame.to_ndarray().reshape(-1).astype(dtype, copy=False)
    if codec == "pcm_s24le":
        return cast(bytes, values.view(np.uint8).reshape(-1, 4)[:, 1:4].tobytes())
    return cast(bytes, values.tobytes())


def _matches_wav_head(head: bytes) -> bool:
    return len(head) >= 12 and head[:4] == b"RIFF" and head[8:12] == b"WAVE"


def _open_wav(
    stream: BinaryIO,
    size: int,
    *,
    observe: Callable[[bytes], None] | None = None,
    cancelled: Callable[[], bool] | None = None,
) -> AudioReader:
    """Route established compressed WAVE layouts; leave others to WAVReader."""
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
                if not 16 <= chunk_size <= FMT_CHUNK_MAX_SIZE:
                    break
                body = stream.read(chunk_size)
                if len(body) != chunk_size:
                    break
                tag = struct.unpack_from("<H", body)[0]
                standard = (
                    (tag == MS_ADPCM_TAG and chunk_size >= MS_ADPCM_FMT_MIN_SIZE)
                    or (tag == IMA_ADPCM_TAG and chunk_size == IMA_ADPCM_FMT_SIZE)
                    or (tag == MP3_TAG and chunk_size == MP3_FMT_SIZE)
                ) or (
                    tag == EXTENSIBLE_TAG
                    and chunk_size == ATRAC9_FMT_SIZE
                    and body[24:40] == ATRAC9_GUID
                )
                if standard:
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
    minimum_temporary=lambda _stream, size, *, cancelled=None, volumes=None: (
        size if size > 4 * 1024 * 1024 else 0
    ),
)
