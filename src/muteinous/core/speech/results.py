"""Immutable scheduled speech-analysis result and cautious coverage summary."""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType

from muteinous.core.filtering.language import LanguageVerdict
from muteinous.core.scan import ScanResult
from muteinous.models.source import SourceAssetId, SourceFingerprint
from muteinous.models.speech import SpeechAnalysisResult

from .analysis import SpeechAssessment, SpeechAssessmentKind
from .signature import AnalysisSignature

_STALE_SENSITIVE_KINDS = frozenset(
    {
        SpeechAssessmentKind.SPEECH_RECOGNIZED,
        SpeechAssessmentKind.NO_SPEECH_RECOGNIZED,
        SpeechAssessmentKind.SILENT,
        SpeechAssessmentKind.GATE_SKIPPED,
        SpeechAssessmentKind.SKIPPED_UNSUPPORTED,
    }
)


def current_assessment(
    scan: ScanResult, speech: SpeechScanResult, segment_id: str
) -> SpeechAssessment | None:
    """Return the segment assessment, marking source-sensitive evidence stale."""
    assessment = speech.assessments.get(segment_id)
    if assessment is None:
        return None
    dependencies = scan.dependencies.get(segment_id, frozenset())
    if assessment.kind in _STALE_SENSITIVE_KINDS and (
        not dependencies
        or any(
            asset not in scan.fingerprints
            or speech.source_fingerprints.get(asset) != scan.fingerprints[asset]
            for asset in dependencies
        )
    ):
        return SpeechAssessment(SpeechAssessmentKind.STALE_SOURCE)
    return assessment


def current_results(scan: ScanResult, speech: SpeechScanResult) -> SpeechScanResult:
    """Restrict saved speech evidence to this scan and mark stale sources."""
    assessments = {
        segment.id: assessment
        for segment in scan.segments
        if (assessment := current_assessment(scan, speech, segment.id)) is not None
    }
    analyses = {
        segment_id: analysis
        for segment_id, analysis in speech.analyses.items()
        if segment_id in assessments
        and assessments[segment_id].kind is not SpeechAssessmentKind.STALE_SOURCE
    }
    return SpeechScanResult(
        speech.content_id,
        speech.source_id,
        speech.signature,
        analyses,
        assessments,
        speech.source_fingerprints,
    )


@dataclass(frozen=True, slots=True)
class SpeechScanResult:
    content_id: str
    source_id: str
    signature: AnalysisSignature
    analyses: Mapping[str, SpeechAnalysisResult]
    assessments: Mapping[str, SpeechAssessment]
    source_fingerprints: Mapping[SourceAssetId, SourceFingerprint]

    def __post_init__(self) -> None:
        object.__setattr__(self, "analyses", MappingProxyType(dict(self.analyses)))
        object.__setattr__(
            self, "assessments", MappingProxyType(dict(self.assessments))
        )
        object.__setattr__(
            self,
            "source_fingerprints",
            MappingProxyType(dict(self.source_fingerprints)),
        )

    @property
    def complete(self) -> bool:
        return not any(
            item.kind
            in {SpeechAssessmentKind.FAILED, SpeechAssessmentKind.STALE_SOURCE}
            for item in self.assessments.values()
        )


def speech_coverage(scan: ScanResult, speech: SpeechScanResult) -> Mapping[str, int]:
    """Count outcomes by kind, plus uninspected and language-unverified totals.

    "language-unverified" overlaps the kind counts: those occurrences were
    attempted as unknown language, whatever the attempt's outcome.
    """
    counts = Counter(item.kind.value for item in speech.assessments.values())
    counts["language-unverified"] = sum(
        item.language == LanguageVerdict.UNKNOWN for item in speech.assessments.values()
    )
    counts["unsupported/uninspected"] += len(scan.failures) + len(
        scan.enumeration_failures
    )
    if scan.skipped:
        counts["skipped"] = len(scan.skipped)
    return MappingProxyType(dict(counts))
