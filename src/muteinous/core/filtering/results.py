"""Content-scoped filtering outcomes and conservative classification reuse."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable, Mapping
from dataclasses import asdict, dataclass
from types import MappingProxyType

from muteinous.core.filtering.effective import EffectiveConfiguration
from muteinous.core.filtering.judgment import (
    JUDGE_INPUT_IDENTITY,
    Cancelled,
    ClassificationResult,
    JudgeIdentity,
    JudgeProvider,
    JudgeRequest,
    JudgeSegment,
    ModelDecision,
    Outcome,
    Unresolved,
    classify_occurrences,
)
from muteinous.core.filtering.matching import MATCH_RULES_IDENTITY
from muteinous.models.source import SourceAssetId, SourceFingerprint

_SIGNATURE_SCHEMA = 1


@dataclass(frozen=True, slots=True)
class FilteringSignature:
    """Canonical filtering identity and its SHA-256 digest."""

    canonical_json: str
    sha256: str


def signature_judge(signature: FilteringSignature) -> JudgeIdentity:
    """Return the judge identity recorded in a filtering signature."""
    return JudgeIdentity(**json.loads(signature.canonical_json)["judge"])


def filtering_signature(
    judge: JudgeIdentity, config: EffectiveConfiguration
) -> FilteringSignature:
    """Build the classification identity, excluding edit-only settings."""
    value = {
        "schema": _SIGNATURE_SCHEMA,
        "judge": asdict(judge),
        "judge_input_identity": JUDGE_INPUT_IDENTITY,
        "match_rules_identity": MATCH_RULES_IDENTITY,
        "catalog_id": config.catalog_id,
        "catalog_version": config.catalog_version,
        "catalog_content_hash": config.catalog_content_hash,
        "policy_fingerprint": config.policy_fingerprint,
    }
    text = json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return FilteringSignature(text, hashlib.sha256(text.encode("utf-8")).hexdigest())


@dataclass(frozen=True, slots=True)
class SavedOccurrence:
    """Saved outcome and input identity for one matched occurrence."""

    segment_id: str
    modality: str
    entry_id: str
    variant_id: str
    target_start: int
    target_end: int
    input_sha256: str | None
    outcome: Outcome


@dataclass(frozen=True, slots=True)
class FilteringResult:
    """Immutable whole-content filtering snapshot with verified source evidence."""

    content_id: str
    signature: FilteringSignature
    sources: Mapping[str, Mapping[SourceAssetId, SourceFingerprint]]
    occurrences: tuple[SavedOccurrence, ...]

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "sources",
            MappingProxyType(
                {
                    key: MappingProxyType(dict(value))
                    for key, value in self.sources.items()
                }
            ),
        )

    @property
    def unresolved(self) -> tuple[SavedOccurrence, ...]:
        return tuple(
            item for item in self.occurrences if isinstance(item.outcome, Unresolved)
        )


@dataclass(frozen=True, slots=True)
class FilteringEvaluation:
    """Queue worker result; persist only its ``result`` member."""

    result: FilteringResult
    classification: ClassificationResult


def _input_hash(request: JudgeRequest) -> str:
    # Persisted override records depend on this serialization; changing it invalidates them.
    occurrence = request.occurrence
    value = {
        "segment_id": occurrence.segment_key.segment_id,
        "modality": occurrence.modality,
        "entry_id": occurrence.entry_id,
        "variant_id": occurrence.variant_id,
        "match": {
            "evidence_start": occurrence.match.evidence_start,
            "evidence_end": occurrence.match.evidence_end,
            "target_start": occurrence.match.target_start,
            "target_end": occurrence.match.target_end,
            "classifications": occurrence.match.classifications,
            "contextual": occurrence.match.contextual,
            "conflict": occurrence.match.conflict,
            "identities": occurrence.match.identities,
        },
        "context": request.context,
        "request_target_start": request.target_start,
        "request_target_end": request.target_end,
        "categories": request.categories,
        "speaker": request.speaker,
        "preceding": request.preceding,
        "following": request.following,
    }
    raw = json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def evaluate_filtering(
    provider: JudgeProvider,
    config: EffectiveConfiguration,
    content_id: str,
    segments: Iterable[JudgeSegment],
    sources: Mapping[str, Mapping[SourceAssetId, SourceFingerprint]],
    *,
    previous: FilteringResult | None = None,
    cancelled: Cancelled = lambda: False,
) -> FilteringEvaluation:
    """Classify a whole content item, reusing only fully matching decisions.

    Callers build segments with this configuration, remove language-excluded
    occurrences, provide nonempty verified fingerprints for every occurrence,
    evaluate all occurrences for the content item, and serialize writers.
    """
    materialized = tuple(segments)
    for segment in materialized:
        for occurrence in segment.occurrences:
            if occurrence.segment_key.content_id != content_id:
                raise ValueError("Occurrence belongs to another content item")
            if not sources.get(occurrence.segment_key.segment_id):
                raise ValueError("Occurrence has no verified source fingerprints")
    old = (
        {
            item.input_sha256: item
            for item in previous.occurrences
            if item.input_sha256 is not None and isinstance(item.outcome, ModelDecision)
        }
        if previous is not None
        else {}
    )

    def reuse(identity: JudgeIdentity, request: JudgeRequest) -> ModelDecision | None:
        if (
            previous is None
            or previous.content_id != content_id
            or previous.signature != filtering_signature(identity, config)
        ):
            return None
        segment_id = request.occurrence.segment_key.segment_id
        input_hash = _input_hash(request)
        saved = old.get(input_hash)
        if saved is None or previous.sources.get(segment_id) != sources.get(segment_id):
            return None
        return saved.outcome if isinstance(saved.outcome, ModelDecision) else None

    classification = classify_occurrences(
        provider, materialized, cancelled, reuse=reuse
    )
    saved: list[SavedOccurrence] = []
    used_sources: dict[str, Mapping[SourceAssetId, SourceFingerprint]] = {}
    for item in classification.occurrences:
        occurrence = item.occurrence
        segment_id = occurrence.segment_key.segment_id
        used_sources[segment_id] = sources[segment_id]
        saved.append(
            SavedOccurrence(
                segment_id,
                occurrence.modality,
                occurrence.entry_id,
                occurrence.variant_id,
                occurrence.match.target_start,
                occurrence.match.target_end,
                None if item.request is None else _input_hash(item.request),
                item.outcome,
            )
        )
    signature = filtering_signature(classification.judge, config)
    result = FilteringResult(content_id, signature, used_sources, tuple(saved))
    return FilteringEvaluation(result, classification)
