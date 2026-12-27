"""sherpa-onnx Parakeet CPU recognizer."""

from __future__ import annotations

from typing import Any

import numpy as np

from muteinous.core.audio.resample import ANALYSIS_RATE
from muteinous.core.speech.stages import (
    AnalysisCancelled,
    Cancelled,
    ClipAnalysisError,
    Recognition,
    Samples,
)

from .identities import parakeet_identity
from .models import ResolvedModel
from .runtime import load_sherpa_onnx


class ParakeetRecognizer:
    max_clip_seconds = 120.0

    def __init__(
        self, resolved: ResolvedModel, *, threads: int, recognizer_factory: Any = None
    ) -> None:
        sherpa_onnx = load_sherpa_onnx()
        paths = {path.name: path for path in resolved.files}
        factory = recognizer_factory or sherpa_onnx.OfflineRecognizer.from_transducer
        self.recognizer = factory(
            encoder=str(paths["encoder.int8.onnx"]),
            decoder=str(paths["decoder.int8.onnx"]),
            joiner=str(paths["joiner.int8.onnx"]),
            tokens=str(paths["tokens.txt"]),
            num_threads=threads,
            sample_rate=ANALYSIS_RATE,
            feature_dim=80,
            decoding_method="greedy_search",
            model_type="nemo_transducer",
            provider="cpu",
        )
        self.identity = parakeet_identity(resolved.manifest)

    def recognize(self, samples: Samples, cancelled: Cancelled) -> Recognition:
        if cancelled():
            raise AnalysisCancelled("recognition cancelled")
        try:
            stream = self.recognizer.create_stream()
            stream.accept_waveform(ANALYSIS_RATE, np.asarray(samples, dtype=np.float32))
            self.recognizer.decode_stream(stream)
            transcript = str(stream.result.text).strip()
        except Exception as error:
            raise ClipAnalysisError(
                "Parakeet inference failed for this clip"
            ) from error
        return Recognition(transcript, tuple(transcript.split()))
