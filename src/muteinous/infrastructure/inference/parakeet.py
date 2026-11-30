"""sherpa-onnx Parakeet CPU recognizer."""

from __future__ import annotations

from typing import Any

import numpy as np
import sherpa_onnx  # type: ignore[import-untyped]

from muteinous.core.speech.stages import (
    AnalysisCancelled,
    Cancelled,
    Recognition,
    Samples,
)

from .models import ResolvedModel


class ParakeetRecognizer:
    max_clip_seconds = 120.0

    def __init__(
        self, resolved: ResolvedModel, *, threads: int, recognizer_factory: Any = None
    ) -> None:
        paths = {path.name: path for path in resolved.files}
        factory = recognizer_factory or sherpa_onnx.OfflineRecognizer.from_transducer
        self.recognizer = factory(
            encoder=str(paths["encoder.int8.onnx"]),
            decoder=str(paths["decoder.int8.onnx"]),
            joiner=str(paths["joiner.int8.onnx"]),
            tokens=str(paths["tokens.txt"]),
            num_threads=threads,
            sample_rate=16000,
            feature_dim=80,
            decoding_method="greedy_search",
            model_type="nemo_transducer",
            provider="cpu",
        )
        self.identity = {
            "engine": "sherpa-onnx",
            "version": sherpa_onnx.__version__,
            "model": resolved.manifest.model_id,
            "revision": resolved.manifest.revision,
            "precision": "int8",
            "language": "en",
            "decoding": "greedy_search",
        }

    def recognize(self, samples: Samples, cancelled: Cancelled) -> Recognition:
        if cancelled():
            raise AnalysisCancelled("recognition cancelled")
        stream = self.recognizer.create_stream()
        stream.accept_waveform(16000, np.asarray(samples, dtype=np.float32))
        self.recognizer.decode_stream(stream)
        result = self.recognizer.get_result(stream)
        transcript = str(result.text).strip()
        return Recognition(transcript, tuple(transcript.split()))
