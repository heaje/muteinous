import tracemalloc

import numpy as np
import pytest

from muteinous.core.audio.pcm import BLOCK_FRAMES, PCMFormat, Representation
from muteinous.core.audio.resample import _resample, prepare_analysis_audio


def _former_resample(samples: np.ndarray, source_rate: int) -> np.ndarray:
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


@pytest.mark.parametrize("rate", [48000, 44100, 24000, 22050, 16000])
def test_phase_table_matches_former_resampler(rate: int) -> None:
    rng = np.random.default_rng(82)
    radius = (
        12
        * max(16000 // np.gcd(rate, 16000), rate // np.gcd(rate, 16000))
        // (16000 // np.gcd(rate, 16000))
    )
    for samples in (
        rng.normal(0, 0.1, 512),
        rng.normal(0, 0.1, max(0, radius - 1)),
        np.empty(0, dtype=np.float64),
    ):
        expected = _former_resample(samples, rate)
        actual = _resample(samples, rate)
        difference = float(np.abs(expected - actual).max(initial=0))
        assert difference <= 2e-8
        if rate in {48000, 24000, 16000}:
            assert np.array_equal(actual, expected)


def test_unusual_rate_tiny_clip_bounds_phase_table_allocation() -> None:
    samples = np.linspace(-0.5, 0.5, 10, dtype=np.float64)
    expected = _former_resample(samples, 100003)

    tracemalloc.start()
    try:
        actual = _resample(samples, 100003)
        _, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()

    np.testing.assert_array_equal(actual, expected)
    assert peak < 5_000_000


@pytest.mark.portable
@pytest.mark.parametrize(
    ("representation", "raw", "expected"),
    [
        ("u8", bytes([0, 128, 255]), [-1, 0, 127 / 128]),
        (
            "s16",
            np.array([-32768, 0, 32767], dtype="<i2").tobytes(),
            [-1, 0, 32767 / 32768],
        ),
        (
            "s32",
            np.array([-2147483648, 0, 2147483647], dtype="<i4").tobytes(),
            [-1, 0, 2147483647 / 2147483648],
        ),
        ("f32", np.array([-1, 0, 1], dtype="<f4").tobytes(), [-1, 0, 1]),
        ("f64", np.array([-1, 0, 1], dtype="<f8").tobytes(), [-1, 0, 1]),
        ("s24", bytes([0, 0, 128, 0, 0, 0, 255, 255, 127]), [-1, 0, 8388607 / 8388608]),
    ],
)
def test_pcm_representations(
    representation: Representation, raw: bytes, expected: list[float]
) -> None:
    result = prepare_analysis_audio(PCMFormat(16000, 1, representation, 3), [raw])
    np.testing.assert_allclose(result, expected, atol=1e-6)


@pytest.mark.portable
def test_stereo_mean_and_reject_nonfinite() -> None:
    raw = np.array([1, -1, 0.5, 0.5], dtype="<f4").tobytes()
    result = prepare_analysis_audio(PCMFormat(16000, 2, "f32", 2), [raw])
    np.testing.assert_allclose(result, [0, 0.5])
    with pytest.raises(ValueError):
        prepare_analysis_audio(
            PCMFormat(16000, 1, "f32", 1), [np.array([np.inf], dtype="<f4").tobytes()]
        )


@pytest.mark.portable
@pytest.mark.parametrize("rate", [44100, 48000, 22050, 16000])
def test_resampling_preserves_frequency_and_length(rate: int) -> None:
    count = rate // 2
    samples = np.sin(2 * np.pi * 440 * np.arange(count) / rate).astype("<f4")
    chunks = [
        samples[index : index + BLOCK_FRAMES].tobytes()
        for index in range(0, count, BLOCK_FRAMES)
    ]
    result = prepare_analysis_audio(PCMFormat(rate, 1, "f32", count), chunks)
    assert len(result) == 8000
    assert (
        abs(
            np.fft.rfftfreq(len(result), 1 / 16000)[
                np.abs(np.fft.rfft(result)).argmax()
            ]
            - 440
        )
        < 3
    )


@pytest.mark.portable
def test_multichannel_blocks_mix_identically_to_whole_array() -> None:
    data = np.array(
        [[0.1, -0.8, 0.3], [-0.5, 0.2, 0.9], [0.4, 0.6, -0.1]],
        dtype="<f4",
    )
    blocks = [data[:1].tobytes(), data[1:].tobytes()]
    expected = data.astype(np.float64).mean(axis=1).astype(np.float32)

    actual = prepare_analysis_audio(PCMFormat(16000, 3, "f32", 3), blocks)

    np.testing.assert_array_equal(actual, expected)
