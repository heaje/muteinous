import hashlib
from pathlib import Path
from typing import cast

import pytest

from muteinous.core.speech.stages import Cancelled, Identity, Recognition, Samples
from muteinous.infrastructure.inference import pipeline
from muteinous.infrastructure.inference.devices import (
    GPU,
    Automatic,
    DeviceUnavailable,
)
from muteinous.infrastructure.inference.manifest import (
    ModelFile,
    ModelManifest,
    ModelRole,
    ModelSettings,
)
from muteinous.infrastructure.inference.models import (
    ActivationApproval,
    ModelStore,
    SetupBlocker,
)
from muteinous.models.speech import WordTiming

pytestmark = pytest.mark.portable


def _manifest(model_id: str, role: ModelRole, engine: str) -> ModelManifest:
    data = model_id.encode()
    return ModelManifest(
        model_id,
        role,
        engine,
        "fake/repo",
        "revision",
        (
            ModelFile(
                "artifact.bin",
                "artifact.bin",
                len(data),
                hashlib.sha256(data).hexdigest(),
            ),
        ),
        "MIT",
        ModelSettings("int8"),
    )


def _store(tmp_path: Path, manifests: tuple[ModelManifest, ...]) -> ModelStore:
    store = ModelStore(tmp_path)
    for manifest in manifests:
        destination = tmp_path / "models" / manifest.model_id / manifest.revision
        destination.mkdir(parents=True)
        (destination / "artifact.bin").write_bytes(manifest.model_id.encode())
        store.activate(
            manifest, ActivationApproval(manifest.model_id, manifest.revision)
        )
    return store


class FakeRecognizer:
    identity: Identity = {"recognizer": "same"}
    max_clip_seconds = 10.0

    def recognize(self, samples: Samples, cancelled: Cancelled) -> Recognition:
        return Recognition("", ())


class FakeAligner:
    identity: Identity = {"aligner": "same"}
    max_clip_seconds = 10.0

    def align(
        self, samples: Samples, words: tuple[str, ...], cancelled: Cancelled
    ) -> tuple[WordTiming, ...]:
        return tuple(WordTiming(word) for word in words)


def test_plan_and_build_are_pinned_without_weights(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    recognizer = _manifest("fake-asr", "recognizer-cpu", "cpu")
    aligner = _manifest("fake-align", "aligner", "cpu")
    monkeypatch.setattr(pipeline, "PARAKEET_TDT_0_6B_V2_INT8", recognizer)
    monkeypatch.setattr(pipeline, "WAV2VEC2_BASE_960H_ONNX", aligner)
    monkeypatch.setattr(
        pipeline, "parakeet_identity", lambda manifest: {"recognizer": "same"}
    )
    monkeypatch.setattr(
        pipeline, "wav2vec2_identity", lambda manifest: {"aligner": "same"}
    )
    store = _store(tmp_path, (recognizer, aligner))
    plan_a = pipeline.plan_speech_analysis(Automatic(), store, whisper_tool=None)
    plan_b = pipeline.plan_speech_analysis(Automatic(), store, whisper_tool=None)
    assert plan_a.engine == "parakeet"
    assert plan_a.resources == ("cpu", "speech")
    assert plan_a.signature == plan_b.signature

    pipeline.build_speech_pipeline(
        plan_a,
        store,
        whisper_tool=None,
        scratch_dir=tmp_path,
        threads=1,
        backend_factory=lambda *_: (FakeRecognizer(), FakeAligner()),
    )

    def mismatched(*_args: object) -> tuple[FakeRecognizer, FakeAligner]:
        recognizer = FakeRecognizer()
        recognizer.identity = cast(Identity, {"recognizer": "different"})
        return recognizer, FakeAligner()

    with pytest.raises(SetupBlocker):
        pipeline.build_speech_pipeline(
            plan_a,
            store,
            whisper_tool=None,
            scratch_dir=tmp_path,
            threads=1,
            backend_factory=mismatched,
        )


def test_plan_refusals_and_capacity_defaults(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    recognizer = _manifest("fake-asr", "recognizer-cpu", "cpu")
    aligner = _manifest("fake-align", "aligner", "cpu")
    monkeypatch.setattr(pipeline, "PARAKEET_TDT_0_6B_V2_INT8", recognizer)
    monkeypatch.setattr(pipeline, "WAV2VEC2_BASE_960H_ONNX", aligner)
    store = _store(tmp_path, (recognizer, aligner))
    with pytest.raises(DeviceUnavailable):
        pipeline.plan_speech_analysis(GPU("0"), store, whisper_tool=None)
    assert pipeline.speech_capacities({}) == {"speech": 1, "gpu": 1}
    assert pipeline.speech_capacities({"speech": 3, "gpu": 0}) == {
        "speech": 3,
        "gpu": 0,
    }

    missing = ModelStore(tmp_path / "empty")
    with pytest.raises(SetupBlocker):
        pipeline.plan_speech_analysis(Automatic(), missing, whisper_tool=None)
