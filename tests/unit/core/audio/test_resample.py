import numpy as np
import pytest

from muteinous.core.audio.pcm import BLOCK_FRAMES, PCMFormat, Representation
from muteinous.core.audio.resample import prepare_analysis_audio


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
