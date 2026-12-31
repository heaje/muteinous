"""Speech-engine planning and construction without model loading during planning."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, cast

from muteinous.core.audio.resample import PREPARATION_IDENTITY
from muteinous.core.speech.analysis import SpeechPipeline
from muteinous.core.speech.limits import LIMITS_IDENTITY
from muteinous.core.speech.signature import AnalysisSignature, analysis_signature
from muteinous.core.speech.stages import Aligner, Identity, NoOpGate, Recognizer

from .identities import parakeet_identity, wav2vec2_identity
from .manifest import (
    PARAKEET_TDT_0_6B_V2_INT8,
    WAV2VEC2_BASE_960H_ONNX,
    ModelManifest,
)
from .models import ModelStore, ResolvedModel, SetupBlocker
from .parakeet import ParakeetRecognizer
from .wav2vec2 import Wav2Vec2Aligner


@dataclass(frozen=True, slots=True)
class AlignerBackend:
    """Explicit composition of an aligner's model, identity and constructor.

    Research callers can supply a backend with a separate model store.
    Normal application callers use the existing default; this is not a
    user-facing model selector or an admission of additional models.
    """

    manifest: ModelManifest
    identity: Callable[[ModelManifest], Identity]
    build: Callable[[ResolvedModel, int], Aligner]


@dataclass(frozen=True, slots=True)
class RecognizerBackend:
    """Explicit composition of a recognizer's engine name, model, identity and constructor.

    The application composes a single CPU backend. Planning, construction and cache
    identity use only these fields, so another engine can be supplied without
    changing them. This is not a user-facing selector.
    """

    engine: str
    manifest: ModelManifest
    identity: Callable[[ModelManifest], Identity]
    build: Callable[[ResolvedModel, int], Recognizer]


def _default_recognizer_backend() -> RecognizerBackend:
    return RecognizerBackend(
        "parakeet",
        PARAKEET_TDT_0_6B_V2_INT8,
        parakeet_identity,
        lambda resolved, threads: ParakeetRecognizer(resolved, threads=threads),
    )


def _default_aligner_backend() -> AlignerBackend:
    return AlignerBackend(
        WAV2VEC2_BASE_960H_ONNX,
        wav2vec2_identity,
        lambda resolved, threads: Wav2Vec2Aligner(resolved, threads=threads),
    )


def speech_analysis_signature(
    recognizer_backend: RecognizerBackend | None = None,
    aligner_backend: AlignerBackend | None = None,
) -> AnalysisSignature:
    """Compute speech identity without checking or loading installed models."""
    recognizer = recognizer_backend or _default_recognizer_backend()
    aligner = aligner_backend or _default_aligner_backend()

    class IdentityStage:
        def __init__(self, identity: Identity) -> None:
            self.identity: Identity = identity

    return analysis_signature(
        cast(Recognizer, IdentityStage(recognizer.identity(recognizer.manifest))),
        cast(Aligner, IdentityStage(aligner.identity(aligner.manifest))),
        NoOpGate(),
        limits=LIMITS_IDENTITY,
        audio_preparation=PREPARATION_IDENTITY,
    )


@dataclass(frozen=True, slots=True)
class SpeechPlan:
    engine: str
    models: tuple[tuple[str, str], ...]
    signature: AnalysisSignature
    workers: int = 1
    threads: int | None = None
    unusable_reason: str | None = None
    resolution_notes: tuple[str, ...] = ()

    def to_json_value(self) -> dict[str, object]:
        return {
            "engine": self.engine,
            "models": [
                {"model_id": name, "revision": revision}
                for name, revision in self.models
            ],
            "workers": self.workers,
            "threads": self.threads,
            "unusable_reason": self.unusable_reason,
            "resolution_notes": list(self.resolution_notes),
            "signature": {
                "sha256": self.signature.sha256,
                "canonical_json": self.signature.canonical_json,
            },
        }


def plan_speech_analysis(
    store: ModelStore,
    *,
    recognizer_backend: RecognizerBackend | None = None,
    aligner_backend: AlignerBackend | None = None,
) -> SpeechPlan:
    recognizer = recognizer_backend or _default_recognizer_backend()
    aligner = aligner_backend or _default_aligner_backend()
    manifests = (recognizer.manifest, aligner.manifest)
    for manifest in manifests:
        reason = store.check_active(manifest)
        if reason is not None:
            raise SetupBlocker(reason)

    signature = speech_analysis_signature(recognizer, aligner)
    return SpeechPlan(
        recognizer.engine,
        tuple((model.model_id, model.revision) for model in manifests),
        signature,
    )


def build_speech_pipeline(
    plan: SpeechPlan,
    store: ModelStore,
    *,
    threads: int,
    recognizer_backend: RecognizerBackend | None = None,
    aligner_backend: AlignerBackend | None = None,
) -> SpeechPipeline:
    threads = plan.threads if plan.threads is not None else threads
    recognizer = recognizer_backend or _default_recognizer_backend()
    aligner = aligner_backend or _default_aligner_backend()
    if (
        recognizer.engine != plan.engine
        or (recognizer.manifest.model_id, recognizer.manifest.revision)
        not in plan.models
    ):
        raise SetupBlocker("Selected recognizer differs from the pinned plan")
    if (aligner.manifest.model_id, aligner.manifest.revision) not in plan.models:
        raise SetupBlocker("Selected aligner differs from the pinned plan")
    manifests = {
        manifest.model_id: manifest
        for manifest in (recognizer.manifest, aligner.manifest)
    }
    models = {
        model_id: store.resolve_active(manifests[model_id])
        for model_id, _ in plan.models
    }
    constructed_recognizer = recognizer.build(
        models[recognizer.manifest.model_id], threads
    )
    constructed_aligner = aligner.build(models[aligner.manifest.model_id], threads)
    pipeline = SpeechPipeline.create(
        constructed_recognizer, constructed_aligner, NoOpGate()
    )
    if pipeline.signature != plan.signature:
        raise SetupBlocker("Constructed speech pipeline does not match the pinned plan")
    return pipeline
