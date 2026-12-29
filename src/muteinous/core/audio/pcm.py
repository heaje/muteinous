"""Segment-local, codec-independent PCM censorship (D22, D32–D39)."""

import math
import struct
from collections import deque
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from itertools import chain
from typing import Literal

WAVE_SPEAKER_MASK = 0x3FFFF
BLOCK_FRAMES = 4096
Curve = Literal["linear", "cosine", "equal_power"]
Representation = Literal["u8", "s16", "s24", "s32", "f32", "f64"]


@dataclass(frozen=True)
class PCMFormat:
    rate: int
    channels: int
    representation: Representation
    frames: int
    channel_mask: int = 0  # WAVE speaker bits 0-17; zero means unspecified, not stereo.

    def __post_init__(self) -> None:
        if not (0 < self.rate <= 0xFFFFFFFF and 0 < self.channels <= 32):
            raise ValueError("unsupported rate or channel count")
        if self.frames < 0 or not 0 <= self.channel_mask <= WAVE_SPEAKER_MASK:
            raise ValueError("invalid frame count or layout")
        if self.channel_mask and self.channel_mask.bit_count() != self.channels:
            raise ValueError("channel mask does not match channel count")
        if self.representation not in ("u8", "s16", "s24", "s32", "f32", "f64"):
            raise ValueError("unsupported sample representation")

    @property
    def width(self) -> int:
        return int(self.representation[1:]) // 8

    @property
    def frame_bytes(self) -> int:
        return self.channels * self.width


@dataclass(frozen=True)
class _Region:
    start: int
    end: int
    word_start: int
    word_end: int


@dataclass(frozen=True, slots=True)
class CensorSpan:
    """A padded edit interval and its fully silenced target interval."""

    start: float
    word_start: float
    word_end: float
    end: float


def _regions(
    info: PCMFormat, ranges: Iterable[tuple[float, float]], before: float, after: float
) -> list[_Region]:
    duration = info.frames / info.rate
    padded = []
    for start, end in ranges:
        if not (
            math.isfinite(start) and math.isfinite(end) and 0 <= start < end <= duration
        ):
            raise ValueError("invalid segment-relative interval")
        padded.append(
            (max(0.0, start - before), min(duration, end + after), start, end)
        )
    return _rounded_regions(info, padded)


def _span_regions(info: PCMFormat, spans: Iterable[CensorSpan]) -> list[_Region]:
    duration = info.frames / info.rate
    raw = []
    for span in spans:
        if not (
            all(
                math.isfinite(value)
                for value in (span.start, span.word_start, span.word_end, span.end)
            )
            and 0
            <= span.start
            <= span.word_start
            < span.word_end
            <= span.end
            <= duration
        ):
            raise ValueError("invalid censor span")
        raw.append((span.start, span.end, span.word_start, span.word_end))
    return _rounded_regions(info, raw)


def _rounded_regions(
    info: PCMFormat, padded: list[tuple[float, float, float, float]]
) -> list[_Region]:
    merged: list[tuple[float, float, float, float]] = []
    for start, end, first, last in sorted(padded):
        if merged and start <= merged[-1][1]:
            a, b, c, d = merged.pop()
            merged.append((a, max(b, end), min(c, first), max(d, last)))
        else:
            merged.append((start, end, first, last))

    def upper(seconds: float) -> int:
        duration = info.frames / info.rate
        return info.frames if seconds == duration else math.ceil(seconds * info.rate)

    result: list[_Region] = []
    for start, end, first, last in merged:
        region = _Region(
            math.floor(start * info.rate),
            upper(end),
            math.floor(first * info.rate),
            upper(last),
        )
        if not (
            0
            <= region.start
            <= region.word_start
            < region.word_end
            <= region.end
            <= info.frames
        ):
            raise ValueError("interval cannot be represented safely")
        # Distinct time ranges can touch or overlap after outward frame rounding.
        if result and region.start <= result[-1].end:
            old = result.pop()
            region = _Region(
                old.start,
                max(old.end, region.end),
                min(old.word_start, region.word_start),
                max(old.word_end, region.word_end),
            )
        result.append(region)
    return result


def _gain(fraction: float, curve: Curve) -> float:
    if curve == "linear":
        return fraction
    if curve == "cosine":
        return (1 - math.cos(math.pi * fraction)) / 2
    return math.sin(math.pi * fraction / 2)


def _scale(sample: bytes, representation: Representation, gain: float) -> bytes:
    if gain == 1:
        return sample
    if representation.startswith("f"):
        code = "<f" if representation == "f32" else "<d"
        value = float(struct.unpack(code, sample)[0])
        if not math.isfinite(value):
            raise ValueError("non-finite sample in fade")
        return struct.pack(code, value * gain)
    unsigned = representation == "u8"
    bias = 128 if unsigned else 0
    value_int = int.from_bytes(sample, "little", signed=not unsigned) - bias
    return (round(value_int * gain) + bias).to_bytes(
        len(sample), "little", signed=not unsigned
    )


def checked_blocks(info: PCMFormat, blocks: Iterable[bytes]) -> Iterator[bytes]:
    """Reject malformed, oversized, short or excess streams; do not buffer the asset."""
    count = 0
    for block in blocks:
        if (
            not block
            or len(block) % info.frame_bytes
            or len(block) > BLOCK_FRAMES * info.frame_bytes
        ):
            raise ValueError("invalid PCM block")
        count += len(block) // info.frame_bytes
        if count > info.frames:
            raise ValueError("excess PCM frames")
        yield block
    if count != info.frames:
        raise ValueError("missing PCM frames")


def censor_blocks(
    info: PCMFormat,
    blocks: Iterable[bytes],
    ranges: Iterable[tuple[float, float]],
    *,
    before: float = 0,
    after: float = 0,
    fade: float = 0,
    curve: Curve = "cosine",
) -> Iterator[bytes]:
    """Consume original-quality interleaved little-endian PCM in bounded blocks.

    The caller must exhaust and validate the stream before accepting its output.
    """
    if any(not math.isfinite(v) or v < 0 for v in (before, after, fade)):
        raise ValueError("invalid margin or fade duration")
    if curve not in ("linear", "cosine", "equal_power"):
        raise ValueError("unknown fade curve")
    regions = _regions(info, ranges, before, after)
    yield from _censor_regions(info, blocks, regions, fade, curve)


def censor_spans(
    info: PCMFormat,
    blocks: Iterable[bytes],
    spans: Iterable[CensorSpan],
    *,
    fade: float = 0,
    curve: Curve = "cosine",
) -> Iterator[bytes]:
    """Apply pre-padded spans without expanding their boundaries."""
    _check_fade(fade, curve)
    yield from _censor_regions(info, blocks, _span_regions(info, spans), fade, curve)


def beep_spans(
    info: PCMFormat,
    blocks: Iterable[bytes],
    spans: Iterable[CensorSpan],
    *,
    frequency: float,
    level: float,
    fade: float = 0,
    curve: Curve = "cosine",
) -> Iterator[bytes]:
    """Replace padded spans with a sine tone phased from each region's first frame."""
    _check_fade(fade, curve)
    if not math.isfinite(frequency) or not 0 < frequency < info.rate / 2:
        raise ValueError("beep frequency must be below Nyquist")
    if not math.isfinite(level) or not 0 < level <= 1:
        raise ValueError("invalid beep level")
    regions = _span_regions(info, spans)

    yield from _beep_regions(info, blocks, regions, fade, curve, frequency, level)


def reverse_spans(
    info: PCMFormat,
    blocks: Iterable[bytes],
    spans: Iterable[CensorSpan],
    *,
    fade: float = 0,
    curve: Curve = "cosine",
) -> Iterator[bytes]:
    """Reverse each merged padded span, preserving complete channel frames."""
    _check_fade(fade, curve)
    regions = _span_regions(info, spans)
    yield from _reverse_regions(info, blocks, regions, fade, curve)


def _check_fade(fade: float, curve: Curve) -> None:
    if not math.isfinite(fade) or fade < 0:
        raise ValueError("invalid fade duration")
    if curve not in ("linear", "cosine", "equal_power"):
        raise ValueError("unknown fade curve")


def _full_scale(representation: Representation) -> int:
    return {"u8": 127, "s16": 32767, "s24": 8388607, "s32": 2147483647}.get(
        representation, 1
    )


def _decode_sample(representation: Representation, sample: bytes) -> int | float:
    if representation.startswith("f"):
        return float(
            struct.unpack("<f" if representation == "f32" else "<d", sample)[0]
        )
    unsigned = representation == "u8"
    return int.from_bytes(sample, "little", signed=not unsigned) - (
        128 if unsigned else 0
    )


def _encode_sample(representation: Representation, value: int | float) -> bytes:
    width = int(representation[1:]) // 8
    if representation.startswith("f"):
        return struct.pack("<f" if representation == "f32" else "<d", value)
    unsigned = representation == "u8"
    low, high = (
        (-128, 127)
        if unsigned
        else (-(1 << (width * 8 - 1)), (1 << (width * 8 - 1)) - 1)
    )
    rounded = max(low, min(high, round(value)))
    return (rounded + (128 if unsigned else 0)).to_bytes(
        width, "little", signed=not unsigned
    )


def _mix(
    info: PCMFormat,
    original: bytes,
    replacement: bytes,
    first: int,
    region: _Region,
    fade_frames: int,
    curve: Curve,
) -> bytearray:
    down = min(fade_frames, region.word_start - region.start)
    up = min(fade_frames, region.end - region.word_end)
    length = region.end - region.start
    count = len(original) // info.frame_bytes
    output = bytearray(replacement)
    for frame in chain(
        range(first, min(first + count, down)),
        range(max(first, length - up), first + count),
    ):
        fraction = (
            (down - frame) / down if frame < down else (frame - (length - up) + 1) / up
        )
        g, h = _gain(fraction, curve), _gain(1 - fraction, curve)
        local = (frame - first) * info.frame_bytes
        for channel in range(info.channels):
            sample = local + channel * info.width
            if h == 0:
                output[sample : sample + info.width] = original[
                    sample : sample + info.width
                ]
            else:
                old = _decode_sample(
                    info.representation, original[sample : sample + info.width]
                )
                new = _decode_sample(
                    info.representation, bytes(output[sample : sample + info.width])
                )
                if info.representation.startswith("f") and not (
                    math.isfinite(old) and math.isfinite(new)
                ):
                    raise ValueError("non-finite sample in fade")
                output[sample : sample + info.width] = _encode_sample(
                    info.representation, old * g + new * h
                )
    return output


def _beep_regions(
    info: PCMFormat,
    blocks: Iterable[bytes],
    regions: list[_Region],
    fade: float,
    curve: Curve,
    frequency: float,
    level: float,
) -> Iterator[bytes]:
    fade_frames = math.floor(min(fade, info.frames / info.rate) * info.rate)
    offset = index = 0
    for block in checked_blocks(info, blocks):
        end = offset + len(block) // info.frame_bytes
        edited = bytearray(block)
        while index < len(regions) and regions[index].start < end:
            region = regions[index]
            a, b = max(offset, region.start), min(end, region.end)
            first = a - region.start
            tone = bytearray()
            scale = _full_scale(info.representation)
            for frame in range(first, b - region.start):
                sample = _encode_sample(
                    info.representation,
                    level
                    * math.sin(2 * math.pi * frequency * frame / info.rate)
                    * scale,
                )
                tone.extend(sample * info.channels)
            lo, hi = (a - offset) * info.frame_bytes, (b - offset) * info.frame_bytes
            edited[lo:hi] = _mix(
                info, block[lo:hi], bytes(tone), first, region, fade_frames, curve
            )
            if region.end <= end:
                index += 1
            else:
                break
        yield bytes(edited)
        offset = end


def _reverse_regions(
    info: PCMFormat,
    blocks: Iterable[bytes],
    regions: list[_Region],
    fade: float,
    curve: Curve,
) -> Iterator[bytes]:
    fade_frames = math.floor(min(fade, info.frames / info.rate) * info.rate)
    pending: deque[tuple[int, bytearray]] = deque()
    offset = index = 0
    for block in checked_blocks(info, blocks):
        pending.append((offset, bytearray(block)))
        offset += len(block) // info.frame_bytes
        while index < len(regions) and regions[index].end <= offset:
            region = regions[index]
            first_byte = region.start * info.frame_bytes
            last_byte = region.end * info.frame_bytes
            original = b"".join(
                bytes(
                    data[
                        max(0, first_byte - start * info.frame_bytes) : min(
                            len(data), last_byte - start * info.frame_bytes
                        )
                    ]
                )
                for start, data in pending
                if start * info.frame_bytes < last_byte
                and start * info.frame_bytes + len(data) > first_byte
            )
            reversed_region = bytearray(len(original))
            for channel_byte in range(info.frame_bytes):
                reversed_region[channel_byte :: info.frame_bytes] = original[
                    channel_byte :: info.frame_bytes
                ][::-1]
            output = _mix(
                info, original, bytes(reversed_region), 0, region, fade_frames, curve
            )
            cursor = 0
            for start, data in pending:
                a = max(0, (region.start - start) * info.frame_bytes)
                b = min(len(data), (region.end - start) * info.frame_bytes)
                if a < b:
                    data[a:b] = output[cursor : cursor + b - a]
                    cursor += b - a
            index += 1
        hold = regions[index].start if index < len(regions) else offset
        while (
            pending and pending[0][0] + len(pending[0][1]) // info.frame_bytes <= hold
        ):
            yield bytes(pending.popleft()[1])


def _censor_regions(
    info: PCMFormat,
    blocks: Iterable[bytes],
    regions: list[_Region],
    fade: float,
    curve: Curve,
) -> Iterator[bytes]:
    fade_frames = math.floor(min(fade, info.frames / info.rate) * info.rate)
    silence = (
        b"\x80" if info.representation == "u8" else bytes(info.width)
    ) * info.channels
    index = offset = 0
    for block in checked_blocks(info, blocks):
        end = offset + len(block) // info.frame_bytes
        if index == len(regions) or regions[index].start >= end:
            yield block
            offset = end
            continue
        edited = bytearray(block)
        while index < len(regions) and regions[index].start < end:
            region = regions[index]
            down = min(fade_frames, region.word_start - region.start)
            up = min(fade_frames, region.end - region.word_end)
            a, b = max(offset, region.start), min(end, region.end)
            mute_a = max(a, region.start + down)
            mute_b = min(b, region.end - up)
            if mute_a < mute_b:
                lo = (mute_a - offset) * info.frame_bytes
                hi = (mute_b - offset) * info.frame_bytes
                edited[lo:hi] = silence * (mute_b - mute_a)
            for frame in chain(
                range(a, min(b, region.start + down)),
                range(max(a, region.end - up), b),
            ):
                pos = (frame - offset) * info.frame_bytes
                if frame < region.start + down:
                    gain = _gain((region.start + down - frame) / down, curve)
                else:
                    gain = _gain((frame - (region.end - up) + 1) / up, curve)
                for channel in range(info.channels):
                    sample = pos + channel * info.width
                    edited[sample : sample + info.width] = _scale(
                        block[sample : sample + info.width], info.representation, gain
                    )
            if region.end > end:
                break
            index += 1
        yield bytes(edited)
        offset = end
