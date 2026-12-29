"""Shared scan-level language assessment API."""

from .evidence import LanguagePortion, with_language_evidence
from .isolation import EditGuard, edit_extent_frames
from .outcome import (
    CoverageStatus,
    Eligibility,
    EvidenceBasis,
    LanguageAssessment,
    LanguageCoverage,
    LanguageOutcomeFingerprint,
    LanguageVerdict,
    SegmentLanguageOutcome,
    TargetDisposition,
    TargetResolution,
    assess_language,
    effective_language_fingerprint,
    resolve_targets,
)
from .rules import LanguageClass, RulesSignature, classify_tag, language_rules_signature

__all__ = [
    "CoverageStatus",
    "EditGuard",
    "Eligibility",
    "EvidenceBasis",
    "LanguageAssessment",
    "LanguageClass",
    "LanguageCoverage",
    "LanguageOutcomeFingerprint",
    "LanguagePortion",
    "LanguageVerdict",
    "RulesSignature",
    "SegmentLanguageOutcome",
    "TargetDisposition",
    "TargetResolution",
    "assess_language",
    "effective_language_fingerprint",
    "classify_tag",
    "edit_extent_frames",
    "language_rules_signature",
    "resolve_targets",
    "with_language_evidence",
]
