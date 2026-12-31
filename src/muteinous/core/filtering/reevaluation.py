"""Edit-outcome identity and inference-free filtering recalculation."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from enum import StrEnum
from types import MappingProxyType

from muteinous.core.filtering.audio_edits import AudioPlan, AudioPlanStatus
from muteinous.core.filtering.effective import EffectiveConfiguration
from muteinous.core.filtering.judgment import (
    Cancelled,
    ClassifiedOccurrence,
    JudgeIdentity,
    JudgeInferenceError,
    JudgeRequest,
    JudgeSegment,
    Unresolved,
)
from muteinous.core.filtering.language import (
    LanguageAssessment,
    effective_language_fingerprint,
)
from muteinous.core.filtering.language.rules import language_rules_signature
from muteinous.core.filtering.matching import Occurrence
from muteinous.core.filtering.overrides import (
    ContextualOverride,
    OverrideApplication,
    apply_overrides,
)
from muteinous.core.filtering.results import (
    FilteringEvaluation,
    FilteringResult,
    evaluate_filtering,
)
from muteinous.core.filtering.settings import (
    PROVISIONAL_BEEP_HZ,
    PROVISIONAL_BEEP_LEVEL,
    AudioStyle,
)
from muteinous.core.filtering.text_edits import TextEditPlan, TextPlanStatus
from muteinous.models.source import SourceAssetId, SourceFingerprint


@dataclass(frozen=True, slots=True)
class EditBasis:
    content_id: str
    audio_settings: str | None
    language_rules: str
    language_outcome: str
    edits: str | None
    sources: Mapping[SourceAssetId, SourceFingerprint]

    def __post_init__(self) -> None:
        object.__setattr__(self, "sources", MappingProxyType(dict(self.sources)))


def edit_basis(
    config: EffectiveConfiguration,
    assessment: LanguageAssessment,
    sources: Mapping[SourceAssetId, SourceFingerprint],
    *,
    audio: Iterable[AudioPlan] = (),
    text: Iterable[TextEditPlan] = (),
    unevaluated: Iterable[str] = (),
) -> EditBasis:
    audio_plans, text_plans = tuple(audio), tuple(text)
    audio_skipped = {
        plan.segment_key.segment_id
        for plan in audio_plans
        if plan.status == AudioPlanStatus.SKIPPED_INCOMPLETE_ISOLATION
    }
    text_skipped = {
        plan.segment_key.segment_id
        for plan in text_plans
        if plan.status == TextPlanStatus.NOT_ISOLATED
    }
    incomplete = set(unevaluated)
    incomplete.update(
        plan.segment_key.segment_id
        for plan in audio_plans
        if plan.status
        in {AudioPlanStatus.BLOCKED, AudioPlanStatus.RATE_TOO_LOW_FOR_BEEP}
    )
    incomplete.update(
        plan.segment_key.segment_id
        for plan in text_plans
        if plan.status in {TextPlanStatus.UNRESOLVED, TextPlanStatus.UNMASKABLE}
    )
    records: dict[str, dict[str, object]] = {}
    for plan in audio_plans:
        sid = plan.segment_key.segment_id
        if plan.instruction is None:
            continue
        instruction = plan.instruction
        record = records.setdefault(sid, {})
        audio_record: dict[str, object] = {
            "style": instruction.style.value,
            "fade": float(instruction.fade),
            "curve": instruction.curve,
            "cuts": [
                [
                    float(cut.start),
                    float(cut.word_start),
                    float(cut.word_end),
                    float(cut.end),
                ]
                for cut in instruction.cuts
            ],
        }
        if instruction.style is AudioStyle.BEEP:
            audio_record["tone"] = [PROVISIONAL_BEEP_HZ, PROVISIONAL_BEEP_LEVEL]
        record["audio"] = audio_record
    for text_plan in text_plans:
        sid = text_plan.segment_key.segment_id
        if not text_plan.edits:
            continue
        records.setdefault(sid, {})["text"] = [
            [edit.start, edit.end, edit.replacement] for edit in text_plan.edits
        ]
    edits = None
    if not incomplete:
        value = {
            "schema": 1,
            "content_id": assessment.content_id,
            "segments": [{"id": sid, **records[sid]} for sid in sorted(records)],
        }
        raw = json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)
        edits = hashlib.sha256(raw.encode("utf-8")).hexdigest()
    return EditBasis(
        assessment.content_id,
        config.audio_fingerprint if config.audio_enabled else None,
        assessment.rules_signature.sha256,
        effective_language_fingerprint(assessment, audio_skipped, text_skipped).sha256,
        edits,
        sources,
    )


class StaleReason(StrEnum):
    SOURCE = "source"
    AUDIO_SETTINGS = "audio-settings"
    LANGUAGE = "language"
    EDITS_CHANGED = "edits-changed"
    EDITS_UNKNOWN = "edits-unknown"


def stale_reasons(recorded: EditBasis, current: EditBasis) -> tuple[StaleReason, ...]:
    reasons = []
    if any(
        current.sources.get(key) != value for key, value in recorded.sources.items()
    ):
        reasons.append(StaleReason.SOURCE)
    if recorded.audio_settings != current.audio_settings:
        reasons.append(StaleReason.AUDIO_SETTINGS)
    if recorded.language_outcome != current.language_outcome:
        reasons.append(StaleReason.LANGUAGE)
    if recorded.edits is None or current.edits is None:
        reasons.append(StaleReason.EDITS_UNKNOWN)
    elif recorded.edits != current.edits:
        reasons.append(StaleReason.EDITS_CHANGED)
    return tuple(reasons)


def language_reassessment_needed(recorded: EditBasis) -> bool:
    return recorded.language_rules != language_rules_signature().sha256


@dataclass(frozen=True, slots=True)
class Recalculation:
    applied: OverrideApplication
    evaluation: FilteringEvaluation

    @property
    def classified(self) -> tuple[ClassifiedOccurrence, ...]:
        return self.applied.classified

    @property
    def pending(self) -> tuple[Occurrence, ...]:
        return tuple(
            item.effective.occurrence
            for item in self.applied.occurrences
            if isinstance(item.effective.outcome, Unresolved)
        )


class _PendingJudge:
    def __init__(self, identity: JudgeIdentity) -> None:
        self.identity = identity

    def judge(self, request: JudgeRequest, cancelled: Cancelled) -> float:
        raise JudgeInferenceError("Pending reevaluation")


class _PendingProvider:
    def __init__(self, identity: JudgeIdentity) -> None:
        self.judge = _PendingJudge(identity)

    def require_judge(self) -> _PendingJudge:
        return self.judge


def recalculate_filtering(
    identity: JudgeIdentity,
    config: EffectiveConfiguration,
    content_id: str,
    segments: Iterable[JudgeSegment],
    sources: Mapping[str, Mapping[SourceAssetId, SourceFingerprint]],
    *,
    previous: FilteringResult | None = None,
    overrides: Iterable[ContextualOverride] = (),
) -> Recalculation:
    evaluation = evaluate_filtering(
        _PendingProvider(identity),
        config,
        content_id,
        segments,
        sources,
        previous=previous,
    )
    return Recalculation(apply_overrides(evaluation, overrides), evaluation)
