from dataclasses import replace
from typing import Any

import pytest

from muteinous.core.audio.pcm import PCMFormat
from muteinous.core.filtering import settings
from muteinous.core.filtering.audio_edits import (
    AudioPlan,
    AudioPlanStatus,
    BlockReason,
    plan_audio_edits,
)
from muteinous.core.filtering.effective import EffectiveConfiguration, resolve
from muteinous.core.filtering.judgment import (
    ClassifiedOccurrence,
    Unconditional,
    classify_occurrences,
)
from muteinous.core.filtering.language import (
    LanguagePortion,
    SegmentLanguageOutcome,
    assess_language,
)
from muteinous.core.filtering.matching import Matcher
from muteinous.core.filtering.settings import AudioSettings, AudioStyle, GlobalSettings
from muteinous.core.scan import AudioMetadata, ScanResult
from muteinous.models.segment import Segment, SegmentKey
from muteinous.models.speech import SpeechAnalysisResult, WordTiming
from tests.support.context_judge import FakeJudge, FakeJudgeProvider
from tests.unit.core.filtering.test_matching import make_catalog

CatalogRows = dict[str, list[tuple[str, str, str, int | None, dict[str, Any] | None]]]


def _case(
    words: tuple[WordTiming, ...],
    *,
    catalog: CatalogRows | None = None,
    text: str | None = None,
    audio_enabled: bool = True,
    before_ms: int = 80,
    after_ms: int = 80,
    fade_ms: int = 8,
    answer: float | tuple[float, ...] = 0.9,
    language_portions: tuple[LanguagePortion, ...] | None = None,
    hint: str = "en",
) -> tuple[
    SpeechAnalysisResult,
    tuple[ClassifiedOccurrence, ...],
    EffectiveConfiguration,
    PCMFormat,
    SegmentLanguageOutcome,
]:
    key = SegmentKey("synthetic", "audio")
    transcript = text or " ".join(word.text for word in words)
    result = SpeechAnalysisResult(key, transcript, words, 3.0)
    catalog_obj = make_catalog(
        catalog or {"bad": [("bad-v", "blorf", "whole", None, {"contextual": True})]}
    )
    config = resolve(
        catalog_obj.as_catalog(),
        GlobalSettings(
            audio_enabled=audio_enabled,
            audio=AudioSettings(
                before_ms=before_ms, after_ms=after_ms, fade_ms=fade_ms
            ),
        ),
    )
    matcher = Matcher(catalog_obj, config)
    from muteinous.core.filtering.judgment import speech_segment

    segment = speech_segment(matcher, result)
    classified = classify_occurrences(
        FakeJudgeProvider(FakeJudge(answer)), (segment,)
    ).occurrences
    pcm = PCMFormat(100, 1, "s16", 300)
    scan = ScanResult(
        "synthetic",
        "source",
        (Segment("audio"),),
        {"audio": AudioMetadata("synthetic", pcm, None)},
        {"audio": frozenset()},
        {},
        {},
        {},
    )
    portions = {"audio": language_portions} if language_portions is not None else None
    language = assess_language(
        scan,
        segment_hints={"audio": hint} if hint else {},
        portions=portions,
    ).outcome("audio")
    return result, classified, config, pcm, language


def _plan(words: tuple[WordTiming, ...], **kwargs: Any) -> AudioPlan:
    result, classified, config, pcm, language = _case(words, **kwargs)
    return plan_audio_edits(
        result,
        classified,
        config=config,
        pcm=pcm,
        language=language,
    )


def test_neighbor_tail_branches_and_nondefault_margins() -> None:
    last = _plan((WordTiming("blorf", 0.5, 0.6),), before_ms=120, after_ms=30)
    assert last.instruction is not None
    assert last.instruction.cuts[0].start == 0.38
    assert last.instruction.cuts[0].end == 0.69

    for next_start, expected in (
        (0.9, 0.14),
        (0.72, 0.08),
        (0.64, 0.0),
    ):
        plan = _plan(
            (
                WordTiming("blorf", 0.5, 0.6),
                WordTiming("next", next_start, next_start + 0.05),
            )
        )
        assert plan.instruction is not None
        assert plan.instruction.cuts[0].end == pytest.approx(0.6 + expected)

    for next_timing in (
        WordTiming("next"),
        WordTiming("next", 0.6, 0.7),
        WordTiming("next", 0.55, 0.7),
    ):
        plan = _plan((WordTiming("blorf", 0.5, 0.6), next_timing))
        assert plan.instruction is not None
        assert plan.instruction.cuts[0].end == pytest.approx(0.68)


def test_phrase_is_single_span_and_any_untimed_phrase_word_blocks() -> None:
    phrase: CatalogRows = {"phrase": [("p-v", "blorf next", "phrase", None, None)]}
    result, classified, config, pcm, language = _case(
        (WordTiming("blorf", 0.5, 0.6), WordTiming("next", 0.7, 0.8)),
        catalog=phrase,
    )
    plan = plan_audio_edits(
        result, classified, config=config, pcm=pcm, language=language
    )
    assert plan.status == AudioPlanStatus.READY
    assert plan.instruction is not None
    assert len(plan.instruction.cuts) == 1
    assert (plan.instruction.cuts[0].word_start, plan.instruction.cuts[0].word_end) == (
        0.5,
        0.8,
    )
    unaligned = _plan(
        (WordTiming("blorf", 0.5, 0.6), WordTiming("next")),
        catalog=phrase,
    )
    assert unaligned.status == AudioPlanStatus.BLOCKED
    assert [item.reason for item in unaligned.blocked] == [BlockReason.UNALIGNED]


def test_keep_unresolved_unaligned_and_disabled_statuses() -> None:
    keep = _plan((WordTiming("blorf", 0.5, 0.6),), answer=0.1)
    assert keep.status == AudioPlanStatus.NO_EDIT
    unresolved = _plan((WordTiming("blorf", 0.5, 0.6),), answer=float("nan"))
    assert unresolved.status == AudioPlanStatus.BLOCKED
    assert unresolved.blocked[0].reason == BlockReason.JUDGMENT_UNRESOLVED
    unaligned = _plan((WordTiming("blorf"),))
    assert unaligned.status == AudioPlanStatus.BLOCKED
    assert unaligned.blocked[0].reason == BlockReason.UNALIGNED
    disabled = _plan((WordTiming("blorf"),), audio_enabled=False)
    assert disabled.status == AudioPlanStatus.DISABLED and not disabled.blocked


@pytest.mark.parametrize(
    ("rate", "style", "expected"),
    (
        (2000, AudioStyle.BEEP, AudioPlanStatus.RATE_TOO_LOW_FOR_BEEP),
        (2001, AudioStyle.BEEP, AudioPlanStatus.READY),
        (2000, AudioStyle.SILENCE, AudioPlanStatus.READY),
        (2000, AudioStyle.REVERSED, AudioPlanStatus.READY),
    ),
)
def test_plan_enforces_renderable_beep_rate(
    monkeypatch: pytest.MonkeyPatch,
    rate: int,
    style: AudioStyle,
    expected: AudioPlanStatus,
) -> None:
    monkeypatch.setattr(settings, "SELECTABLE_AUDIO_STYLES", frozenset(AudioStyle))
    result, classified, config, _, language = _case((WordTiming("blorf", 0.5, 0.6),))
    config = replace(config, audio=AudioSettings(style=style))
    pcm = PCMFormat(rate, 1, "s16", rate * 3)
    plan = plan_audio_edits(
        result, classified, config=config, pcm=pcm, language=language
    )
    assert plan.status is expected
    if expected is AudioPlanStatus.RATE_TOO_LOW_FOR_BEEP:
        assert plan.instruction is None
    else:
        assert plan.instruction is not None


def test_unconditional_occurrence_produces_ready_target_cut() -> None:
    result, classified, config, pcm, language = _case(
        (WordTiming("blorf", 0.5, 0.6),),
        catalog={"bad": [("bad-v", "blorf", "whole", None, None)]},
    )
    assert len(classified) == 1
    assert isinstance(classified[0].outcome, Unconditional)

    plan = plan_audio_edits(
        result, classified, config=config, pcm=pcm, language=language
    )
    assert plan.status == AudioPlanStatus.READY
    assert plan.instruction is not None
    assert len(plan.instruction.cuts) == 1
    cut = plan.instruction.cuts[0]
    assert (cut.start, cut.word_start, cut.word_end, cut.end) == pytest.approx(
        (0.42, 0.5, 0.6, 0.74)
    )


def test_unsupported_and_mixed_language_isolation() -> None:
    unsupported = _plan((WordTiming("blorf", 0.2, 0.3),), hint="ja")
    assert unsupported.status == AudioPlanStatus.NO_EDIT

    portions = (
        LanguagePortion("en", audio=(0.0, 1.5)),
        LanguagePortion("ja", audio=(1.5, 3.0)),
    )
    permitted = _plan(
        (WordTiming("blorf", 1.0, 1.1),),
        language_portions=portions,
        hint="",
    )
    assert permitted.status == AudioPlanStatus.READY
    protected = _plan(
        (WordTiming("blorf", 2.0, 2.1),),
        language_portions=portions,
        hint="",
    )
    assert protected.status == AudioPlanStatus.NO_EDIT
    crossing = _plan(
        (WordTiming("blorf", 1.42, 1.48),),
        language_portions=portions,
        hint="",
    )
    assert crossing.status == AudioPlanStatus.SKIPPED_INCOMPLETE_ISOLATION


def test_mixed_isolation_guard_includes_fade_extent() -> None:
    portions = (
        LanguagePortion("en", audio=(0.0, 1.5)),
        LanguagePortion("ja", audio=(1.5, 3.0)),
    )
    words = (WordTiming("blorf", 1.3, 1.45), WordTiming("next", 1.46, 1.6))
    with_fade = _plan(
        words,
        before_ms=0,
        after_ms=0,
        fade_ms=100,
        language_portions=portions,
        hint="",
    )
    assert with_fade.status == AudioPlanStatus.SKIPPED_INCOMPLETE_ISOLATION

    without_fade = _plan(
        words,
        before_ms=0,
        after_ms=0,
        fade_ms=0,
        language_portions=portions,
        hint="",
    )
    assert without_fade.status == AudioPlanStatus.READY


def test_overlapping_required_targets_join_before_padding_and_clip_edges() -> None:
    catalog = {
        "first": [("first-v", "blorf", "whole", None, None)],
        "second": [("second-v", "plonk", "whole", None, None)],
    }
    plan = _plan(
        (WordTiming("blorf", 0.05, 0.25), WordTiming("plonk", 0.2, 0.4)),
        catalog=catalog,
    )
    assert plan.instruction is not None
    assert len(plan.instruction.cuts) == 1
    assert (plan.instruction.cuts[0].start, plan.instruction.cuts[0].end) == (
        0.0,
        0.54,
    )
    assert (plan.instruction.cuts[0].word_start, plan.instruction.cuts[0].word_end) == (
        0.05,
        0.4,
    )


def test_repeated_words_are_separate_and_censored_neighbors_merge() -> None:
    repeated = _plan(
        (WordTiming("blorf", 0.2, 0.3), WordTiming("blorf", 0.8, 0.9)),
        text="blorf blorf",
    )
    assert repeated.instruction is not None
    assert len(repeated.instruction.cuts) == 2
    assert [cut.end for cut in repeated.instruction.cuts] == pytest.approx((0.44, 1.04))

    catalog: CatalogRows = {
        "first": [("first-v", "blorf", "whole", None, None)],
        "second": [("second-v", "plonk", "whole", None, None)],
    }
    adjacent = _plan(
        (WordTiming("blorf", 0.5, 0.6), WordTiming("plonk", 0.68, 0.78)),
        catalog=catalog,
        text="blorf plonk",
    )
    assert adjacent.instruction is not None
    assert len(adjacent.instruction.cuts) == 1
    cut = adjacent.instruction.cuts[0]
    assert (cut.start, cut.word_start, cut.word_end, cut.end) == pytest.approx(
        (0.42, 0.5, 0.78, 0.92)
    )


def test_clip_end_padding_is_clipped_and_missing_immediate_timing_is_not_skipped() -> (
    None
):
    last = _plan((WordTiming("blorf", 2.95, 3.0),))
    assert last.instruction is not None
    assert last.instruction.cuts[0].end == 3.0

    gap_catalog: CatalogRows = {
        "first": [("first-v", "blorf", "whole", None, None)],
        "later": [("later-v", "plonk", "whole", None, None)],
    }
    plan = _plan(
        (
            WordTiming("blorf", 0.5, 0.6),
            WordTiming("ordinary"),
            WordTiming("plonk", 1.0, 1.1),
        ),
        catalog=gap_catalog,
        text="blorf ordinary plonk",
    )
    assert plan.instruction is not None
    assert len(plan.instruction.cuts) == 2
    assert plan.instruction.cuts[0].end == pytest.approx(0.68)
