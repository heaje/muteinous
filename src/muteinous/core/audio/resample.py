"""Decode supported interleaved PCM and prepare deterministic 16 kHz mono audio."""

from __future__ import annotations

import math
from collections.abc import Iterable, Iterator
from math import gcd
from typing import cast

import numpy as np
from numpy.typing import NDArray

from .pcm import PCMFormat, checked_blocks

ANALYSIS_RATE = 16_000
SINC_ZERO_CROSSINGS = 12
KAISER_BETA = 8.6
OUTPUT_SAMPLES_PER_STEP = 16_384
MINIMUM_KERNEL_WEIGHT_TOTAL = 1e-12

# source_decode is bumped when a source audio decoder change alters decoded samples;
# 2: Ogg Opus uses libopus (#394).
PREPARATION_IDENTITY = {
    "method": "numpy-kaiser-polyphase",
    "version": 2,
    "source_decode": 2,
}


def _decode(data: bytes, representation: str) -> NDArray[np.float64]:
    if representation == "u8":
        return (np.frombuffer(data, dtype=np.uint8).astype(np.float64) - 128) / 128
    if representation == "s24":
        raw = np.frombuffer(data, dtype=np.uint8).reshape(-1, 3)
        values = (
            raw[:, 0].astype(np.int32)
            | raw[:, 1].astype(np.int32) << 8
            | raw[:, 2].astype(np.int32) << 16
        )
        values = np.where(values & 0x800000, values - 0x1000000, values)
        return values.astype(np.float64) / 8388608
    if representation[0] == "s":
        width = int(representation[1:]) // 8
        return cast(
            NDArray[np.float64],
            np.frombuffer(data, dtype=f"<i{width}").astype(np.float64)
            / (2 ** (width * 8 - 1)),
        )
    values = np.frombuffer(data, dtype="<f4" if representation == "f32" else "<f8")
    if not np.isfinite(values).all():
        raise ValueError("non-finite PCM samples")
    return values.astype(np.float64)


def _resample(samples: NDArray[np.float64], source_rate: int) -> NDArray[np.float32]:
    return _resample_blocks((samples,), source_rate, len(samples))


def _resample_blocks(
    blocks: Iterable[NDArray[np.float64]], source_rate: int, total: int
) -> NDArray[np.float32]:
    """Hold only samples still reached by the next output batch."""
    target = ANALYSIS_RATE
    divisor = gcd(source_rate, target)
    up, down = target // divisor, source_rate // divisor
    output_count = math.ceil(total * up / down)
    output = np.empty(output_count, dtype=np.float32)
    if source_rate == target:
        offset = 0
        for block in blocks:
            output[offset : offset + len(block)] = block
            offset += len(block)
        return output
    radius = SINC_ZERO_CROSSINGS * max(up, down) // up
    cutoff = min(1.0, target / source_rate)
    offsets = np.arange(-radius, radius + 1)
    phase_indices = np.arange(min(up, output_count), dtype=np.int64)
    phase_positions = phase_indices * down / up
    phase_centers = np.floor(phase_positions).astype(np.int64)
    phase_sources = phase_centers[:, None] + offsets
    phase_distances = phase_positions[:, None] - phase_sources
    window_arg = np.clip(phase_distances / (radius + 1), -1, 1)
    phase_windows = np.i0(KAISER_BETA * np.sqrt(1 - window_arg**2)) / np.i0(KAISER_BETA)
    phase_weights = cutoff * np.sinc(cutoff * phase_distances) * phase_windows
    pending: list[NDArray[np.float64]] = []
    received = 0
    base = 0
    first = 0

    for block in blocks:
        pending.append(block)
        received += len(block)
        while first < output_count:
            end = min(first + OUTPUT_SAMPLES_PER_STEP, output_count)
            indices = np.arange(first, end)
            centers = np.floor(indices * down / up).astype(np.int64)
            needed = min(int(centers[-1]) + radius + 1, total)
            if received < needed:
                break
            samples = np.concatenate(pending)
            source = centers[:, None] + offsets
            weights = phase_weights[indices % up].copy()
            valid = (source >= 0) & (source < total)
            values = samples[np.clip(source, 0, max(0, total - 1)) - base]
            weights *= valid
            totals = weights.sum(axis=1)
            output[first:end] = (
                (weights * values).sum(axis=1)
                / np.where(np.abs(totals) > MINIMUM_KERNEL_WEIGHT_TOTAL, totals, 1)
            ).astype(np.float32)
            first = end
            keep = max(0, math.floor(end * down / up) - radius)
            pending = [samples[keep - base :]]
            base = keep
    return output


def prepare_analysis_audio(
    info: PCMFormat, blocks: Iterable[bytes]
) -> NDArray[np.float32]:
    decoded: Iterator[NDArray[np.float64]] = (
        _decode(block, info.representation).reshape(-1, info.channels).mean(axis=1)
        for block in checked_blocks(info, blocks)
    )
    return _resample_blocks(decoded, info.rate, info.frames)
