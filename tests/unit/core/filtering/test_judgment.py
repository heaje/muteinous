from typing import Any

import pytest

from muteinous.core.filtering.effective import resolve
from muteinous.core.filtering.judgment import (
    JUDGE_INPUT_IDENTITY,
    MAX_CONTEXT_CHARS,
    MAX_NEIGHBOR_CHARS,
    JudgeIdentity,
    JudgeInferenceError,
    JudgeSetupBlocker,
    JudgeUnavailability,
    JudgmentCancelled,
    ModelDecision,
    Unconditional,
    Unresolved,
    classify_occurrences,
    native_text_segment,
    speech_segment,
)
from muteinous.core.filtering.matching import Matcher
from muteinous.core.filtering.settings import GlobalSettings
from muteinous.models.segment import SegmentKey
from muteinous.models.speech import SpeechAnalysisResult, WordTiming
from tests.support.context_judge import FakeJudge, FakeJudgeProvider
from tests.unit.core.filtering.test_matching import make_catalog


def setup_matcher(*, unconditional: bool = False) -> Matcher:
    entries: dict[
        str, list[tuple[str, str, str, int | None, dict[str, Any] | None]]
    ] = {
        "context": [("context-v", "blorf", "whole", None, {"contextual": True})],
    }
    if unconditional:
        entries["always"] = [("always-v", "plonk", "whole", None, None)]
        entries["phrase"] = [
            ("phrase-v", "blorf plonk", "phrase", None, {"contextual": True})
        ]
    catalog = make_catalog(entries)
    return Matcher(catalog, resolve(catalog.as_catalog(), GlobalSettings()))


def test_required_model_blockers_apply_with_and_without_candidates() -> None:
    matcher = setup_matcher()
    candidates = native_text_segment(matcher, SegmentKey("synthetic", "line"), "blorf")
    empty = native_text_segment(matcher, SegmentKey("synthetic", "empty"), "ordinary")
    for reason in JudgeUnavailability:
        for segment in (candidates, empty):
            judge = FakeJudge()
            provider = FakeJudgeProvider(judge, reason)
            with pytest.raises(JudgeSetupBlocker) as error:
                classify_occurrences(provider, (segment,))
            assert error.value.reason is reason
            assert provider.required
            assert judge.requests == []


def test_required_judge_even_without_context_and_keeps_unconditional_result() -> None:
    matcher = setup_matcher(unconditional=True)
    segment = native_text_segment(matcher, SegmentKey("synthetic", "line"), "plonk")
    judge = FakeJudge()
    result = classify_occurrences(FakeJudgeProvider(judge), (segment,))
    assert len(result.occurrences) == 1
    assert isinstance(result.occurrences[0].outcome, Unconditional)
    assert result.occurrences[0].request is None
    assert judge.requests == []
    assert result.input_identity == JUDGE_INPUT_IDENTITY


def test_repeated_text_occurrences_have_distinct_requests_and_answers() -> None:
    matcher = setup_matcher()
    segment = native_text_segment(
        matcher, SegmentKey("synthetic", "repeated"), "blorf then blorf"
    )
    judge = FakeJudge((0.9, 0.1))
    result = classify_occurrences(FakeJudgeProvider(judge), (segment,))
    assert len(result.occurrences) == 2
    assert [
        item.request.marked_context for item in result.occurrences if item.request
    ] == [
        "[[blorf]] then blorf",
        "blorf then [[blorf]]",
    ]
    assert [
        item.outcome.censor
        for item in result.occurrences
        if isinstance(item.outcome, ModelDecision)
    ] == [True, False]
    assert all(item.request is not None for item in result.occurrences)
    first_request = result.occurrences[0].request
    assert first_request is not None
    assert first_request.preceding is None
    assert first_request.following is None


def test_phrase_mark_and_unconditional_nested_occurrence_are_separate() -> None:
    matcher = setup_matcher(unconditional=True)
    segment = native_text_segment(
        matcher, SegmentKey("synthetic", "phrase"), "blorf plonk"
    )
    judge = FakeJudge()
    result = classify_occurrences(FakeJudgeProvider(judge), (segment,))
    assert any(isinstance(item.outcome, Unconditional) for item in result.occurrences)
    assert any(
        item.request is not None and item.request.marked_context == "[[blorf plonk]]"
        for item in result.occurrences
    )
    assert len(judge.requests) == 1


def test_audio_mark_sentence_context_and_bounded_neighbors() -> None:
    matcher = setup_matcher()
    text = "Before sentence. A smart-ass, blorf. After sentence."
    speech = SpeechAnalysisResult(
        SegmentKey("synthetic", "audio"),
        text,
        tuple(WordTiming(word) for word in text.split()),
        10.0,
    )
    segment = speech_segment(
        matcher,
        speech,
        preceding="p" * (MAX_NEIGHBOR_CHARS + 5),
        following="f" * (MAX_NEIGHBOR_CHARS + 5),
    )
    judge = FakeJudge()
    classify_occurrences(FakeJudgeProvider(judge), (segment,))
    request = judge.requests[0]
    assert request.context == "A smart-ass, blorf."
    assert request.marked_context == "A smart-ass, [[blorf]]."
    assert (
        request.preceding is not None and len(request.preceding) == MAX_NEIGHBOR_CHARS
    )
    assert (
        request.following is not None and len(request.following) == MAX_NEIGHBOR_CHARS
    )


def test_audio_mark_widens_inner_target_to_punctuated_recognized_word() -> None:
    catalog = make_catalog(
        {"compound": [("compound-v", "smart blorf", "phrase", 1, {"contextual": True})]}
    )
    matcher = Matcher(catalog, resolve(catalog.as_catalog(), GlobalSettings()))
    speech = SpeechAnalysisResult(
        SegmentKey("synthetic", "hyphenated"),
        "smart-blorf,",
        (WordTiming("smart-blorf,"),),
        1.0,
    )
    judge = FakeJudge()
    classify_occurrences(FakeJudgeProvider(judge), (speech_segment(matcher, speech),))
    assert judge.requests[0].marked_context == "[[smart-blorf]],"


def test_audio_whole_word_punctuation_trim_and_long_context_preserve_mark() -> None:
    matcher = setup_matcher()
    words = ("x" * 500, "smart-ass,", "blorf.", "y" * 500)
    speech = SpeechAnalysisResult(
        SegmentKey("synthetic", "long-audio"),
        " ".join(words),
        tuple(WordTiming(word) for word in words),
        10.0,
    )
    judge = FakeJudge()
    classify_occurrences(FakeJudgeProvider(judge), (speech_segment(matcher, speech),))
    request = judge.requests[0]
    assert request.marked_context == "smart-ass, [[blorf]]."
    assert len(request.context) <= MAX_CONTEXT_CHARS
    assert "x" * 50 not in request.context


def test_low_confidence_decisions_use_threshold_and_keep_unaligned_audio() -> None:
    matcher = setup_matcher()
    speech = SpeechAnalysisResult(
        SegmentKey("synthetic", "unaligned"),
        "blorf blorf",
        (
            WordTiming("blorf", alignment_score=0.0),
            WordTiming("blorf", alignment_score=0.99),
        ),
        2.0,
    )
    identity = JudgeIdentity("fake", "r2", "p", "v2", "rule", 0.7, 0.8)
    judge = FakeJudge((0.75, 0.65), identity)
    result = classify_occurrences(
        FakeJudgeProvider(judge),
        (speech_segment(matcher, speech),),
    )
    assert [item.outcome for item in result.occurrences] == [
        ModelDecision(True, 0.75, True),
        ModelDecision(False, 0.35, True),
    ]
    assert all(item.request is not None for item in result.occurrences)
    assert [
        item.request.marked_context for item in result.occurrences if item.request
    ] == ["[[blorf]] blorf", "blorf [[blorf]]"]


def test_long_unpunctuated_context_at_text_end_keeps_boundaries_and_mark() -> None:
    matcher = setup_matcher()
    text = "w " * 300 + "blorf now"
    segment = native_text_segment(matcher, SegmentKey("synthetic", "long-tail"), text)
    judge = FakeJudge()
    classify_occurrences(FakeJudgeProvider(judge), (segment,))
    request = judge.requests[0]
    assert len(request.context) <= MAX_CONTEXT_CHARS
    assert request.context.startswith("w ")
    assert request.context.endswith("blorf now")
    assert all(word == "w" for word in request.context.split()[:-2])
    assert "[[blorf]] now" in request.marked_context


def test_inference_failure_and_invalid_answers_are_unresolved_but_retained() -> None:
    matcher = setup_matcher()
    segment = native_text_segment(
        matcher, SegmentKey("synthetic", "failures"), "blorf blorf blorf"
    )

    def answers(request: object) -> float:
        if len(judge.requests) == 1:
            raise JudgeInferenceError("unavailable")
        return float("nan") if len(judge.requests) == 2 else 0.9

    judge = FakeJudge(answers)
    result = classify_occurrences(FakeJudgeProvider(judge), (segment,))
    assert len(result.occurrences) == 3
    assert [isinstance(item.outcome, Unresolved) for item in result.occurrences] == [
        True,
        True,
        False,
    ]
    assert len(result.unresolved) == 2


def test_cancellation_prevents_classification_result() -> None:
    matcher = setup_matcher()
    segment = native_text_segment(matcher, SegmentKey("synthetic", "cancel"), "blorf")
    with pytest.raises(JudgmentCancelled):
        classify_occurrences(FakeJudgeProvider(FakeJudge()), (segment,), lambda: True)
