"""Preserve-container writer for already-PCM Wwise media."""

from __future__ import annotations

import struct
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO

from muteinous.core.audio.pcm import BLOCK_FRAMES, PCMFormat, span_frames
from muteinous.core.filtering.audio_edits import (
    AudioInstruction,
    render_audio_instruction,
)
from muteinous.core.temporary_space import require_temporary_space
from muteinous.infrastructure.sources.fingerprints import (
    SourceHasher,
    fingerprint_file,
    open_stable_source,
)
from muteinous.infrastructure.sources.validity import StaleSourceEvidenceError
from muteinous.infrastructure.tools import ToolError
from muteinous.infrastructure.tools.vgmstream import VgmstreamDecoder
from muteinous.models.source import SourceFingerprint
from muteinous.plugins.video_games.formats.audio.temporary import temporary_directory
from muteinous.plugins.video_games.formats.audio.wwise_vorbis import (
    censored_vorbis_blocks,
    read_vorbis_layout,
    verify_decoded,
    verify_silenced_bytes,
)
from muteinous.plugins.video_games.formats.errors import (
    MalformedFormat,
    ReadCancelled,
    UnsupportedFormat,
)

_COPY_WINDOW = 64 * 1024


@dataclass(frozen=True, slots=True)
class WwiseMedia:
    complete: bool
    format_tag: int | None
    channels: int | None
    rate: int | None
    data_offset: int | None
    data_size: int | None
    pcm16: bool


def parse_media(stream: BinaryIO, offset: int, size: int) -> WwiseMedia | None:
    """Inspect chunk headers within one bounded Wwise media region."""
    if size < 12:
        return None
    stream.seek(offset)
    header = stream.read(12)
    if len(header) != 12 or header[:4] not in (b"RIFF", b"RIFX"):
        return None
    if header[:4] == b"RIFX":
        return WwiseMedia(True, None, None, None, None, None, False)

    position = 12
    fmt_count = data_count = 0
    tag = channels = rate = None
    fmt_size = None
    data_offset = data_size = None
    chunks = 0
    complete = True
    while position < size:
        remaining = size - position
        if remaining < 8:
            stream.seek(offset + position)
            tail = stream.read(remaining)
            complete = len(tail) == remaining and not any(tail)
            break
        stream.seek(offset + position)
        raw_header = stream.read(8)
        if len(raw_header) != 8:
            complete = False
            break
        name, length = struct.unpack("<4sI", raw_header)
        body = position + 8
        end = body + length
        chunks += 1
        if chunks > 100_000 or end > size:
            if name == b"data":
                data_count += 1
                data_offset, data_size = body, length
            complete = False
            break
        if name == b"fmt ":
            fmt_count += 1
            fmt_size = length
            if length >= 16:
                stream.seek(offset + body)
                raw_fmt = stream.read(16)
                if len(raw_fmt) == 16:
                    tag, channels, rate, _, align, bits = struct.unpack(
                        "<HHIIHH", raw_fmt
                    )
                else:
                    tag = channels = rate = None
        elif name == b"data":
            data_count += 1
            data_offset, data_size = body, length
        position = end

    complete = complete and fmt_count > 0 and data_count > 0
    is_pcm = bool(
        complete
        and fmt_count == 1
        and data_count == 1
        and tag in (1, 0xFFFE)
        and fmt_size in (0x10, 0x12, 0x18, 0x28)
        and channels is not None
        and 1 <= channels <= 32
        and rate is not None
        and rate > 0
        and align == 2 * channels
        and bits == 16
        and data_size is not None
        and data_size > 0
        and data_size % (2 * channels) == 0
    )
    if is_pcm and data_offset is not None:
        stream.seek(offset + data_offset)
        is_pcm = stream.read(4) != b"OggS"
    return WwiseMedia(
        complete, tag, channels, rate, data_offset, data_size, bool(is_pcm)
    )


def _check_cancelled(cancelled: Callable[[], bool] | None) -> None:
    if cancelled is not None and cancelled():
        raise ReadCancelled("Wwise writing cancelled")


def _raw_blocks(stream: BinaryIO, offset: int, info: PCMFormat) -> Iterator[bytes]:
    position = offset
    remaining = info.frames
    while remaining:
        count = min(remaining, BLOCK_FRAMES)
        amount = count * info.frame_bytes
        stream.seek(position)
        block = stream.read(amount)
        if len(block) != amount:
            raise UnsupportedFormat("Wwise PCM sample bytes are incomplete")
        yield block
        position += amount
        remaining -= count


def censored_blocks(
    stream: BinaryIO,
    offset: int,
    size: int,
    media: WwiseMedia,
    instruction: AudioInstruction,
    *,
    cancelled: Callable[[], bool] | None = None,
) -> Iterator[bytes]:
    """Yield one complete Wwise region with its audio censored."""
    if media.format_tag == 0xFFFF:
        yield from censored_vorbis_blocks(
            stream, offset, size, instruction, cancelled=cancelled
        )
        return
    if not media.pcm16 or media.channels is None or media.rate is None:
        raise UnsupportedFormat("Wwise media is not writable PCM16")
    assert media.data_offset is not None and media.data_size is not None
    frame_bytes = 2 * media.channels
    frames = media.data_size // frame_bytes
    info = PCMFormat(media.rate, media.channels, "s16", frames)
    data_start = media.data_offset
    data_end = min(size, data_start + media.data_size)
    cursor = 0
    samples = iter(
        render_audio_instruction(
            info,
            _raw_blocks(stream, offset + data_start, info),
            instruction,
            read_frames=lambda start, count: _read_frames(
                stream, offset + data_start, info, start, count
            ),
        )
    )
    sample_block = b""
    while cursor < size:
        _check_cancelled(cancelled)
        if cursor < data_start or cursor >= data_end:
            end = min(
                size, data_start if cursor < data_start else cursor + _COPY_WINDOW
            )
            amount = min(_COPY_WINDOW, end - cursor)
            stream.seek(offset + cursor)
            block = stream.read(amount)
            if len(block) != amount:
                raise UnsupportedFormat("Wwise media region is incomplete")
            yield block
            cursor += amount
            continue
        if not sample_block:
            sample_block = next(samples, b"")
            if not sample_block:
                raise UnsupportedFormat("Wwise PCM sample bytes are incomplete")
        amount = min(len(sample_block), data_end - cursor)
        yield sample_block[:amount]
        sample_block = sample_block[amount:]
        cursor += amount


def _read_frames(
    stream: BinaryIO, data_start: int, info: PCMFormat, start: int, count: int
) -> bytes:
    stream.seek(data_start + start * info.frame_bytes)
    return stream.read(count * info.frame_bytes)


@dataclass(frozen=True, slots=True)
class MediaPatch:
    offset: int
    length: int
    source: str
    source_offset: int
    source_size: int
    instruction: AudioInstruction


def _copy_step(
    source: BinaryIO,
    output: BinaryIO,
    start: int,
    end: int,
    cancelled: Callable[[], bool] | None,
) -> None:
    source.seek(start)
    while start < end:
        _check_cancelled(cancelled)
        block = source.read(min(_COPY_WINDOW, end - start))
        if not block:
            raise MalformedFormat("Source ended during Wwise copy")
        output.write(block)
        start += len(block)


def _patch_info(
    stream: BinaryIO, patch: MediaPatch
) -> tuple[WwiseMedia, PCMFormat | None]:
    media = parse_media(stream, patch.source_offset, patch.source_size)
    if media is None or not media.complete:
        raise UnsupportedFormat("Wwise source media is not complete")
    if media.format_tag == 0xFFFF:
        return media, None
    if not media.pcm16:
        raise UnsupportedFormat("Wwise source media is not complete PCM16")
    assert media.channels is not None and media.rate is not None
    assert media.data_size is not None
    info = PCMFormat(
        media.rate, media.channels, "s16", media.data_size // (2 * media.channels)
    )
    return media, info


def _render_patch(
    stream: BinaryIO,
    patch: MediaPatch,
    media: WwiseMedia,
    cancelled: Callable[[], bool] | None,
) -> Iterator[bytes]:
    yield from censored_blocks(
        stream,
        patch.source_offset,
        patch.source_size if media.format_tag == 0xFFFF else patch.length,
        media,
        patch.instruction,
        cancelled=cancelled,
    )


def _verify_staged(
    original: Path,
    staged: Path,
    patches: Sequence[MediaPatch],
    sources: Callable[[str], Path],
    size: int,
    cancelled: Callable[[], bool] | None,
    decoder: VgmstreamDecoder | None,
) -> SourceFingerprint:
    with (
        open_stable_source(original) as (before, original_size),
        staged.open("rb") as after,
    ):
        if original_size != size or staged.stat().st_size != size:
            raise MalformedFormat("Staged Wwise file failed preservation checks")
        position = 0
        for patch in patches:
            _check_cancelled(cancelled)
            _verify_unchanged(before, after, position, patch.offset, cancelled)
            source_path = sources(patch.source)
            with open_stable_source(source_path) as (media_stream, source_size):
                if (
                    patch.length > patch.source_size
                    or patch.source_offset + patch.source_size > source_size
                ):
                    raise MalformedFormat(
                        "Staged Wwise file failed preservation checks"
                    )
                media, info = _patch_info(media_stream, patch)
                if media.format_tag == 0xFFFF:
                    layout = read_vorbis_layout(
                        media_stream, patch.source_offset, patch.source_size
                    )
                    verify_silenced_bytes(
                        before,
                        patch.offset,
                        after,
                        patch.offset,
                        patch.length,
                        layout,
                        patch.instruction,
                        cancelled=cancelled,
                    )
                    if patch.length == patch.source_size:
                        if decoder is None:
                            raise UnsupportedFormat(
                                "vgmstream is needed to check silenced Wwise Vorbis"
                            )
                        with (
                            temporary_directory() as original_dir,
                            temporary_directory() as staged_dir,
                        ):
                            require_temporary_space(2 * patch.source_size)
                            original_wem = Path(original_dir) / "original.wem"
                            staged_wem = Path(staged_dir) / "staged.wem"
                            for source_stream, start, destination in (
                                (before, patch.offset, original_wem),
                                (after, patch.offset, staged_wem),
                            ):
                                source_stream.seek(start)
                                with destination.open("xb") as target:
                                    remaining = patch.source_size
                                    while remaining:
                                        amount = min(_COPY_WINDOW, remaining)
                                        block = source_stream.read(amount)
                                        if len(block) != amount:
                                            raise MalformedFormat(
                                                "Staged Wwise file failed preservation checks"
                                            )
                                        target.write(block)
                                        remaining -= amount
                            verify_decoded(
                                original_wem,
                                staged_wem,
                                layout,
                                patch.instruction,
                                decoder,
                                cancelled=cancelled,
                            )
                    position = patch.offset + patch.length
                    continue
                assert info is not None
                assert media.data_offset is not None
                permitted = tuple(
                    (
                        patch.offset + media.data_offset + first * info.frame_bytes,
                        min(
                            patch.offset + patch.length,
                            patch.offset + media.data_offset + last * info.frame_bytes,
                        ),
                    )
                    for first, last in span_frames(info, patch.instruction.cuts)
                    if patch.offset + media.data_offset + first * info.frame_bytes
                    < patch.offset + patch.length
                )
                rendered_bytes = 0
                for block in _render_patch(media_stream, patch, media, cancelled):
                    for start in range(0, len(block), _COPY_WINDOW):
                        _check_cancelled(cancelled)
                        piece = block[start : start + _COPY_WINDOW]
                        if rendered_bytes + len(piece) > patch.length:
                            piece = piece[: patch.length - rendered_bytes]
                        if not piece:
                            break
                        absolute = patch.offset + rendered_bytes
                        after.seek(absolute)
                        staged_piece = after.read(len(piece))
                        before.seek(absolute)
                        original_piece = before.read(len(piece))
                        if (
                            len(staged_piece) != len(piece)
                            or len(original_piece) != len(piece)
                            or staged_piece != piece
                        ):
                            raise MalformedFormat(
                                "Staged Wwise file failed preservation checks"
                            )
                        preserved = bytearray(original_piece)
                        piece_end = absolute + len(piece)
                        for allowed_start, allowed_end in permitted:
                            lo = max(absolute, allowed_start)
                            hi = min(piece_end, allowed_end)
                            if lo < hi:
                                preserved[lo - absolute : hi - absolute] = staged_piece[
                                    lo - absolute : hi - absolute
                                ]
                        if bytes(preserved) != staged_piece:
                            raise MalformedFormat(
                                "Staged Wwise file failed preservation checks"
                            )
                        rendered_bytes += len(piece)
                    if rendered_bytes == patch.length:
                        break
                if rendered_bytes != patch.length:
                    raise MalformedFormat(
                        "Staged Wwise file failed preservation checks"
                    )
            position = patch.offset + patch.length
        _verify_unchanged(before, after, position, size, cancelled)
    return fingerprint_file(staged, cancelled=cancelled)


def _verify_unchanged(
    original: BinaryIO,
    staged: BinaryIO,
    start: int,
    end: int,
    cancelled: Callable[[], bool] | None,
) -> None:
    position = start
    while position < end:
        _check_cancelled(cancelled)
        amount = min(_COPY_WINDOW, end - position)
        original.seek(position)
        staged.seek(position)
        left = original.read(amount)
        right = staged.read(amount)
        if len(left) != amount or right != left:
            raise MalformedFormat("Staged Wwise file failed preservation checks")
        position += amount


def write_patched_file(
    original: Path,
    staged: Path,
    patches: Sequence[MediaPatch],
    sources: Callable[[str], Path],
    *,
    expected: SourceFingerprint | None,
    cancelled: Callable[[], bool] | None = None,
    decoder: Callable[[], VgmstreamDecoder] | None = None,
) -> tuple[SourceFingerprint, SourceFingerprint]:
    """Write and independently verify a patched Wwise container."""
    created = False
    try:
        normalized: list[MediaPatch] = []
        for patch in sorted(patches, key=lambda item: (item.offset, item.length)):
            if patch.offset < 0 or patch.length < 0 or patch.source_offset < 0:
                raise UnsupportedFormat("Invalid Wwise media patch extent")
            if (
                normalized
                and patch.offset < normalized[-1].offset + normalized[-1].length
            ):
                previous = normalized[-1]
                if (
                    patch.offset == previous.offset
                    and patch.length == previous.length
                    and patch.source == previous.source
                    and patch.source_offset == previous.source_offset
                    and patch.source_size == previous.source_size
                    and patch.instruction == previous.instruction
                ):
                    continue
                raise UnsupportedFormat("Overlapping Wwise media patches")
            normalized.append(patch)
        with open_stable_source(original) as (source, size):
            hasher = SourceHasher()
            with staged.open("xb") as output:
                created = True
                position = 0
                for patch in normalized:
                    _check_cancelled(cancelled)
                    if (
                        patch.length > patch.source_size
                        or patch.offset + patch.length > size
                    ):
                        raise StaleSourceEvidenceError("Wwise patch extent changed")
                    media_path = sources(patch.source)
                    with open_stable_source(media_path) as (
                        media_stream,
                        media_file_size,
                    ):
                        if patch.source_offset + patch.source_size > media_file_size:
                            raise StaleSourceEvidenceError(
                                "Wwise source media extent changed"
                            )
                        media, _ = _patch_info(media_stream, patch)
                        source_compare = media_stream
                        source_compare.seek(patch.source_offset)
                        source.seek(patch.offset)
                        remaining = patch.length
                        while remaining:
                            amount = min(_COPY_WINDOW, remaining)
                            left, right = (
                                source.read(amount),
                                source_compare.read(amount),
                            )
                            if len(left) != amount or left != right:
                                raise StaleSourceEvidenceError(
                                    "Wwise media premise changed"
                                )
                            remaining -= amount
                        _copy_step(source, output, position, patch.offset, cancelled)
                        remaining_patch = patch.length
                        for block in _render_patch(
                            media_stream, patch, media, cancelled
                        ):
                            _check_cancelled(cancelled)
                            if not remaining_patch:
                                break
                            write = block[:remaining_patch]
                            output.write(write)
                            remaining_patch -= len(write)
                        if remaining_patch:
                            raise MalformedFormat("Wwise patch output is incomplete")
                        position = patch.offset + patch.length
                _copy_step(source, output, position, size, cancelled)
            source.seek(0)
            while True:
                _check_cancelled(cancelled)
                block = source.read(_COPY_WINDOW)
                if not block:
                    break
                hasher.update(block)
            if hasher.bytes_read != size:
                raise MalformedFormat("Original Wwise file ended during hashing")
            original_fingerprint = hasher.fingerprint()
            if expected is not None and original_fingerprint != expected:
                raise StaleSourceEvidenceError("Wwise source fingerprint changed")
        has_vorbis = False
        for patch in normalized:
            with sources(patch.source).open("rb") as media_stream:
                candidate = parse_media(
                    media_stream, patch.source_offset, patch.source_size
                )
            if candidate is not None and candidate.format_tag == 0xFFFF:
                has_vorbis = True
                break
        if has_vorbis:
            if decoder is None:
                raise UnsupportedFormat(
                    "vgmstream is needed to check silenced Wwise Vorbis"
                )
            try:
                resolved_decoder = decoder()
            except ToolError as error:
                raise UnsupportedFormat(
                    "vgmstream is needed to check silenced Wwise Vorbis"
                ) from error
        else:
            resolved_decoder = None
        staged_fingerprint = _verify_staged(
            original, staged, normalized, sources, size, cancelled, resolved_decoder
        )
        return original_fingerprint, staged_fingerprint
    except BaseException as error:
        if created:
            try:
                staged.unlink()
            except OSError as cleanup_error:
                error.add_note(f"Could not remove staged Wwise file: {cleanup_error}")
        raise
