import tracemalloc
from collections.abc import Iterator

import numpy as np
import pytest

from muteinous.core.audio.pcm import BLOCK_FRAMES, PCMFormat, Representation
from muteinous.core.audio.resample import _decode, _resample, prepare_analysis_audio


def _current_resample_reference(samples: np.ndarray, source_rate: int) -> np.ndarray:
    from math import gcd

    if source_rate == 16000:
        return samples.astype(np.float32)
    divisor = gcd(source_rate, 16000)
    up, down = 16000 // divisor, source_rate // divisor
    count = int(np.ceil(len(samples) * up / down))
    radius = 12 * max(up, down) // up
    offsets = np.arange(-radius, radius + 1)
    phase = np.arange(min(up, count), dtype=np.int64)
    positions = phase * down / up
    centers = np.floor(positions).astype(np.int64)
    source = centers[:, None] + offsets
    distance = positions[:, None] - source
    window_arg = np.clip(distance / (radius + 1), -1, 1)
    window = np.i0(8.6 * np.sqrt(1 - window_arg**2)) / np.i0(8.6)
    phase_weights = (
        min(1.0, 16000 / source_rate)
        * np.sinc(min(1.0, 16000 / source_rate) * distance)
        * window
    )
    output = np.empty(count, dtype=np.float64)
    for first in range(0, count, 16384):
        indices = np.arange(first, min(first + 16384, count))
        centers = np.floor(indices * down / up).astype(np.int64)
        source = centers[:, None] + offsets
        weights = phase_weights[indices % up].copy()
        valid = (source >= 0) & (source < len(samples))
        values = samples[np.clip(source, 0, max(0, len(samples) - 1))]
        weights *= valid
        total = weights.sum(axis=1)
        output[first : first + len(indices)] = (weights * values).sum(
            axis=1
        ) / np.where(np.abs(total) > 1e-12, total, 1)
    return output.astype(np.float32)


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


def _assert_streaming_matches(
    rate: int,
    representation: Representation,
    channels: int,
    frames: int,
    block_sizes: tuple[int, ...],
) -> None:
    rng = np.random.default_rng(rate + channels)
    dtype = {
        "u8": "u1",
        "s16": "<i2",
        "s24": "u1",
        "s32": "<i4",
        "f32": "<f4",
        "f64": "<f8",
    }[representation]
    if representation == "s24":
        values = rng.integers(-8388608, 8388608, size=(frames, channels))
        raw_values = (values.reshape(-1) & 0xFFFFFF).astype("<i4")
        raw = (
            np.stack(
                [raw_values & 255, (raw_values >> 8) & 255, (raw_values >> 16) & 255],
                axis=1,
            )
            .astype("u1")
            .tobytes()
        )
    elif representation == "u8":
        raw = rng.integers(0, 256, size=(frames, channels), dtype="u1").tobytes()
    elif representation.startswith("s"):
        bits = int(representation[1:])
        raw = rng.integers(
            -(1 << (bits - 1)),
            1 << (bits - 1),
            size=(frames, channels),
            dtype=dtype,
        ).tobytes()
    else:
        raw = rng.normal(0, 0.2, size=(frames, channels)).astype(dtype).tobytes()
    blocks: list[bytes] = []
    start = 0
    while start < frames:
        size = min(block_sizes[len(blocks) % len(block_sizes)], frames - start)
        width = 3 if representation == "s24" else np.dtype(dtype).itemsize
        blocks.append(raw[start * channels * width : (start + size) * channels * width])
        start += size
    info = PCMFormat(rate, channels, representation, frames)
    decoded = [
        _decode(block, representation).reshape(-1, channels).mean(axis=1)
        for block in blocks
    ]
    mono = np.concatenate(decoded) if decoded else np.empty(0, dtype=np.float64)
    expected = _current_resample_reference(mono, rate)
    actual = prepare_analysis_audio(info, blocks)
    assert actual.dtype == expected.dtype
    assert actual.tobytes() == expected.tobytes()


@pytest.mark.parametrize(
    "rate", [8000, 11025, 16000, 22050, 24000, 32000, 44100, 48000, 96000, 100003]
)
def test_each_rate_matches_current_whole_clip_bytes(rate: int) -> None:
    target_outputs = 12000 if rate == 100003 else 33000
    frames = int(np.ceil(target_outputs * rate / 16000))
    _assert_streaming_matches(rate, "s16", 2, frames, (1, 47, 4096, 13, 791))


@pytest.mark.parametrize("rate", [16000, 44100, 48000])
@pytest.mark.parametrize("representation", ["u8", "s16", "s24", "s32", "f32", "f64"])
@pytest.mark.parametrize("channels", [1, 2, 6])
def test_representations_and_channels_match_current_whole_clip_bytes(
    rate: int, representation: Representation, channels: int
) -> None:
    _assert_streaming_matches(
        rate, representation, channels, 2 * BLOCK_FRAMES + 9, (1, 37, 4096, 3)
    )


@pytest.mark.parametrize("rate", [8000, 16000, 48000, 100003])
@pytest.mark.parametrize(
    "frames_kind", ["empty", "one", "two", "radius", "before", "at", "after"]
)
def test_short_and_block_boundary_lengths_match_reference(
    rate: int, frames_kind: str
) -> None:
    divisor = int(np.gcd(rate, 16000))
    up, down = 16000 // divisor, rate // divisor
    radius = 12 * max(up, down) // up
    frames = {
        "empty": 0,
        "one": 1,
        "two": 2,
        "radius": max(0, radius - 1),
        "before": BLOCK_FRAMES - 1,
        "at": BLOCK_FRAMES,
        "after": BLOCK_FRAMES + 1,
    }[frames_kind]
    _assert_streaming_matches(rate, "f32", 1, frames, (1,))


def test_streaming_memory_growth_is_bounded_by_output_growth() -> None:
    def peak_for(frames: int) -> tuple[int, int]:
        info = PCMFormat(48000, 1, "f32", frames)

        def blocks() -> Iterator[bytes]:
            chunk = np.zeros(BLOCK_FRAMES, dtype="<f4").tobytes()
            remaining = frames
            while remaining:
                count = min(remaining, BLOCK_FRAMES)
                yield chunk[: count * 4]
                remaining -= count

        tracemalloc.start()
        try:
            result = prepare_analysis_audio(info, blocks())
            _, peak = tracemalloc.get_traced_memory()
        finally:
            tracemalloc.stop()
        return peak, result.nbytes

    short_peak, short_size = peak_for(48_000 * 4)
    long_peak, long_size = peak_for(48_000 * 16)
    assert long_peak - short_peak < 3 * (long_size - short_size)


def test_resampled_source_checks_frames_blocks_and_nonfinite_samples() -> None:
    info = PCMFormat(48000, 1, "f32", 2)
    good = np.array([0.1], dtype="<f4").tobytes()
    with pytest.raises(ValueError, match="missing PCM frames"):
        prepare_analysis_audio(info, [good])
    with pytest.raises(ValueError, match="excess PCM frames"):
        prepare_analysis_audio(info, [good, good, good])
    with pytest.raises(ValueError, match="invalid PCM block"):
        prepare_analysis_audio(info, [good, b"\0"])
    bad = np.array([np.inf], dtype="<f4").tobytes()
    with pytest.raises(ValueError, match="non-finite PCM samples"):
        prepare_analysis_audio(
            PCMFormat(48000, 1, "f32", 3 * BLOCK_FRAMES + 1),
            [bytes(BLOCK_FRAMES * 4)] * 3 + [bad],
        )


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
