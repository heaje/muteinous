"""Coordinate recognition and alignment for one already-verified audio clip."""

from dataclasses import dataclass
from enum import StrEnum

from muteinous.core.audio.limits import DEFAULT_LIMITS
from muteinous.core.audio.resample import ANALYSIS_RATE, PREPARATION_IDENTITY
from muteinous.core.filtering.language import LanguageVerdict
from muteinous.models.segment import SegmentKey
from muteinous.models.speech import SpeechAnalysisResult, WordTiming

from .limits import LIMITS_IDENTITY, bound_recognition
from .pieces import piece_seconds, split_pieces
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
    *,
    max_speech_clip_seconds: int = DEFAULT_LIMITS.max_speech_clip_seconds,
) -> tuple[SpeechAssessment, SpeechAnalysisResult | None]:
    if decoded_duration > max_speech_clip_seconds:
        return SpeechAssessment(
            SpeechAssessmentKind.NOT_ASSESSED,
            "Decoded duration exceeds the qualified clip limit",
        ), None
    if not samples.any():
        return SpeechAssessment(SpeechAssessmentKind.SILENT), None
    if not pipeline.gate.has_speech(samples):
        return SpeechAssessment(SpeechAssessmentKind.GATE_SKIPPED), None

    max_piece_samples = int(piece_seconds(pipeline.max_clip_seconds) * ANALYSIS_RATE)
    pieces = (
        ((0, samples),)
        if len(samples) <= max_piece_samples
        else split_pieces(samples, max_piece_samples)
    )
    transcripts: list[str] = []
    all_words: list[WordTiming] = []
    was_bounded = False
    for offset, piece in pieces:
        if not piece.any():
            continue
        try:
            recognition = pipeline.recognizer.recognize(piece, cancelled)
        except ClipAnalysisError as error:
            return SpeechAssessment(SpeechAssessmentKind.FAILED, str(error)), None
        duration = (
            decoded_duration
            if len(samples) <= max_piece_samples
            else len(piece) / ANALYSIS_RATE
        )
        bounded, piece_bounded = bound_recognition(recognition, duration)
        was_bounded = was_bounded or piece_bounded
        if not bounded.words:
            if bounded.transcript:
                return SpeechAssessment(
                    SpeechAssessmentKind.FAILED,
                    "Recognizer returned transcript without recognized words",
                    was_bounded,
                ), None
            continue
        try:
            aligned = pipeline.aligner.align(piece, bounded.words, cancelled)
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
        transcripts.append(bounded.transcript)
        all_words.extend(
            WordTiming(
                word.text,
                None if word.start is None else word.start + offset / ANALYSIS_RATE,
                None if word.end is None else word.end + offset / ANALYSIS_RATE,
                word.alignment_score,
            )
            for word in aligned
        )
    if not all_words:
        try:
            result = SpeechAnalysisResult(key, "", (), decoded_duration)
        except ValueError as error:
            return SpeechAssessment(SpeechAssessmentKind.FAILED, str(error)), None
        return SpeechAssessment(
            SpeechAssessmentKind.NO_SPEECH_RECOGNIZED, bounded_output=was_bounded
        ), result
    try:
        result = SpeechAnalysisResult(
            key, " ".join(transcripts), tuple(all_words), decoded_duration
        )
    except (ValueError, TypeError) as error:
        return SpeechAssessment(
            SpeechAssessmentKind.FAILED, str(error), was_bounded
        ), None
    return SpeechAssessment(
        SpeechAssessmentKind.SPEECH_RECOGNIZED, bounded_output=was_bounded
    ), result
