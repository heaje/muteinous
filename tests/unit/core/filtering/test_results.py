from dataclasses import Field, fields, replace
from typing import Any, cast

import pytest

import muteinous.core.filtering.results as results
from muteinous.core.filtering.judgment import (
    JUDGE_INPUT_IDENTITY,
    JudgeIdentity,
    JudgeInferenceError,
    JudgeRequest,
    JudgeSegment,
    JudgeSetupBlocker,
    JudgeUnavailability,
    Unconditional,
    native_text_segment,
    speech_segment,
)
from muteinous.core.filtering.matching import Match, Matcher, Occurrence
from muteinous.core.filtering.results import (
    _input_hash,
    evaluate_filtering,
    filtering_signature,
)
from muteinous.models.segment import SegmentKey
from muteinous.models.source import SourceAssetId, SourceFingerprint
from muteinous.models.speech import SpeechAnalysisResult, WordTiming
from tests.support.context_judge import FakeJudge, FakeJudgeProvider
from tests.unit.core.filtering.test_judgment import setup_matcher


def _source(
    *, line: str = "one", other: str = "one"
) -> dict[str, dict[SourceAssetId, SourceFingerprint]]:
    return {
        "line": {SourceAssetId("asset"): SourceFingerprint(line)},
        "other": {SourceAssetId("asset"): SourceFingerprint(other)},
    }


def _segment(matcher: Matcher, segment_id: str, text: str) -> JudgeSegment:
    return native_text_segment(matcher, SegmentKey("synthetic", segment_id), text)


def test_input_hash_pins_persisted_judge_request_identity() -> None:
    occurrence = Occurrence(
        SegmentKey("content-1", "line-2"),
        "text",
        4,
        8,
        "entry-1",
        "variant-1",
        Match(
            "entry-1",
            "variant-1",
            4,
            8,
            4,
            8,
            (("profanity", "moderate"),),
            True,
            False,
            (("catalog-1", "version-1"),),
        ),
    )
    request = JudgeRequest(
        occurrence,
        "calm blorf now",
        5,
        10,
        ("profanity-mild",),
        "speaker-a",
        "previous line",
        "next line",
    )
    assert (
        _input_hash(request)
        == "9165752cd44e3f9dde37246aa7442689cb133d219184c3bd1a3b3b3304abc0e8"
    )


@pytest.mark.parametrize("field", fields(JudgeIdentity), ids=lambda item: item.name)
def test_signature_changes_for_each_judge_identity_field(field: Field[Any]) -> None:
    matcher = setup_matcher()
    identity = FakeJudge().identity
    current_value = getattr(identity, field.name)
    changed_value: Any = (
        "changed" if isinstance(current_value, str) else current_value + 0.1
    )
    changed = replace(identity, **cast(dict[str, Any], {field.name: changed_value}))
    assert filtering_signature(changed, matcher.config) != filtering_signature(
        identity, matcher.config
    )


def test_signature_tracks_input_identity_catalog_and_policy(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    matcher = setup_matcher()
    judge = FakeJudge().identity
    base = filtering_signature(judge, matcher.config)
    monkeypatch.setattr(results, "JUDGE_INPUT_IDENTITY", JUDGE_INPUT_IDENTITY + "-new")
    assert filtering_signature(judge, matcher.config) != base
    monkeypatch.setattr(results, "JUDGE_INPUT_IDENTITY", JUDGE_INPUT_IDENTITY)
    monkeypatch.setattr(results, "MATCH_RULES_IDENTITY", "match-rules-next")
    assert filtering_signature(judge, matcher.config) != base
    monkeypatch.setattr(results, "MATCH_RULES_IDENTITY", "match-rules-1")
    for changed in (
        replace(matcher.config, catalog_id="different"),
        replace(matcher.config, catalog_version="different"),
        replace(matcher.config, catalog_content_hash="different"),
        replace(matcher.config, preset_id="different"),
    ):
        assert filtering_signature(judge, changed) != filtering_signature(
            judge, matcher.config
        )


def test_previous_match_rules_identity_is_not_reused(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    matcher = setup_matcher()
    segment = _segment(matcher, "line", "blorf")
    judge = FakeJudge()
    provider = FakeJudgeProvider(judge)
    monkeypatch.setattr(results, "MATCH_RULES_IDENTITY", "match-rules-2")
    old = evaluate_filtering(
        provider, matcher.config, "synthetic", (segment,), _source()
    )
    monkeypatch.undo()
    current = evaluate_filtering(
        provider,
        matcher.config,
        "synthetic",
        (segment,),
        _source(),
        previous=old.result,
    )
    assert current.result.signature != old.result.signature
    assert len(judge.requests) == 2


def test_signature_ignores_audio_margin_and_text_enablement() -> None:
    matcher = setup_matcher()
    judge = FakeJudge().identity
    base = filtering_signature(judge, matcher.config)
    audio = replace(matcher.config, audio=replace(matcher.config.audio, before_ms=17))
    text = replace(matcher.config, text_enabled=not matcher.config.text_enabled)
    assert filtering_signature(judge, audio) == base
    assert filtering_signature(judge, text) == base


def test_signature_change_rejudges_and_unchanged_result_reuses() -> None:
    matcher = setup_matcher()
    segment = _segment(matcher, "line", "blorf")
    judge = FakeJudge()
    provider = FakeJudgeProvider(judge)
    first = evaluate_filtering(
        provider, matcher.config, "synthetic", (segment,), _source()
    )
    reused = evaluate_filtering(
        provider,
        matcher.config,
        "synthetic",
        (segment,),
        _source(),
        previous=first.result,
    )
    assert len(judge.requests) == 1
    assert reused.result.occurrences == first.result.occurrences
    revision = replace(judge.identity, model_revision="2")
    judge.identity = revision
    changed = evaluate_filtering(
        provider,
        matcher.config,
        "synthetic",
        (segment,),
        _source(),
        previous=first.result,
    )
    assert len(judge.requests) == 2
    assert changed.result.signature != first.result.signature


def test_segment_text_source_and_repeated_occurrences_reuse_independently() -> None:
    matcher = setup_matcher()
    first, second = (
        _segment(matcher, "line", "blorf"),
        _segment(matcher, "other", "blorf"),
    )
    judge = FakeJudge()
    provider = FakeJudgeProvider(judge)
    saved = evaluate_filtering(
        provider, matcher.config, "synthetic", (first, second), _source()
    )
    evaluate_filtering(
        provider,
        matcher.config,
        "synthetic",
        (_segment(matcher, "line", "blorf!"), second),
        _source(),
        previous=saved.result,
    )
    assert len(judge.requests) == 3
    changed_source = evaluate_filtering(
        provider,
        matcher.config,
        "synthetic",
        (first, second),
        _source(line="two"),
        previous=saved.result,
    )
    assert len(judge.requests) == 4
    repeated = _segment(matcher, "line", "blorf then blorf")
    two = evaluate_filtering(
        provider, matcher.config, "synthetic", (repeated,), _source(), previous=None
    )
    calls = len(judge.requests)
    again = evaluate_filtering(
        provider,
        matcher.config,
        "synthetic",
        (repeated,),
        _source(),
        previous=two.result,
    )
    assert len(two.result.occurrences) == 2
    assert two.result.occurrences[0] != two.result.occurrences[1]
    assert len(judge.requests) == calls
    assert again.result.occurrences == two.result.occurrences
    assert changed_source.result.sources["line"] != saved.result.sources["line"]


def test_audio_timing_does_not_change_input_but_context_text_does() -> None:
    matcher = setup_matcher()
    judge = FakeJudge()
    provider = FakeJudgeProvider(judge)
    sources = _source()
    first_speech = SpeechAnalysisResult(
        SegmentKey("synthetic", "line"),
        "calm blorf",
        (WordTiming("calm", 1.0, 1.2), WordTiming("blorf", 1.3, 1.6)),
        3.0,
    )
    first = evaluate_filtering(
        provider,
        matcher.config,
        "synthetic",
        (speech_segment(matcher, first_speech),),
        sources,
    )
    retimed_speech = SpeechAnalysisResult(
        SegmentKey("synthetic", "line"),
        "calm blorf",
        (WordTiming("calm", None, None), WordTiming("blorf", 2.1, 2.5)),
        3.0,
    )
    retimed = evaluate_filtering(
        provider,
        matcher.config,
        "synthetic",
        (speech_segment(matcher, retimed_speech),),
        sources,
        previous=first.result,
    )
    assert len(judge.requests) == 1
    assert retimed.result.occurrences == first.result.occurrences
    changed_speech = SpeechAnalysisResult(
        SegmentKey("synthetic", "line"),
        "quiet blorf",
        (WordTiming("quiet", None, None), WordTiming("blorf", 2.1, 2.5)),
        3.0,
    )
    evaluate_filtering(
        provider,
        matcher.config,
        "synthetic",
        (speech_segment(matcher, changed_speech),),
        sources,
        previous=first.result,
    )
    assert len(judge.requests) == 2


def test_unresolved_retries_and_unconditional_is_not_judged() -> None:
    matcher = setup_matcher(unconditional=True)
    contextual = _segment(matcher, "line", "blorf")
    always = _segment(matcher, "other", "plonk")

    def fail(_request: object) -> float:
        raise JudgeInferenceError("offline")

    judge = FakeJudge(fail)
    provider = FakeJudgeProvider(judge)
    first = evaluate_filtering(
        provider, matcher.config, "synthetic", (contextual, always), _source()
    )
    assert len(first.result.unresolved) == 1
    assert isinstance(first.result.occurrences[1].outcome, Unconditional)
    assert first.result.occurrences[1].input_sha256 is None
    evaluate_filtering(
        provider,
        matcher.config,
        "synthetic",
        (contextual, always),
        _source(),
        previous=first.result,
    )
    assert len(judge.requests) == 2


def test_invalid_previous_content_and_missing_sources_are_rejected() -> None:
    matcher = setup_matcher()
    segment = _segment(matcher, "line", "blorf")
    foreign_content_segment = native_text_segment(
        matcher, SegmentKey("other-content", "line"), "blorf"
    )
    fake = FakeJudge()
    provider = FakeJudgeProvider(fake)
    first = evaluate_filtering(
        provider, matcher.config, "synthetic", (segment,), _source()
    )
    evaluate_filtering(
        provider,
        matcher.config,
        "synthetic",
        (segment,),
        _source(),
        previous=replace(first.result, content_id="other"),
    )
    assert len(fake.requests) == 2
    with pytest.raises(ValueError):
        evaluate_filtering(
            provider,
            matcher.config,
            "synthetic",
            (foreign_content_segment,),
            _source(),
        )
    with pytest.raises(ValueError):
        evaluate_filtering(
            provider,
            matcher.config,
            "synthetic",
            (_segment(matcher, "wrong", "blorf"),),
            _source(),
        )
    with pytest.raises(ValueError):
        evaluate_filtering(provider, matcher.config, "synthetic", (segment,), {})
    with pytest.raises(ValueError):
        evaluate_filtering(
            provider, matcher.config, "synthetic", (segment,), {"line": {}}
        )


def test_required_judge_gate_blocks_even_if_previous_matches() -> None:
    matcher = setup_matcher()
    segment = _segment(matcher, "line", "blorf")
    judge = FakeJudge()
    first = evaluate_filtering(
        FakeJudgeProvider(judge), matcher.config, "synthetic", (segment,), _source()
    )
    blocked = FakeJudgeProvider(judge, JudgeUnavailability.MISSING)
    with pytest.raises(JudgeSetupBlocker):
        evaluate_filtering(
            blocked,
            matcher.config,
            "synthetic",
            (segment,),
            _source(),
            previous=first.result,
        )
    assert blocked.required
