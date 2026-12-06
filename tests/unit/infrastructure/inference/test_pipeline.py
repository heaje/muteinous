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
    ResolvedModel,
    SetupBlocker,
)
from muteinous.infrastructure.inference.whisper_cpp import ValidatedWhisperTool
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


@pytest.mark.parametrize("use_gpu", [False, True])
def test_explicit_aligner_is_independent_of_recognizer(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, use_gpu: bool
) -> None:
    cpu = _manifest("fake-cpu", "recognizer-cpu", "cpu")
    gpu = _manifest("fake-gpu", "recognizer-gpu", "gpu")
    baseline = _manifest("fake-baseline", "aligner", "cpu")
    candidate = _manifest("fake-candidate", "aligner", "cpu")
    monkeypatch.setattr(pipeline, "PARAKEET_TDT_0_6B_V2_INT8", cpu)
    monkeypatch.setattr(pipeline, "WHISPER_LARGE_V3_TURBO_Q5_0", gpu)
    monkeypatch.setattr(pipeline, "WAV2VEC2_BASE_960H_ONNX", baseline)
    monkeypatch.setattr(
        pipeline, "parakeet_identity", lambda manifest: FakeRecognizer.identity
    )
    monkeypatch.setattr(
        pipeline, "whisper_identity", lambda tool, manifest: FakeRecognizer.identity
    )
    monkeypatch.setattr(
        pipeline, "wav2vec2_identity", lambda manifest: FakeAligner.identity
    )
    monkeypatch.setattr(
        pipeline, "ParakeetRecognizer", lambda *a, **kw: FakeRecognizer()
    )
    monkeypatch.setattr(
        pipeline, "WhisperCppRecognizer", lambda *a, **kw: FakeRecognizer()
    )
    monkeypatch.setattr(pipeline, "Wav2Vec2Aligner", lambda *a, **kw: FakeAligner())

    selected = FakeAligner()
    selected.identity = {"aligner": "candidate", "revision": candidate.revision}

    def build(resolved: ResolvedModel, threads: int) -> FakeAligner:
        assert resolved.manifest == candidate
        assert threads == 2
        return selected

    backend = pipeline.AlignerBackend(
        candidate, lambda manifest: selected.identity, build
    )
    tool = ValidatedWhisperTool(("fake",), "tool-sha", 1) if use_gpu else None
    expected_engine = pipeline.GPU_ENGINE if use_gpu else pipeline.CPU_ENGINE
    recognizer = gpu if use_gpu else cpu

    normal_store = _store(tmp_path / "normal", (recognizer, baseline))
    research_store = _store(tmp_path / "research", (recognizer, candidate))
    normal_plan = pipeline.plan_speech_analysis(
        Automatic(), normal_store, whisper_tool=tool
    )
    normal = pipeline.build_speech_pipeline(
        normal_plan, normal_store, whisper_tool=tool, scratch_dir=tmp_path, threads=2
    )
    assert normal.aligner.identity == FakeAligner.identity
    assert normal.signature == normal_plan.signature

    plan = pipeline.plan_speech_analysis(
        Automatic(), research_store, whisper_tool=tool, aligner_backend=backend
    )
    assert plan.engine == normal_plan.engine == expected_engine
    assert plan.models == (
        (recognizer.model_id, recognizer.revision),
        (candidate.model_id, candidate.revision),
    )
    assert plan.signature != normal_plan.signature
    assert plan.resources == normal_plan.resources
    result = pipeline.build_speech_pipeline(
        plan,
        research_store,
        whisper_tool=tool,
        scratch_dir=tmp_path,
        threads=2,
        aligner_backend=backend,
    )
    assert result.aligner is selected
    assert result.signature == plan.signature

    with pytest.raises(SetupBlocker):
        pipeline.build_speech_pipeline(
            plan, research_store, whisper_tool=tool, scratch_dir=tmp_path, threads=2
        )
    with pytest.raises(SetupBlocker):
        pipeline.plan_speech_analysis(
            Automatic(), normal_store, whisper_tool=tool, aligner_backend=backend
        )
