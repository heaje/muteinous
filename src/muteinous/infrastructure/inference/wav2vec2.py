"""CPU ONNX wav2vec2 emissions and CTC word alignment."""

from __future__ import annotations

import json
import math
import re
import unicodedata
from typing import Any, cast

import numpy as np

from muteinous.core.audio.resample import ANALYSIS_RATE
from muteinous.core.speech.stages import (
    AnalysisCancelled,
    Cancelled,
    ClipAnalysisError,
    Samples,
)
from muteinous.models.speech import WordTiming

from .identities import wav2vec2_identity
from .models import ResolvedModel
from .runtime import load_onnxruntime


class PlacementError(RuntimeError):
    """The inference provider did not honor required execution placement."""


FRAME_STRIDE_SAMPLES = 320
RECEPTIVE_FIELD_SAMPLES = 400
# The wav2vec2 convolutional feature extractor has a 400-sample receptive field.
MAX_SINGLE_CALL_SAMPLES = 20 * ANALYSIS_RATE
WINDOW_CORE_SAMPLES = 19 * ANALYSIS_RATE
WINDOW_CONTEXT_SAMPLES = ANALYSIS_RATE
MIN_ALIGNMENT_SAMPLES = RECEPTIVE_FIELD_SAMPLES


def normalize_word(word: str) -> str | None:
    text = (
        unicodedata.normalize("NFKC", word)
        .casefold()
        .replace("’", "'")
        .replace("‘", "'")
    )
    text = "".join(" " if ch in "-‐‑‒–—―" else ch for ch in text).strip()
    while text and unicodedata.category(text[0]).startswith("P"):
        text = text[1:]
    while text and unicodedata.category(text[-1]).startswith("P"):
        text = text[:-1]
    if re.fullmatch(r"[0-9]+(?:,[0-9]{3})*", text):
        text = _spell_integer(int(text.replace(",", "")))
    if not re.fullmatch(r"[a-z]+(?:'[a-z]+)*(?: [a-z]+(?:'[a-z]+)*)*", text):
        return None
    return text


def _spell_integer(number: int) -> str:
    ones = (
        "zero",
        "one",
        "two",
        "three",
        "four",
        "five",
        "six",
        "seven",
        "eight",
        "nine",
        "ten",
        "eleven",
        "twelve",
        "thirteen",
        "fourteen",
        "fifteen",
        "sixteen",
        "seventeen",
        "eighteen",
        "nineteen",
    )
    tens = (
        "",
        "",
        "twenty",
        "thirty",
        "forty",
        "fifty",
        "sixty",
        "seventy",
        "eighty",
        "ninety",
    )
    if number < 20:
        return ones[number]
    if number < 100:
        return tens[number // 10] + (" " + ones[number % 10] if number % 10 else "")
    if number < 1000:
        return (
            ones[number // 100]
            + " hundred"
            + (" " + _spell_integer(number % 100) if number % 100 else "")
        )
    if number < 1_000_000:
        return (
            _spell_integer(number // 1000)
            + " thousand"
            + (" " + _spell_integer(number % 1000) if number % 1000 else "")
        )
    return str(number)


def forced_align(
    log_probs: np.ndarray,
    token_sequences: tuple[tuple[int, ...] | None, ...],
    blank_id: int,
    separator_id: int | None = None,
) -> tuple[tuple[int, int, float] | None, ...]:
    valid_indices = [
        i for i, tokens in enumerate(token_sequences) if tokens is not None and tokens
    ]
    if not valid_indices:
        return tuple(None for _ in token_sequences)
    states: list[int] = [blank_id]
    word_bounds: dict[int, tuple[int, int]] = {}
    for index in valid_indices:
        sequence = token_sequences[index]
        assert sequence is not None
        if separator_id is not None and word_bounds:
            states.extend((separator_id, blank_id))
        start = len(states)
        for token in sequence:
            states.extend((token, blank_id))
        word_bounds[index] = (start, len(states) - 2)
    time_count, _ = log_probs.shape
    if time_count == 0:
        return tuple(None for _ in token_sequences)
    score = np.full((time_count, len(states)), -np.inf)
    back = np.full((time_count, len(states)), -1, dtype=np.int32)
    score[0, 0] = log_probs[0, blank_id]
    if len(states) > 1:
        score[0, 1] = log_probs[0, states[1]]
    skip_allowed = np.zeros(len(states), dtype=bool)
    for s in range(2, len(states)):
        skip_allowed[s] = states[s] != blank_id and states[s] != states[s - 2]
    for t in range(1, time_count):
        candidates = np.full((3, len(states)), -np.inf)
        candidates[0] = score[t - 1]
        candidates[1, 1:] = score[t - 1, :-1]
        candidates[2, 2:] = np.where(skip_allowed[2:], score[t - 1, :-2], -np.inf)
        choice = np.argmax(candidates, axis=0)
        score[t] = candidates[choice, np.arange(len(states))] + log_probs[t, states]
        back[t] = np.arange(len(states), dtype=np.int32) - choice
    state = max((len(states) - 1, len(states) - 2), key=lambda s: score[-1, s])
    if not math.isfinite(float(score[-1, state])):
        return tuple(None for _ in token_sequences)
    path = [state]
    for t in range(time_count - 1, 0, -1):
        state = int(back[t, state])
        path.append(state)
    path.reverse()
    result: list[tuple[int, int, float] | None] = [None] * len(token_sequences)
    for index, (first, last) in word_bounds.items():
        frames = [
            i
            for i, s in enumerate(path)
            if first <= s <= last and states[s] != blank_id
        ]
        if not frames:
            result[index] = None
        else:
            result[index] = (
                frames[0],
                frames[-1] + 1,
                float(np.mean([log_probs[i, states[path[i]]] for i in frames])),
            )
    return tuple(result)


class Wav2Vec2Aligner:
    max_clip_seconds = 120.0

    def __init__(
        self, resolved: ResolvedModel, *, threads: int, session_factory: Any = None
    ) -> None:
        ort = load_onnxruntime()

        model_path = next(path for path in resolved.files if path.name == "model.onnx")
        vocab_path = next(path for path in resolved.files if path.name == "vocab.json")
        options = ort.SessionOptions()
        # Memory: #289; results unchanged.
        options.enable_cpu_mem_arena = False
        options.intra_op_num_threads = threads
        options.inter_op_num_threads = 1
        factory = session_factory or ort.InferenceSession
        self.session = factory(
            str(model_path), sess_options=options, providers=["CPUExecutionProvider"]
        )
        self.session.disable_fallback()
        if self.session.get_providers() != ["CPUExecutionProvider"]:
            raise PlacementError("wav2vec2 session is not CPU-only")
        vocab = json.loads(vocab_path.read_text(encoding="utf-8"))
        self.vocab = vocab
        self.token_ids = {
            key.casefold(): value
            for key, value in vocab.items()
            if len(key) == 1 and isinstance(value, int)
        }
        self.blank_id = vocab.get("<pad>", vocab.get("[PAD]"))
        if not isinstance(self.blank_id, int):
            raise ValueError("wav2vec2 vocabulary has no blank/pad id")
        self.input_name = self.session.get_inputs()[0].name
        self.identity = wav2vec2_identity(resolved.manifest)

    def _emissions(self, samples: Samples) -> np.ndarray:
        values = np.asarray(samples, dtype=np.float32)
        std = float(values.std())
        normalized = (values - float(values.mean())) / max(std, 1e-7)
        if len(values) <= MAX_SINGLE_CALL_SAMPLES:
            try:
                result: Any = self.session.run(
                    None, {self.input_name: normalized[None, :]}
                )
            except Exception as error:
                raise ClipAnalysisError(
                    "wav2vec2 inference failed for this clip"
                ) from error
            logits = np.asarray(result[0])[0]
        else:
            core_size, context = WINDOW_CORE_SAMPLES, WINDOW_CONTEXT_SAMPLES
            pieces: list[np.ndarray] = []
            for core_start in range(0, len(values), core_size):
                core_end = min(core_start + core_size, len(values))
                start, end = (
                    max(0, core_start - context),
                    min(len(values), core_end + context),
                )
                try:
                    output: Any = self.session.run(
                        None, {self.input_name: normalized[None, start:end]}
                    )
                except Exception as error:
                    raise ClipAnalysisError(
                        "wav2vec2 inference failed for this clip"
                    ) from error
                result = np.asarray(output[0])[0]
                first = (core_start - start) // FRAME_STRIDE_SAMPLES
                last = min(len(result), (core_end - start) // FRAME_STRIDE_SAMPLES)
                pieces.append(result[first:last])
            logits = np.concatenate(pieces, axis=0)
        maximum = logits.max(axis=-1, keepdims=True)
        return cast(
            np.ndarray,
            logits
            - maximum
            - np.log(np.exp(logits - maximum).sum(axis=-1, keepdims=True)),
        )

    def align(
        self, samples: Samples, words: tuple[str, ...], cancelled: Cancelled
    ) -> tuple[WordTiming, ...]:
        if cancelled():
            raise AnalysisCancelled("alignment cancelled")
        if len(samples) < MIN_ALIGNMENT_SAMPLES:
            return tuple(WordTiming(word) for word in words)
        emissions = self._emissions(samples)
        sequences: list[tuple[int, ...] | None] = []
        normalized: list[str | None] = []
        for word in words:
            value = normalize_word(word)
            normalized.append(value)
            ids = (
                None
                if value is None
                else tuple(
                    self.token_ids.get(char.casefold())
                    for char in value.replace(" ", "|")
                )
            )
            sequences.append(
                None
                if ids is None or any(not isinstance(i, int) for i in ids)
                else tuple(cast(int, i) for i in ids)
            )
        aligned = forced_align(
            emissions, tuple(sequences), self.blank_id, self.token_ids.get("|")
        )
        expected_frames = max(
            0, (len(samples) - RECEPTIVE_FIELD_SAMPLES) // FRAME_STRIDE_SAMPLES + 1
        )
        if abs(emissions.shape[0] - expected_frames) > 1:
            raise ClipAnalysisError("wav2vec2 frame stride is inconsistent")
        output = []
        for word, item in zip(words, aligned, strict=True):
            if item is None:
                output.append(WordTiming(word))
            else:
                start, end, score = item
                output.append(
                    WordTiming(
                        word,
                        float(start * FRAME_STRIDE_SAMPLES / ANALYSIS_RATE),
                        float(end * FRAME_STRIDE_SAMPLES / ANALYSIS_RATE),
                        float(score),
                    )
                )
        return tuple(output)
