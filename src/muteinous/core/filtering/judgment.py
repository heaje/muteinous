"""A valid decision is a probability-thresholded censor/keep answer.

A low-confidence best guess is still used and flagged. An unresolved outcome
has no censor value, while a setup blocker means the required judge is
unavailable or incompatible. Callers enforce language eligibility first.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol, TypeAlias

from muteinous.core.filtering.matching import (
    Matcher,
    Occurrence,
    native_text_occurrences,
    speech_occurrences,
    speech_text,
)
from muteinous.models.segment import SegmentKey
from muteinous.models.speech import SpeechAnalysisResult

JUDGE_INPUT_IDENTITY = "judge-input-1"
MAX_CONTEXT_CHARS = 400
MAX_NEIGHBOR_CHARS = 200
Cancelled: TypeAlias = Callable[[], bool]


class JudgeUnavailability(StrEnum):
    MISSING = "missing"
    DECLINED = "declined"
    CORRUPT = "corrupt"
    INCOMPATIBLE = "incompatible"


class JudgeSetupBlocker(Exception):
    def __init__(self, reason: JudgeUnavailability, detail: str = "") -> None:
        super().__init__(detail or reason.value)
        self.reason = reason


class JudgeInferenceError(Exception):
    """Inference failed or was unavailable for this request."""


class JudgmentCancelled(Exception):
    """Context judgment was cooperatively cancelled."""


@dataclass(frozen=True, slots=True)
class JudgeIdentity:
    """D180 signature inputs; answer rule and thresholds are model-specific."""

    model_id: str
    model_revision: str
    prompt_id: str
    prompt_version: str
    answer_rule: str
    decision_threshold: float
    low_confidence_below: float


@dataclass(frozen=True, slots=True)
class JudgeRequest:
    occurrence: Occurrence
    context: str
    target_start: int
    target_end: int
    categories: tuple[str, ...]
    speaker: str | None
    preceding: str | None
    following: str | None

    @property
    def marked_context(self) -> str:
        return (
            self.context[: self.target_start]
            + "[["
            + self.context[self.target_start : self.target_end]
            + "]]"
            + self.context[self.target_end :]
        )


class ContextJudge(Protocol):
    identity: JudgeIdentity

    def judge(self, request: JudgeRequest, cancelled: Cancelled) -> float:
        """Return probability in [0, 1] that the marked unit should be censored.

        Raise ``JudgeInferenceError`` for inference failures. A deferred model
        load can raise ``JudgeSetupBlocker``; it propagates from
        ``classify_occurrences`` without a partial result.
        """
        ...


class JudgeProvider(Protocol):
    def require_judge(self) -> ContextJudge:
        """Verify a compatible judge, even when no candidate exists.

        Verification need not load the model. No substitute or fallback is
        returned.
        """
        ...


@dataclass(frozen=True, slots=True)
class JudgeSegment:
    """Exact matched text and only trustworthy, caller-established metadata.

    ``text`` is the exact string the occurrences were matched in. Speaker is
    included only when trustworthy. The caller removes language-excluded
    occurrences. Preceding/following dialogue is included only when the caller
    reliably established the relationship; the core never infers it from order.
    """

    text: str
    occurrences: tuple[Occurrence, ...]
    speaker: str | None = None
    preceding: str | None = None
    following: str | None = None


def native_text_segment(
    matcher: Matcher,
    segment_key: SegmentKey,
    text: str,
    *,
    speaker: str | None = None,
    preceding: str | None = None,
    following: str | None = None,
) -> JudgeSegment:
    return JudgeSegment(
        text,
        native_text_occurrences(matcher, segment_key, text),
        speaker,
        preceding,
        following,
    )


def speech_segment(
    matcher: Matcher,
    result: SpeechAnalysisResult,
    *,
    speaker: str | None = None,
    preceding: str | None = None,
    following: str | None = None,
) -> JudgeSegment:
    text = speech_text(result)
    return JudgeSegment(
        text, speech_occurrences(matcher, result), speaker, preceding, following
    )


@dataclass(frozen=True, slots=True)
class Unconditional:
    """Deterministically censored occurrence, never sent to the judge."""


@dataclass(frozen=True, slots=True)
class ModelDecision:
    """Valid answer with chosen-answer probability, independent of alignment.

    Confidence can be below 0.5 when the decision threshold is not 0.5.
    """

    censor: bool
    confidence: float
    low_confidence: bool


@dataclass(frozen=True, slots=True)
class Unresolved:
    """Inference has no censor value and blocks preparation of this occurrence."""

    detail: str


Outcome: TypeAlias = Unconditional | ModelDecision | Unresolved


@dataclass(frozen=True, slots=True)
class ClassifiedOccurrence:
    occurrence: Occurrence
    outcome: Outcome
    request: JudgeRequest | None


@dataclass(frozen=True, slots=True)
class ClassificationResult:
    judge: JudgeIdentity
    occurrences: tuple[ClassifiedOccurrence, ...]
    input_identity: str = JUDGE_INPUT_IDENTITY

    @property
    def unresolved(self) -> tuple[ClassifiedOccurrence, ...]:
        return tuple(
            item for item in self.occurrences if isinstance(item.outcome, Unresolved)
        )


def _audio_target(text: str, start: int, end: int) -> tuple[int, int]:
    left = text.rfind(" ", 0, start) + 1
    right = text.find(" ", end)
    right = len(text) if right < 0 else right
    while left < start and not _letter_number_mark(text[left]):
        left += 1
    while right > end and not _letter_number_mark(text[right - 1]):
        right -= 1
    return min(left, start), max(right, end)


def _letter_number_mark(char: str) -> bool:
    return unicodedata.category(char)[0] in {"L", "N", "M"}


def _sentence_window(text: str, start: int, end: int) -> tuple[int, int]:
    boundaries = list(re.finditer(r"(?:[.!?…]+[\"'”’)\]}]*\s+|\n+)", text))
    left, right = 0, len(text)
    for boundary in boundaries:
        if boundary.end() <= start:
            left = boundary.end()
        if boundary.start() >= end:
            right = boundary.end()
            break
    return left, right


def _bounded_context(text: str, start: int, end: int) -> tuple[str, int, int]:
    left, right = _sentence_window(text, start, end)
    while left < right and text[left].isspace():
        left += 1
    while right > left and text[right - 1].isspace():
        right -= 1
    if right - left <= MAX_CONTEXT_CHARS:
        return text[left:right], start - left, end - left
    if end - start > MAX_CONTEXT_CHARS:
        left, right = start, end
    else:
        half = (MAX_CONTEXT_CHARS - (end - start)) // 2
        left = max(left, start - half)
        right = min(right, end + MAX_CONTEXT_CHARS - (end - start) - half)
        while left < start and left > 0 and not text[left - 1].isspace():
            left += 1
        while end < right < len(text) and not text[right].isspace():
            right -= 1
    return text[left:right], start - left, end - left


def _request(segment: JudgeSegment, occurrence: Occurrence) -> JudgeRequest:
    start = occurrence.match.target_start
    end = occurrence.match.target_end
    if occurrence.modality == "audio":
        start, end = _audio_target(segment.text, start, end)
    context, start, end = _bounded_context(segment.text, start, end)
    preceding = (
        None if segment.preceding is None else segment.preceding[-MAX_NEIGHBOR_CHARS:]
    )
    following = (
        None if segment.following is None else segment.following[:MAX_NEIGHBOR_CHARS]
    )
    return JudgeRequest(
        occurrence,
        context,
        start,
        end,
        occurrence.match.judge_categories,
        segment.speaker,
        preceding,
        following,
    )


def classify_occurrences(
    provider: JudgeProvider,
    segments: Iterable[JudgeSegment],
    cancelled: Cancelled = lambda: False,
    *,
    reuse: Callable[[JudgeIdentity, JudgeRequest], ModelDecision | None] = (
        lambda _identity, _request: None
    ),
) -> ClassificationResult:
    """Require judge first, propagate blockers, then classify in order.

    Check cancellation before each contextual inference; cancellation returns
    no partial classification result.
    """
    judge = provider.require_judge()
    classified = []
    for segment in segments:
        for occurrence in segment.occurrences:
            if not occurrence.match.contextual:
                classified.append(
                    ClassifiedOccurrence(occurrence, Unconditional(), None)
                )
                continue
            if cancelled():
                raise JudgmentCancelled()
            request = _request(segment, occurrence)
            reused = reuse(judge.identity, request)
            if reused is not None:
                outcome: Outcome = reused
            else:
                try:
                    probability = judge.judge(request, cancelled)
                except JudgeInferenceError as error:
                    outcome = Unresolved(str(error))
                else:
                    if not 0 <= probability <= 1:
                        outcome = Unresolved("judge returned an invalid probability")
                    else:
                        censor = probability >= judge.identity.decision_threshold
                        confidence = probability if censor else 1 - probability
                        outcome = ModelDecision(
                            censor,
                            confidence,
                            confidence < judge.identity.low_confidence_below,
                        )
            classified.append(ClassifiedOccurrence(occurrence, outcome, request))
    return ClassificationResult(judge.identity, tuple(classified))
