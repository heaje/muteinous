"""Plan safe, segment-local audio censorship edits."""

from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass
from enum import StrEnum
from typing import assert_never, cast

from muteinous.core.audio.pcm import (
    CensorSpan,
    Curve,
    PCMFormat,
    beep_renderable,
    beep_spans,
    censor_spans,
    reverse_spans,
)
from muteinous.core.filtering.effective import EffectiveConfiguration
from muteinous.core.filtering.judgment import (
    ClassifiedOccurrence,
    ModelDecision,
    Unresolved,
)
from muteinous.core.filtering.language import (
    EditGuard,
    Eligibility,
    LanguageVerdict,
    SegmentLanguageOutcome,
    TargetDisposition,
)
from muteinous.core.filtering.matching import Occurrence, speech_word_indices
from muteinous.core.filtering.settings import (
    PROVISIONAL_BEEP_HZ,
    PROVISIONAL_BEEP_LEVEL,
    AudioStyle,
)
from muteinous.models.segment import SegmentKey
from muteinous.models.speech import SpeechAnalysisResult

TAIL_EXTRA_SECONDS = 0.060
NEXT_WORD_GUARD_SECONDS = 0.040


class AudioPlanStatus(StrEnum):
    DISABLED = "disabled"
    NO_EDIT = "no-edit"
    READY = "ready"
    BLOCKED = "blocked"
    SKIPPED_INCOMPLETE_ISOLATION = "skipped-incomplete-isolation"
    RATE_TOO_LOW_FOR_BEEP = "rate-too-low-for-beep"


class BlockReason(StrEnum):
    UNALIGNED = "unaligned"
    JUDGMENT_UNRESOLVED = "judgment-unresolved"


@dataclass(frozen=True, slots=True)
class BlockedTarget:
    occurrence: Occurrence
    reason: BlockReason


@dataclass(frozen=True, slots=True)
class AudioInstruction:
    segment_key: SegmentKey
    style: AudioStyle
    fade: float
    curve: str
    cuts: tuple[CensorSpan, ...]


@dataclass(frozen=True, slots=True)
class AudioPlan:
    segment_key: SegmentKey
    status: AudioPlanStatus
    instruction: AudioInstruction | None
    blocked: tuple[BlockedTarget, ...]


@dataclass
class _Target:
    occurrence: Occurrence
    indices: frozenset[int]
    start: float
    end: float
    last_index: int


def _join_targets(targets: list[_Target]) -> list[_Target]:
    joined: list[_Target] = []
    for target in sorted(
        targets, key=lambda item: (item.start, item.end, item.last_index)
    ):
        index = 0
        while index < len(joined):
            current = joined[index]
            if target.indices.isdisjoint(current.indices) and not (
                target.start < current.end and current.start < target.end
            ):
                index += 1
                continue
            target = _Target(
                target.occurrence,
                target.indices | current.indices,
                min(target.start, current.start),
                max(target.end, current.end),
                max(target.last_index, current.last_index),
            )
            joined.pop(index)
            index = 0
        joined.append(target)
    return sorted(joined, key=lambda item: (item.start, item.end))


def _merge_spans(spans: list[CensorSpan]) -> tuple[CensorSpan, ...]:
    result: list[CensorSpan] = []
    for span in sorted(spans, key=lambda item: (item.start, item.end)):
        if result and span.start <= result[-1].end:
            old = result.pop()
            result.append(
                CensorSpan(
                    min(old.start, span.start),
                    min(old.word_start, span.word_start),
                    max(old.word_end, span.word_end),
                    max(old.end, span.end),
                )
            )
        else:
            result.append(span)
    return tuple(result)


def plan_audio_edits(
    result: SpeechAnalysisResult,
    classified: Iterable[ClassifiedOccurrence],
    *,
    config: EffectiveConfiguration,
    pcm: PCMFormat,
    language: SegmentLanguageOutcome,
) -> AudioPlan:
    """Create an atomic audio-edit plan for one analyzed segment."""
    key = result.segment_key

    def plan(
        status: AudioPlanStatus, blocked: tuple[BlockedTarget, ...] = ()
    ) -> AudioPlan:
        return AudioPlan(key, status, None, blocked)

    if not config.audio_enabled:
        return plan(AudioPlanStatus.DISABLED)
    if language.verdict == LanguageVerdict.UNSUPPORTED:
        return plan(AudioPlanStatus.NO_EDIT)

    blocked: list[BlockedTarget] = []
    targets: list[_Target] = []
    for classified_item in classified:
        occurrence = classified_item.occurrence
        outcome = classified_item.outcome
        if isinstance(outcome, ModelDecision) and not outcome.censor:
            continue
        indices = speech_word_indices(result, occurrence.match)
        words = tuple(result.words[index] for index in indices)
        aligned = bool(words) and all(
            word.start is not None and word.end is not None for word in words
        )
        if aligned:
            start = min(word.start for word in words if word.start is not None)
            end = max(word.end for word in words if word.end is not None)
            if (
                language.classify_audio_target(start, end, EditGuard())
                == TargetDisposition.LANGUAGE_EXCLUDED
            ):
                continue
        if isinstance(outcome, Unresolved):
            blocked.append(BlockedTarget(occurrence, BlockReason.JUDGMENT_UNRESOLVED))
        elif not aligned:
            blocked.append(BlockedTarget(occurrence, BlockReason.UNALIGNED))
        else:
            targets.append(
                _Target(occurrence, frozenset(indices), start, end, max(indices))
            )

    joined = _join_targets(targets)
    before = config.audio.before_seconds
    fade = config.audio.fade_seconds
    duration = pcm.frames / pcm.rate
    spans: list[CensorSpan] = []
    isolation_failed = False
    for target in joined:
        next_index = target.last_index + 1
        if next_index >= len(result.words):
            tail = config.audio.after_seconds + TAIL_EXTRA_SECONDS
        else:
            next_word = result.words[next_index]
            if next_word.start is None or next_word.start <= target.end:
                tail = config.audio.after_seconds
            else:
                tail = max(
                    0.0,
                    min(
                        config.audio.after_seconds + TAIL_EXTRA_SECONDS,
                        next_word.start - NEXT_WORD_GUARD_SECONDS - target.end,
                    ),
                )
        if (
            language.classify_audio_target(
                target.start,
                target.end,
                EditGuard(before=before, after=tail, fade=fade),
            )
            != TargetDisposition.PERMITTED
        ):
            isolation_failed = True
        spans.append(
            CensorSpan(
                max(0.0, target.start - before),
                target.start,
                target.end,
                min(duration, target.end + tail),
            )
        )
    cuts = _merge_spans(spans)
    blocked_tuple = tuple(blocked)
    if language.audio == Eligibility.SKIPPED and (joined or blocked_tuple):
        return plan(AudioPlanStatus.SKIPPED_INCOMPLETE_ISOLATION, blocked_tuple)
    if blocked_tuple:
        return plan(AudioPlanStatus.BLOCKED, blocked_tuple)
    if isolation_failed:
        return plan(AudioPlanStatus.SKIPPED_INCOMPLETE_ISOLATION)
    if not cuts:
        return plan(AudioPlanStatus.NO_EDIT)
    if config.audio.style is AudioStyle.BEEP and not beep_renderable(
        pcm, PROVISIONAL_BEEP_HZ
    ):
        return plan(AudioPlanStatus.RATE_TOO_LOW_FOR_BEEP)
    return AudioPlan(
        key,
        AudioPlanStatus.READY,
        AudioInstruction(key, config.audio.style, fade, config.audio.curve, cuts),
        (),
    )


def render_audio_instruction(
    info: PCMFormat,
    blocks: Iterable[bytes],
    instruction: AudioInstruction,
    *,
    read_frames: Callable[[int, int], bytes],
) -> Iterator[bytes]:
    match instruction.style:
        case AudioStyle.SILENCE:
            return censor_spans(
                info,
                blocks,
                instruction.cuts,
                fade=instruction.fade,
                curve=cast(Curve, instruction.curve),
            )
        case AudioStyle.BEEP:
            return beep_spans(
                info,
                blocks,
                instruction.cuts,
                frequency=PROVISIONAL_BEEP_HZ,
                level=PROVISIONAL_BEEP_LEVEL,
                fade=instruction.fade,
                curve=cast(Curve, instruction.curve),
            )
        case AudioStyle.REVERSED:
            return reverse_spans(
                info,
                blocks,
                instruction.cuts,
                read_frames=read_frames,
                fade=instruction.fade,
                curve=cast(Curve, instruction.curve),
            )
        case _ as unreachable:
            assert_never(unreachable)
