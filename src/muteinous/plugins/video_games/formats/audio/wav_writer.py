"""Preserve-container writer for planned PCM WAV censorship."""

import struct
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import BinaryIO

from muteinous.core.audio.pcm import BLOCK_FRAMES, PCMFormat, span_frames
from muteinous.core.filtering.audio_edits import (
    AudioInstruction,
    render_audio_instruction,
)
from muteinous.infrastructure.sources.fingerprints import (
    SourceHasher,
    open_stable_source,
)
from muteinous.infrastructure.sources.validity import StaleSourceEvidenceError
from muteinous.models.source import SourceFingerprint
from muteinous.plugins.video_games.formats.audio.base import AudioReader
from muteinous.plugins.video_games.formats.audio.wav import WAV_FORMAT
from muteinous.plugins.video_games.formats.errors import (
    MalformedFormat,
    ReadCancelled,
    UnsupportedFormat,
)

_COPY_WINDOW = 64 * 1024


def _check_cancelled(cancelled: Callable[[], bool] | None) -> None:
    if cancelled is not None and cancelled():
        raise ReadCancelled("WAV writing cancelled")


def _copy(
    source: BinaryIO,
    output: BinaryIO,
    start: int,
    end: int,
    cancelled: Callable[[], bool] | None,
) -> None:
    source.seek(start)
    remaining = end - start
    while remaining:
        _check_cancelled(cancelled)
        block = source.read(min(remaining, _COPY_WINDOW))
        if not block:
            raise MalformedFormat("Source ended during WAV copy")
        output.write(block)
        remaining -= len(block)


def _raw_blocks(source: BinaryIO, info: PCMFormat, data_start: int) -> Iterator[bytes]:
    source.seek(data_start)
    remaining = info.frames
    position = data_start
    while remaining:
        count = min(remaining, BLOCK_FRAMES)
        source.seek(position)
        block = source.read(count * info.frame_bytes)
        if len(block) != count * info.frame_bytes:
            raise UnsupportedFormat("WAV sample bytes are incomplete")
        yield block
        remaining -= count
        position += len(block)


def _paired_blocks(
    reader: AudioReader, source: BinaryIO, info: PCMFormat, data_start: int
) -> Iterator[bytes]:
    source_blocks = _raw_blocks(source, info, data_start)
    for decoded, raw in zip(reader.blocks(), source_blocks, strict=True):
        if decoded != raw:
            raise UnsupportedFormat("decoded samples differ from packed PCM")
        yield decoded


def _read_frames(
    source: BinaryIO, data_start: int, info: PCMFormat, start: int, count: int
) -> bytes:
    source.seek(data_start + start * info.frame_bytes)
    return source.read(count * info.frame_bytes)


def _data_layout(source: BinaryIO, size: int) -> tuple[int, int, int]:
    fmt = []
    data = []
    position = 12
    while position + 8 <= size:
        source.seek(position)
        header = source.read(8)
        if len(header) != 8:
            break
        name, length = struct.unpack("<4sI", header)
        body = position + 8
        if name == b"fmt ":
            fmt.append((body, length))
        elif name == b"data":
            data.append((body, length))
        position = body + length + (length & 1)
    if len(fmt) != 1:
        raise UnsupportedFormat("WAV must contain exactly one fmt chunk")
    if len(data) != 1:
        raise UnsupportedFormat("WAV must contain exactly one data chunk")
    fmt_start, _ = fmt[0]
    data_start, data_length = data[0]
    source.seek(fmt_start + 12)
    alignment = struct.unpack("<H", source.read(2))[0]
    return data_start, data_length, alignment


def _same_outside(
    source: BinaryIO,
    staged: BinaryIO,
    size: int,
    data_start: int,
    info: PCMFormat,
    ranges: tuple[tuple[int, int], ...],
    cancelled: Callable[[], bool] | None,
) -> bool:
    edited = iter(ranges)
    current = next(edited, None)
    position = 0
    while position < size:
        _check_cancelled(cancelled)
        if current is not None:
            lo = data_start + current[0] * info.frame_bytes
            hi = data_start + current[1] * info.frame_bytes
            if position >= lo:
                position = hi
                current = next(edited, None)
                continue
            end = min(size, lo)
        else:
            end = size
        amount = min(_COPY_WINDOW, end - position)
        source.seek(position)
        staged.seek(position)
        if source.read(amount) != staged.read(amount):
            return False
        position += amount
    return True


def write_censored_wav(
    source: Path,
    staged: Path,
    instruction: AudioInstruction,
    *,
    fingerprint: SourceFingerprint,
    pcm: PCMFormat,
    cancelled: Callable[[], bool] | None = None,
) -> SourceFingerprint:
    """Write and verify a staged censored replacement while preserving other bytes."""
    created = False
    try:
        with open_stable_source(source) as (stream, size):
            hasher = SourceHasher()
            reader = WAV_FORMAT.open(
                stream, size, observe=hasher.update, cancelled=cancelled
            )
            try:
                if not (
                    reader.native_encoding.startswith("wav-pcm-")
                    or reader.native_encoding.startswith("wav-extensible-pcm-")
                ):
                    raise UnsupportedFormat(
                        f"Only uncompressed PCM WAV can be written, not "
                        f"{reader.native_encoding}"
                    )
                if hasher.bytes_read != size or hasher.fingerprint() != fingerprint:
                    raise StaleSourceEvidenceError("WAV source fingerprint changed")
                if reader.info != pcm:
                    raise StaleSourceEvidenceError("WAV PCM format changed")
                native_encoding = reader.native_encoding
                data_start, data_length, alignment = _data_layout(stream, size)
                if alignment > pcm.frame_bytes:
                    raise UnsupportedFormat("WAV frames contain sample padding")
                audio_bytes = pcm.frames * pcm.frame_bytes
                if data_length < audio_bytes:
                    raise UnsupportedFormat(
                        "WAV data chunk is shorter than decoded PCM"
                    )
                ranges = span_frames(pcm, instruction.cuts)
                with staged.open("xb") as output:
                    created = True
                    _copy(stream, output, 0, data_start, cancelled)
                    blocks = _paired_blocks(reader, stream, pcm, data_start)
                    for block in render_audio_instruction(
                        pcm,
                        blocks,
                        instruction,
                        read_frames=lambda start, count: _read_frames(
                            stream, data_start, pcm, start, count
                        ),
                    ):
                        _check_cancelled(cancelled)
                        output.write(block)
                    _copy(
                        stream,
                        output,
                        data_start + audio_bytes,
                        size,
                        cancelled,
                    )
                staged_hasher = SourceHasher()
                with staged.open("rb") as verified:
                    staged_size = staged.stat().st_size
                    staged_reader = WAV_FORMAT.open(
                        verified,
                        staged_size,
                        observe=staged_hasher.update,
                        cancelled=cancelled,
                    )
                    try:
                        if (
                            reader.info != pcm
                            or staged_reader.info != pcm
                            or staged_reader.native_encoding != native_encoding
                            or staged_size != size
                            or not _same_outside(
                                stream,
                                verified,
                                size,
                                data_start,
                                pcm,
                                ranges,
                                cancelled,
                            )
                        ):
                            raise MalformedFormat(
                                "Staged WAV failed preservation checks"
                            )
                        expected = render_audio_instruction(
                            pcm,
                            _paired_blocks(reader, stream, pcm, data_start),
                            instruction,
                            read_frames=lambda start, count: _read_frames(
                                stream, data_start, pcm, start, count
                            ),
                        )
                        for left, right in zip(
                            expected, staged_reader.blocks(), strict=True
                        ):
                            if left != right:
                                raise MalformedFormat(
                                    "Staged WAV samples differ from preview"
                                )
                    finally:
                        staged_reader.close()
                if staged_hasher.bytes_read != staged_size:
                    raise MalformedFormat("Staged WAV fingerprint is incomplete")
                return staged_hasher.fingerprint()
            finally:
                reader.close()
    except BaseException as error:
        if created:
            try:
                staged.unlink()
            except OSError as cleanup_error:
                error.add_note(f"Could not remove staged WAV: {cleanup_error}")
        raise
