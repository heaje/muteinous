"""Deterministic evidence for polyphase resampler float64 rounding differences."""

from __future__ import annotations

import json
import math
from fractions import Fraction
from pathlib import Path
from typing import Any

import numpy as np
from resample_candidate import per_output_resample, phase_table_resample

RATES = (48000, 24000, 16000, 44100, 22050)
OUTPUT_INDICES = (101, 5001, 100001, 400001)
DURATIONS = (0.2, 4.5, 25.0)


def is_power_of_two(value: int) -> bool:
    return value > 0 and value & (value - 1) == 0


def ratio(rate: int) -> tuple[int, int]:
    divisor = math.gcd(rate, 16000)
    return 16000 // divisor, rate // divisor


def distance_errors(
    rate: int, indices: tuple[int, ...] = OUTPUT_INDICES
) -> dict[str, Any]:
    up, down = ratio(rate)
    radius = 12 * max(up, down) // up
    production_errors = []
    candidate_errors = []
    phase_delta = []
    for index in indices:
        phase = index % up
        phase_position = phase * down / up
        phase_center = math.floor(phase_position)
        center = math.floor(index * down / up)
        offsets = range(-radius, radius + 1)
        production = []
        candidate = []
        for offset in offsets:
            source = center + offset
            exact = Fraction(index * down, up) - source
            production_value = index * down / up - source
            phase_value = phase_position - (phase_center + offset)
            production.append(abs(Fraction.from_float(production_value) - exact))
            candidate.append(
                abs(
                    Fraction.from_float(phase_value)
                    - (Fraction(phase * down, up) - phase_center - offset)
                )
            )
        production_errors.append(float(max(production, default=Fraction(0))))
        candidate_errors.append(float(max(candidate, default=Fraction(0))))
        phase_delta.append(
            float(
                max(
                    (
                        abs(
                            Fraction.from_float(index * down / up - (center + offset))
                            - Fraction.from_float(
                                phase_position - (phase_center + offset)
                            )
                        )
                        for offset in offsets
                    ),
                    default=Fraction(0),
                )
            )
        )
    return {
        "up": up,
        "down": down,
        "up_is_power_of_two": is_power_of_two(up),
        "output_indices": list(indices),
        "production_max_abs_error_vs_exact": max(production_errors, default=0.0),
        "candidate_max_abs_error_vs_exact": max(candidate_errors, default=0.0),
        "production_candidate_max_abs_difference": max(phase_delta, default=0.0),
    }


def noise_comparison(rate: int, duration: float, seed: int = 82) -> dict[str, Any]:
    samples = (
        np.random.default_rng(seed + rate + round(duration * 100))
        .normal(0, 0.1, round(rate * duration))
        .astype(np.float64)
    )
    # Legacy "production" output keys refer to the former version-1 baseline.
    production = per_output_resample(samples, rate)
    candidate = phase_table_resample(samples, rate)
    difference = np.abs(production - candidate)
    hybrid = candidate if is_power_of_two(ratio(rate)[0]) else production
    return {
        "source_rate": rate,
        "duration_seconds": duration,
        "fraction_samples_differ_float32": float(
            np.count_nonzero(difference) / len(difference)
        )
        if len(difference)
        else 0.0,
        "max_abs_difference_float32": float(difference.max(initial=0)),
        "hybrid_bit_identical_to_production": bool(np.array_equal(hybrid, production)),
    }


def diagnose(
    rates: tuple[int, ...] = RATES,
    durations: tuple[float, ...] = DURATIONS,
) -> dict[str, Any]:
    distances = [dict(source_rate=rate, **distance_errors(rate)) for rate in rates]
    noise = [
        noise_comparison(rate, duration) for rate in rates for duration in durations
    ]
    return {
        "rates": list(rates),
        "distance_rounding": distances,
        "seeded_noise_comparisons": noise,
        "hybrid_bit_identical_cases": sum(
            row["hybrid_bit_identical_to_production"] for row in noise
        ),
        "hybrid_case_count": len(noise),
        "hybrid_bit_identical_all_cases": all(
            row["hybrid_bit_identical_to_production"] for row in noise
        ),
    }


def main() -> None:
    result = diagnose()
    output = Path(__file__).parent / "results" / "resample-diagnosis.json"
    output.write_text(
        json.dumps(result, indent=2, allow_nan=False) + "\n", encoding="utf-8"
    )
    print(json.dumps(result, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
