"""Decode supported interleaved PCM and prepare deterministic 16 kHz mono audio."""

from __future__ import annotations

import math
from collections.abc import Iterable
from math import gcd
from typing import cast

import numpy as np
from numpy.typing import NDArray

from .pcm import PCMFormat, checked_blocks

PREPARATION_IDENTITY = {"method": "numpy-kaiser-polyphase", "version": 1}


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
    target = 16000
    if source_rate == target:
        return samples.astype(np.float32)
    divisor = gcd(source_rate, target)
    up, down = target // divisor, source_rate // divisor
    output_count = math.ceil(len(samples) * up / down)
    radius = 12 * max(up, down) // up
    output = np.empty(output_count, dtype=np.float64)
    cutoff = min(1.0, target / source_rate)
    for first in range(0, output_count, 16384):
        indices = np.arange(first, min(first + 16384, output_count))
        positions = indices * down / up
        centers = np.floor(positions).astype(np.int64)
        offsets = np.arange(-radius, radius + 1)
        source = centers[:, None] + offsets
        distance = positions[:, None] - source
        window_arg = np.clip(distance / (radius + 1), -1, 1)
        window = np.i0(8.6 * np.sqrt(1 - window_arg**2)) / np.i0(8.6)
        weights = cutoff * np.sinc(cutoff * distance) * window
        valid = (source >= 0) & (source < len(samples))
        values = samples[np.clip(source, 0, max(0, len(samples) - 1))]
        weights *= valid
        totals = weights.sum(axis=1)
        output[first : first + len(indices)] = (weights * values).sum(
            axis=1
        ) / np.where(np.abs(totals) > 1e-12, totals, 1)
    return output.astype(np.float32)


def prepare_analysis_audio(
    info: PCMFormat, blocks: Iterable[bytes]
) -> NDArray[np.float32]:
    decoded = [
        _decode(block, info.representation) for block in checked_blocks(info, blocks)
    ]
    interleaved = np.concatenate(decoded) if decoded else np.empty(0, dtype=np.float64)
    mono = interleaved.reshape(-1, info.channels).mean(axis=1)
    return _resample(mono, info.rate)
