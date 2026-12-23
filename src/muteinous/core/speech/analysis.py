"""Coordinate recognition and alignment for one already-verified audio clip."""

from dataclasses import dataclass
from enum import StrEnum

from muteinous.core.audio.resample import PREPARATION_IDENTITY
from muteinous.core.filtering.language import LanguageVerdict
from muteinous.models.segment import SegmentKey
from muteinous.models.speech import SpeechAnalysisResult

from .limits import LIMITS_IDENTITY, bound_recognition
from .signature import AnalysisSignature, analysis_signature
from .stages import (
    Aligner,
    Cancelled,
    ClipAnalysisError,
    Recognizer,
    Samples,
    SpeechGate,
)


class SpeechAssessmentKind(StrEnum):
    """Outcome categories; each description explicitly limits its evidence."""

    SPEECH_RECOGNIZED = "speech-recognized"
    """Inferred likely speech from recognition; not a confirmed speech role or verified transcript."""

    NO_SPEECH_RECOGNIZED = "no-speech-recognized"
    """Successful empty recognition; uncertain and not proof of no speech."""

    SILENT = "silent"
    """Every prepared sample is exactly zero, establishing known non-speech."""

    GATE_SKIPPED = "gate-skipped"
    """An enabled gate reported no speech; this is distinct from verified absence."""

    NOT_ASSESSED = "not-assessed"
    """Analysis was proportionally skipped; this is not evidence of speech absence."""

    STALE_SOURCE = "stale-source"
    """The scanned source evidence no longer matches; this is not an analysis."""

    FAILED = "failed"
    """Per-clip analysis failed; this does not establish speech absence."""

    SKIPPED_UNSUPPORTED = "skipped-unsupported-language"
    """Known unsupported language; not analyzed and says nothing about speech."""


@dataclass(frozen=True, slots=True)
class SpeechAssessment:
    kind: SpeechAssessmentKind
    detail: str | None = None
    bounded_output: bool = False
    language: LanguageVerdict | None = None
    """Language assessment applied to this occurrence; UNKNOWN means unverified.

    None means none was recorded, never that the language was confirmed.
    """


@dataclass(frozen=True, slots=True)
class SpeechPipeline:
    recognizer: Recognizer
    aligner: Aligner
    gate: SpeechGate
    signature: AnalysisSignature

    @classmethod
    def create(
        cls, recognizer: Recognizer, aligner: Aligner, gate: SpeechGate
    ) -> SpeechPipeline:
        return cls(
            recognizer,
            aligner,
            gate,
            analysis_signature(
                recognizer,
                aligner,
                gate,
                limits=LIMITS_IDENTITY,
                audio_preparation=PREPARATION_IDENTITY,
            ),
        )

    @property
    def max_clip_seconds(self) -> float:
        return min(self.recognizer.max_clip_seconds, self.aligner.max_clip_seconds)


def analyze_clip(
    key: SegmentKey,
    samples: Samples,
    decoded_duration: float,
    pipeline: SpeechPipeline,
    cancelled: Cancelled,
) -> tuple[SpeechAssessment, SpeechAnalysisResult | None]:
    if decoded_duration > pipeline.max_clip_seconds:
        return SpeechAssessment(
            SpeechAssessmentKind.NOT_ASSESSED,
            "Decoded duration exceeds the qualified clip limit",
        ), None
    if not samples.any():
        return SpeechAssessment(SpeechAssessmentKind.SILENT), None
    if not pipeline.gate.has_speech(samples):
        return SpeechAssessment(SpeechAssessmentKind.GATE_SKIPPED), None

    try:
        recognition = pipeline.recognizer.recognize(samples, cancelled)
    except ClipAnalysisError as error:
        return SpeechAssessment(SpeechAssessmentKind.FAILED, str(error)), None
    bounded, was_bounded = bound_recognition(recognition, decoded_duration)
    if not bounded.words:
        if bounded.transcript:
            return SpeechAssessment(
                SpeechAssessmentKind.FAILED,
                "Recognizer returned transcript without recognized words",
                was_bounded,
            ), None
        try:
            result = SpeechAnalysisResult(key, "", (), decoded_duration)
        except ValueError as error:
            return SpeechAssessment(
                SpeechAssessmentKind.FAILED, str(error), was_bounded
            ), None
        return SpeechAssessment(
            SpeechAssessmentKind.NO_SPEECH_RECOGNIZED, bounded_output=was_bounded
        ), result

    try:
        aligned = pipeline.aligner.align(samples, bounded.words, cancelled)
    except ClipAnalysisError as error:
        return SpeechAssessment(
            SpeechAssessmentKind.FAILED, str(error), was_bounded
        ), None
    if tuple(word.text for word in aligned) != bounded.words:
        return SpeechAssessment(
            SpeechAssessmentKind.FAILED,
            "Aligner output words differ from recognition",
            was_bounded,
        ), None
    try:
        result = SpeechAnalysisResult(
            key, bounded.transcript, tuple(aligned), decoded_duration
        )
    except (ValueError, TypeError) as error:
        return SpeechAssessment(
            SpeechAssessmentKind.FAILED, str(error), was_bounded
        ), None
    return SpeechAssessment(
        SpeechAssessmentKind.SPEECH_RECOGNIZED, bounded_output=was_bounded
    ), result
