"""Validated, frame-preserving HCA silence edits."""

from __future__ import annotations

import io
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from typing import cast

import av
import numpy as np

from muteinous.core.audio.pcm import PCMFormat, span_frames
from muteinous.core.filtering.audio_edits import AudioInstruction
from muteinous.core.filtering.settings import AudioStyle
from muteinous.plugins.video_games.formats.errors import (
    MalformedFormat,
    ReadCancelled,
    UnsupportedFormat,
)


@dataclass(frozen=True, slots=True)
class HCAHeader:
    version: int
    channels: int
    rate: int
    frame_count: int
    delay: int
    padding: int
    frame_size: int
    header_size: int


def _crc_table_entry(value: int) -> int:
    crc = value << 8
    for _ in range(8):
        crc = ((crc << 1) ^ (0x8005 if crc & 0x8000 else 0)) & 0xFFFF
    return crc


_CRC_TABLE = tuple(_crc_table_entry(index) for index in range(256))


def crc16(data: bytes) -> int:
    crc = 0
    for byte in data:
        crc = ((crc << 8) ^ _CRC_TABLE[((crc >> 8) ^ byte) & 0xFF]) & 0xFFFF
    return crc


def _frame_runs(
    ranges: tuple[tuple[int, int], ...], parsed: HCAHeader
) -> tuple[tuple[int, int], ...]:
    return tuple(
        (
            max(0, (start + parsed.delay - 128) // 1024)
            if start + parsed.delay >= 128
            else 0,
            min(parsed.frame_count - 1, (end + parsed.delay - 1) // 1024),
        )
        for start, end in ranges
    )


def parse_hca_header(data: bytes) -> HCAHeader:
    if len(data) < 8 or bytes(value & 0x7F for value in data[:4]) != b"HCA\0":
        raise MalformedFormat("Invalid HCA header")
    version, size = int.from_bytes(data[4:6], "big"), int.from_bytes(data[6:8], "big")
    if version not in (0x0101, 0x0102, 0x0103, 0x0200):
        raise UnsupportedFormat("Unsupported HCA version")
    if size < 8 or size != len(data):
        raise MalformedFormat("Invalid HCA header size")
    if crc16(data) != 0:
        raise MalformedFormat("Invalid HCA header CRC")
    pos = 8
    fmt: tuple[int, int, int, int, int] | None = None
    frame_size: int | None = None
    cipher: int | None = None
    while pos + 4 <= size - 2:
        tag_raw = data[pos : pos + 4]
        tag = bytes(value & 0x7F for value in tag_raw)
        lengths = {
            b"fmt\0": 16,
            b"comp": 16,
            b"dec\0": 12,
            b"vbr\0": 8,
            b"ath\0": 6,
            b"loop": 16,
            b"ciph": 6,
            b"rva\0": 8,
        }
        if tag in (b"comm", b"pad\0"):
            break
        length = lengths.get(tag)
        if length is None or pos + length > size - 2:
            raise MalformedFormat("Invalid HCA chunk structure")
        chunk = data[pos : pos + length]
        if tag == b"fmt\0":
            if fmt is not None:
                raise MalformedFormat("Duplicate HCA fmt chunk")
            fmt = (
                chunk[4],
                int.from_bytes(chunk[5:8], "big"),
                int.from_bytes(chunk[8:12], "big"),
                int.from_bytes(chunk[12:14], "big"),
                int.from_bytes(chunk[14:16], "big"),
            )
        elif tag in (b"comp", b"dec\0"):
            if frame_size is not None:
                raise MalformedFormat("Duplicate HCA frame-size chunk")
            frame_size = int.from_bytes(chunk[4:6], "big")
        elif tag == b"ciph":
            cipher = int.from_bytes(chunk[4:6], "big")
        pos += length
    if fmt is None or frame_size is None:
        raise MalformedFormat("HCA fmt or frame-size chunk is missing")
    channels, rate, count, delay, padding = fmt
    if not 1 <= channels <= 16 or not rate or count <= 0:
        raise MalformedFormat("Invalid HCA audio format")
    if frame_size == 0:
        raise UnsupportedFormat("Variable-size HCA frames are unsupported")
    if frame_size < 8:
        raise MalformedFormat("Invalid HCA frame size")
    if cipher not in (None, 0):
        raise UnsupportedFormat("Encrypted HCA is unsupported")
    return HCAHeader(version, channels, rate, count, delay, padding, frame_size, size)


def _cancel(cancelled: Callable[[], bool] | None) -> None:
    if cancelled is not None and cancelled():
        raise ReadCancelled("HCA writing cancelled")


def _silent_frame(size: int) -> bytes:
    body = b"\xff\xff" + bytes(size - 4)
    return body + crc16(body).to_bytes(2, "big")


def _decode(
    header: bytes, frames: bytes, cancelled: Callable[[], bool] | None
) -> Iterable[np.ndarray]:
    _cancel(cancelled)
    try:
        container = cast(
            av.container.InputContainer,
            av.open(io.BytesIO(header + frames), format="hca"),
        )
        try:
            for item in container.decode(audio=0):
                _cancel(cancelled)
                yield item.to_ndarray()
        finally:
            container.close()
    except (av.error.FFmpegError, ValueError) as error:
        raise MalformedFormat("HCA decoder rejected the stream") from error


def verify_silenced_hca(
    header: bytes,
    original: bytes,
    replacement: bytes,
    instruction: AudioInstruction,
    pcm: PCMFormat,
    *,
    cancelled: Callable[[], bool] | None = None,
) -> None:
    parsed = parse_hca_header(header)
    ranges = span_frames(pcm, instruction.cuts)
    frame_runs = _frame_runs(ranges, parsed)
    if (
        len(original) != len(replacement)
        or len(original) != parsed.frame_count * parsed.frame_size
    ):
        raise MalformedFormat("HCA frame data length changed")
    for index in range(parsed.frame_count):
        _cancel(cancelled)
        lo = index * parsed.frame_size
        source, output = (
            original[lo : lo + parsed.frame_size],
            replacement[lo : lo + parsed.frame_size],
        )
        if (
            source[:2] != b"\xff\xff"
            or crc16(source) != 0
            or output[:2] != b"\xff\xff"
            or crc16(output) != 0
        ):
            raise MalformedFormat("Invalid HCA frame sync or CRC")
        selected = any(first <= index <= last for first, last in frame_runs)
        if not selected and source != output:
            raise MalformedFormat("HCA bytes changed outside replaced frames")
    position = 0
    source_blocks, output_blocks = (
        iter(_decode(header, original, cancelled)),
        iter(_decode(header, replacement, cancelled)),
    )
    total = 0
    while True:
        _cancel(cancelled)
        try:
            left = next(source_blocks)
        except StopIteration:
            left = None
        try:
            right = next(output_blocks)
        except StopIteration:
            right = None
        if left is None or right is None:
            if left is not right:
                raise MalformedFormat("HCA decoded lengths differ")
            break
        if (
            left.shape != right.shape
            or left.ndim != 2
            or left.shape[0] != parsed.channels
        ):
            raise MalformedFormat("HCA decoder channel layout changed")
        n = left.shape[1]
        for start, end in ranges:
            lo, hi = (
                max(0, start + parsed.delay - position),
                min(n, end + parsed.delay - position),
            )
            if lo < hi and np.any(right[:, lo:hi] != 0):
                raise MalformedFormat("HCA output did not silence requested samples")
        mutable_ranges = sorted(
            (first * 1024, (last + 1) * 1024 + 128) for first, last in frame_runs
        )
        cursor = position
        block_end = position + n
        for start, end in mutable_ranges:
            if start > cursor:
                lo, hi = max(0, cursor - position), min(n, start - position)
                if lo < hi and not np.array_equal(left[:, lo:hi], right[:, lo:hi]):
                    raise MalformedFormat("HCA output changed outside silence overlap")
            cursor = max(cursor, end)
        if cursor < block_end:
            lo = max(0, cursor - position)
            if lo < n and not np.array_equal(left[:, lo:], right[:, lo:]):
                raise MalformedFormat("HCA output changed outside silence overlap")
        total += n
        position += n
    if total != parsed.frame_count * 1024:
        raise MalformedFormat("HCA decoded length differs from header")


def silence_hca(
    header: bytes,
    frames: bytes,
    instruction: AudioInstruction,
    pcm: PCMFormat,
    *,
    cancelled: Callable[[], bool] | None = None,
) -> bytes:
    parsed = parse_hca_header(header)
    if instruction.style is not AudioStyle.SILENCE:
        raise UnsupportedFormat("Only silence censorship is supported")
    if (pcm.channels, pcm.rate, pcm.frames) != (
        parsed.channels,
        parsed.rate,
        parsed.frame_count * 1024 - parsed.delay - parsed.padding,
    ):
        raise UnsupportedFormat("PCM format does not match HCA header")
    if len(frames) != parsed.frame_count * parsed.frame_size:
        raise MalformedFormat("HCA frame data length does not match header")
    ranges = span_frames(pcm, instruction.cuts)
    output = bytearray(frames)
    for start, end in ranges:
        first, last = _frame_runs(((start, end),), parsed)[0]
        for index in range(first, last + 1):
            _cancel(cancelled)
            lo = index * parsed.frame_size
            frame = frames[lo : lo + parsed.frame_size]
            if frame[:2] != b"\xff\xff" or crc16(frame) != 0:
                raise UnsupportedFormat("Invalid source HCA frame")
            output[lo : lo + parsed.frame_size] = _silent_frame(parsed.frame_size)
    result = bytes(output)
    verify_silenced_hca(header, frames, result, instruction, pcm, cancelled=cancelled)
    return result
