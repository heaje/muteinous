from dataclasses import replace
from typing import Any

from muteinous.core.audio.pcm import PCMFormat
from muteinous.core.filtering.audio_edits import plan_audio_edits
from muteinous.core.filtering.effective import resolve
from muteinous.core.filtering.judgment import (
    JudgeIdentity,
    native_text_segment,
    speech_segment,
)
from muteinous.core.filtering.language import LanguagePortion, assess_language
from muteinous.core.filtering.matching import Matcher
from muteinous.core.filtering.overrides import (
    apply_overrides,
    contextual_override,
)
from muteinous.core.filtering.reevaluation import (
    EditBasis,
    StaleReason,
    edit_basis,
    language_reassessment_needed,
    recalculate_filtering,
    stale_reasons,
)
from muteinous.core.filtering.results import evaluate_filtering
from muteinous.core.filtering.settings import (
    AudioSettings,
    GlobalSettings,
    TextStyle,
)
from muteinous.core.filtering.text_edits import plan_text_edits
from muteinous.core.scan import AudioMetadata, ScanResult
from muteinous.models.segment import Segment, SegmentKey
from muteinous.models.source import SourceAssetId, SourceFingerprint
from muteinous.models.speech import SpeechAnalysisResult, WordTiming
from tests.support.context_judge import FakeJudge, FakeJudgeProvider
from tests.unit.core.filtering.test_judgment import setup_matcher
from tests.unit.core.filtering.test_matching import make_catalog

SOURCE = {"line": {SourceAssetId("asset"): SourceFingerprint("synthetic:v1")}}
IDENTITY = JudgeIdentity("fake", "1", "p", "1", "rule", 0.5, 0.7)


def _scan(*, mixed: bool = False, text: str = "blorf") -> tuple[ScanResult, Any]:
    pcm = PCMFormat(100, 1, "s16", 100)
    scan = ScanResult(
        "content",
        "source",
        (Segment("line"),),
        {"line": AudioMetadata("synthetic", pcm, None)},
        {"line": frozenset()},
        {},
        {},
        {},
    )
    portions = (
        {
            "line": (
                LanguagePortion("en", audio=(0.0, 0.4), text=(0, 4)),
                LanguagePortion("ja", audio=(0.4, 1.0), text=(4, len(text))),
            )
        }
        if mixed
        else None
    )
    assessment = assess_language(
        scan,
        segment_hints={} if mixed else {"line": "en"},
        portions=portions,
        source_texts={"line": text},
    )
    return scan, assessment


def _text_basis(
    matcher: Matcher,
    config: Any,
    classified: tuple[Any, ...],
    *,
    text: str = "blorf",
    source: str = "synthetic:v1",
    style: TextStyle = TextStyle.ASTERISKS,
    mixed: bool = False,
    unevaluated: tuple[str, ...] = (),
) -> EditBasis:
    _, assessment = _scan(mixed=mixed, text=text)
    plan = plan_text_edits(
        SegmentKey("content", "line"),
        text,
        classified,
        assessment.outcome("line"),
        enabled=True,
        style=style,
    )
    return edit_basis(
        config,
        assessment,
        {SourceAssetId("asset"): SourceFingerprint(source)},
        text=(plan,),
        unevaluated=unevaluated,
    )


def test_judge_revision_same_edits_and_unconditional_recalculation() -> None:
    matcher = setup_matcher()
    segment = native_text_segment(matcher, SegmentKey("content", "line"), "blorf")
    first = evaluate_filtering(
        FakeJudgeProvider(FakeJudge(0.9)), matcher.config, "content", (segment,), SOURCE
    )
    second = evaluate_filtering(
        FakeJudgeProvider(
            FakeJudge(0.9, identity=replace(IDENTITY, model_revision="2"))
        ),
        matcher.config,
        "content",
        (segment,),
        SOURCE,
    )
    a = _text_basis(matcher, matcher.config, first.classification.occurrences)
    b = _text_basis(matcher, matcher.config, second.classification.occurrences)
    assert stale_reasons(a, b) == ()

    unconditional = setup_matcher(unconditional=True)
    only = native_text_segment(unconditional, SegmentKey("content", "line"), "plonk")
    recalculated = recalculate_filtering(
        IDENTITY,
        unconditional.config,
        "content",
        (only,),
        SOURCE,
    )
    before = _text_basis(unconditional, unconditional.config, recalculated.classified)
    changed_catalog = make_catalog(
        {
            "always": [("always-v", "plonk", "whole", None, None)],
            "phrase": [
                ("phrase-v", "blorf plonk", "phrase", None, {"contextual": True})
            ],
            "unrelated": [("unrelated-v", "different", "whole", None, None)],
        }
    )
    changed_config = resolve(changed_catalog.as_catalog(), GlobalSettings())
    changed_matcher = Matcher(changed_catalog, changed_config)
    changed_segment = native_text_segment(
        changed_matcher, SegmentKey("content", "line"), "plonk"
    )
    changed_recalculated = recalculate_filtering(
        IDENTITY,
        changed_config,
        "content",
        (changed_segment,),
        SOURCE,
    )
    after = _text_basis(
        changed_matcher, changed_config, changed_recalculated.classified
    )
    assert unconditional.config.policy_fingerprint != changed_config.policy_fingerprint
    assert recalculated.pending == ()
    assert changed_recalculated.pending == ()
    assert stale_reasons(before, after) == ()


def test_contextual_overrides_change_edits_and_reactivate() -> None:
    matcher = setup_matcher()
    segment = native_text_segment(matcher, SegmentKey("content", "line"), "blorf")
    evaluation = evaluate_filtering(
        FakeJudgeProvider(FakeJudge(0.9)), matcher.config, "content", (segment,), SOURCE
    )
    censor = contextual_override(
        evaluation.result, evaluation.result.occurrences[0], censor=False
    )
    kept = apply_overrides(evaluation, (censor,))
    original_basis = _text_basis(
        matcher, matcher.config, evaluation.classification.occurrences
    )
    keep_basis = _text_basis(matcher, matcher.config, kept.classified)
    assert stale_reasons(original_basis, keep_basis) == (StaleReason.EDITS_CHANGED,)
    assert stale_reasons(keep_basis, original_basis) == (StaleReason.EDITS_CHANGED,)
    reset_basis = _text_basis(
        matcher, matcher.config, evaluation.classification.occurrences
    )
    assert stale_reasons(original_basis, reset_basis) == ()

    changed_segment = native_text_segment(
        matcher, SegmentKey("content", "line"), "blorf calm"
    )
    changed = evaluate_filtering(
        FakeJudgeProvider(FakeJudge(0.9)),
        matcher.config,
        "content",
        (changed_segment,),
        SOURCE,
    )
    inactive = apply_overrides(changed, (censor,))
    assert inactive.inactive == (censor,)
    assert stale_reasons(
        keep_basis,
        _text_basis(matcher, matcher.config, inactive.classified, text="blorf calm"),
    ) == (StaleReason.EDITS_CHANGED,)
    returned = evaluate_filtering(
        FakeJudgeProvider(FakeJudge(0.9)), matcher.config, "content", (segment,), SOURCE
    )
    active = apply_overrides(returned, (censor,))
    assert active.occurrences[0].override == censor
    assert (
        stale_reasons(
            keep_basis, _text_basis(matcher, matcher.config, active.classified)
        )
        == ()
    )

    audio = SpeechAnalysisResult(
        SegmentKey("content", "line"),
        "blorf",
        (WordTiming("blorf", 0.2, 0.4),),
        1.0,
    )
    audio_segment = speech_segment(matcher, audio)
    audio_eval = evaluate_filtering(
        FakeJudgeProvider(FakeJudge(0.9)),
        matcher.config,
        "content",
        (audio_segment,),
        SOURCE,
    )
    audio_choice = contextual_override(
        audio_eval.result, audio_eval.result.occurrences[0], censor=False
    )
    _, assessment = _scan()
    pcm = PCMFormat(100, 1, "s16", 100)
    censor_plan = plan_audio_edits(
        audio,
        audio_eval.classification.occurrences,
        config=matcher.config,
        pcm=pcm,
        language=assessment.outcome("line"),
    )
    keep_applied = apply_overrides(audio_eval, (audio_choice,))
    keep_plan = plan_audio_edits(
        audio,
        keep_applied.classified,
        config=matcher.config,
        pcm=pcm,
        language=assessment.outcome("line"),
    )
    censor_basis = edit_basis(
        matcher.config, assessment, SOURCE["line"], audio=(censor_plan,)
    )
    keep_audio_basis = edit_basis(
        matcher.config, assessment, SOURCE["line"], audio=(keep_plan,)
    )
    assert stale_reasons(censor_basis, keep_audio_basis) == (StaleReason.EDITS_CHANGED,)


def test_pending_saved_override_unaligned_audio_and_unevaluated() -> None:
    matcher = setup_matcher()
    segment = native_text_segment(matcher, SegmentKey("content", "line"), "blorf")
    evaluation = evaluate_filtering(
        FakeJudgeProvider(FakeJudge(0.9)), matcher.config, "content", (segment,), SOURCE
    )
    override = contextual_override(
        evaluation.result, evaluation.result.occurrences[0], censor=False
    )
    new_identity = replace(IDENTITY, model_revision="new")
    pending = recalculate_filtering(
        new_identity,
        matcher.config,
        "content",
        (segment,),
        SOURCE,
        previous=evaluation.result,
    )
    unresolved_basis = _text_basis(matcher, matcher.config, pending.classified)
    assert pending.pending
    assert stale_reasons(
        _text_basis(matcher, matcher.config, evaluation.classification.occurrences),
        unresolved_basis,
    ) == (StaleReason.EDITS_UNKNOWN,)
    resolved = recalculate_filtering(
        new_identity,
        matcher.config,
        "content",
        (segment,),
        SOURCE,
        previous=evaluation.result,
        overrides=(override,),
    )
    assert not resolved.pending
    assert _text_basis(matcher, matcher.config, resolved.classified).edits is not None

    audio_matcher = setup_matcher()
    speech = SpeechAnalysisResult(
        SegmentKey("content", "line"),
        "blorf",
        (WordTiming("blorf", None, None),),
        1.0,
    )
    audio_segment = speech_segment(audio_matcher, speech)
    audio_eval = evaluate_filtering(
        FakeJudgeProvider(FakeJudge(0.9)),
        audio_matcher.config,
        "content",
        (audio_segment,),
        SOURCE,
    )
    _, assessment = _scan()
    blocked = plan_audio_edits(
        speech,
        audio_eval.classification.occurrences,
        config=audio_matcher.config,
        pcm=PCMFormat(100, 1, "s16", 100),
        language=assessment.outcome("line"),
    )
    assert (
        edit_basis(
            audio_matcher.config, assessment, SOURCE["line"], audio=(blocked,)
        ).edits
        is None
    )
    assert (
        _text_basis(
            matcher,
            matcher.config,
            evaluation.classification.occurrences,
            unevaluated=("other",),
        ).edits
        is None
    )


def test_audio_settings_and_text_style_edit_outcomes() -> None:
    matcher = setup_matcher()
    speech = SpeechAnalysisResult(
        SegmentKey("content", "line"),
        "blorf",
        (WordTiming("blorf", 0.2, 0.4),),
        1.0,
    )
    segment = speech_segment(matcher, speech)
    evaluation = evaluate_filtering(
        FakeJudgeProvider(FakeJudge(0.9)), matcher.config, "content", (segment,), SOURCE
    )
    _, assessment = _scan()
    pcm = PCMFormat(100, 1, "s16", 100)
    plan = plan_audio_edits(
        speech,
        evaluation.classification.occurrences,
        config=matcher.config,
        pcm=pcm,
        language=assessment.outcome("line"),
    )
    first = edit_basis(matcher.config, assessment, SOURCE["line"], audio=(plan,))
    changed_config = replace(
        matcher.config, audio=AudioSettings(before_ms=100, after_ms=80, fade_ms=8)
    )
    changed_plan = plan_audio_edits(
        speech,
        evaluation.classification.occurrences,
        config=changed_config,
        pcm=pcm,
        language=assessment.outcome("line"),
    )
    second = edit_basis(
        changed_config, assessment, SOURCE["line"], audio=(changed_plan,)
    )
    assert stale_reasons(first, second) == (
        StaleReason.AUDIO_SETTINGS,
        StaleReason.EDITS_CHANGED,
    )
    no_audio = edit_basis(matcher.config, assessment, SOURCE["line"])
    other_audio = edit_basis(changed_config, assessment, SOURCE["line"])
    assert stale_reasons(no_audio, other_audio) == (StaleReason.AUDIO_SETTINGS,)

    text_segment = native_text_segment(matcher, SegmentKey("content", "line"), "blorf")
    text_eval = evaluate_filtering(
        FakeJudgeProvider(FakeJudge(0.9)),
        matcher.config,
        "content",
        (text_segment,),
        SOURCE,
    )
    a = _text_basis(matcher, matcher.config, text_eval.classification.occurrences)
    b = _text_basis(
        matcher,
        matcher.config,
        text_eval.classification.occurrences,
        style=TextStyle.FIRST_LETTER_VISIBLE,
    )
    assert stale_reasons(a, b) == (StaleReason.EDITS_CHANGED,)


def test_language_skip_drops_both_modalities_and_source_changes_are_stale() -> None:
    matcher = setup_matcher()
    segment = native_text_segment(matcher, SegmentKey("content", "line"), "blorf")
    evaluation = evaluate_filtering(
        FakeJudgeProvider(FakeJudge(0.9)), matcher.config, "content", (segment,), SOURCE
    )
    _, mixed_assessment = _scan(mixed=True)
    keep_evaluation = evaluate_filtering(
        FakeJudgeProvider(FakeJudge(0.1)), matcher.config, "content", (segment,), SOURCE
    )
    keep_plan = plan_text_edits(
        SegmentKey("content", "line"),
        "blorf",
        keep_evaluation.classification.occurrences,
        mixed_assessment.outcome("line"),
        enabled=True,
        style=TextStyle.ASTERISKS,
    )
    required_plan = plan_text_edits(
        SegmentKey("content", "line"),
        "blorf",
        evaluation.classification.occurrences,
        mixed_assessment.outcome("line"),
        enabled=True,
        style=TextStyle.ASTERISKS,
    )
    before_basis = edit_basis(
        matcher.config, mixed_assessment, SOURCE["line"], text=(keep_plan,)
    )
    after_basis = edit_basis(
        matcher.config, mixed_assessment, SOURCE["line"], text=(required_plan,)
    )
    assert keep_plan.edits == ()
    assert required_plan.status.value == "not-isolated"
    assert required_plan.edits == ()
    assert stale_reasons(before_basis, after_basis) == (StaleReason.LANGUAGE,)
    ordinary = _text_basis(
        matcher, matcher.config, evaluation.classification.occurrences
    )
    changed_source = _text_basis(
        matcher,
        matcher.config,
        evaluation.classification.occurrences,
        source="synthetic:v2",
    )
    assert stale_reasons(ordinary, changed_source) == (StaleReason.SOURCE,)
    assert language_reassessment_needed(replace(ordinary, language_rules="0" * 64))

    speech = SpeechAnalysisResult(
        SegmentKey("content", "line"),
        "blorf",
        (WordTiming("blorf", 0.2, 0.4),),
        1.0,
    )
    audio_segment = speech_segment(matcher, speech)
    audio_eval = evaluate_filtering(
        FakeJudgeProvider(FakeJudge(0.9)),
        matcher.config,
        "content",
        (audio_segment,),
        SOURCE,
    )
    portions = {
        "line": (
            LanguagePortion("en", audio=(0.0, 0.15), text=(0, 5)),
            LanguagePortion("ja", audio=(0.7, 1.0), text=(5, 6)),
        )
    }
    scan, _ = _scan(mixed=True, text="blorf!")
    mixed_assessment = assess_language(
        scan,
        segment_hints={},
        portions=portions,
        source_texts={"line": "blorf!"},
    )
    audio_skip = plan_audio_edits(
        speech,
        audio_eval.classification.occurrences,
        config=matcher.config,
        pcm=PCMFormat(100, 1, "s16", 100),
        language=mixed_assessment.outcome("line"),
    )
    text_edit = plan_text_edits(
        SegmentKey("content", "line"),
        "blorf!",
        evaluation.classification.occurrences,
        mixed_assessment.outcome("line"),
        enabled=True,
        style=TextStyle.ASTERISKS,
    )
    assert audio_skip.status.value == "skipped-incomplete-isolation"
    assert text_edit.edits
    combined = edit_basis(
        matcher.config,
        mixed_assessment,
        SOURCE["line"],
        audio=(audio_skip,),
        text=(text_edit,),
    )
    no_plan_basis = edit_basis(matcher.config, mixed_assessment, SOURCE["line"])
    assert combined.edits == no_plan_basis.edits


def test_edit_basis_source_change_missing_and_extra_assets() -> None:
    matcher = setup_matcher()
    segment = native_text_segment(matcher, SegmentKey("content", "line"), "blorf")
    evaluation = evaluate_filtering(
        FakeJudgeProvider(FakeJudge(0.9)), matcher.config, "content", (segment,), SOURCE
    )
    base = _text_basis(matcher, matcher.config, evaluation.classification.occurrences)
    changed = _text_basis(
        matcher,
        matcher.config,
        evaluation.classification.occurrences,
        source="synthetic:v2",
    )
    _, assessment = _scan()
    text_plan = plan_text_edits(
        SegmentKey("content", "line"),
        "blorf",
        evaluation.classification.occurrences,
        assessment.outcome("line"),
        enabled=True,
        style=TextStyle.ASTERISKS,
    )
    extra = edit_basis(
        matcher.config,
        assessment,
        {
            **SOURCE["line"],
            SourceAssetId("extra"): SourceFingerprint("synthetic:extra"),
        },
        text=(text_plan,),
    )
    missing = edit_basis(matcher.config, assessment, {}, text=(text_plan,))
    assert stale_reasons(base, changed) == (StaleReason.SOURCE,)
    assert stale_reasons(base, missing) == (StaleReason.SOURCE,)
    assert stale_reasons(base, extra) == ()
