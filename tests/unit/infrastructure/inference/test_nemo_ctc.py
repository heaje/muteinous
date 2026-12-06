import math
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import numpy as np
import pytest

from muteinous.core.speech.stages import (
    AnalysisCancelled,
    ClipAnalysisError,
)
from muteinous.infrastructure.inference import nemo_ctc
from muteinous.infrastructure.inference.manifest import ModelManifest, ModelSettings
from muteinous.infrastructure.inference.models import ResolvedModel
from muteinous.infrastructure.inference.wav2vec2 import PlacementError
from muteinous.models.speech import WordTiming

pytestmark = pytest.mark.portable


def _model(
    tmp_path: Path,
    *,
    model_name: str = "model.onnx",
    additional_models: tuple[str, ...] = (),
    session_factory: Any = None,
    omit_vocab: bool = False,
) -> nemo_ctc.NemoCtcAligner:
    tmp_path.mkdir(parents=True, exist_ok=True)
    files = []
    for name in (model_name, *additional_models):
        path = tmp_path / name
        path.write_bytes(b"fake")
        files.append(path)
    tokens = ["<unk>", "▁a", "a", "▁b", "b"]
    tokens.extend(f"unused-{i}" for i in range(5, 1024))
    tokens.append("<blk>")
    token_path = tmp_path / "tokens.txt"
    token_path.write_text(
        "".join(f"{piece} {index}\n" for index, piece in enumerate(tokens)),
        encoding="utf-8",
    )
    vocab_path = tmp_path / "bpe.vocab"
    if not omit_vocab:
        vocab_path.write_text(
            "<unk>\t-10\n▁a\t-1\na\t-3\n▁b\t-1\nb\t-3\n", encoding="utf-8"
        )
        files.append(vocab_path)
    files.append(token_path)
    manifest = ModelManifest(
        "fake-nemo",
        "aligner",
        "onnxruntime",
        "fake/repo",
        "revision",
        (),
        "CC-BY-4.0",
        ModelSettings("int8"),
    )
    return nemo_ctc.NemoCtcAligner(
        ResolvedModel(manifest, tmp_path, tuple(files)),
        threads=1,
        session_factory=session_factory,
    )


class _Session:
    def __init__(self, failure: bool = False) -> None:
        self.failure = failure
        self.emissions = np.full((8, 1025), -10.0, dtype=np.float32)
        self.emissions[:, 1024] = 0.0
        self.emissions[2, 1] = 1.0

    def get_providers(self) -> list[str]:
        return ["CPUExecutionProvider"]

    def get_inputs(self) -> list[SimpleNamespace]:
        return [SimpleNamespace(name="audio_signal"), SimpleNamespace(name="length")]

    def run(self, outputs: object, inputs: dict[str, np.ndarray]) -> list[np.ndarray]:
        if self.failure:
            raise RuntimeError("inference failure")
        assert inputs["audio_signal"].shape == (1, 80, 21)
        assert inputs["length"].tolist() == [21]
        return [self.emissions[None, :, :]]


def test_feature_shape_length_and_per_feature_normalization() -> None:
    samples = np.sin(np.arange(3200, dtype=np.float32) / 17)
    features, length = nemo_ctc.extract_features(samples)
    assert features.shape == (1, 80, 21)
    assert features.dtype == np.float32
    assert length == 21
    assert np.allclose(features.mean(axis=2), 0.0, atol=1e-5)
    deviations = features.std(axis=2, ddof=1)
    assert np.all(deviations <= 1.0 + 2e-4)


def test_sine_tone_has_expected_frame_count_and_energy_near_its_slaney_band() -> None:
    sample_count = 16000
    frequency = 1000.0
    samples = np.sin(
        2 * math.pi * frequency * np.arange(sample_count, dtype=np.float32) / 16000
    ).astype(np.float32)
    samples[: sample_count // 4] = 0.0
    samples[3 * sample_count // 4 :] = 0.0
    features, frame_count = nemo_ctc.extract_features(samples)
    assert frame_count == sample_count // 160 + 1
    assert features.shape == (1, 80, frame_count)

    def hz_to_mel(hz: float) -> float:
        if hz < 1000.0:
            return hz / (1000.0 / 15.0)
        return 15.0 + math.log(hz / 1000.0) / (math.log(6.4) / 27.0)

    def mel_to_hz(mel: float) -> float:
        if mel < 15.0:
            return mel * 1000.0 / 15.0
        return 1000.0 * math.exp((mel - 15.0) * (math.log(6.4) / 27.0))

    edges = [mel_to_hz(float(mel)) for mel in np.linspace(0.0, hz_to_mel(8000.0), 82)]
    expected_band = min(
        range(80),
        key=lambda band: abs(edges[band + 1] - frequency),
    )
    center = sample_count // 2
    frame = samples[center - 200 : center + 200] * np.hanning(400)
    spectrum = np.square(np.abs(np.fft.rfft(frame, n=512)))
    fft_frequencies = np.linspace(0.0, 8000.0, 257)
    band_energy = []
    for band in range(80):
        low, center_hz, high = edges[band : band + 3]
        weights = np.maximum(
            0.0,
            np.minimum(
                (fft_frequencies - low) / (center_hz - low),
                (high - fft_frequencies) / (high - center_hz),
            ),
        )
        band_energy.append(float(np.sum(weights * spectrum)))
    assert band_energy[expected_band] >= 0.9 * max(band_energy)


def test_slaney_filterbank_matches_independent_reference() -> None:
    def hz_to_mel(hz: float) -> float:
        if hz < 1000.0:
            return hz / (1000.0 / 15.0)
        return 15.0 + math.log(hz / 1000.0) / (math.log(6.4) / 27.0)

    def mel_to_hz(mel: float) -> float:
        if mel < 15.0:
            return mel * 1000.0 / 15.0
        return 1000.0 * math.exp((mel - 15.0) * (math.log(6.4) / 27.0))

    mel_points = np.linspace(0.0, hz_to_mel(8000.0), 82)
    edges = [mel_to_hz(float(value)) for value in mel_points]
    frequencies = np.linspace(0.0, 8000.0, 257)
    expected = np.zeros((80, 257), dtype=np.float64)
    for band in range(80):
        low, center, high = edges[band : band + 3]
        scale = 2.0 / (high - low)
        for index, frequency in enumerate(frequencies):
            expected[band, index] = (
                max(
                    0.0,
                    min(
                        (frequency - low) / (center - low),
                        (high - frequency) / (high - center),
                    ),
                )
                * scale
            )

    actual = nemo_ctc._mel_filterbank()
    assert not np.any(np.all(actual == 0.0, axis=1))
    assert np.allclose(
        edges[1:6], [37.23921026, 74.47842053, 111.71763079, 148.95684106, 186.19605132]
    )
    assert np.allclose(actual, expected, rtol=2e-6, atol=1e-8)
    areas = np.trapezoid(actual, frequencies, axis=1)
    assert np.allclose(areas, 1.0, rtol=0.12)


def test_unigram_tokenizer_uses_best_score_and_falls_back_to_characters() -> None:
    ids = {"▁ab": 0, "a": 1, "b": 2, "▁z": 3, "z": 4, "▁": 5}
    scores = {
        "▁ab": -5.0,
        "▁a": -0.1,
        "a": -0.2,
        "b": -0.2,
        "▁z": -1.0,
        "z": -2.0,
        "▁": -3.0,
    }
    assert nemo_ctc._unigram_tokens("ab", ids, scores) == (5, 1, 2)
    assert nemo_ctc._unigram_tokens("z", ids, scores) == (3,)


def test_fake_ctc_alignment_times_ordered_words_and_leaves_unnormalizable_untimed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    session = _Session()
    monkeypatch.setattr(
        nemo_ctc,
        "nemo_ctc_identity",
        lambda manifest, precision: {"precision": precision},
    )
    aligner = _model(tmp_path, session_factory=lambda *args, **kwargs: session)
    result = aligner.align(
        np.zeros(3200, dtype=np.float32), ("a", "123abc"), lambda: False
    )
    assert result[0].text == "a"
    assert (result[0].start, result[0].end, result[0].alignment_score) == pytest.approx(
        (0.08, 0.12, 1.0)
    )
    assert result[1] == WordTiming("123abc")


def test_missing_or_ambiguous_model_files_are_rejected(tmp_path: Path) -> None:
    with pytest.raises(ValueError):
        _model(tmp_path, additional_models=("model.int8.onnx",))
    empty = tmp_path / "empty"
    empty.mkdir()
    with pytest.raises(ValueError):
        _model(empty, model_name="missing.onnx")
    with pytest.raises(ValueError):
        _model(tmp_path / "missing-vocab", omit_vocab=True)


def test_inference_failure_and_cancellation_are_reported(tmp_path: Path) -> None:
    failed = _model(
        tmp_path / "failed",
        session_factory=lambda *args, **kwargs: _Session(failure=True),
    )
    with pytest.raises(ClipAnalysisError):
        failed.align(np.zeros(3200, dtype=np.float32), ("a",), lambda: False)

    stopped = _model(
        tmp_path / "stopped", session_factory=lambda *args, **kwargs: _Session()
    )
    checks = iter((False, True))
    with pytest.raises(AnalysisCancelled):
        stopped.align(np.zeros(3200, dtype=np.float32), ("a",), lambda: next(checks))
    short = _model(
        tmp_path / "short", session_factory=lambda *args, **kwargs: _Session()
    )
    assert short.align(np.zeros(100, dtype=np.float32), ("a",), lambda: False) == (
        WordTiming("a"),
    )


def test_identity_and_cpu_placement(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        nemo_ctc, "nemo_ctc_identity", lambda manifest, precision: {"p": precision}
    )

    def factory(*args: object, **kwargs: object) -> _Session:
        return _Session()

    fp32 = _model(tmp_path / "fp32", session_factory=factory)
    int8 = _model(
        tmp_path / "int8", model_name="model.int8.onnx", session_factory=factory
    )
    assert fp32.identity != int8.identity

    with pytest.raises(PlacementError):
        _model(
            tmp_path / "gpu",
            session_factory=lambda *args, **kwargs: SimpleNamespace(
                get_providers=lambda: ["CUDAExecutionProvider"]
            ),
        )


def test_identity_policy_and_precision_are_part_of_the_contract(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import onnxruntime  # type: ignore[import-untyped]

    monkeypatch.setattr(onnxruntime, "__version__", "test-version")
    manifest = ModelManifest(
        "candidate",
        "aligner",
        "onnxruntime",
        "fake/repo",
        "rev",
        (),
        "CC-BY-4.0",
        ModelSettings("int8"),
    )
    fp32 = nemo_ctc.nemo_ctc_identity(manifest, "fp32")
    int8 = nemo_ctc.nemo_ctc_identity(manifest, "int8")
    assert fp32["precision"] == "fp32"
    assert int8["precision"] == "int8"
    assert fp32["engine"] == "onnxruntime"
    assert fp32["version"] == "test-version"
    assert fp32["model"] == manifest.model_id
    assert fp32["revision"] == manifest.revision
    assert fp32["feature_policy"] == nemo_ctc.FEATURE_POLICY
    assert fp32["tokenizer_policy"] == nemo_ctc.TOKENIZER_POLICY
    assert fp32["timing_policy"] == nemo_ctc.TIMING_POLICY
    monkeypatch.setattr(nemo_ctc, "FEATURE_POLICY", "changed-feature-policy")
    assert (
        nemo_ctc.nemo_ctc_identity(manifest, "fp32")["feature_policy"]
        != fp32["feature_policy"]
    )
    monkeypatch.setattr(nemo_ctc, "TOKENIZER_POLICY", "changed-tokenizer-policy")
    assert (
        nemo_ctc.nemo_ctc_identity(manifest, "fp32")["tokenizer_policy"]
        != fp32["tokenizer_policy"]
    )
    monkeypatch.setattr(nemo_ctc, "TIMING_POLICY", "changed-timing-policy")
    assert (
        nemo_ctc.nemo_ctc_identity(manifest, "fp32")["timing_policy"]
        != fp32["timing_policy"]
    )


def test_alignment_withholds_words_when_spoken_edge_symbols_are_stripped(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    session = _Session()
    monkeypatch.setattr(nemo_ctc, "nemo_ctc_identity", lambda manifest, precision: {})
    monkeypatch.setattr(nemo_ctc, "normalize_word", lambda word: "a")
    monkeypatch.setattr(nemo_ctc, "_unigram_tokens", lambda word, ids, scores: (1,))
    aligner = _model(tmp_path, session_factory=lambda *args, **kwargs: session)

    for word in ("50%", "C++", "@home"):
        assert aligner.align(
            np.zeros(3200, dtype=np.float32), (word,), lambda: False
        ) == (WordTiming(word),)

    result = aligner.align(np.zeros(3200, dtype=np.float32), ("a",), lambda: False)
    assert result[0].text == "a"
    assert (result[0].start, result[0].end, result[0].alignment_score) == pytest.approx(
        (0.08, 0.12, 1.0)
    )


def test_non_finite_emissions_are_a_clip_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    session = _Session()
    session.emissions[2, 1] = np.nan
    monkeypatch.setattr(nemo_ctc, "nemo_ctc_identity", lambda manifest, precision: {})
    aligner = _model(tmp_path, session_factory=lambda *args, **kwargs: session)
    with pytest.raises(ClipAnalysisError):
        aligner.align(np.zeros(3200, dtype=np.float32), ("a",), lambda: False)
