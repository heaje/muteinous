"""Grounded, content-scoped filtering coverage counts."""

from collections import Counter
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, replace
from enum import Enum
from types import MappingProxyType
from typing import TypeVar

from muteinous.core.filtering.audio_edits import AudioPlan, AudioPlanStatus, BlockReason
from muteinous.core.filtering.effective import EffectiveConfiguration
from muteinous.core.filtering.judgment import (
    ClassifiedOccurrence,
    ModelDecision,
    Unconditional,
    Unresolved,
)
from muteinous.core.filtering.language.outcome import (
    LanguageAssessment,
    LanguageCoverage,
)
from muteinous.core.filtering.text_edits import TextEditPlan, TextPlanStatus
from muteinous.core.scan import ScanFailureKind, ScanResult
from muteinous.core.speech.analysis import SpeechAssessment, SpeechAssessmentKind
from muteinous.core.speech.results import SpeechScanResult, speech_coverage

E = TypeVar("E", bound=Enum)
_STALE_SENSITIVE_KINDS = frozenset(
    {
        SpeechAssessmentKind.SPEECH_RECOGNIZED,
        SpeechAssessmentKind.NO_SPEECH_RECOGNIZED,
        SpeechAssessmentKind.SILENT,
        SpeechAssessmentKind.GATE_SKIPPED,
        SpeechAssessmentKind.SKIPPED_UNSUPPORTED,
    }
)


@dataclass(frozen=True, slots=True)
class InspectionCoverage:
    inspected_segments: int
    failures: Mapping[ScanFailureKind, int]
    enumeration_failures: Mapping[ScanFailureKind, int]


@dataclass(frozen=True, slots=True)
class SpeechCoverage:
    assessments: Mapping[SpeechAssessmentKind, int]
    not_assessed: int
    language_unverified: int
    bounded_output: int


@dataclass(frozen=True, slots=True)
class ModalityClassification:
    matched: int
    unconditional: int
    decided: int
    low_confidence: int
    unresolved: int


@dataclass(frozen=True, slots=True)
class ClassificationCoverage:
    audio: ModalityClassification
    text: ModalityClassification


@dataclass(frozen=True, slots=True)
class AudioRequiredEdits:
    plans: Mapping[AudioPlanStatus, int]
    not_planned: int
    blocked_targets: Mapping[BlockReason, int]


@dataclass(frozen=True, slots=True)
class TextRequiredEdits:
    source_segments: int | None
    plans: Mapping[TextPlanStatus, int]
    not_planned: int | None
    language_excluded_targets: int


@dataclass(frozen=True, slots=True)
class RequiredEditsCoverage:
    audio: AudioRequiredEdits
    text: TextRequiredEdits


@dataclass(frozen=True, slots=True)
class UserExclusionCoverage:
    audio_enabled: bool
    text_enabled: bool
    audio_kept: int
    text_kept: int


@dataclass(frozen=True, slots=True)
class FilteringCoverage:
    inspection: InspectionCoverage
    speech: SpeechCoverage | None
    language: LanguageCoverage
    classification: ClassificationCoverage | None
    required_edits: RequiredEditsCoverage
    user_exclusion: UserExclusionCoverage


def _counts(enum_type: type[E], values: Iterable[E]) -> Mapping[E, int]:
    counter = Counter(values)
    return MappingProxyType({member: counter[member] for member in enum_type})


def _segment_ids(scan: ScanResult) -> set[str]:
    return {segment.id for segment in scan.segments}


def filtering_coverage(
    scan: ScanResult,
    *,
    config: EffectiveConfiguration,
    language: LanguageAssessment,
    speech: SpeechScanResult | None = None,
    model: Iterable[ClassifiedOccurrence] | None = None,
    effective: Iterable[ClassifiedOccurrence] | None = None,
    audio_plans: Iterable[AudioPlan] = (),
    text_plans: Iterable[TextEditPlan] = (),
    source_texts: Mapping[str, str] | None = None,
) -> FilteringCoverage:
    """Summarize only evidence supplied for this scan; never infer readiness."""
    ids = _segment_ids(scan)
    if (
        language.content_id != scan.content_id
        or {item.segment_id for item in language.outcomes} != ids
    ):
        raise ValueError("language assessment does not match scan")

    current_assessments: dict[str, SpeechAssessment] = {}
    if speech is not None:
        if speech.content_id != scan.content_id or speech.source_id != scan.source_id:
            raise ValueError("speech result does not match scan")
        audio_ids = set(scan.audio)
        for sid in audio_ids:
            assessment = speech.assessments.get(sid)
            if assessment is None:
                continue
            deps = scan.dependencies.get(sid, frozenset())
            if assessment.kind in _STALE_SENSITIVE_KINDS and (
                not deps
                or any(
                    asset not in scan.fingerprints
                    or speech.source_fingerprints.get(asset) != scan.fingerprints[asset]
                    for asset in deps
                )
            ):
                assessment = SpeechAssessment(SpeechAssessmentKind.STALE_SOURCE)
            current_assessments[sid] = assessment
        # Use the established speech summary logic over this scan's adjusted assessments.
        adjusted = replace(speech, assessments=current_assessments)
        raw_coverage = speech_coverage(scan, adjusted)
        speech_counts = _counts(
            SpeechAssessmentKind,
            (item.kind for item in current_assessments.values()),
        )
        speech_summary = SpeechCoverage(
            speech_counts,
            len(audio_ids) - len(current_assessments),
            raw_coverage.get("language-unverified", 0),
            sum(item.bounded_output for item in current_assessments.values()),
        )
    else:
        speech_summary = None

    model_items = None if model is None else tuple(model)
    effective_items = model_items if effective is None else tuple(effective)
    if effective is not None and model_items is None:
        raise ValueError("effective occurrences require model occurrences")
    if model_items is not None and effective_items is not None:
        if len(model_items) != len(effective_items) or any(
            left.occurrence != right.occurrence
            for left, right in zip(model_items, effective_items, strict=True)
        ):
            raise ValueError("effective occurrences do not match model occurrences")
    for item in (model_items or ()) + (effective_items or ()):
        key = item.occurrence.segment_key
        if key.content_id != scan.content_id or key.segment_id not in ids:
            raise ValueError("occurrence does not match scan")
        if item.occurrence.modality == "audio" and (
            speech_summary is None
            or key.segment_id not in current_assessments
            or current_assessments[key.segment_id].kind
            not in {
                SpeechAssessmentKind.SPEECH_RECOGNIZED,
                SpeechAssessmentKind.NO_SPEECH_RECOGNIZED,
            }
        ):
            raise ValueError("audio occurrence lacks current speech analysis")

    classification = None
    if model_items is not None:

        def modality_count(name: str) -> ModalityClassification:
            items = tuple(
                item for item in model_items if item.occurrence.modality == name
            )
            decisions = tuple(
                item for item in items if isinstance(item.outcome, ModelDecision)
            )
            return ModalityClassification(
                len(items),
                sum(isinstance(item.outcome, Unconditional) for item in items),
                len(decisions),
                sum(
                    item.outcome.low_confidence
                    for item in decisions
                    if isinstance(item.outcome, ModelDecision)
                ),
                sum(isinstance(item.outcome, Unresolved) for item in items),
            )

        classification = ClassificationCoverage(
            modality_count("audio"), modality_count("text")
        )

    audio_plan_items = tuple(audio_plans)
    text_plan_items = tuple(text_plans)
    for plans in (audio_plan_items, text_plan_items):
        plan_ids = [item.segment_key.segment_id for item in plans]
        if len(plan_ids) != len(set(plan_ids)):
            raise ValueError("duplicate plan for segment")
        if any(
            item.segment_key.content_id != scan.content_id
            or item.segment_key.segment_id not in ids
            for item in plans
        ):
            raise ValueError("plan does not match scan")
    if source_texts is not None and any(sid not in ids for sid in source_texts):
        raise ValueError("source text does not match scan")
    if any(
        (model_items is None and plan.status != AudioPlanStatus.DISABLED)
        for plan in audio_plan_items
    ) or any(
        model_items is None and plan.status != TextPlanStatus.DISABLED
        for plan in text_plan_items
    ):
        raise ValueError("plans require completed classification")
    if source_texts is not None and any(
        item.segment_key.segment_id not in source_texts for item in text_plan_items
    ):
        raise ValueError("text plan lacks source text")
    if any(
        speech_summary is None
        or plan.segment_key.segment_id not in current_assessments
        or current_assessments[plan.segment_key.segment_id].kind
        not in {
            SpeechAssessmentKind.SPEECH_RECOGNIZED,
            SpeechAssessmentKind.NO_SPEECH_RECOGNIZED,
        }
        for plan in audio_plan_items
    ):
        raise ValueError("audio plan lacks current speech analysis")
    audio_plan_ids = {item.segment_key.segment_id for item in audio_plan_items}
    text_plan_ids = {item.segment_key.segment_id for item in text_plan_items}
    audio_coverage = AudioRequiredEdits(
        _counts(AudioPlanStatus, (item.status for item in audio_plan_items)),
        len(scan.audio) - len(audio_plan_ids),
        _counts(
            BlockReason,
            (target.reason for plan in audio_plan_items for target in plan.blocked),
        ),
    )
    text_coverage = TextRequiredEdits(
        None if source_texts is None else len(source_texts),
        _counts(TextPlanStatus, (item.status for item in text_plan_items)),
        None if source_texts is None else len(set(source_texts) - text_plan_ids),
        sum(len(item.language_excluded) for item in text_plan_items),
    )

    def kept(name: str) -> int:
        return sum(
            model_item.occurrence.modality == name
            and effective_item.occurrence.modality == name
            and isinstance(effective_item.outcome, ModelDecision)
            and not effective_item.outcome.censor
            and (
                isinstance(model_item.outcome, Unresolved)
                or (
                    isinstance(model_item.outcome, ModelDecision)
                    and model_item.outcome.censor
                )
            )
            for model_item, effective_item in zip(
                model_items or (), effective_items or (), strict=True
            )
        )

    return FilteringCoverage(
        InspectionCoverage(
            len(scan.segments),
            _counts(ScanFailureKind, (item.kind for item in scan.failures.values())),
            _counts(
                ScanFailureKind,
                (item.kind for item in scan.enumeration_failures.values()),
            ),
        ),
        speech_summary,
        language.coverage,
        classification,
        RequiredEditsCoverage(audio_coverage, text_coverage),
        UserExclusionCoverage(
            config.audio_enabled, config.text_enabled, kept("audio"), kept("text")
        ),
    )
