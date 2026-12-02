"""Shared, weight-free backend identities used by planning and construction."""

from __future__ import annotations

from typing import TYPE_CHECKING

from muteinous.core.speech.stages import Identity

from .manifest import ModelManifest

if TYPE_CHECKING:
    from .whisper_cpp import ValidatedWhisperTool


def parakeet_identity(manifest: ModelManifest) -> Identity:
    import sherpa_onnx  # type: ignore[import-untyped]

    return {
        "engine": "sherpa-onnx",
        "version": sherpa_onnx.__version__,
        "model": manifest.model_id,
        "revision": manifest.revision,
        "precision": "int8",
        "language": "en",
        "decoding": "greedy_search",
    }


def wav2vec2_identity(manifest: ModelManifest) -> Identity:
    import onnxruntime as ort  # type: ignore[import-untyped]

    return {
        "engine": "onnxruntime",
        "version": ort.__version__,
        "model": manifest.model_id,
        "revision": manifest.revision,
        "precision": manifest.settings.precision,
    }


def whisper_identity(tool: ValidatedWhisperTool, manifest: ModelManifest) -> Identity:
    return {
        "engine": "whisper.cpp-vulkan",
        "version": "1.9.6",
        "tool_sha256": tool.executable_sha256,
        "model": manifest.model_id,
        "revision": manifest.revision,
        "precision": "q5_0",
        "language": "en",
        "decoding": {"max_context": 0, "gpu": True},
    }
