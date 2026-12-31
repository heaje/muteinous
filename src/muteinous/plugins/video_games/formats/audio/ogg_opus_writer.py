"""Selective packet reconstruction for staged loose Ogg Opus censorship."""

from __future__ import annotations

import math
import struct
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path
from typing import Any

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
from muteinous.plugins.video_games.formats.audio.ogg import OGG_FORMAT, ogg_checksum
from muteinous.plugins.video_games.formats.errors import (
    MalformedFormat,
    ReadCancelled,
    UnsupportedFormat,
)

_FRAME_DURATIONS = {
    120,
    240,
    480,
    960,
    1920,
    2880,
    3840,
    4800,
    5760,
}


@dataclass(frozen=True, slots=True)
class OpusWriteResult:
    staged: SourceFingerprint
    ranges: tuple[tuple[int, int], ...]


@dataclass(frozen=True, slots=True)
class _Page:
    raw: bytes
    flags: int
    granule: int
    serial: int
    sequence: int
    lacing: bytes
    completed: tuple[int, ...]


def _check(cancelled: Callable[[], bool] | None) -> None:
    if cancelled is not None and cancelled():
        raise ReadCancelled("Ogg Opus writing cancelled")


def _packet_samples(packet: bytes) -> int:
    if not packet:
        raise MalformedFormat("Empty Opus packet")
    toc = packet[0]
    config = toc >> 3
    if config < 12:
        frame = (480, 960, 1920, 2880)[config & 3]
    elif config < 16:
        frame = (480, 960)[config & 1]
    else:
        frame = (120, 240, 480, 960)[config & 3]
    code = toc & 3
    if code == 0:
        count = 1
    elif code in (1, 2):
        count = 2
    else:
        if len(packet) < 2:
            raise MalformedFormat("Truncated Opus frame-count header")
        count = packet[1] & 0x3F
        if not 1 <= count <= 48:
            raise MalformedFormat("Invalid Opus frame count")
    samples = frame * count
    if samples > 5760:
        raise MalformedFormat("Opus packet exceeds 120 ms")
    return samples


def _read_stream(stream: Any, size: int) -> tuple[list[bytes], list[_Page]]:
    packets: list[bytes] = []
    pages: list[_Page] = []
    packet = bytearray()
    position = 0
    while position < size:
        header = stream.read(27)
        if len(header) != 27 or header[:4] != b"OggS" or header[4] != 0:
            raise MalformedFormat("Invalid Ogg page")
        count = header[26]
        lacing = stream.read(count)
        if len(lacing) != count:
            raise MalformedFormat("Truncated Ogg lacing table")
        payload_length = sum(lacing)
        payload = stream.read(payload_length)
        if len(payload) != payload_length:
            raise MalformedFormat("Truncated Ogg page payload")
        raw = header + lacing + payload
        flags = header[5]
        granule, page_serial, page_sequence = struct.unpack_from("<QII", header, 6)
        completed = []
        offset = 0
        for length in lacing:
            packet.extend(payload[offset : offset + length])
            offset += length
            if length < 255:
                packets.append(bytes(packet))
                completed.append(len(packets) - 1)
                packet.clear()
        pages.append(
            _Page(
                raw,
                flags,
                granule,
                page_serial,
                page_sequence,
                lacing,
                tuple(completed),
            )
        )
        position += len(raw)
    if packet:
        raise MalformedFormat("Ogg stream ends with an incomplete packet")
    return packets, pages


def _packet_page_segments(
    pages: list[_Page], count: int
) -> list[list[tuple[int, tuple[int, ...]]]]:
    layouts: list[list[tuple[int, tuple[int, ...]]]] = [[] for _ in range(count)]
    packet_index = 0
    for page_index, page in enumerate(pages):
        segments: list[int] = []
        for length in page.lacing:
            segments.append(length)
            if length < 255:
                layouts[packet_index].append((page_index, tuple(segments)))
                segments.clear()
                packet_index += 1
        if segments:
            layouts[packet_index].append((page_index, tuple(segments)))
    return layouts


def _packet_lacing(
    packet: bytes, original: list[tuple[int, tuple[int, ...]]]
) -> dict[int, tuple[int, ...]]:
    remaining = len(packet)
    result: dict[int, tuple[int, ...]] = {}
    for index, (page_index, original_segments) in enumerate(original):
        final = index == len(original) - 1
        if final:
            needed = remaining // 255 + 1
            if needed > 255:
                raise UnsupportedFormat("Re-encoded packet exceeds Ogg page capacity")
            values = [255] * (needed - 1) + [remaining % 255]
            result[page_index] = tuple(values)
            remaining = 0
            break
        amount = min(len(original_segments), remaining // 255)
        if amount:
            result[page_index] = (255,) * amount
        remaining -= amount * 255
    if remaining:
        raise UnsupportedFormat("Packet layout cannot be preserved after re-encoding")
    return result


def _write_page(page: _Page, flags: int, lacing: list[int], payload: bytes) -> bytes:
    if len(lacing) > 255:
        raise UnsupportedFormat("Rebuilt Ogg page exceeds segment capacity")
    header = bytearray(page.raw[:27])
    header[5] = flags
    header[26] = len(lacing)
    header[22:26] = bytes(4)
    raw = bytes(header) + bytes(lacing) + payload
    checksum = ogg_checksum(raw)
    mutable = bytearray(raw)
    struct.pack_into("<I", mutable, 22, checksum)
    return bytes(mutable)


def _rewrite(
    packets: list[bytes],
    pages: list[_Page],
    changed: dict[int, bytes],
) -> bytes:
    layouts = _packet_page_segments(pages, len(packets))
    by_page: list[list[tuple[bytes, tuple[int, ...], int]]] = [[] for _ in pages]
    for packet_index, packet in enumerate(packets):
        contents = changed.get(packet_index, packet)
        layout: dict[int, tuple[int, ...]]
        if packet_index in changed:
            layout = _packet_lacing(contents, layouts[packet_index])
        else:
            layout = {
                page_index: lengths for page_index, lengths in layouts[packet_index]
            }
        offset = 0
        for page_index, lengths in layout.items():
            length = sum(lengths)
            by_page[page_index].append(
                (contents[offset : offset + length], lengths, packet_index)
            )
            offset += length
    output = bytearray()
    open_packet = False
    for page_index, page in enumerate(pages):
        entries = by_page[page_index]
        lacing: list[int] = []
        payload = bytearray()
        for data, lengths, _ in entries:
            if len(data) != sum(lengths):
                raise UnsupportedFormat("Packet layout cannot be preserved")
            payload.extend(data)
            lacing.extend(lengths)
        flags = (page.flags & ~1) | int(open_packet)
        output.extend(_write_page(page, flags, lacing, bytes(payload)))
        if lacing:
            open_packet = lacing[-1] == 255
    return bytes(output)


def _collect_ranges(
    blocks: Iterator[bytes],
    pcm: PCMFormat,
    ranges: Sequence[tuple[int, int]],
    cancelled: Callable[[], bool] | None,
) -> list[np.ndarray]:
    """Collect requested frame ranges while consuming a PCM stream once."""
    collected: list[list[np.ndarray]] = [[] for _ in ranges]
    position = 0
    for block in blocks:
        _check(cancelled)
        values = np.frombuffer(block, dtype="<f4").reshape(-1, pcm.channels)
        end = position + len(values)
        for index, (start, stop) in enumerate(ranges):
            overlap_start = max(start, position)
            overlap_end = min(stop, end)
            if overlap_start < overlap_end:
                collected[index].append(
                    values[overlap_start - position : overlap_end - position]
                )
        position = end
    return [
        np.concatenate(parts, axis=0)
        if parts
        else np.empty((0, pcm.channels), dtype=np.float32)
        for parts in collected
    ]


def _collect_pair_ranges(
    first: Iterator[bytes],
    second: Iterator[bytes],
    pcm: PCMFormat,
    ranges: list[tuple[int, int]],
    prefix_end: int,
    cancelled: Callable[[], bool] | None,
) -> tuple[list[np.ndarray], list[np.ndarray]]:
    """Collect ranges from two decoded streams while checking them in lockstep."""
    first_parts: list[list[np.ndarray]] = [[] for _ in ranges]
    second_parts: list[list[np.ndarray]] = [[] for _ in ranges]
    position = 0
    first_done = second_done = False
    while not (first_done and second_done):
        _check(cancelled)
        try:
            first_block = next(first)
        except StopIteration:
            first_done = True
            first_block = b""
        try:
            second_block = next(second)
        except StopIteration:
            second_done = True
            second_block = b""
        if first_done != second_done or len(first_block) != len(second_block):
            raise MalformedFormat("Decoded source and staged audio lengths differ")
        if not first_block:
            break
        first_values = np.frombuffer(first_block, dtype="<f4").reshape(-1, pcm.channels)
        second_values = np.frombuffer(second_block, dtype="<f4").reshape(
            -1, pcm.channels
        )
        end = position + len(first_values)
        if position < prefix_end:
            compared_end = min(prefix_end, end)
            first_prefix = first_values[: compared_end - position]
            second_prefix = second_values[: compared_end - position]
            if not np.array_equal(first_prefix, second_prefix):
                different = np.flatnonzero(
                    np.any(first_prefix != second_prefix, axis=1)
                )
                raise MalformedFormat(
                    "Staged Opus changed audio before the edit window at "
                    f"frame {position + int(different[0])}"
                )
        for index, (start, stop) in enumerate(ranges):
            overlap_start = max(start, position)
            overlap_end = min(stop, end)
            if overlap_start < overlap_end:
                selection = slice(overlap_start - position, overlap_end - position)
                first_parts[index].append(first_values[selection])
                second_parts[index].append(second_values[selection])
        position = end

    def build(groups: list[list[np.ndarray]]) -> list[np.ndarray]:
        return [
            np.concatenate(parts, axis=0)
            if parts
            else np.empty((0, pcm.channels), dtype=np.float32)
            for parts in groups
        ]

    return build(first_parts), build(second_parts)


def _verification_word_range(cut: Any, pcm: PCMFormat) -> tuple[int, int]:
    start = max(0, int(cut.word_start * pcm.rate))
    end = min(pcm.frames, math.ceil(cut.word_end * pcm.rate))
    if end - start > pcm.rate * 30 // 1000:
        margin = pcm.rate // 100
        start += margin
        end -= margin
    return start, end


def _verify_outside_audio(
    source_blocks: Iterator[bytes],
    staged_blocks: Iterator[bytes],
    pcm: PCMFormat,
    ranges: Sequence[tuple[int, int]],
    cancelled: Callable[[], bool] | None,
) -> None:
    """Compare audible source audio outside codec-smearing allowances."""
    block_frames = pcm.rate // 50
    allowance = pcm.rate * 15 // 1000
    source_pending = np.empty((0, pcm.channels), dtype=np.float32)
    staged_pending = np.empty((0, pcm.channels), dtype=np.float32)
    position = 0
    source_done = staged_done = False
    while not (source_done and staged_done):
        _check(cancelled)
        try:
            source_data = next(source_blocks)
        except StopIteration:
            source_done = True
            source_data = b""
        try:
            staged_data = next(staged_blocks)
        except StopIteration:
            staged_done = True
            staged_data = b""
        if source_done != staged_done or len(source_data) != len(staged_data):
            raise MalformedFormat("Decoded source and staged audio lengths differ")
        if source_data:
            source_pending = np.concatenate(
                (
                    source_pending,
                    np.frombuffer(source_data, dtype="<f4").reshape(-1, pcm.channels),
                )
            )
            staged_pending = np.concatenate(
                (
                    staged_pending,
                    np.frombuffer(staged_data, dtype="<f4").reshape(-1, pcm.channels),
                )
            )
        while len(source_pending) >= block_frames:
            _check(cancelled)
            source_values = source_pending[:block_frames]
            staged_values = staged_pending[:block_frames]
            end = position + block_frames
            position = end
            source_pending = source_pending[block_frames:]
            staged_pending = staged_pending[block_frames:]
            if any(
                position - block_frames < stop + allowance
                and position > start - allowance
                for start, stop in ranges
            ):
                continue
            source_level = float(np.sqrt(np.mean(source_values**2)))
            if source_level < 0.001:
                continue
            staged_level = float(np.sqrt(np.mean(staged_values**2)))
            if not 0.1 <= staged_level / source_level <= 4.0:
                raise MalformedFormat(
                    "Staged Opus changed an audible level outside the edit windows"
                )
    if source_pending.size or staged_pending.size:
        if source_pending.shape != staged_pending.shape:
            raise MalformedFormat("Decoded source and staged audio lengths differ")
        # The terminal partial block is checked under the same bounds.
        if not any(
            position < stop + allowance
            and position + len(source_pending) > start - allowance
            for start, stop in ranges
        ):
            source_level = float(np.sqrt(np.mean(source_pending**2)))
            if source_level >= 0.001:
                staged_level = float(np.sqrt(np.mean(staged_pending**2)))
                if not 0.1 <= staged_level / source_level <= 4.0:
                    raise MalformedFormat(
                        "Staged Opus changed an audible level outside the edit windows"
                    )


def write_censored_opus(
    source: Path,
    staged: Path,
    instruction: AudioInstruction,
    *,
    fingerprint: SourceFingerprint,
    pcm: PCMFormat,
    cancelled: Callable[[], bool] | None = None,
) -> OpusWriteResult:
    """Write a staged Opus stream, preserving packets outside packet windows."""
    created = False
    try:
        with open_stable_source(source) as (stream, size):
            hasher = SourceHasher()
            reader = OGG_FORMAT.open(
                stream, size, observe=hasher.update, cancelled=cancelled
            )
            try:
                if reader.native_encoding != "opus":
                    raise UnsupportedFormat("Only Ogg Opus can be written")
                if hasher.bytes_read != size or hasher.fingerprint() != fingerprint:
                    raise StaleSourceEvidenceError(
                        "Ogg Opus source fingerprint changed"
                    )
                if reader.info != pcm:
                    raise StaleSourceEvidenceError("Ogg Opus PCM format changed")
                if instruction.style is not AudioStyle.SILENCE:
                    raise UnsupportedFormat("Only silence censorship is supported")
                stream.seek(0)
                packets, pages = _read_stream(stream, size)
                if len(packets) < 3:
                    raise MalformedFormat("Ogg Opus has no audio packets")
                head = packets[0]
                channels = head[9]
                pre_skip = struct.unpack_from("<H", head, 10)[0]
                gain = struct.unpack_from("<h", head, 16)[0]
                durations = [_packet_samples(packet) for packet in packets[2:]]
                positions = []
                raw_position = 0
                for duration in durations:
                    positions.append(raw_position)
                    raw_position += duration
                average_rate = (
                    sum(len(packet) * 8 for packet in packets[2:])
                    * 48000
                    // max(1, raw_position)
                )
                ranges = span_frames(pcm, instruction.cuts)
                raw_windows: list[tuple[int, int]] = []
                for lo, hi in ranges:
                    a, b = lo + pre_skip - 480, hi + pre_skip + 2400
                    first = next(
                        (
                            i
                            for i, (pos, n) in enumerate(
                                zip(positions, durations, strict=True)
                            )
                            if pos + n > a
                        ),
                        len(durations),
                    )
                    last = next(
                        (i for i, pos in enumerate(positions) if pos >= b),
                        len(durations),
                    )
                    if first < last:
                        if raw_windows and first <= raw_windows[-1][1]:
                            raw_windows[-1] = (raw_windows[-1][0], last)
                        else:
                            raw_windows.append((first, last))
                changed: dict[int, bytes] = {}
                factor = 10 ** (gain / (20 * 256))
                encoder_states = []
                request_ranges = []
                for first, last in raw_windows:
                    selected = durations[first:last]
                    if not selected or len(set(selected)) != 1:
                        raise UnsupportedFormat(
                            "Edited Opus packets have mixed durations"
                        )
                    duration = selected[0]
                    if duration not in _FRAME_DURATIONS:
                        raise UnsupportedFormat("Unsupported Opus packet duration")
                    config = packets[first + 2][0] >> 3
                    encoder = av.CodecContext.create("libopus", "w")
                    encoder.sample_rate = 48000
                    encoder.layout = "mono" if channels == 1 else "stereo"
                    encoder.format = "flt"
                    encoder.bit_rate = max(
                        64000 * channels if config >= 16 else 32000,
                        min(256000 * channels, 2 * average_rate),
                    )
                    encoder.options = {
                        "frame_duration": f"{duration / 48:g}",
                        "application": "audio",
                        "vbr": "on",
                        "dtx": "1",
                    }
                    encoder.open()
                    if encoder.extradata is None or len(encoder.extradata) < 12:
                        raise MalformedFormat(
                            "Opus encoder omitted its identification header"
                        )
                    delay = struct.unpack_from("<H", encoder.extradata, 10)[0]
                    prime = max(duration, (24000 // duration) * duration)
                    start = positions[first] - prime
                    feed_count = prime + (last - first) * duration + delay + duration
                    pcm_start = max(0, start + delay - pre_skip)
                    pcm_end = min(pcm.frames, start + feed_count + delay - pre_skip)
                    request_ranges.append((pcm_start, pcm_end))
                    encoder_states.append(
                        (first, last, encoder, duration, delay, start)
                    )
                rendered = render_audio_instruction(
                    pcm,
                    reader.blocks(),
                    instruction,
                    read_frames=lambda _start, _end: b"",
                )
                edited_ranges = _collect_ranges(
                    iter(rendered), pcm, request_ranges, cancelled
                )
                for (
                    (first, last, encoder, duration, delay, start),
                    (pcm_start, _pcm_end),
                    edited_values,
                ) in zip(encoder_states, request_ranges, edited_ranges, strict=True):
                    prime = max(duration, (24000 // duration) * duration)
                    feed_count = prime + (last - first) * duration + delay + duration
                    samples = np.zeros((feed_count, channels), dtype=np.float32)
                    insertion = pcm_start - (start + delay - pre_skip)
                    if edited_values.size:
                        samples[insertion : insertion + len(edited_values)] = (
                            edited_values
                        )
                    output_packets = []
                    for offset in range(0, feed_count, duration):
                        frame_samples = samples[offset : offset + duration]
                        frame = av.AudioFrame.from_ndarray(
                            (frame_samples / factor).T.copy(),
                            format="fltp",
                            layout="mono" if channels == 1 else "stereo",
                        )
                        frame.sample_rate = 48000
                        frame.pts = offset
                        frame.time_base = Fraction(1, 48000)
                        output_packets.extend(encoder.encode(frame))
                    output_packets.extend(encoder.encode(None))
                    candidates = [
                        bytes(packet) for packet in output_packets[prime // duration :]
                    ]
                    if len(candidates) < last - first:
                        raise MalformedFormat("Opus encoder emitted too few packets")
                    candidates = candidates[: last - first]
                    for packet in candidates:
                        if _packet_samples(packet) != duration:
                            raise MalformedFormat(
                                "Opus encoder packet duration changed"
                            )
                    changed.update(
                        {
                            index + 2: packet
                            for index, packet in zip(
                                range(first, last), candidates, strict=True
                            )
                        }
                    )
                output_data = _rewrite(packets, pages, changed)
                with staged.open("xb") as output:
                    created = True
                    _check(cancelled)
                    output.write(output_data)
                output_fingerprint = SourceHasher()
                with staged.open("rb") as verify:
                    staged_size = staged.stat().st_size
                    staged_reader = OGG_FORMAT.open(
                        verify,
                        staged_size,
                        observe=output_fingerprint.update,
                        cancelled=cancelled,
                    )
                    try:
                        if (
                            staged_reader.info != pcm
                            or staged_reader.native_encoding != "opus"
                        ):
                            raise MalformedFormat(
                                "Staged Ogg Opus failed decode validation"
                            )
                        verify.seek(0)
                        verify_packets, verify_pages = _read_stream(verify, staged_size)
                        if len(verify_packets) != len(packets):
                            raise MalformedFormat(
                                "Staged Ogg Opus packet count changed"
                            )
                        for index, packet in enumerate(packets):
                            if index not in changed and verify_packets[index] != packet:
                                raise MalformedFormat("Unedited Opus packet changed")
                            if index >= 2 and _packet_samples(
                                packet
                            ) != _packet_samples(verify_packets[index]):
                                raise MalformedFormat("Opus packet duration changed")
                        if [
                            (p.granule, p.serial, p.sequence) for p in verify_pages
                        ] != [(p.granule, p.serial, p.sequence) for p in pages]:
                            raise MalformedFormat("Ogg page metadata changed")
                        first_window = (
                            max(0, positions[raw_windows[0][0]] - pre_skip)
                            if raw_windows
                            else pcm.frames
                        )
                        word_ranges = [
                            _verification_word_range(cut, pcm)
                            for cut in instruction.cuts
                        ]
                        original_ranges, staged_ranges = _collect_pair_ranges(
                            iter(reader.blocks()),
                            iter(staged_reader.blocks()),
                            pcm,
                            word_ranges,
                            first_window,
                            cancelled,
                        )
                        for original_values, staged_values in zip(
                            original_ranges, staged_ranges, strict=True
                        ):
                            if not original_values.size or len(original_values) != len(
                                staged_values
                            ):
                                raise MalformedFormat(
                                    "Staged Opus cut verification failed"
                                )
                            original_rms = float(np.sqrt(np.mean(original_values**2)))
                            staged_rms = float(np.sqrt(np.mean(staged_values**2)))
                            if staged_rms > max(0.03 * original_rms, 0.001):
                                raise MalformedFormat(
                                    "Staged Opus did not sufficiently silence a cut"
                                )
                        _verify_outside_audio(
                            iter(reader.blocks()),
                            iter(staged_reader.blocks()),
                            pcm,
                            ranges,
                            cancelled,
                        )
                    finally:
                        staged_reader.close()
                return OpusWriteResult(output_fingerprint.fingerprint(), ranges)
            finally:
                reader.close()
    except BaseException as error:
        if created:
            try:
                staged.unlink()
            except OSError as cleanup_error:
                error.add_note(f"Could not remove staged Ogg Opus: {cleanup_error}")
        raise
