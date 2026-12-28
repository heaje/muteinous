"""Source- and judge-input-bound user choices for contextual occurrences."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

from muteinous.core.filtering.judgment import (
    ClassifiedOccurrence,
    ModelDecision,
)
from muteinous.core.filtering.results import (
    FilteringEvaluation,
    FilteringResult,
    SavedOccurrence,
)
from muteinous.models.source import SourceAssetId, SourceFingerprint


@dataclass(frozen=True, slots=True)
class OccurrenceBinding:
    content_id: str
    segment_id: str
    input_sha256: str
    sources: tuple[tuple[SourceAssetId, SourceFingerprint], ...]


@dataclass(frozen=True, slots=True)
class ContextualOverride:
    binding: OccurrenceBinding
    censor: bool
    original: ModelDecision
    modality: str
    entry_id: str
    variant_id: str
    target_start: int
    target_end: int


def _binding(result: FilteringResult, occurrence: SavedOccurrence) -> OccurrenceBinding:
    if occurrence.input_sha256 is None:
        raise ValueError("Occurrence has no contextual judge input.")
    sources = result.sources[occurrence.segment_id]
    return OccurrenceBinding(
        result.content_id,
        occurrence.segment_id,
        occurrence.input_sha256,
        tuple(sorted(sources.items(), key=lambda item: str(item[0]))),
    )


def contextual_override(
    result: FilteringResult, occurrence: SavedOccurrence, *, censor: bool
) -> ContextualOverride:
    """Create a choice only from a valid model decision."""
    if not isinstance(occurrence.outcome, ModelDecision):
        raise ValueError("Only a valid contextual model decision can be overridden.")
    if not isinstance(censor, bool):
        raise ValueError("Censor choice must be boolean.")
    return ContextualOverride(
        _binding(result, occurrence),
        censor,
        occurrence.outcome,
        occurrence.modality,
        occurrence.entry_id,
        occurrence.variant_id,
        occurrence.target_start,
        occurrence.target_end,
    )


@dataclass(frozen=True, slots=True)
class EffectiveOccurrence:
    saved: SavedOccurrence
    original: ClassifiedOccurrence
    effective: ClassifiedOccurrence
    override: ContextualOverride | None


@dataclass(frozen=True, slots=True)
class OverrideApplication:
    occurrences: tuple[EffectiveOccurrence, ...]
    inactive: tuple[ContextualOverride, ...]

    @property
    def classified(self) -> tuple[ClassifiedOccurrence, ...]:
        return tuple(item.effective for item in self.occurrences)


def apply_overrides(
    evaluation: FilteringEvaluation, overrides: Iterable[ContextualOverride]
) -> OverrideApplication:
    """Apply choices while keeping confidence as a description of model output."""
    records = tuple(overrides)
    by_binding = {item.binding: item for item in records}
    matched: set[OccurrenceBinding] = set()
    effective: list[EffectiveOccurrence] = []
    for saved, original in zip(
        evaluation.result.occurrences,
        evaluation.classification.occurrences,
        strict=True,
    ):
        binding = (
            _binding(evaluation.result, saved)
            if saved.input_sha256 is not None
            else None
        )
        found = by_binding.get(binding) if binding is not None else None
        if found is not None:
            matched.add(found.binding)
            outcome = ModelDecision(
                found.censor, found.original.confidence, found.original.low_confidence
            )
            current = ClassifiedOccurrence(
                original.occurrence, outcome, original.request
            )
        else:
            current = original
        effective.append(EffectiveOccurrence(saved, original, current, found))
    inactive = tuple(
        item
        for item in records
        if item.binding.content_id == evaluation.result.content_id
        and item.binding not in matched
    )
    return OverrideApplication(tuple(effective), inactive)
