import hashlib
from pathlib import Path

import pytest

from muteinous.core.speech.stages import Cancelled, Identity, Recognition, Samples
from muteinous.infrastructure.inference import pipeline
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
    max_clip_seconds = 10.0

    def __init__(self, identity: Identity) -> None:
        self.identity = identity

    def recognize(self, samples: Samples, cancelled: Cancelled) -> Recognition:
        return Recognition("", ())


class FakeAligner:
    identity: Identity = {"aligner": "same"}
    max_clip_seconds = 10.0

    def align(
        self, samples: Samples, words: tuple[str, ...], cancelled: Cancelled
    ) -> tuple[WordTiming, ...]:
        return tuple(WordTiming(word) for word in words)


def test_second_recognizer_backend_is_planned_and_built(tmp_path: Path) -> None:
    recognizer = _manifest("fake-asr", "recognizer-cpu", "fake-engine")
    aligner = _manifest("fake-align", "aligner", "cpu")
    store = _store(tmp_path, (recognizer, aligner))
    recognizer_identity: Identity = {"recognizer": "fake", "revision": "revision"}
    selected = FakeRecognizer(recognizer_identity)
    backend = pipeline.RecognizerBackend(
        "fake-engine",
        recognizer,
        lambda manifest: recognizer_identity,
        lambda resolved, threads: selected,
    )
    aligner_backend = pipeline.AlignerBackend(
        aligner,
        lambda manifest: FakeAligner.identity,
        lambda resolved, threads: FakeAligner(),
    )

    plan = pipeline.plan_speech_analysis(
        store, recognizer_backend=backend, aligner_backend=aligner_backend
    )

    assert plan.engine == "fake-engine"
    assert plan.models == (
        (recognizer.model_id, recognizer.revision),
        (aligner.model_id, aligner.revision),
    )
    assert "fake" in plan.signature.canonical_json
    built = pipeline.build_speech_pipeline(
        plan,
        store,
        threads=2,
        recognizer_backend=backend,
        aligner_backend=aligner_backend,
    )
    assert built.recognizer is selected
    assert built.signature == plan.signature


def test_build_refuses_recognizer_that_differs_from_plan(tmp_path: Path) -> None:
    recognizer = _manifest("fake-asr", "recognizer-cpu", "fake-engine")
    aligner = _manifest("fake-align", "aligner", "cpu")
    store = _store(tmp_path, (recognizer, aligner))
    identity: Identity = {"recognizer": "fake"}
    aligner_backend = pipeline.AlignerBackend(
        aligner,
        lambda manifest: FakeAligner.identity,
        lambda resolved, threads: FakeAligner(),
    )
    planned_backend = pipeline.RecognizerBackend(
        "fake-engine",
        recognizer,
        lambda manifest: identity,
        lambda resolved, threads: FakeRecognizer(identity),
    )
    plan = pipeline.plan_speech_analysis(
        store, recognizer_backend=planned_backend, aligner_backend=aligner_backend
    )
    differing_backend = pipeline.RecognizerBackend(
        "other-engine",
        recognizer,
        lambda manifest: identity,
        lambda resolved, threads: FakeRecognizer(identity),
    )

    with pytest.raises(
        SetupBlocker, match="Selected recognizer differs from the pinned plan"
    ):
        pipeline.build_speech_pipeline(
            plan,
            store,
            threads=2,
            recognizer_backend=differing_backend,
            aligner_backend=aligner_backend,
        )


def test_aligner_backend_remains_pinned(tmp_path: Path) -> None:
    recognizer = _manifest("fake-asr", "recognizer-cpu", "fake-engine")
    aligner = _manifest("fake-align", "aligner", "cpu")
    candidate = _manifest("candidate-align", "aligner", "cpu")
    store = _store(tmp_path, (recognizer, aligner, candidate))
    recognizer_identity: Identity = {"recognizer": "same"}
    recognizer_backend = pipeline.RecognizerBackend(
        "fake-engine",
        recognizer,
        lambda manifest: recognizer_identity,
        lambda resolved, threads: FakeRecognizer(recognizer_identity),
    )
    normal_aligner = pipeline.AlignerBackend(
        aligner,
        lambda manifest: FakeAligner.identity,
        lambda resolved, threads: FakeAligner(),
    )
    candidate_backend = pipeline.AlignerBackend(
        candidate,
        lambda manifest: {"aligner": "candidate"},
        lambda resolved, threads: FakeAligner(),
    )

    plan = pipeline.plan_speech_analysis(
        store,
        recognizer_backend=recognizer_backend,
        aligner_backend=candidate_backend,
    )
    assert plan.models == (
        (recognizer.model_id, recognizer.revision),
        (candidate.model_id, candidate.revision),
    )
    with pytest.raises(SetupBlocker, match="Selected aligner differs"):
        pipeline.build_speech_pipeline(
            plan,
            store,
            threads=2,
            recognizer_backend=recognizer_backend,
            aligner_backend=normal_aligner,
        )


def test_plan_refuses_missing_active_models(tmp_path: Path) -> None:
    store = ModelStore(tmp_path)
    with pytest.raises(SetupBlocker):
        pipeline.plan_speech_analysis(store)
