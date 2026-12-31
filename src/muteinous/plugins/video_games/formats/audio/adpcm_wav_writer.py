"""Block-preserving writer for censored MS/IMA ADPCM WAV files."""

from __future__ import annotations

import math
import struct
from collections.abc import Callable
from fractions import Fraction
from pathlib import Path
from typing import Any, BinaryIO

import av
import numpy as np

from muteinous.core.audio.pcm import PCMFormat, span_frames
from muteinous.core.filtering.audio_edits import (
    AudioInstruction,
    render_audio_instruction,
)
from muteinous.core.filtering.settings import AudioStyle
from muteinous.infrastructure.sources.fingerprints import (
    SourceHasher,
    open_stable_source,
)
from muteinous.infrastructure.sources.validity import StaleSourceEvidenceError
from muteinous.models.source import SourceFingerprint
from muteinous.plugins.video_games.formats.audio.wav import WAV_FORMAT
from muteinous.plugins.video_games.formats.errors import (
    MalformedFormat,
    ReadCancelled,
    UnsupportedFormat,
)

_WINDOW = 64 * 1024


def _check(cancelled: Callable[[], bool] | None) -> None:
    if cancelled is not None and cancelled():
        raise ReadCancelled("ADPCM WAV writing cancelled")


def _layout(stream: BinaryIO, size: int) -> tuple[int, int, int, int]:
    position = 12
    fmt: tuple[int, int] | None = None
    data: tuple[int, int] | None = None
    while position + 8 <= size:
        stream.seek(position)
        header = stream.read(8)
        if len(header) != 8:
            raise MalformedFormat("Incomplete WAV chunk header")
        name, length = struct.unpack("<4sI", header)
        body = position + 8
        if body + length > size:
            raise MalformedFormat("WAV chunk exceeds source size")
        if name == b"fmt ":
            if fmt is not None:
                raise UnsupportedFormat("WAV must contain exactly one fmt chunk")
            fmt = (body, length)
        elif name == b"data":
            if data is not None:
                raise UnsupportedFormat("WAV must contain exactly one data chunk")
            data = (body, length)
        position = body + length + (length & 1)
    if fmt is None or data is None or fmt[1] < 16:
        raise UnsupportedFormat("WAV must contain fmt and data chunks")
    stream.seek(fmt[0])
    header = stream.read(16)
    tag, channels, _, _, align, _ = struct.unpack("<HHIIHH", header)
    return data[0], data[1], align, tag


def _capacity(tag: int, channels: int, align: int) -> int:
    if tag == 2:
        return 2 + (align - 7 * channels) * 2 // channels
    return 1 + (align - 4 * channels) * 2 // channels


def _encode(
    codec: str, samples: np.ndarray, previous: np.ndarray, rate: int, block_size: int
) -> bytes:
    """Encode one block after priming the ADPCM state with its predecessor."""
    channels = samples.shape[1]
    encoder: Any = av.CodecContext.create(codec, "w")
    encoder.sample_rate = rate
    encoder.layout = "mono" if channels == 1 else "stereo"
    planar = codec == "adpcm_ima_wav" or channels == 1
    encoder.format = "s16p" if planar else "s16"
    encoder.options = {"block_size": str(block_size), "trellis": "3"}
    try:
        encoder.open()
    except av.error.FFmpegError as error:
        raise UnsupportedFormat(
            "ADPCM encoder cannot represent this block layout"
        ) from error
    frame_size = encoder.frame_size

    def feed(values: np.ndarray, pts: int) -> list[bytes]:
        padded = np.zeros((frame_size, channels), dtype=np.int16)
        padded[: min(frame_size, len(values))] = values[:frame_size]
        array = padded.T.copy() if planar else padded.reshape(1, -1).copy()
        frame = av.AudioFrame.from_ndarray(
            array, format="s16p" if planar else "s16", layout=encoder.layout.name
        )
        frame.sample_rate = rate
        frame.pts = pts
        frame.time_base = Fraction(1, rate)
        return [bytes(packet) for packet in encoder.encode(frame)]

    feed(previous, 0)
    packets = feed(samples, frame_size)
    packets.extend(bytes(packet) for packet in encoder.encode(None))
    output = b"".join(packets)
    if len(output) < block_size:
        raise MalformedFormat("ADPCM encoder emitted no complete block")
    return output[-block_size:]


def _copy(
    source: BinaryIO,
    output: BinaryIO,
    start: int,
    end: int,
    cancelled: Callable[[], bool] | None,
) -> None:
    source.seek(start)
    while start < end:
        _check(cancelled)
        block = source.read(min(_WINDOW, end - start))
        if not block:
            raise MalformedFormat("Source ended during WAV copy")
        output.write(block)
        start += len(block)


def _same_outside(
    source: BinaryIO,
    staged: BinaryIO,
    size: int,
    data_start: int,
    align: int,
    data_length: int,
    rewritten: set[int],
    cancelled: Callable[[], bool] | None,
) -> bool:
    boundaries = [
        (data_start + i * align, data_start + min((i + 1) * align, data_length))
        for i in sorted(rewritten)
    ]
    position = 0
    for lo, hi in boundaries:
        while position < lo:
            _check(cancelled)
            amount = min(_WINDOW, lo - position)
            source.seek(position)
            staged.seek(position)
            if source.read(amount) != staged.read(amount):
                return False
            position += amount
        position = hi
    while position < size:
        _check(cancelled)
        amount = min(_WINDOW, size - position)
        source.seek(position)
        staged.seek(position)
        if source.read(amount) != staged.read(amount):
            return False
        position += amount
    return True


def _verify(
    source: BinaryIO,
    staged: BinaryIO,
    size: int,
    data_start: int,
    data_length: int,
    align: int,
    capacity: int,
    rewritten: set[int],
    expected: dict[int, np.ndarray],
    pcm: PCMFormat,
    ranges: tuple[tuple[int, int], ...],
    instruction: AudioInstruction,
    cancelled: Callable[[], bool] | None,
) -> None:
    staged.seek(0)
    checked = WAV_FORMAT.open(staged, size, cancelled=cancelled)
    original = WAV_FORMAT.open(source, size, cancelled=cancelled)
    try:
        if checked.info != pcm or checked.native_encoding != original.native_encoding:
            raise MalformedFormat("Staged ADPCM WAV format changed")
        if not _same_outside(
            source, staged, size, data_start, align, data_length, rewritten, cancelled
        ):
            raise MalformedFormat("Staged ADPCM WAV changed untouched bytes")
        orig_iter, got_iter = iter(original.blocks()), iter(checked.blocks())
        orig = np.concatenate(
            [np.frombuffer(b, dtype="<i2").reshape(-1, pcm.channels) for b in orig_iter]
        )
        got = np.concatenate(
            [np.frombuffer(b, dtype="<i2").reshape(-1, pcm.channels) for b in got_iter]
        )
        if len(orig) != pcm.frames or len(got) != pcm.frames:
            raise MalformedFormat("Staged ADPCM WAV sample count changed")
        for index in range((data_length + align - 1) // align):
            start = index * capacity
            end = min(pcm.frames, start + capacity)
            if index not in rewritten:
                if not np.array_equal(orig[start:end], got[start:end]):
                    raise MalformedFormat("Untouched ADPCM samples changed")
                continue
            want = expected[index][: end - start].astype(np.float64)
            actual = got[start:end].astype(np.float64)
            for channel in range(pcm.channels):
                for offset in range(0, len(want), 128):
                    stop = min(offset + 128, len(want))
                    excluded = np.zeros(stop - offset, dtype=bool)
                    for lo, hi in ranges:
                        a, b = max(start + offset, lo), min(start + stop, hi + 128)
                        if a < b:
                            excluded[a - start - offset : b - start - offset] = True
                    mask = ~excluded
                    if not mask.any():
                        continue
                    e, g = (
                        want[offset:stop, channel][mask],
                        actual[offset:stop, channel][mask],
                    )
                    erms, grms = (
                        float(np.sqrt(np.mean(e * e))),
                        float(np.sqrt(np.mean(g * g))),
                    )
                    if erms > 100:
                        error = float(np.sqrt(np.mean((g - e) ** 2)))
                        if error / erms > 0.85 or not 0.5 <= grms / erms <= 1.5:
                            raise MalformedFormat(
                                "Staged ADPCM damaged uncensored audio"
                            )
                    elif grms > 400:
                        raise MalformedFormat(
                            "Staged ADPCM introduced uncensored audio"
                        )
            for cut in instruction.cuts:
                lo = math.floor(cut.word_start * pcm.rate)
                hi = min(pcm.frames, math.ceil(cut.word_end * pcm.rate))
                lo, hi = max(lo, start), min(hi, end)
                if hi <= lo:
                    continue
                if (
                    math.floor(cut.word_start * pcm.rate)
                    - math.floor(cut.start * pcm.rate)
                    < 128
                ):
                    lo = min(hi, lo + 128)
                if hi - lo < 256:
                    lo += (hi - lo) // 2
                if lo < hi and np.max(np.abs(got[lo:hi])) > 64:
                    raise MalformedFormat("Staged ADPCM cut was not silenced")
    finally:
        checked.close()
        original.close()


def write_censored_adpcm_wav(
    source: Path,
    staged: Path,
    instruction: AudioInstruction,
    *,
    fingerprint: SourceFingerprint,
    pcm: PCMFormat,
    cancelled: Callable[[], bool] | None = None,
) -> SourceFingerprint:
    """Write and verify a staged, block-preserving ADPCM silence edit."""
    created = False
    try:
        with open_stable_source(source) as (stream, size):
            hasher = SourceHasher()
            reader = WAV_FORMAT.open(
                stream, size, observe=hasher.update, cancelled=cancelled
            )
            try:
                if reader.native_encoding not in ("wav-ms-adpcm", "wav-ima-adpcm"):
                    raise UnsupportedFormat("Only MS/IMA ADPCM WAV is writable")
                if (
                    hasher.bytes_read != size
                    or hasher.fingerprint() != fingerprint
                    or reader.info != pcm
                ):
                    raise StaleSourceEvidenceError("ADPCM WAV source evidence changed")
                if instruction.style is not AudioStyle.SILENCE:
                    raise UnsupportedFormat("Only silence censorship is supported")
                data_start, data_length, align, tag = _layout(stream, size)
                if tag not in (2, 0x11) or align <= 0 or pcm.representation != "s16":
                    raise UnsupportedFormat("Unsupported ADPCM WAV layout")
                if align > 8192:
                    raise UnsupportedFormat("ADPCM block exceeds encoder limit")
                capacity = _capacity(tag, pcm.channels, align)
                ranges = span_frames(pcm, instruction.cuts)
                count = (data_length + align - 1) // align
                rewritten = {
                    i
                    for i in range(count)
                    if any(
                        i * capacity < end and (i + 1) * capacity > start
                        for start, end in ranges
                    )
                }
                block_size = max(32, 1 << (align - 1).bit_length())
                if block_size > 8192:
                    raise UnsupportedFormat("ADPCM block exceeds encoder limit")

                rendered = render_audio_instruction(
                    pcm, reader.blocks(), instruction, read_frames=lambda _a, _b: b""
                )
                needed = rewritten | {i - 1 for i in rewritten if i > 0}
                expected: dict[int, np.ndarray] = {}
                position = 0
                pending = bytearray()
                for chunk in rendered:
                    pending.extend(chunk)
                    while len(pending) >= capacity * pcm.frame_bytes:
                        raw = bytes(pending[: capacity * pcm.frame_bytes])
                        del pending[: capacity * pcm.frame_bytes]
                        index = position // capacity
                        if index in needed:
                            values = (
                                np.frombuffer(raw, dtype="<i2")
                                .reshape(capacity, pcm.channels)
                                .copy()
                            )
                            expected[index] = values
                        position += capacity
                if pending:
                    index = position // capacity
                    if index in needed:
                        values = np.zeros((capacity, pcm.channels), dtype=np.int16)
                        values[: len(pending) // pcm.frame_bytes] = np.frombuffer(
                            pending, dtype="<i2"
                        ).reshape(-1, pcm.channels)
                        expected[index] = values
                with staged.open("xb") as output:
                    created = True
                    _copy(stream, output, 0, data_start, cancelled)
                    for i in range(count):
                        _check(cancelled)
                        start = data_start + i * align
                        length = min(align, data_length - i * align)
                        if i in rewritten:
                            prev = expected.get(
                                i - 1,
                                np.zeros((capacity, pcm.channels), dtype=np.int16),
                            )
                            samples = expected.get(
                                i, np.zeros((capacity, pcm.channels), dtype=np.int16)
                            )
                            packet = _encode(
                                "adpcm_ms" if tag == 2 else "adpcm_ima_wav",
                                samples,
                                prev,
                                pcm.rate,
                                block_size,
                            )
                            output.write(packet[:length])
                        else:
                            _copy(stream, output, start, start + length, cancelled)
                    _copy(stream, output, data_start + data_length, size, cancelled)
                staged_hash = SourceHasher()
                with staged.open("rb") as verified:
                    staged_size = staged.stat().st_size
                    staged_hash.update(verified.read())
                    _verify(
                        stream,
                        verified,
                        staged_size,
                        data_start,
                        data_length,
                        align,
                        capacity,
                        rewritten,
                        expected,
                        pcm,
                        ranges,
                        instruction,
                        cancelled,
                    )
                return staged_hash.fingerprint()
            finally:
                reader.close()
    except BaseException as error:
        if created:
            try:
                staged.unlink()
            except OSError as cleanup_error:
                error.add_note(f"Could not remove staged ADPCM WAV: {cleanup_error}")
        raise
