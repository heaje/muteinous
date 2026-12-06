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
    assert np.all((np.isclose(deviations, 1.0, atol=2e-4)) | (deviations == 0.0))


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
    assert result == (WordTiming("a", 0.08, 0.12, 1.0), WordTiming("123abc"))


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
