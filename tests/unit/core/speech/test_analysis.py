import numpy as np
import pytest

from muteinous.core.speech.analysis import (
    SpeechAssessmentKind,
    SpeechPipeline,
    analyze_clip,
)
from muteinous.core.speech.stages import (
    AnalysisCancelled,
    Cancelled,
    ClipAnalysisError,
    Identity,
    Recognition,
    Samples,
)
from muteinous.models.segment import SegmentKey
from muteinous.models.speech import WordTiming

pytestmark = pytest.mark.portable


class Recognizer:
    identity: Identity = {"recognizer": "test"}
    max_clip_seconds = 2.0

    def __init__(self, result: Recognition) -> None:
        self.result = result
        self.calls = 0

    def recognize(self, samples: Samples, cancelled: Cancelled) -> Recognition:
        self.calls += 1
        return self.result


class Aligner:
    identity: Identity = {"aligner": "test"}
    max_clip_seconds = 1.0

    def __init__(self, words: tuple[WordTiming, ...] | None = None) -> None:
        self.words = words

    def align(
        self, samples: Samples, words: tuple[str, ...], cancelled: Cancelled
    ) -> tuple[WordTiming, ...]:
        return (
            self.words
            if self.words is not None
            else tuple(WordTiming(word, 0.1, 0.2) for word in words)
        )


class Gate:
    identity: Identity = {"gate": "test"}

    def __init__(self, enabled: bool = True) -> None:
        self.enabled = enabled

    def has_speech(self, samples: Samples) -> bool:
        return self.enabled


def test_assessments_and_no_clamping() -> None:
    key = SegmentKey("content", "ast:x")
    samples = np.ones(16000, dtype=np.float32)
    recognizer = Recognizer(Recognition("hello", ("hello",)))
    pipeline = SpeechPipeline.create(recognizer, Aligner(), Gate())
    assessment, result = analyze_clip(key, samples, 1.0, pipeline, lambda: False)
    assert assessment.kind == SpeechAssessmentKind.SPEECH_RECOGNIZED
    assert result is not None and result.segment_key == key

    assessment, result = analyze_clip(
        key, np.zeros_like(samples), 1.0, pipeline, lambda: False
    )
    assert assessment.kind == SpeechAssessmentKind.SILENT and result is None
    assessment, result = analyze_clip(key, samples, 1.1, pipeline, lambda: False)
    assert assessment.kind == SpeechAssessmentKind.SPEECH_RECOGNIZED
    assert result is not None

    gated = SpeechPipeline.create(recognizer, Aligner(), Gate(False))
    assessment, _ = analyze_clip(key, samples, 1.0, gated, lambda: False)
    assert assessment.kind == SpeechAssessmentKind.GATE_SKIPPED
    assert recognizer.calls == 2

    empty = SpeechPipeline.create(Recognizer(Recognition("", ())), Aligner(), Gate())
    assessment, result = analyze_clip(key, samples, 1.0, empty, lambda: False)
    assert assessment.kind == SpeechAssessmentKind.NO_SPEECH_RECOGNIZED
    assert result is not None and result.transcript == ""

    excessive_words = tuple(f"word{index}" for index in range(9))
    bounded = SpeechPipeline.create(
        Recognizer(Recognition(" ".join(excessive_words), excessive_words)),
        Aligner(),
        Gate(),
    )
    assessment, result = analyze_clip(key, samples, 1.0, bounded, lambda: False)
    assert assessment.kind == SpeechAssessmentKind.SPEECH_RECOGNIZED
    assert assessment.bounded_output
    assert result is not None and len(result.words) == 8

    mismatch = SpeechPipeline.create(
        Recognizer(Recognition("hello", ("hello",))),
        Aligner((WordTiming("other", 0.1, 0.2),)),
        Gate(),
    )
    assessment, result = analyze_clip(key, samples, 1.0, mismatch, lambda: False)
    assert assessment.kind == SpeechAssessmentKind.FAILED and result is None

    invalid = SpeechPipeline.create(
        Recognizer(Recognition("hello", ("hello",))),
        Aligner((WordTiming("hello", 0.1, 2.0),)),
        Gate(),
    )
    assessment, result = analyze_clip(key, samples, 1.0, invalid, lambda: False)
    assert assessment.kind == SpeechAssessmentKind.FAILED and result is None

    class CancelledRecognizer(Recognizer):
        def recognize(self, samples: Samples, cancelled: Cancelled) -> Recognition:
            raise AnalysisCancelled("cancelled")

    cancelled_pipeline = SpeechPipeline.create(
        CancelledRecognizer(Recognition("", ())), Aligner(), Gate()
    )
    with pytest.raises(AnalysisCancelled):
        analyze_clip(key, samples, 1.0, cancelled_pipeline, lambda: True)


def test_multi_piece_analysis_offsets_words_and_joins_transcripts() -> None:
    key = SegmentKey("content", "ast:pieces")
    samples = np.ones(32000, dtype=np.float32)
    recognizer = Recognizer(Recognition("hello", ("hello",)))
    pipeline = SpeechPipeline.create(recognizer, Aligner(), Gate())

    assessment, result = analyze_clip(key, samples, 2.0, pipeline, lambda: False)

    assert assessment.kind == SpeechAssessmentKind.SPEECH_RECOGNIZED
    assert result is not None and result.transcript == "hello hello hello"
    assert [word.start for word in result.words] == [0.1, 0.7, 1.3]
    assert recognizer.calls == 3


def test_single_piece_uses_one_call_and_preserves_decoded_duration_bound() -> None:
    key = SegmentKey("content", "ast:single")
    recognizer = Recognizer(Recognition("hello", ("hello",)))
    pipeline = SpeechPipeline.create(recognizer, Aligner(), Gate())

    assessment, result = analyze_clip(
        key, np.ones(16000, dtype=np.float32), 1.1, pipeline, lambda: False
    )

    assert assessment.kind == SpeechAssessmentKind.SPEECH_RECOGNIZED
    assert result is not None and result.transcript == "hello"
    assert recognizer.calls == 1

    assessment, result = analyze_clip(
        key,
        np.ones(1, dtype=np.float32),
        1801,
        pipeline,
        lambda: False,
    )
    assert assessment.kind == SpeechAssessmentKind.NOT_ASSESSED
    assert result is None
    assessment, result = analyze_clip(
        key,
        np.ones(1, dtype=np.float32),
        1801,
        pipeline,
        lambda: False,
        max_speech_clip_seconds=3600,
    )
    assert assessment.kind == SpeechAssessmentKind.SPEECH_RECOGNIZED
    assert result is not None


def test_a_failed_piece_fails_the_whole_clip() -> None:
    class FailsOnSecondCall(Recognizer):
        def recognize(self, samples: Samples, cancelled: Cancelled) -> Recognition:
            self.calls += 1
            if self.calls == 2:
                raise ClipAnalysisError("piece failed")
            return self.result

    recognizer = FailsOnSecondCall(Recognition("hello", ("hello",)))
    pipeline = SpeechPipeline.create(recognizer, Aligner(), Gate())

    assessment, result = analyze_clip(
        SegmentKey("content", "ast:failure"),
        np.ones(32000, dtype=np.float32),
        2.0,
        pipeline,
        lambda: False,
    )

    assert assessment.kind == SpeechAssessmentKind.FAILED
    assert result is None


def test_silent_piece_is_skipped_without_skipping_later_analysis() -> None:
    samples = np.zeros(24000, dtype=np.float32)
    samples[:1600] = 1
    recognizer = Recognizer(Recognition("hello", ("hello",)))
    pipeline = SpeechPipeline.create(recognizer, Aligner(), Gate())

    assessment, result = analyze_clip(
        SegmentKey("content", "ast:silent-piece"),
        samples,
        1.5,
        pipeline,
        lambda: False,
    )

    assert assessment.kind == SpeechAssessmentKind.SPEECH_RECOGNIZED
    assert result is not None and result.transcript == "hello"
    assert recognizer.calls == 1


def test_repetition_bound_in_one_piece_preserves_later_piece() -> None:
    class RepeatsThenSpeaks:
        identity: Identity = {"recognizer": "sequence"}
        max_clip_seconds = 1.0

        def __init__(self) -> None:
            self.calls = 0

        def recognize(self, samples: Samples, cancelled: Cancelled) -> Recognition:
            self.calls += 1
            words = ("echo",) * 8 if self.calls == 1 else ("later",)
            return Recognition(" ".join(words), words)

    recognizer = RepeatsThenSpeaks()
    pipeline = SpeechPipeline.create(recognizer, Aligner(), Gate())

    assessment, result = analyze_clip(
        SegmentKey("content", "ast:repetition"),
        np.ones(32000, dtype=np.float32),
        2.0,
        pipeline,
        lambda: False,
    )

    assert assessment.kind == SpeechAssessmentKind.SPEECH_RECOGNIZED
    assert result is not None and result.transcript == "echo later later"
    assert recognizer.calls == 3
