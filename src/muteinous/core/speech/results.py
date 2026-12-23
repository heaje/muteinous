"""Immutable scheduled speech-analysis result and cautious coverage summary."""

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
    return MappingProxyType(dict(counts))
