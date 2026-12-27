"""Research-only adapter for sherpa-onnx's English MFA forced aligner."""

from __future__ import annotations

import json
import unicodedata
from collections.abc import Callable
from pathlib import Path
from typing import Any

from muteinous.core.audio.resample import ANALYSIS_RATE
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
from .runtime import load_sherpa_onnx
from .symbol_policy import is_spoken_symbol


def mfa_identity(manifest: ModelManifest) -> Identity:
    sherpa_onnx = load_sherpa_onnx()

    return {
        "engine": "sherpa-onnx-mfa",
        "version": sherpa_onnx.__version__,
        "model": manifest.model_id,
        "revision": manifest.revision,
        "timing_policy": "word-tier-no-unknown-phone-v2",
    }


def _new_aligner(directory: Path) -> Any:
    sherpa_onnx = load_sherpa_onnx()

    config = sherpa_onnx.ForcedAlignerConfig()
    config.model_dir = str(directory)
    config.lexicon = str(directory / "lexicon.txt")
    return sherpa_onnx.ForcedAligner(config)


def _tokens(word: str) -> tuple[tuple[str, ...], bool]:
    # Pass whitespace-separated words with punctuation at their edges removed.
    # Preserve internal punctuation, and verify the provider's labels before
    # assigning any returned timing to the original recognition words.
    tokens = []
    lost_symbol = False
    for token in word.lower().split():
        while token and unicodedata.category(token[0]).startswith(("P", "S")):
            lost_symbol |= is_spoken_symbol(token[0])
            token = token[1:]
        while token and unicodedata.category(token[-1]).startswith(("P", "S")):
            lost_symbol |= is_spoken_symbol(token[-1])
            token = token[:-1]
        if token:
            tokens.append(token)
    return tuple(tokens), lost_symbol


class MfaAligner:
    """Unadmitted candidate; use only a separately verified research model.

    The duration cap is a research limit, not a qualified model capability.
    Each call uses its own stream; sharing the native aligner concurrently
    is not qualified.
    """

    max_clip_seconds = 120.0

    def __init__(
        self,
        resolved: ResolvedModel,
        *,
        aligner_factory: Callable[[Path], Any] = _new_aligner,
    ) -> None:
        metadata = json.loads(
            (resolved.directory / "meta.json").read_text(encoding="utf-8")
        )
        unknown = metadata.get("oov_phone")
        if not isinstance(unknown, str) or not unknown:
            raise ValueError("MFA metadata has an invalid unknown phone")
        phone_mapping = metadata.get("phone_mapping")
        if phone_mapping is not None and (
            not isinstance(phone_mapping, dict) or unknown not in phone_mapping
        ):
            raise ValueError("MFA unknown phone is absent from its phone mapping")
        self._unknown_phone = unknown
        self._aligner = aligner_factory(resolved.directory)
        self.identity = mfa_identity(resolved.manifest)

    def align(
        self, samples: Samples, words: tuple[str, ...], cancelled: Cancelled
    ) -> tuple[WordTiming, ...]:
        if cancelled():
            raise AnalysisCancelled("alignment cancelled")
        normalized = tuple(_tokens(word) for word in words)
        labels = tuple(token for group, _ in normalized for token in group)
        if not labels or not len(samples):
            return tuple(WordTiming(word) for word in words)
        try:
            stream = self._aligner.create_stream()
            stream.accept_waveform(ANALYSIS_RATE, samples)
            result = self._aligner.compute(stream, " ".join(labels))
        except Exception as error:
            raise ClipAnalysisError("MFA inference failed for this clip") from error
        if cancelled():
            raise AnalysisCancelled("alignment cancelled")

        try:
            return self._timings(
                result, words, normalized, labels, len(samples) / ANALYSIS_RATE
            )
        except (AttributeError, TypeError, ValueError) as error:
            raise ClipAnalysisError("MFA returned invalid word timing") from error

    def _timings(
        self,
        result: Any,
        words: tuple[str, ...],
        normalized: tuple[tuple[tuple[str, ...], bool], ...],
        labels: tuple[str, ...],
        duration: float,
    ) -> tuple[WordTiming, ...]:
        if not result.tiers:
            return tuple(WordTiming(word) for word in words)
        tiers = {tier.name: tier.intervals for tier in result.tiers}
        if "words" not in tiers or not tiers.get("phones"):
            raise ValueError("MFA result lacks required alignment tiers")
        intervals = tuple(item for item in tiers["words"] if item.text)
        if tuple(item.text for item in intervals) != labels:
            raise ValueError("MFA output labels differ from input words")

        # The provider maps unknown words to a generic phone and can return
        # seemingly valid word intervals for them. Those are not evidence of
        # the actual pronunciation: retain the word but withhold its timing.
        unknown_intervals = tuple(
            (float(item.start), float(item.end))
            for item in tiers["phones"]
            if item.text == self._unknown_phone
        )
        timings = []
        previous_start = 0.0
        for item in intervals:
            start, end = float(item.start), float(item.end)
            if not previous_start <= start < end <= duration:
                raise ValueError("MFA interval is outside the audio or unordered")
            previous_start = start
            timings.append((start, end))

        output = []
        offset = 0
        for word, (group, lost_symbol) in zip(words, normalized, strict=True):
            pieces = timings[offset : offset + len(group)]
            offset += len(group)
            # A stripped symbol may have been spoken (e.g. C++ as "C plus
            # plus"). A timing for the remaining token cannot cover that word.
            if not pieces or lost_symbol:
                output.append(WordTiming(word))
                continue
            start, end = pieces[0][0], pieces[-1][1]
            if any(
                unknown_start < end and unknown_end > start
                for unknown_start, unknown_end in unknown_intervals
            ):
                output.append(WordTiming(word))
            else:
                output.append(WordTiming(word, start, end))
        return tuple(output)
