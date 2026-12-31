"""Selective, fixed-size frame reconstruction for loose MP3 files."""

from __future__ import annotations

import math
from collections.abc import Callable
from pathlib import Path
from typing import Any, cast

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
from muteinous.plugins.video_games.formats.audio.decode import (
    create_decoder,
    decode_packet,
    interleaved,
)
from muteinous.plugins.video_games.formats.audio.mp3 import (
    MP3_DECODER_DELAY,
    MP3_FORMAT,
    MP3Reader,
)
from muteinous.plugins.video_games.formats.audio.mp3_frames import (
    Mp3Frame,
    parse_frames,
    refresh_lame_music_crc,
    split_frames,
    transplant,
)
from muteinous.plugins.video_games.formats.errors import (
    MalformedFormat,
    ReadCancelled,
    UnsupportedFormat,
)


def _check(cancelled: Callable[[], bool] | None) -> None:
    if cancelled is not None and cancelled():
        raise ReadCancelled("MP3 writing cancelled")


def _verification_word_range(cut: Any, pcm: PCMFormat) -> tuple[int, int]:
    start = max(0, int(cut.word_start * pcm.rate))
    end = min(pcm.frames, math.ceil(cut.word_end * pcm.rate))
    if end - start > pcm.rate * 30 // 1000:
        margin = pcm.rate // 100
        start += margin
        end -= margin
    return start, end


def _decode_blocks(
    raw: bytes,
    frames: list[Mp3Frame],
    rate: int,
    channels: int,
    cancelled: Callable[[], bool] | None = None,
) -> Any:
    decoder = create_decoder("mp3float", b"", rate, channels)
    for index, frame in enumerate(frames):
        if index % 256 == 0:
            _check(cancelled)
        for decoded in decode_packet(
            decoder, raw[frame.offset : frame.offset + frame.size]
        ):
            values = np.frombuffer(interleaved(decoded), dtype="<f4")
            yield values.reshape(-1, channels)
    _check(cancelled)
    for decoded in decode_packet(decoder, None):
        values = np.frombuffer(interleaved(decoded), dtype="<f4")
        yield values.reshape(-1, channels)


def _copy_window_overlaps(
    block: np.ndarray,
    position: int,
    windows: list[tuple[int, int, np.ndarray]],
) -> None:
    end = position + len(block)
    for start, stop, values in windows:
        lo, hi = max(position, start), min(end, stop)
        if lo < hi:
            values[lo - start : hi - start] = block[lo - position : hi - position]


def _fill_windows(
    blocks: Any,
    windows: list[tuple[int, int, np.ndarray]],
    position_offset: int = 0,
) -> int:
    position = position_offset
    for block in blocks:
        _copy_window_overlaps(block, position, windows)
        position += len(block)
    return position - position_offset


def _make_windows(
    runs: list[tuple[int, int]], spf: int, frame_count: int, channels: int
) -> list[tuple[int, int, np.ndarray]]:
    return [
        (
            max(0, (first - 4) * spf),
            min(frame_count * spf, (last + 5) * spf),
            np.zeros(
                (
                    min(frame_count * spf, (last + 5) * spf)
                    - max(0, (first - 4) * spf),
                    channels,
                ),
                dtype=np.float32,
            ),
        )
        for first, last in runs
    ]


def _encode_run(
    feed: np.ndarray, rate: int, channels: int, joint: bool, bitrate: int
) -> list[bytes]:
    encoder = av.CodecContext.create("libmp3lame", "w")
    encoder.sample_rate = rate
    encoder.layout = "mono" if channels == 1 else "stereo"
    encoder.format = "fltp"
    encoder.bit_rate = bitrate
    encoder.options = {"reservoir": "0", "joint_stereo": "1" if joint else "0"}
    encoder.open()
    spf = 1152 if rate >= 32000 else 576
    packets = []
    for offset in range(0, len(feed), spf):
        values = feed[offset : offset + spf]
        if len(values) < spf:
            values = np.pad(values, ((0, spf - len(values)), (0, 0)))
        frame = av.AudioFrame.from_ndarray(
            values.T.copy(), format="fltp", layout=encoder.layout.name
        )
        frame.sample_rate = rate
        frame.pts = offset
        packets.extend(encoder.encode(frame))
    packets.extend(encoder.encode(None))
    return split_frames(b"".join(bytes(packet) for packet in packets))


def _collect_rendered_windows(
    reader: Any,
    pcm: PCMFormat,
    instruction: AudioInstruction,
    windows: list[tuple[int, int, np.ndarray]],
    trim: int,
) -> int:
    return _fill_windows(
        (
            np.frombuffer(block, dtype="<f4").reshape(-1, pcm.channels)
            for block in render_audio_instruction(
                pcm,
                reader.blocks(),
                instruction,
                read_frames=lambda _start, _count: b"",
            )
        ),
        windows,
        trim,
    )


def _verify_staged(
    source: bytes,
    staged: Path,
    size: int,
    pcm: PCMFormat,
    original_frames: list[Mp3Frame],
    ranges: list[tuple[int, int]],
    file_ranges: list[tuple[int, int]],
    source_windows: list[tuple[int, int, np.ndarray]],
    expected_windows: list[tuple[int, int, np.ndarray]],
    instruction: AudioInstruction,
    trim: int,
    spf: int,
    cancelled: Callable[[], bool] | None,
) -> SourceFingerprint:
    hasher = SourceHasher()
    with staged.open("rb") as stream:
        staged_bytes = stream.read()
        if len(staged_bytes) != size:
            raise MalformedFormat("Staged MP3 size changed")
        stream.seek(0)
        staged_reader = MP3_FORMAT.open(
            stream, size, observe=hasher.update, cancelled=cancelled
        )
        staged_reader = cast(MP3Reader, staged_reader)
        try:
            if staged_reader.info != pcm:
                raise MalformedFormat("Staged MP3 PCM format changed")
            staged_start, staged_end = staged_reader._start, staged_reader._end
            staged_skip = staged_reader._layout._skip_first
        finally:
            staged_reader.close()
    # Compare all unreported bytes exactly; only transplant ranges may differ.
    covered = bytearray(size)
    for lo, hi in file_ranges:
        covered[lo:hi] = b"\1" * (hi - lo)
    source_view = np.frombuffer(source, dtype=np.uint8)
    staged_view = np.frombuffer(staged_bytes, dtype=np.uint8)
    if np.any(
        (source_view != staged_view) & (np.frombuffer(covered, dtype=np.uint8) == 0)
    ):
        raise MalformedFormat("Staged MP3 changed bytes outside replacement ranges")
    staged_frames = parse_frames(
        staged_bytes, staged_start, staged_end, skip_first=staged_skip
    )
    source_position = 0
    staged_position = 0
    staged_windows = [
        (lo, hi, np.zeros_like(values)) for lo, hi, values in source_windows
    ]
    source_blocks = iter(
        _decode_blocks(source, original_frames, pcm.rate, pcm.channels, cancelled)
    )
    staged_blocks = iter(
        _decode_blocks(staged_bytes, staged_frames, pcm.rate, pcm.channels, cancelled)
    )
    sentinel = object()
    allowed_ranges = []
    for first, last in ranges:
        lo = max(0, first * spf)
        hi = min(len(original_frames) * spf, last * spf + 576 + MP3_DECODER_DELAY)
        allowed_ranges.append((lo, hi))
    while True:
        original_block = next(source_blocks, sentinel)
        staged_block = next(staged_blocks, sentinel)
        if original_block is sentinel and staged_block is sentinel:
            break
        if original_block is sentinel or staged_block is sentinel:
            raise MalformedFormat("Staged MP3 decoded length changed")
        assert isinstance(original_block, np.ndarray)
        assert isinstance(staged_block, np.ndarray)
        if len(original_block) != len(staged_block):
            raise MalformedFormat("Staged MP3 decoded length changed")
        _copy_window_overlaps(original_block, source_position, source_windows)
        _copy_window_overlaps(staged_block, staged_position, staged_windows)
        block_end = source_position + len(original_block)
        cursor = source_position
        for lo, hi in allowed_ranges:
            if hi <= cursor or lo >= block_end:
                continue
            gap_end = min(lo, block_end)
            if cursor < gap_end and not np.array_equal(
                original_block[cursor - source_position : gap_end - source_position],
                staged_block[cursor - staged_position : gap_end - staged_position],
            ):
                raise MalformedFormat("Staged MP3 changed kept decoded audio")
            cursor = max(cursor, min(hi, block_end))
        if cursor < block_end and not np.array_equal(
            original_block[cursor - source_position :],
            staged_block[cursor - staged_position :],
        ):
            raise MalformedFormat("Staged MP3 changed kept decoded audio")
        source_position = block_end
        staged_position += len(staged_block)
    if (
        source_position != staged_position
        or source_position != len(original_frames) * spf
    ):
        raise MalformedFormat("Staged MP3 decoded length changed")
    if source_position < trim + pcm.frames:
        raise MalformedFormat("Staged MP3 PCM length changed")
    for run_index, (run_first, run_last) in enumerate(ranges):
        window_start, window_end, expected_window = expected_windows[run_index]
        _, _, source_window = source_windows[run_index]
        _, _, staged_window = staged_windows[run_index]
        lo, hi = max(0, run_first * spf), min(source_position, (run_last + 1) * spf)
        a = max(trim, lo)
        b = min(trim + pcm.frames, hi)
        window = max(1, spf // 2)
        if a < b:
            for raw_start in range(a, b - window + 1, window):
                raw_end = raw_start + window
                # Samples near censored spans are not evidence about kept audio.
                overlaps_cut = any(
                    raw_start < min(trim + pcm.frames, hi + trim + window)
                    and raw_end > max(trim, lo + trim - window)
                    for lo, hi in span_frames(pcm, instruction.cuts)
                )
                if overlaps_cut:
                    continue
                target = expected_window[
                    raw_start - window_start : raw_end - window_start
                ]
                observed = staged_window[
                    raw_start - window_start : raw_end - window_start
                ]
                for channel in range(pcm.channels):
                    expected_channel = target[:, channel]
                    observed_channel = observed[:, channel]
                    rms = float(np.sqrt(np.mean(expected_channel**2)))
                    expected_start = raw_start - window_start
                    expected_end = raw_end - window_start
                    ref = float(
                        max(
                            float(
                                np.sqrt(
                                    np.mean(
                                        expected_window[
                                            max(
                                                0, expected_start + offset * window
                                            ) : min(
                                                len(expected_window),
                                                expected_end + offset * window,
                                            ),
                                            channel,
                                        ]
                                        ** 2
                                    )
                                )
                            )
                            for offset in (-1, 0, 1)
                        )
                    )
                    if ref <= 0.01:
                        continue
                    got = float(np.sqrt(np.mean(observed_channel**2)))
                    diff = float(
                        np.sqrt(np.mean((observed_channel - expected_channel) ** 2))
                    )
                    # Local loudness prevents quiet transition windows from inflating relative error.
                    if (
                        diff / ref > 0.9
                        or got / ref > 2.0
                        or (rms > 0.25 * ref and got < 0.15 * rms)
                    ):
                        raise MalformedFormat("Staged MP3 damaged kept audio")
    for cut in instruction.cuts:
        lo, hi = _verification_word_range(cut, pcm)
        if hi <= lo:
            raise MalformedFormat("MP3 cut has no verification samples")
        raw_lo, raw_hi = lo + trim, hi + trim
        matching = next(
            (
                values
                for start, end, values in source_windows
                if start <= raw_lo and raw_hi <= end
            ),
            None,
        )
        actual_matching = next(
            (
                values
                for start, end, values in staged_windows
                if start <= raw_lo and raw_hi <= end
            ),
            None,
        )
        if matching is None or actual_matching is None:
            raise MalformedFormat("MP3 cut has no verification samples")
        start = next(
            start
            for start, end, _ in source_windows
            if start <= raw_lo and raw_hi <= end
        )
        before = matching[raw_lo - start : raw_hi - start]
        after = actual_matching[raw_lo - start : raw_hi - start]
        before_rms = float(np.sqrt(np.mean(before**2)))
        after_rms = float(np.sqrt(np.mean(after**2)))
        if after_rms > max(0.03 * before_rms, 0.001):
            raise MalformedFormat("Staged MP3 did not sufficiently silence a cut")
    return hasher.fingerprint()


def write_censored_mp3(
    source: Path,
    staged: Path,
    instruction: AudioInstruction,
    *,
    fingerprint: SourceFingerprint,
    pcm: PCMFormat,
    cancelled: Callable[[], bool] | None = None,
) -> SourceFingerprint:
    created = False
    try:
        if instruction.style is not AudioStyle.SILENCE:
            raise UnsupportedFormat("Only silence censorship is supported")
        with open_stable_source(source) as (stream, size):
            hasher = SourceHasher()
            reader = MP3_FORMAT.open(
                stream, size, observe=hasher.update, cancelled=cancelled
            )
            reader = cast(MP3Reader, reader)
            try:
                if reader.native_encoding != "mp3":
                    raise UnsupportedFormat("Only native MP3 can be written")
                if hasher.bytes_read != size or hasher.fingerprint() != fingerprint:
                    raise StaleSourceEvidenceError("MP3 source fingerprint changed")
                if reader.info != pcm:
                    raise StaleSourceEvidenceError("MP3 PCM format changed")
                stream.seek(0)
                original = stream.read()
                all_frames = parse_frames(
                    original,
                    reader._start,
                    reader._end,
                    skip_first=False,
                )
                if (
                    all_frames
                    and not reader._layout._skip_first
                    and not (original[all_frames[0].offset + 1] & 1)
                    and original[
                        all_frames[0].area_offset : all_frames[0].area_offset + 4
                    ]
                    in (b"Xing", b"Info")
                ):
                    raise UnsupportedFormat(
                        "CRC-protected MP3 Xing/Info tag is not supported"
                    )
                frames = parse_frames(
                    original,
                    reader._start,
                    reader._end,
                    skip_first=reader._layout._skip_first,
                )
                if not frames:
                    raise MalformedFormat("MP3 has no audio frames")
                spf = frames[0].samples
                trim = (
                    reader._layout._delay + MP3_DECODER_DELAY
                    if reader._layout._gapless
                    else 0
                )
                margin = 1 if frames[0].version == 1 else 2
                n = len(frames)
                runs: list[tuple[int, int]] = []
                for lo, hi in span_frames(pcm, instruction.cuts):
                    first = max(0, (lo + trim) // spf - margin)
                    last = min(n, (hi + trim - 1) // spf + 1 + margin)
                    if runs and first <= runs[-1][1] + 2:
                        runs[-1] = (runs[-1][0], max(runs[-1][1], last))
                    else:
                        runs.append((first, last))
                source_windows = _make_windows(runs, spf, n, pcm.channels)
                expected_windows = [
                    (lo, hi, np.zeros_like(values)) for lo, hi, values in source_windows
                ]
                source_length = _fill_windows(
                    _decode_blocks(original, frames, pcm.rate, pcm.channels, cancelled),
                    source_windows,
                )
                rendered_length = _collect_rendered_windows(
                    reader, pcm, instruction, expected_windows, trim
                )
                if source_length < trim + pcm.frames or rendered_length != pcm.frames:
                    raise MalformedFormat("Decoded MP3 PCM length changed")
                output = bytearray(original)
                changed_ranges = []
                bitrates = (
                    (320, 256, 224, 192, 160, 128, 112, 96, 80, 64, 56, 48, 40, 32)
                    if frames[0].version == 1
                    else (160, 144, 128, 112, 96, 80, 64, 56, 48, 40, 32, 24, 16, 8)
                )
                for run_index, (first, last) in enumerate(runs):
                    _check(cancelled)
                    count = last - first
                    feed_start = (first - 3) * spf + 1105
                    feed_count = (3 + count + 3) * spf
                    feed = np.zeros((feed_count, pcm.channels), dtype=np.float32)
                    window_start, window_end, decoded = source_windows[run_index]
                    raw_lo, raw_hi = (
                        max(0, feed_start),
                        min(source_length, feed_start + feed_count),
                    )
                    copy_lo, copy_hi = (
                        max(raw_lo, window_start),
                        min(raw_hi, window_end),
                    )
                    if copy_lo < copy_hi:
                        feed[copy_lo - feed_start : copy_hi - feed_start] = decoded[
                            copy_lo - window_start : copy_hi - window_start
                        ]
                    _, _, expected = expected_windows[run_index]
                    for lo, hi in span_frames(pcm, instruction.cuts):
                        a, b = (
                            max(lo + trim, feed_start),
                            min(hi + trim, feed_start + feed_count),
                        )
                        if a < b:
                            feed[a - feed_start : b - feed_start] = expected[
                                a - window_start : b - window_start
                            ]
                        if lo == 0 and feed_start < trim:
                            feed[: max(0, min(feed_count, trim - feed_start))] = 0
                        if (
                            hi == pcm.frames
                            and trim + pcm.frames < feed_start + feed_count
                        ):
                            feed[max(0, trim + pcm.frames - feed_start) :] = 0
                    candidates = []
                    for bitrate in bitrates:
                        try:
                            candidates = _encode_run(
                                feed,
                                pcm.rate,
                                pcm.channels,
                                frames[first].mode == 1,
                                bitrate * 1000,
                            )
                        except av.error.FFmpegError, ValueError:
                            continue
                        if len(candidates) < 3 + count:
                            continue
                        replacements = candidates[3 : 3 + count]
                        trial = bytearray(output)
                        try:
                            file_ranges = transplant(trial, frames, first, replacements)
                        except UnsupportedFormat:
                            continue
                        output = trial
                        changed_ranges.extend(file_ranges)
                        break
                    else:
                        raise UnsupportedFormat(
                            "No MP3 bitrate fits replacement frames"
                        )
                if reader._layout._skip_first:
                    tag_frames = parse_frames(
                        original,
                        reader._start,
                        reader._end,
                        skip_first=False,
                    )
                    if tag_frames:
                        changed_ranges.extend(
                            refresh_lame_music_crc(output, original, tag_frames[0])
                        )
                with staged.open("xb") as target:
                    created = True
                    _check(cancelled)
                    target.write(output)
                return _verify_staged(
                    original,
                    staged,
                    size,
                    pcm,
                    frames,
                    runs,
                    changed_ranges,
                    source_windows,
                    expected_windows,
                    instruction,
                    trim,
                    spf,
                    cancelled,
                )
            finally:
                reader.close()
    except BaseException as error:
        if created:
            try:
                staged.unlink()
            except OSError as cleanup_error:
                error.add_note(f"Could not remove staged MP3: {cleanup_error}")
        raise
