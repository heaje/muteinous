"""Speech-engine planning and construction without model loading during planning."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Mapping, cast

from muteinous.core.audio.resample import PREPARATION_IDENTITY
from muteinous.core.speech.analysis import SpeechPipeline
from muteinous.core.speech.limits import LIMITS_IDENTITY
from muteinous.core.speech.signature import AnalysisSignature, analysis_signature
from muteinous.core.speech.stages import Aligner, Identity, NoOpGate, Recognizer

from .devices import GPU, DeviceSelection, DeviceUnavailable, resolve_engine
from .identities import parakeet_identity, wav2vec2_identity, whisper_identity
from .manifest import (
    PARAKEET_TDT_0_6B_V2_INT8,
    WAV2VEC2_BASE_960H_ONNX,
    WHISPER_LARGE_V3_TURBO_Q5_0,
    ModelManifest,
)
from .models import ModelStore, ResolvedModel, SetupBlocker
from .parakeet import ParakeetRecognizer
from .wav2vec2 import Wav2Vec2Aligner
from .whisper_cpp import ValidatedWhisperTool, WhisperCppRecognizer

CPU_ENGINE = "parakeet"
GPU_ENGINE = "whisper.cpp-vulkan"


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


def _default_aligner_backend() -> AlignerBackend:
    return AlignerBackend(
        WAV2VEC2_BASE_960H_ONNX,
        wav2vec2_identity,
        lambda resolved, threads: Wav2Vec2Aligner(resolved, threads=threads),
    )


@dataclass(frozen=True, slots=True)
class SpeechPlan:
    engine: str
    device_id: str | None
    models: tuple[tuple[str, str], ...]
    whisper_tool_sha256: str | None
    signature: AnalysisSignature
    resources: tuple[str, ...]

    def to_json_value(self) -> dict[str, object]:
        return {
            "engine": self.engine,
            "device_id": self.device_id,
            "models": [
                {"model_id": name, "revision": revision}
                for name, revision in self.models
            ],
            "whisper_tool_sha256": self.whisper_tool_sha256,
            "signature": {
                "sha256": self.signature.sha256,
                "canonical_json": self.signature.canonical_json,
            },
            "resources": list(self.resources),
        }


def _identities(
    engine: str, tool: ValidatedWhisperTool | None, backend: AlignerBackend
) -> tuple[Identity, Identity]:
    aligner = backend.identity(backend.manifest)
    recognizer = (
        parakeet_identity(PARAKEET_TDT_0_6B_V2_INT8)
        if engine == CPU_ENGINE
        else whisper_identity(tool, WHISPER_LARGE_V3_TURBO_Q5_0)  # type: ignore[arg-type]
    )
    return recognizer, aligner


def plan_speech_analysis(
    selection: DeviceSelection,
    store: ModelStore,
    *,
    whisper_tool: ValidatedWhisperTool | None,
    aligner_backend: AlignerBackend | None = None,
) -> SpeechPlan:
    backend = aligner_backend or _default_aligner_backend()
    devices = (
        tuple(str(index) for index in range(whisper_tool.device_count))
        if whisper_tool is not None and whisper_tool.device_count
        else None
    )
    if isinstance(selection, GPU) and whisper_tool is None:
        raise DeviceUnavailable("Explicit GPU requires a validated whisper.cpp tool")
    chosen = resolve_engine(
        selection,
        validated_gpu_devices=devices,
        cpu_engine=CPU_ENGINE,
        gpu_engine=GPU_ENGINE,
    )
    manifests = (
        (PARAKEET_TDT_0_6B_V2_INT8, backend.manifest)
        if chosen.engine == CPU_ENGINE
        else (WHISPER_LARGE_V3_TURBO_Q5_0, backend.manifest)
    )
    for manifest in manifests:
        reason = store.check_active(manifest)
        if reason is not None:
            raise SetupBlocker(reason)
    recognizer_id, aligner_id = _identities(chosen.engine, whisper_tool, backend)

    # Signature construction uses the same pinned identities as the backends,
    # without resolving model files or constructing inference sessions.
    class IdentityStage:
        def __init__(self, identity: Identity) -> None:
            self.identity: Identity = identity

    signature = analysis_signature(
        cast(Recognizer, IdentityStage(recognizer_id)),
        cast(Aligner, IdentityStage(aligner_id)),
        NoOpGate(),
        limits=LIMITS_IDENTITY,
        audio_preparation=PREPARATION_IDENTITY,
    )
    resources = (
        ("cpu", "speech") if chosen.engine == CPU_ENGINE else ("cpu", "speech", "gpu")
    )
    return SpeechPlan(
        chosen.engine,
        chosen.device_id,
        tuple((model.model_id, model.revision) for model in manifests),
        whisper_tool.executable_sha256
        if chosen.engine != CPU_ENGINE and whisper_tool
        else None,
        signature,
        resources,
    )


def speech_capacities(capacities: Mapping[str, int]) -> dict[str, int]:
    return {
        "speech": 1,
        **({"gpu": 1} if "gpu" not in capacities else {}),
        **capacities,
    }


def build_speech_pipeline(
    plan: SpeechPlan,
    store: ModelStore,
    *,
    whisper_tool: ValidatedWhisperTool | None,
    scratch_dir: Path,
    threads: int,
    backend_factory: Callable[..., tuple[object, object]] | None = None,
    aligner_backend: AlignerBackend | None = None,
) -> SpeechPipeline:
    backend = aligner_backend or _default_aligner_backend()
    if (backend.manifest.model_id, backend.manifest.revision) not in plan.models:
        raise SetupBlocker("Selected aligner differs from the pinned plan")
    manifests = {
        manifest.model_id: manifest
        for manifest in (
            PARAKEET_TDT_0_6B_V2_INT8,
            backend.manifest,
            WHISPER_LARGE_V3_TURBO_Q5_0,
        )
    }
    models = {
        model_id: store.resolve_active(manifests[model_id])
        for model_id, _ in plan.models
    }
    if backend_factory is not None:
        recognizer, aligner = backend_factory(
            plan, models, whisper_tool, scratch_dir, threads
        )
    else:
        aligner = backend.build(models[backend.manifest.model_id], threads)
        if plan.engine == CPU_ENGINE:
            recognizer = ParakeetRecognizer(
                models[PARAKEET_TDT_0_6B_V2_INT8.model_id], threads=threads
            )
        else:
            if (
                whisper_tool is None
                or whisper_tool.executable_sha256 != plan.whisper_tool_sha256
            ):
                raise SetupBlocker(
                    "Validated whisper.cpp tool differs from the pinned plan"
                )
            assert plan.device_id is not None
            recognizer = WhisperCppRecognizer(
                whisper_tool,
                models[WHISPER_LARGE_V3_TURBO_Q5_0.model_id],
                int(plan.device_id),
                scratch_dir,
                threads,
            )
    pipeline = SpeechPipeline.create(recognizer, aligner, NoOpGate())  # type: ignore[arg-type]
    if pipeline.signature != plan.signature:
        raise SetupBlocker("Constructed speech pipeline does not match the pinned plan")
    return pipeline
