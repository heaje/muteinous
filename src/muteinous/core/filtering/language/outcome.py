"""Per-occurrence language assessment, coverage, and deterministic identity."""

from __future__ import annotations

import hashlib
import json
import math
from collections import Counter
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

from muteinous.core.scan import ScanResult
from muteinous.models.source import SourceAssetId

from .evidence import LanguagePortion
from .isolation import (
    EditGuard,
    edit_extent_frames,
    inward_frames,
    merge_ranges,
)
from .rules import (
    LanguageClass,
    RulesSignature,
    classify_tag,
    heuristic_signals,
    language_rules_signature,
)


class LanguageVerdict(StrEnum):
    ENGLISH = "english"
    UNSUPPORTED = "unsupported"
    UNKNOWN = "unknown"
    MIXED = "mixed"


class EvidenceBasis(StrEnum):
    SEGMENT_METADATA = "segment-metadata"
    ASSET_METADATA = "asset-metadata"
    HEURISTIC = "heuristic"
    CONFLICT = "conflict"
    NONE = "none"


class Eligibility(StrEnum):
    FULL = "full"
    PARTIAL = "partial"
    SKIPPED = "skipped"


class CoverageStatus(StrEnum):
    VERIFIED_ENGLISH = "verified-english"
    UNVERIFIED = "unverified"
    SKIPPED_UNSUPPORTED = "skipped-unsupported"
    PARTIAL = "partial"
    SKIPPED_INCOMPLETE_ISOLATION = "skipped-incomplete-isolation"


class TargetDisposition(StrEnum):
    PERMITTED = "permitted"
    LANGUAGE_EXCLUDED = "language-excluded"
    NOT_ISOLATED = "not-isolated"


def _contains(ranges: tuple[tuple[int, int], ...], a: int, b: int) -> bool:
    return any(lo <= a and b <= hi for lo, hi in ranges)


@dataclass(frozen=True, slots=True)
class SegmentLanguageOutcome:
    segment_id: str
    verdict: LanguageVerdict
    basis: EvidenceBasis
    audio: Eligibility
    text: Eligibility
    coverage: CoverageStatus
    audio_rate: int | None
    audio_total_frames: int | None
    english_audio_frames: tuple[tuple[int, int], ...]
    protected_audio_seconds: tuple[tuple[float, float], ...]
    english_text: tuple[tuple[int, int], ...]
    protected_text: tuple[tuple[int, int], ...]

    def classify_audio_target(
        self, start: float, end: float, guard: EditGuard
    ) -> TargetDisposition:
        if self.verdict != LanguageVerdict.MIXED:
            return (
                TargetDisposition.LANGUAGE_EXCLUDED
                if self.audio == Eligibility.SKIPPED
                else TargetDisposition.PERMITTED
            )
        if (
            self.audio != Eligibility.PARTIAL
            or self.audio_rate is None
            or self.audio_total_frames is None
        ):
            return TargetDisposition.NOT_ISOLATED
        lo, hi = edit_extent_frames(
            start,
            end,
            rate=self.audio_rate,
            frames=self.audio_total_frames,
            guard=guard,
        )
        if _contains(self.english_audio_frames, lo, hi):
            return TargetDisposition.PERMITTED
        if any(a <= start and end <= b for a, b in self.protected_audio_seconds):
            return TargetDisposition.LANGUAGE_EXCLUDED
        return TargetDisposition.NOT_ISOLATED

    def classify_text_target(self, start: int, end: int) -> TargetDisposition:
        if self.verdict != LanguageVerdict.MIXED:
            return (
                TargetDisposition.LANGUAGE_EXCLUDED
                if self.text == Eligibility.SKIPPED
                else TargetDisposition.PERMITTED
            )
        if self.text != Eligibility.PARTIAL:
            return TargetDisposition.NOT_ISOLATED
        if _contains(self.english_text, start, end):
            return TargetDisposition.PERMITTED
        if any(a <= start and end <= b for a, b in self.protected_text):
            return TargetDisposition.LANGUAGE_EXCLUDED
        return TargetDisposition.NOT_ISOLATED


@dataclass(frozen=True, slots=True)
class LanguageOutcomeFingerprint:
    canonical_json: str
    sha256: str


@dataclass(frozen=True, slots=True)
class LanguageCoverage:
    counts: Mapping[CoverageStatus, int]
    total: int
    segments_by_status: Mapping[CoverageStatus, tuple[str, ...]]

    @property
    def verified_complete(self) -> bool:
        return (
            self.total > 0
            and self.counts[CoverageStatus.VERIFIED_ENGLISH] == self.total
        )

    @property
    def warnings(self) -> tuple[CoverageStatus, ...]:
        return tuple(
            status
            for status in CoverageStatus
            if status != CoverageStatus.VERIFIED_ENGLISH and self.counts[status]
        )


@dataclass(frozen=True, slots=True)
class LanguageAssessment:
    content_id: str
    outcomes: tuple[SegmentLanguageOutcome, ...]
    rules_signature: RulesSignature
    fingerprint: LanguageOutcomeFingerprint
    coverage: LanguageCoverage
    _by_id: dict[str, SegmentLanguageOutcome] = field(
        init=False, repr=False, compare=False
    )

    def __post_init__(self) -> None:
        index: dict[str, SegmentLanguageOutcome] = {}
        for item in self.outcomes:
            index.setdefault(item.segment_id, item)
        object.__setattr__(self, "_by_id", index)

    def outcome(self, segment_id: str) -> SegmentLanguageOutcome:
        return self._by_id[segment_id]


def _mapping_get(mapping: object, key: object, default: Any = None) -> Any:
    try:
        return mapping.get(key, default) if isinstance(mapping, Mapping) else default
    except TypeError, AttributeError:
        return default


def _overlap(a: tuple[float, float], b: tuple[float, float]) -> bool:
    return max(a[0], b[0]) < min(a[1], b[1])


def _portion_values(raw: object) -> tuple[LanguagePortion | None, ...]:
    if not isinstance(raw, (tuple, list)):
        return (None,)
    return tuple(
        item
        if isinstance(item, LanguagePortion) and isinstance(item.tag, str)
        else None
        for item in raw
    )


def _segment_tier(
    segment_id: str,
    segment_hints: object,
    portions: tuple[LanguagePortion | None, ...],
) -> tuple[LanguageVerdict, EvidenceBasis] | None:
    segment_classes: set[LanguageClass] = set()
    segment_class = classify_tag(_mapping_get(segment_hints, segment_id))
    if segment_class is not None:
        segment_classes.add(segment_class)
    segment_classes.update(
        item
        for portion in portions
        if portion is not None and (item := classify_tag(portion.tag)) is not None
    )
    if segment_classes:
        if len(segment_classes) == 2:
            return LanguageVerdict.MIXED, EvidenceBasis.SEGMENT_METADATA
        if segment_classes == {LanguageClass.ENGLISH} and any(
            portion is None or classify_tag(portion.tag) is None for portion in portions
        ):
            return LanguageVerdict.UNKNOWN, EvidenceBasis.CONFLICT
        return LanguageVerdict(
            next(iter(segment_classes)).value
        ), EvidenceBasis.SEGMENT_METADATA
    return None


def _asset_tier(
    segment_id: str, dependencies: object, asset_hints: object
) -> tuple[LanguageVerdict, EvidenceBasis] | None:
    assets = _mapping_get(dependencies, segment_id, frozenset())
    asset_classes: set[LanguageClass] = set()
    if isinstance(assets, (set, frozenset, tuple, list)):
        for asset in assets:
            asset_class = classify_tag(_mapping_get(asset_hints, asset))
            if asset_class is not None:
                asset_classes.add(asset_class)
    if len(asset_classes) > 1:
        return LanguageVerdict.UNKNOWN, EvidenceBasis.CONFLICT
    if asset_classes:
        return LanguageVerdict(
            next(iter(asset_classes)).value
        ), EvidenceBasis.ASSET_METADATA
    return None


def _heuristic_tier(
    segment_id: str, dependencies: object, source_texts: object
) -> tuple[LanguageVerdict, EvidenceBasis]:
    assets = _mapping_get(dependencies, segment_id, frozenset())
    signals = heuristic_signals(assets, _mapping_get(source_texts, segment_id))
    if len(signals) > 1:
        return LanguageVerdict.UNKNOWN, EvidenceBasis.CONFLICT
    if signals:
        return LanguageVerdict(next(iter(signals)).value), EvidenceBasis.HEURISTIC
    return LanguageVerdict.UNKNOWN, EvidenceBasis.NONE


def _determine_verdict(
    segment_id: str,
    dependencies: object,
    asset_hints: object,
    segment_hints: object,
    source_texts: object,
    portions: tuple[LanguagePortion | None, ...],
) -> tuple[LanguageVerdict, EvidenceBasis]:
    segment_result = _segment_tier(segment_id, segment_hints, portions)
    if segment_result is not None:
        return segment_result
    has_unclassified_portions = any(
        portion is None or classify_tag(portion.tag) is None for portion in portions
    )

    def preserve_non_english_or_conflict(
        result: tuple[LanguageVerdict, EvidenceBasis],
    ) -> tuple[LanguageVerdict, EvidenceBasis]:
        verdict, basis = result
        if verdict == LanguageVerdict.UNSUPPORTED or (
            verdict == LanguageVerdict.UNKNOWN and basis == EvidenceBasis.CONFLICT
        ):
            return result
        return LanguageVerdict.UNKNOWN, EvidenceBasis.CONFLICT

    asset_result = _asset_tier(segment_id, dependencies, asset_hints)
    if asset_result is not None:
        return (
            preserve_non_english_or_conflict(asset_result)
            if has_unclassified_portions
            else asset_result
        )
    heuristic_result = _heuristic_tier(segment_id, dependencies, source_texts)
    return (
        preserve_non_english_or_conflict(heuristic_result)
        if has_unclassified_portions
        else heuristic_result
    )


def _valid_audio_range(value: object, duration: float) -> tuple[float, float] | None:
    if (
        not isinstance(value, tuple)
        or len(value) != 2
        or any(
            type(item) not in (int, float) or not math.isfinite(item) for item in value
        )
        or not 0 <= value[0] < value[1] <= duration
    ):
        return None
    return float(value[0]), float(value[1])


def _valid_text_range(value: object, length: int | None) -> tuple[int, int] | None:
    if (
        not isinstance(value, tuple)
        or len(value) != 2
        or any(type(item) is not int for item in value)
        or not 0 <= value[0] < value[1]
        or (length is not None and value[1] > length)
    ):
        return None
    return value[0], value[1]


def _mixed_isolation(
    portions: tuple[LanguagePortion | None, ...],
    duration: float,
    rate: int | None,
    frames: int | None,
    text_length: int | None,
) -> tuple[
    Eligibility,
    Eligibility,
    tuple[tuple[int, int], ...],
    tuple[tuple[float, float], ...],
    tuple[tuple[int, int], ...],
    tuple[tuple[int, int], ...],
]:
    english_audio: list[tuple[float, float]] = []
    protected_audio: list[tuple[float, float]] = []
    english_text: list[tuple[int, int]] = []
    protected_text: list[tuple[int, int]] = []
    audio_valid = bool(portions) and rate is not None and frames is not None
    text_valid = bool(portions)
    for portion in portions:
        language = classify_tag(portion.tag) if portion is not None else None
        audio_range = _valid_audio_range(
            portion.audio if portion is not None else None, duration
        )
        if audio_range is None or rate is None or frames is None:
            audio_valid = False
        elif language == LanguageClass.ENGLISH:
            english_audio.append(audio_range)
        else:
            protected_audio.append(audio_range)
        text_range = _valid_text_range(
            portion.text if portion is not None else None, text_length
        )
        if text_range is None:
            text_valid = False
        elif language == LanguageClass.ENGLISH:
            english_text.append(text_range)
        else:
            protected_text.append(text_range)

    audio_valid = (
        audio_valid
        and bool(english_audio)
        and not any(
            _overlap(english, protected)
            for english in english_audio
            for protected in protected_audio
        )
    )
    text_valid = (
        text_valid
        and bool(english_text)
        and not any(
            max(en[0], other[0]) < min(en[1], other[1])
            for en in english_text
            for other in protected_text
        )
    )
    audio_frames: tuple[tuple[int, int], ...] = ()
    if audio_valid and rate is not None and frames is not None:
        rounded = tuple(
            inward_frames(start, end, rate=rate, frames=frames)
            for start, end in merge_ranges(tuple(english_audio))
        )
        audio_frames = tuple(sorted((lo, hi) for lo, hi in rounded if lo < hi))
        audio_valid = bool(audio_frames)
    text_ranges = merge_ranges(tuple(english_text)) if text_valid else ()
    if text_valid:
        text_valid = bool(text_ranges)
    return (
        Eligibility.PARTIAL if audio_valid else Eligibility.SKIPPED,
        Eligibility.PARTIAL if text_valid else Eligibility.SKIPPED,
        audio_frames,
        merge_ranges(tuple(protected_audio)),
        text_ranges,
        merge_ranges(tuple(protected_text)),
    )


def _coverage_summary(
    outcomes: tuple[SegmentLanguageOutcome, ...],
) -> LanguageCoverage:
    counts = Counter(item.coverage for item in outcomes)
    by_status = {
        status: tuple(
            sorted(item.segment_id for item in outcomes if item.coverage == status)
        )
        for status in CoverageStatus
    }
    return LanguageCoverage(
        {status: counts[status] for status in CoverageStatus}, len(outcomes), by_status
    )


def _fingerprint(
    outcomes: tuple[SegmentLanguageOutcome, ...],
) -> LanguageOutcomeFingerprint:
    records = [
        {
            "id": item.segment_id,
            "audio": item.audio.value,
            "text": item.text.value,
            "coverage": item.coverage.value,
            "audio_rate": item.audio_rate,
            "audio_frames": [list(value) for value in item.english_audio_frames],
            "text_ranges": [list(value) for value in item.english_text],
        }
        for item in sorted(outcomes, key=lambda result: result.segment_id)
    ]
    canonical = json.dumps(
        {"schema": 1, "segments": records},
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
    )
    return LanguageOutcomeFingerprint(
        canonical, hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    )


def effective_language_fingerprint(
    assessment: LanguageAssessment,
    audio_skipped_segment_ids: Iterable[str],
    text_skipped_segment_ids: Iterable[str],
) -> LanguageOutcomeFingerprint:
    """Fingerprint reported language coverage after per-modality isolation skips."""
    audio_skipped = frozenset(audio_skipped_segment_ids)
    text_skipped = frozenset(text_skipped_segment_ids)
    if not audio_skipped and not text_skipped:
        return assessment.fingerprint
    outcomes = tuple(
        SegmentLanguageOutcome(
            item.segment_id,
            item.verdict,
            item.basis,
            Eligibility.SKIPPED if item.segment_id in audio_skipped else item.audio,
            Eligibility.SKIPPED if item.segment_id in text_skipped else item.text,
            CoverageStatus.SKIPPED_INCOMPLETE_ISOLATION
            if item.segment_id in audio_skipped or item.segment_id in text_skipped
            else item.coverage,
            item.audio_rate,
            item.audio_total_frames,
            item.english_audio_frames,
            item.protected_audio_seconds,
            item.english_text,
            item.protected_text,
        )
        if item.segment_id in audio_skipped or item.segment_id in text_skipped
        else item
        for item in assessment.outcomes
    )
    return _fingerprint(outcomes)


def assess_language(
    scan: ScanResult,
    *,
    asset_hints: Mapping[SourceAssetId, str] | None = None,
    segment_hints: Mapping[str, str] | None = None,
    portions: Mapping[str, tuple[LanguagePortion, ...]] | None = None,
    source_texts: Mapping[str, str] | None = None,
) -> LanguageAssessment:
    """Assess scan occurrences. Text is native source text only; no transcript input exists.

    An omitted hint or portion mapping uses the evidence stored in the scan.
    """
    if asset_hints is None:
        asset_hints = scan.asset_language_hints
    if segment_hints is None:
        segment_hints = scan.segment_language_hints
    if portions is None:
        portions = scan.language_portions
    outcomes: list[SegmentLanguageOutcome] = []
    for segment in scan.segments:
        sid = segment.id
        segment_portions = _portion_values(_mapping_get(portions, sid, ()))
        verdict, basis = _determine_verdict(
            sid,
            scan.dependencies,
            asset_hints,
            segment_hints,
            source_texts,
            segment_portions,
        )

        audio_meta = _mapping_get(scan.audio, sid)
        pcm = getattr(audio_meta, "pcm", None)
        raw_rate, raw_frames = (
            (getattr(pcm, "rate", None), getattr(pcm, "frames", None))
            if pcm is not None
            else (None, None)
        )
        rate = raw_rate if isinstance(raw_rate, int) and raw_rate > 0 else None
        frames = raw_frames if isinstance(raw_frames, int) and raw_frames >= 0 else None
        duration = frames / rate if rate is not None and frames is not None else 0.0
        source_text = _mapping_get(source_texts, sid)
        text_len = len(source_text) if isinstance(source_text, str) else None
        english_audio: tuple[tuple[int, int], ...]
        protected_audio: tuple[tuple[float, float], ...]
        english_text: tuple[tuple[int, int], ...]
        protected_text: tuple[tuple[int, int], ...]
        if verdict == LanguageVerdict.ENGLISH:
            audio, text = Eligibility.FULL, Eligibility.FULL
            coverage = CoverageStatus.VERIFIED_ENGLISH
            english_audio, protected_audio, english_text, protected_text = (
                (),
                (),
                (),
                (),
            )
        elif verdict == LanguageVerdict.UNKNOWN:
            audio, text = Eligibility.FULL, Eligibility.FULL
            coverage = CoverageStatus.UNVERIFIED
            english_audio, protected_audio, english_text, protected_text = (
                (),
                (),
                (),
                (),
            )
        elif verdict == LanguageVerdict.UNSUPPORTED:
            audio, text = Eligibility.SKIPPED, Eligibility.SKIPPED
            coverage = CoverageStatus.SKIPPED_UNSUPPORTED
            english_audio, protected_audio, english_text, protected_text = (
                (),
                (),
                (),
                (),
            )
        else:
            (
                audio,
                text,
                english_audio,
                protected_audio,
                english_text,
                protected_text,
            ) = _mixed_isolation(segment_portions, duration, rate, frames, text_len)
            coverage = (
                CoverageStatus.PARTIAL
                if audio == Eligibility.PARTIAL or text == Eligibility.PARTIAL
                else CoverageStatus.SKIPPED_INCOMPLETE_ISOLATION
            )
        outcomes.append(
            SegmentLanguageOutcome(
                sid,
                verdict,
                basis,
                audio,
                text,
                coverage,
                rate
                if verdict == LanguageVerdict.MIXED and audio == Eligibility.PARTIAL
                else None,
                frames
                if verdict == LanguageVerdict.MIXED and audio == Eligibility.PARTIAL
                else None,
                english_audio,
                protected_audio,
                english_text,
                protected_text,
            )
        )
    assessed = tuple(outcomes)
    return LanguageAssessment(
        scan.content_id,
        assessed,
        language_rules_signature(),
        _fingerprint(assessed),
        _coverage_summary(assessed),
    )


@dataclass(frozen=True, slots=True)
class TargetResolution:
    skipped: bool
    audio: tuple[tuple[float, float], ...]
    text: tuple[tuple[int, int], ...]
    excluded_audio: tuple[tuple[float, float], ...]
    excluded_text: tuple[tuple[int, int], ...]
    coverage: CoverageStatus


def resolve_targets(
    outcome: SegmentLanguageOutcome,
    guard: EditGuard,
    audio_targets: tuple[tuple[float, float], ...] = (),
    text_targets: tuple[tuple[int, int], ...] = (),
) -> TargetResolution:
    """Resolve every target atomically; callers must report incomplete-isolation skips."""
    permitted_audio: list[tuple[float, float]] = []
    excluded_audio: list[tuple[float, float]] = []
    permitted_text: list[tuple[int, int]] = []
    excluded_text: list[tuple[int, int]] = []
    failed = False
    for target in audio_targets:
        result = outcome.classify_audio_target(*target, guard)
        if result == TargetDisposition.PERMITTED:
            permitted_audio.append(target)
        elif result == TargetDisposition.LANGUAGE_EXCLUDED:
            excluded_audio.append(target)
        else:
            failed = True
    for target in text_targets:
        result = outcome.classify_text_target(*target)
        if result == TargetDisposition.PERMITTED:
            permitted_text.append(target)
        elif result == TargetDisposition.LANGUAGE_EXCLUDED:
            excluded_text.append(target)
        else:
            failed = True
    if failed:
        return TargetResolution(
            True,
            (),
            (),
            (),
            (),
            CoverageStatus.SKIPPED_INCOMPLETE_ISOLATION,
        )
    return TargetResolution(
        False,
        tuple(permitted_audio),
        tuple(permitted_text),
        tuple(excluded_audio),
        tuple(excluded_text),
        outcome.coverage,
    )
