"""Research-only NeMo Conformer CTC aligner backed by CPU ONNX Runtime."""

from __future__ import annotations

import math
import unicodedata
from pathlib import Path
from typing import Any, Literal

import numpy as np

from muteinous.core.speech.stages import (
    AnalysisCancelled,
    Cancelled,
    ClipAnalysisError,
    Identity,
    Samples,
)
from muteinous.models.speech import WordTiming

from .manifest import ModelManifest
from .models import ResolvedModel
from .runtime import load_onnxruntime
from .symbol_policy import is_spoken_symbol
from .wav2vec2 import PlacementError, forced_align, normalize_word

FEATURE_POLICY = "nemo-mel-per-feature-v2"
TOKENIZER_POLICY = "sp-unigram-nfkc-dummy-prefix-v1"
TIMING_POLICY = "ctc-40ms-left-edge-lost-symbols-160-samples-v1"
MIN_ALIGNMENT_SAMPLES = 160


def nemo_ctc_identity(
    manifest: ModelManifest, precision: Literal["fp32", "int8"]
) -> Identity:
    ort = load_onnxruntime()

    return {
        "engine": "onnxruntime",
        "version": ort.__version__,
        "model": manifest.model_id,
        "revision": manifest.revision,
        "precision": precision,
        "feature_policy": FEATURE_POLICY,
        "tokenizer_policy": TOKENIZER_POLICY,
        "timing_policy": TIMING_POLICY,
    }


def _mel_filterbank() -> np.ndarray:
    """Librosa-compatible Slaney filterbank for the pinned 16 kHz model."""
    sample_rate, n_fft, n_mels = 16000, 512, 80
    min_log_hz = 1000.0
    mel_break = 15.0
    log_step = math.log(6.4) / 27.0

    def hz_to_mel(hz: np.ndarray) -> np.ndarray:
        linear = hz * mel_break / min_log_hz
        logarithmic = (
            mel_break + np.log(np.maximum(hz, min_log_hz) / min_log_hz) / log_step
        )
        result: np.ndarray = np.where(hz < min_log_hz, linear, logarithmic)
        return result

    def mel_to_hz(mel: np.ndarray) -> np.ndarray:
        linear = mel * min_log_hz / mel_break
        logarithmic = min_log_hz * np.exp(log_step * (mel - mel_break))
        result: np.ndarray = np.where(mel < mel_break, linear, logarithmic)
        return result

    points = mel_to_hz(
        np.linspace(
            hz_to_mel(np.array([0.0]))[0], hz_to_mel(np.array([8000.0]))[0], n_mels + 2
        )
    )
    frequencies = np.linspace(0.0, sample_rate / 2, n_fft // 2 + 1)
    ramps = points[:, None] - frequencies[None, :]
    widths = np.diff(points)
    lower = -ramps[:-2] / widths[:-1, None]
    upper = ramps[2:] / widths[1:, None]
    weights = np.maximum(0.0, np.minimum(lower, upper))
    weights *= (2.0 / (points[2:] - points[:-2]))[:, None]
    result: np.ndarray = weights.astype(np.float32)
    return result


_MEL = _mel_filterbank()
_WINDOW = np.hanning(400).astype(np.float32)


def extract_features(samples: Samples) -> tuple[np.ndarray, int]:
    """Return NeMo [1, 80, frames] features and the valid feature-frame count."""
    values = np.asarray(samples, dtype=np.float32)
    if values.ndim != 1 or not np.isfinite(values).all():
        raise ValueError("audio must be a finite mono signal")
    if len(values) < MIN_ALIGNMENT_SAMPLES:
        return np.empty((1, 80, 0), dtype=np.float32), 0

    emphasized = np.empty_like(values)
    emphasized[0] = values[0]
    emphasized[1:] = values[1:] - np.float32(0.97) * values[:-1]
    padded = np.pad(emphasized, (256, 256), mode="reflect")
    frames = np.lib.stride_tricks.sliding_window_view(padded, 512)[::160]
    # NeMo's torch.hann_window(400, periodic=False) is centered in the 512 frame.
    windowed = frames[:, 56:456] * _WINDOW
    spectrum = np.fft.rfft(windowed, n=512, axis=1)
    power = np.square(np.abs(spectrum)).astype(np.float32)
    mel = _MEL @ power.T
    logged = np.log(mel + np.float32(2**-24))
    mean = logged.mean(axis=1, keepdims=True)
    std = logged.std(axis=1, ddof=1, keepdims=True)
    normalized = (logged - mean) / (std + np.float32(1e-5))
    return np.ascontiguousarray(normalized[None, :, :], dtype=np.float32), int(
        logged.shape[1]
    )


def _read_tokenizer(
    tokens_path: Path, vocab_path: Path
) -> tuple[dict[str, int], dict[str, float]]:
    ids: dict[str, int] = {}
    for expected, line in enumerate(
        tokens_path.read_text(encoding="utf-8").splitlines()
    ):
        piece, separator, raw_id = line.rpartition(" ")
        if not separator or int(raw_id) != expected:
            raise ValueError("tokens.txt IDs must match line order")
        ids[piece] = expected

    scores: dict[str, float] = {}
    for line in vocab_path.read_text(encoding="utf-8").splitlines():
        piece, separator, raw_score = line.rpartition("\t")
        if not separator:
            piece, separator, raw_score = line.rpartition(" ")
        if not separator:
            raise ValueError("invalid SentencePiece vocabulary row")
        scores[piece] = float(raw_score)
    return ids, scores


def _stripped_spoken_symbol(word: str) -> bool:
    text = unicodedata.normalize("NFKC", word)
    while text and unicodedata.category(text[0]).startswith(("P", "S")):
        if is_spoken_symbol(text[0]):
            return True
        text = text[1:]
    while text and unicodedata.category(text[-1]).startswith(("P", "S")):
        if is_spoken_symbol(text[-1]):
            return True
        text = text[:-1]
    return False


def _unigram_tokens(
    word: str, ids: dict[str, int], scores: dict[str, float]
) -> tuple[int, ...] | None:
    normalized = unicodedata.normalize("NFKC", word).lower()
    text = "▁" + normalized.replace(" ", "▁")
    best: list[tuple[float, tuple[int, ...]] | None] = [None] * (len(text) + 1)
    best[0] = (0.0, ())
    for start in range(len(text)):
        prior = best[start]
        if prior is None:
            continue
        for piece, score in scores.items():
            end = start + len(piece)
            if end <= len(text) and text.startswith(piece, start) and piece in ids:
                candidate = (prior[0] + score, prior[1] + (ids[piece],))
                current = best[end]
                if current is None or candidate[0] > current[0]:
                    best[end] = candidate
    result = best[-1]
    return None if result is None else result[1]


class NemoCtcAligner:
    """Unadmitted candidate; use only a separately verified research model.

    A 30-second cap is conservative for this full-attention encoder: local
    measurements rose from about 220 MiB peak RSS at 30 seconds to 385 MiB at
    60 seconds and 1.3 GiB at 120 seconds.
    """

    max_clip_seconds = 30.0
    blank_id = 1024
    frame_seconds = 0.04

    def __init__(
        self, resolved: ResolvedModel, *, threads: int, session_factory: Any = None
    ) -> None:
        ort = load_onnxruntime()

        files = {path.name: path for path in resolved.files}
        model_names = [
            name for name in ("model.onnx", "model.int8.onnx") if name in files
        ]
        if (
            len(model_names) != 1
            or "tokens.txt" not in files
            or "bpe.vocab" not in files
        ):
            raise ValueError(
                "NeMo model requires one ONNX precision and tokenizer files"
            )
        model_name = model_names[0]
        required = (files[model_name], files["tokens.txt"], files["bpe.vocab"])
        if any(not path.is_file() for path in required):
            raise ValueError("NeMo model or tokenizer file is missing")
        options = ort.SessionOptions()
        options.intra_op_num_threads = threads
        options.inter_op_num_threads = 1
        factory = session_factory or ort.InferenceSession
        self.session = factory(
            str(files[model_name]),
            sess_options=options,
            providers=["CPUExecutionProvider"],
        )
        if self.session.get_providers() != ["CPUExecutionProvider"]:
            raise PlacementError("NeMo CTC session is not CPU-only")
        self.input_names = tuple(item.name for item in self.session.get_inputs())
        try:
            self.ids, self.scores = _read_tokenizer(
                files["tokens.txt"], files["bpe.vocab"]
            )
        except (OSError, ValueError) as error:
            raise ValueError("NeMo tokenizer files are invalid") from error
        self.precision: Literal["fp32", "int8"] = (
            "fp32" if model_name == "model.onnx" else "int8"
        )
        self.identity = nemo_ctc_identity(resolved.manifest, self.precision)

    def align(
        self, samples: Samples, words: tuple[str, ...], cancelled: Cancelled
    ) -> tuple[WordTiming, ...]:
        if cancelled():
            raise AnalysisCancelled("alignment cancelled")
        if len(samples) < MIN_ALIGNMENT_SAMPLES:
            return tuple(WordTiming(word) for word in words)
        try:
            features, length = extract_features(samples)
            result = self.session.run(
                None,
                {
                    self.input_names[0]: features,
                    self.input_names[1]: np.asarray([length], dtype=np.int64),
                },
            )
            emissions = np.asarray(result[0])[0]
            if emissions.ndim != 2 or emissions.shape[1] != self.blank_id + 1:
                raise ValueError("unexpected CTC emissions shape")
            if not np.isfinite(emissions).all():
                raise ValueError("CTC emissions contain non-finite values")
        except Exception as error:
            raise ClipAnalysisError(
                "NeMo CTC inference failed for this clip"
            ) from error
        if cancelled():
            raise AnalysisCancelled("alignment cancelled")

        sequences: list[tuple[int, ...] | None] = []
        for word in words:
            normalized = normalize_word(word)
            if normalized is None or _stripped_spoken_symbol(word):
                sequences.append(None)
                continue
            sequences.append(_unigram_tokens(normalized, self.ids, self.scores))
        aligned = forced_align(emissions, tuple(sequences), self.blank_id)
        output: list[WordTiming] = []
        for word, item in zip(words, aligned, strict=True):
            if item is None:
                output.append(WordTiming(word))
            else:
                start, end, score = item
                # Output frame i is assigned its nominal left edge i*40 ms.
                # The model's subsampling phase has not been independently
                # calibrated, so no learned or speculative offset is applied.
                start_time = start * self.frame_seconds
                end_time = min(end * self.frame_seconds, len(samples) / 16000)
                if start_time >= end_time:
                    output.append(WordTiming(word))
                    continue
                output.append(
                    WordTiming(
                        word,
                        float(start_time),
                        float(end_time),
                        float(score),
                    )
                )
        return tuple(output)
