"""Benchmark-only polyphase-table prototype for the production resampler."""

from __future__ import annotations

import argparse
import json
import statistics
import time
from collections import defaultdict
from pathlib import Path
from typing import Any

import numpy as np
from aggregate import compare
from common import analyze_occurrence, build_pipeline, run_digest, sampled, scan_root

from muteinous.core.audio.pcm import checked_blocks
from muteinous.core.audio.resample import _decode
from muteinous.infrastructure.sources.fingerprints import open_stable_source
from muteinous.infrastructure.sources.paths import source_path
from muteinous.plugins.video_games.formats.audio.supported import AUDIO_FORMATS


def phase_table_resample(samples: np.ndarray, source_rate: int) -> np.ndarray:
    """Reuse one production-formula weight vector per polyphase index."""
    target = 16000
    if source_rate == target:
        return samples.astype(np.float32)
    from math import gcd

    divisor = gcd(source_rate, target)
    up, down = target // divisor, source_rate // divisor
    output_count = int(np.ceil(len(samples) * up / down))
    radius = 12 * max(up, down) // up
    offsets = np.arange(-radius, radius + 1)
    cutoff = min(1.0, target / source_rate)

    phase_indices = np.arange(up, dtype=np.int64)
    phase_positions = phase_indices * down / up
    phase_centers = np.floor(phase_positions).astype(np.int64)
    phase_sources = phase_centers[:, None] + offsets
    phase_distances = phase_positions[:, None] - phase_sources
    window_arg = np.clip(phase_distances / (radius + 1), -1, 1)
    phase_windows = np.i0(8.6 * np.sqrt(1 - window_arg**2)) / np.i0(8.6)
    phase_weights = cutoff * np.sinc(cutoff * phase_distances) * phase_windows

    output = np.empty(output_count, dtype=np.float64)
    for first in range(0, output_count, 16384):
        indices = np.arange(first, min(first + 16384, output_count))
        positions = indices * down / up
        centers = np.floor(positions).astype(np.int64)
        source = centers[:, None] + offsets
        phases = indices % up
        weights = phase_weights[phases].copy()
        valid = (source >= 0) & (source < len(samples))
        values = samples[np.clip(source, 0, max(0, len(samples) - 1))]
        weights *= valid
        totals = weights.sum(axis=1)
        output[first : first + len(indices)] = (weights * values).sum(
            axis=1
        ) / np.where(np.abs(totals) > 1e-12, totals, 1)
    return output.astype(np.float32)


def per_output_resample(samples: np.ndarray, source_rate: int) -> np.ndarray:
    """Retain the former production implementation as the benchmark baseline."""
    target = 16000
    if source_rate == target:
        return samples.astype(np.float32)
    from math import gcd

    divisor = gcd(source_rate, target)
    up, down = target // divisor, source_rate // divisor
    output_count = int(np.ceil(len(samples) * up / down))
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


def _decode_mono(info: Any, blocks: Any) -> np.ndarray:
    decoded = [
        _decode(block, info.representation) for block in checked_blocks(info, blocks)
    ]
    interleaved = np.concatenate(decoded) if decoded else np.empty(0, np.float64)
    return interleaved.reshape(-1, info.channels).mean(axis=1)


def _mono_blocks(item: Any) -> tuple[Any, tuple[bytes, ...], np.ndarray]:
    fmt = next(value for value in AUDIO_FORMATS if value.id == item.format_id)
    with open_stable_source(source_path(Path(item.root), Path(item.asset_id))) as (
        source,
        size,
    ):
        reader = fmt.open(source, size)
        blocks = tuple(reader.blocks())
    return reader.info, blocks, _decode_mono(reader.info, blocks)


def _prepare_with_resampler(info: Any, blocks: Any, resampler: Any) -> np.ndarray:
    return resampler(_decode_mono(info, blocks), info.rate)


def prepare_candidate(info: Any, blocks: Any) -> np.ndarray:
    """Prepare audio with production decoding/mixing and the phase-table resampler."""
    return _prepare_with_resampler(info, blocks, phase_table_resample)


def prepare_baseline(info: Any, blocks: Any) -> np.ndarray:
    """Prepare audio with the retained former per-output resampler."""
    return _prepare_with_resampler(info, blocks, per_output_resample)


def _duration_bucket(duration: float) -> str:
    if duration < 1:
        return "under_1s"
    if duration < 3:
        return "1_to_3s"
    if duration < 10:
        return "3_to_10s"
    return "10_to_25s"


def _timed_pair(samples: np.ndarray, rate: int) -> dict[str, Any]:
    production_times = []
    candidate_times = []
    production = None
    candidate = None
    for _ in range(3):
        start = time.perf_counter()
        production = per_output_resample(samples, rate)
        production_times.append(time.perf_counter() - start)
        start = time.perf_counter()
        candidate = phase_table_resample(samples, rate)
        candidate_times.append(time.perf_counter() - start)
    assert production is not None and candidate is not None
    difference = np.abs(production - candidate)
    audio_seconds = len(samples) / rate
    return {
        "production_seconds_per_audio_second": statistics.median(production_times)
        / audio_seconds,
        "candidate_seconds_per_audio_second": statistics.median(candidate_times)
        / audio_seconds,
        "speedup": statistics.median(production_times)
        / statistics.median(candidate_times),
        "bit_identical": bool(np.array_equal(production, candidate)),
        "max_abs_difference_float32": float(difference.max(initial=0)),
    }


def _downstream(items: list[Any], pipeline: Any) -> dict[str, Any]:
    baseline = [
        analyze_occurrence(item, pipeline, prepare_audio=prepare_baseline)
        for item in items
    ]
    candidate = [
        analyze_occurrence(item, pipeline, prepare_audio=prepare_candidate)
        for item in items
    ]
    return compare(
        {"clips": baseline, "run_digest": run_digest(baseline)},
        {"clips": candidate, "run_digest": run_digest(candidate)},
    )


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", required=True, type=Path)
    parser.add_argument("--models-root", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--sample", type=int, default=40)
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--threads", type=int, default=4)
    args = parser.parse_args()

    rates = (48000, 44100, 24000, 22050, 16000)
    durations = (0.2, 0.5, 1.0, 3.0, 10.0, 25.0)
    generator = np.random.default_rng(82)
    grouped: dict[tuple[str, int, str], list[dict[str, Any]]] = defaultdict(list)
    for rate in rates:
        for duration in durations:
            samples = generator.normal(0, 0.1, round(rate * duration)).astype(
                np.float64
            )
            grouped[("synthetic_noise", rate, f"{duration:g}s")].append(
                _timed_pair(samples, rate)
            )

    inventory, _ = scan_root(args.root)
    items = sampled(inventory, args.sample, args.seed)
    for item in items:
        info, _, mono = _mono_blocks(item)
        grouped[("sample_corpus", info.rate, _duration_bucket(item.duration))].append(
            _timed_pair(mono, info.rate)
        )

    measurements = []
    for (population, rate, duration), rows in sorted(grouped.items()):
        measurements.append(
            {
                "population": population,
                "source_rate": rate,
                "duration_or_bucket": duration,
                "clips": len(rows),
                "median_speedup": statistics.median(row["speedup"] for row in rows),
                "fraction_bit_identical": sum(row["bit_identical"] for row in rows)
                / len(rows),
                "max_abs_difference_float32": max(
                    row["max_abs_difference_float32"] for row in rows
                ),
                "median_production_seconds_per_audio_second": statistics.median(
                    row["production_seconds_per_audio_second"] for row in rows
                ),
                "median_candidate_seconds_per_audio_second": statistics.median(
                    row["candidate_seconds_per_audio_second"] for row in rows
                ),
            }
        )

    pipeline, plan = build_pipeline(args.models_root, args.threads, args.out)
    downstream = _downstream(items, pipeline)
    result = {
        "candidate": "phase_table_resample",
        "formula": "Kaiser-windowed sinc weights computed with production expressions at one representative output per phase, then gathered and applied by output phase.",
        "rounding_note": "The former per-output baseline computes positions and weights independently at every output index. The candidate reuses weights from a representative index for each phase; mathematically equivalent phases can differ in float64 rounding before the final float32 cast. The production_* keys refer to that former version-1 baseline.",
        "signature_consequence": "Activating phase-table resampling changes PREPARATION_IDENTITY from numpy-kaiser-polyphase version 1 to version 2, invalidating stored speech-analysis results while preserving scan evidence.",
        "signature_sha256": plan.signature.sha256,
        "synthetic_rates": list(rates),
        "synthetic_durations_seconds": list(durations),
        "corpus_clip_count": len(items),
        "measurements": measurements,
        "downstream_identity": downstream,
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
