"""Pure policy shared by filtering workflows."""

from __future__ import annotations

from muteinous.core.filtering.judgment import JudgeSegment, speech_segment
from muteinous.core.filtering.language import LanguageAssessment
from muteinous.core.filtering.language.isolation import EditGuard
from muteinous.core.filtering.language.outcome import (
    Eligibility,
    SegmentLanguageOutcome,
    TargetDisposition,
)
from muteinous.core.filtering.matching import Matcher, Occurrence
from muteinous.core.scan import ScanResult
from muteinous.core.speech.analysis import SpeechAssessmentKind
from muteinous.core.speech.results import SpeechScanResult, current_assessment
from muteinous.models.source import SourceAssetId, SourceFingerprint


def judge_inputs(
    scan: ScanResult,
    speech: SpeechScanResult,
    matcher: Matcher,
    language: LanguageAssessment,
) -> tuple[
    list[JudgeSegment],
    dict[str, dict[SourceAssetId, SourceFingerprint]],
]:
    """Build current judge segments and their source evidence."""
    segments: list[JudgeSegment] = []
    sources: dict[str, dict[SourceAssetId, SourceFingerprint]] = {}
    for scanned in scan.segments:
        analysis = speech.analyses.get(scanned.id)
        if analysis is None:
            continue
        segment = speech_segment(matcher, analysis)
        eligible, _excluded = eligible_occurrences(
            segment, language.outcome(scanned.id)
        )
        segments.append(
            JudgeSegment(
                segment.text,
                eligible,
                segment.speaker,
                segment.preceding,
                segment.following,
            )
        )
        if eligible:
            sources[scanned.id] = {
                asset: scan.fingerprints[asset]
                for asset in scan.dependencies[scanned.id]
            }
    return segments, sources


def eligible_occurrences(
    segment: JudgeSegment, language_outcome: SegmentLanguageOutcome
) -> tuple[tuple[Occurrence, ...], set[Occurrence]]:
    """Separate matches that can be judged from language-excluded matches."""
    eligible = []
    excluded = set()
    for occurrence in segment.occurrences:
        if language_outcome.audio == Eligibility.SKIPPED or (
            occurrence.start is not None
            and occurrence.end is not None
            and language_outcome.classify_audio_target(
                occurrence.start, occurrence.end, EditGuard()
            )
            == TargetDisposition.LANGUAGE_EXCLUDED
        ):
            excluded.add(occurrence)
        else:
            eligible.append(occurrence)
    return tuple(eligible), excluded


def segments_without_complete_assessment(
    scan: ScanResult, speech: SpeechScanResult
) -> tuple[str, ...]:
    """Return scanned audio IDs without a complete current assessment."""
    complete = {
        SpeechAssessmentKind.SPEECH_RECOGNIZED,
        SpeechAssessmentKind.NO_SPEECH_RECOGNIZED,
        SpeechAssessmentKind.SILENT,
        SpeechAssessmentKind.GATE_SKIPPED,
        SpeechAssessmentKind.SKIPPED_UNSUPPORTED,
    }
    return tuple(
        segment_id
        for segment_id in scan.audio
        if (
            (assessment := current_assessment(scan, speech, segment_id)) is None
            or assessment.kind not in complete
        )
    )
