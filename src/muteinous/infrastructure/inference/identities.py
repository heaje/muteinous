"""Shared, weight-free backend identities used by planning and construction."""

from __future__ import annotations

from muteinous.core.speech.stages import Identity

from .manifest import ModelManifest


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
