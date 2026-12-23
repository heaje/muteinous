"""Shared, weight-free backend identities used by planning and construction."""

from __future__ import annotations

from muteinous.core.speech.stages import Identity

from .manifest import ModelManifest
from .runtime import load_onnxruntime, load_sherpa_onnx


def parakeet_identity(manifest: ModelManifest) -> Identity:
    sherpa_onnx = load_sherpa_onnx()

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
    ort = load_onnxruntime()

    return {
        "engine": "onnxruntime",
        "version": ort.__version__,
        "model": manifest.model_id,
        "revision": manifest.revision,
        "precision": manifest.settings.precision,
    }
