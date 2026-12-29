from dataclasses import replace
from pathlib import Path

import pytest

from muteinous.core.audio.pcm import PCMFormat
from muteinous.core.filtering.audio_edits import AudioPlanStatus, plan_audio_edits
from muteinous.core.filtering.effective import resolve
from muteinous.core.filtering.judgment import (
    JudgeIdentity,
    JudgeInferenceError,
    JudgeSegment,
    ModelDecision,
    Unresolved,
    native_text_segment,
    speech_segment,
)
from muteinous.core.filtering.language.outcome import (
    CoverageStatus,
    Eligibility,
    EvidenceBasis,
    LanguageVerdict,
    SegmentLanguageOutcome,
)
from muteinous.core.filtering.matching import Matcher
from muteinous.core.filtering.overrides import (
    OverrideApplication,
    OverrideProvenance,
    apply_overrides,
    contextual_override,
)
from muteinous.core.filtering.results import FilteringEvaluation, evaluate_filtering
from muteinous.core.filtering.settings import GlobalSettings, Preference, TextStyle
from muteinous.core.filtering.text_edits import TextEditPlan, plan_text_edits
from muteinous.infrastructure.persistence.contextual_overrides import (
    load_overrides,
    set_override,
)
from muteinous.models.segment import SegmentKey
from muteinous.models.source import SourceAssetId, SourceFingerprint
from muteinous.models.speech import SpeechAnalysisResult, WordTiming
from tests.support.context_judge import FakeJudge, FakeJudgeProvider
from tests.unit.core.filtering.test_judgment import setup_matcher
from tests.unit.core.filtering.test_matching import make_catalog


@pytest.mark.parametrize(
    ("probability", "choice", "model_censor", "confidence", "low"),
    [
        (0.9, False, True, 0.9, False),
        (0.6, False, True, 0.6, True),
        (0.1, True, False, 0.9, False),
        (0.4, True, False, 0.6, True),
    ],
)
def test_override_keeps_model_view_and_changes_edit_plan(
    probability: float, choice: bool, model_censor: bool, confidence: float, low: bool
) -> None:
    matcher = setup_matcher()
    segment = native_text_segment(matcher, SegmentKey("content", "line"), "blorf")
    result = evaluate_filtering(
        FakeJudgeProvider(FakeJudge(probability)),
        matcher.config,
        "content",
        (segment,),
        {"line": {SourceAssetId("asset"): SourceFingerprint("source")}},
    )
    saved = result.result.occurrences[0]
    override = contextual_override(result.result, saved, censor=choice)
    application = apply_overrides(result, (override,))
    original = application.occurrences[0].original.outcome
    assert isinstance(original, ModelDecision)
    assert original.censor is model_censor
    assert application.occurrences[0].effective.outcome == ModelDecision(
        choice, confidence, low
    )
    assert application.occurrences[0].provenance is OverrideProvenance.CURRENT
    assert result.result.occurrences[0].outcome == original
    plan = plan_text_edits(
        SegmentKey("content", "line"),
        "blorf",
        application.classified,
        SegmentLanguageOutcome(
            "line",
            LanguageVerdict.ENGLISH,
            EvidenceBasis.SEGMENT_METADATA,
            Eligibility.FULL,
            Eligibility.FULL,
            CoverageStatus.VERIFIED_ENGLISH,
            None,
            None,
            (),
            (),
            (),
            (),
        ),
        enabled=True,
        style=TextStyle.ASTERISKS,
    )
    assert bool(plan.edits) is choice
    assert not application.inactive


def test_unconditional_occurrence_cannot_be_overridden() -> None:
    matcher = setup_matcher(unconditional=True)
    segment = native_text_segment(matcher, SegmentKey("content", "line"), "plonk")
    evaluation = evaluate_filtering(
        FakeJudgeProvider(FakeJudge()),
        matcher.config,
        "content",
        (segment,),
        {"line": {SourceAssetId("asset"): SourceFingerprint("source")}},
    )
    with pytest.raises(ValueError):
        contextual_override(
            evaluation.result, evaluation.result.occurrences[0], censor=False
        )


def _language() -> SegmentLanguageOutcome:
    return SegmentLanguageOutcome(
        "line",
        LanguageVerdict.ENGLISH,
        EvidenceBasis.SEGMENT_METADATA,
        Eligibility.FULL,
        Eligibility.FULL,
        CoverageStatus.VERIFIED_ENGLISH,
        None,
        None,
        (),
        (),
        (),
        (),
    )


def _plan(
    evaluation: FilteringEvaluation,
    application: OverrideApplication,
    text: str = "blorf",
    segment_id: str = "line",
) -> TextEditPlan:
    return plan_text_edits(
        SegmentKey("content", segment_id),
        text,
        application.classified,
        _language(),
        enabled=True,
        style=TextStyle.ASTERISKS,
    )


def test_stale_source_context_and_match_identity_are_inactive() -> None:
    matcher = setup_matcher()
    source = {"line": {SourceAssetId("asset"): SourceFingerprint("v1")}}
    segment = native_text_segment(matcher, SegmentKey("content", "line"), "blorf")
    first = evaluate_filtering(
        FakeJudgeProvider(FakeJudge(0.9)), matcher.config, "content", (segment,), source
    )
    record = contextual_override(
        first.result, first.result.occurrences[0], censor=False
    )
    cases = (
        evaluate_filtering(
            FakeJudgeProvider(FakeJudge(0.9)),
            matcher.config,
            "content",
            (segment,),
            {"line": {SourceAssetId("asset"): SourceFingerprint("v2")}},
        ),
        evaluate_filtering(
            FakeJudgeProvider(FakeJudge(0.9)),
            matcher.config,
            "content",
            (
                native_text_segment(
                    matcher, SegmentKey("content", "line"), "calm blorf"
                ),
            ),
            source,
        ),
    )
    other_catalog = make_catalog(
        {"different": [("different-v", "blorf", "whole", None, {"contextual": True})]}
    )
    other_matcher = Matcher(
        other_catalog, resolve(other_catalog.as_catalog(), GlobalSettings())
    )
    other = evaluate_filtering(
        FakeJudgeProvider(FakeJudge(0.9)),
        other_matcher.config,
        "content",
        (native_text_segment(other_matcher, SegmentKey("content", "line"), "blorf"),),
        source,
    )
    for current in (*cases, other):
        applied = apply_overrides(current, (record,))
        assert applied.inactive == (record,)
        original = applied.occurrences[0].original.outcome
        assert isinstance(original, ModelDecision)
        assert applied.occurrences[0].effective.outcome == original
        text = "calm blorf" if current is cases[1] else "blorf"
        assert bool(_plan(current, applied, text).edits) is original.censor


def test_compatible_audio_retiming_keeps_override_active() -> None:
    matcher = setup_matcher()
    source = {"line": {SourceAssetId("asset"): SourceFingerprint("v1")}}

    def audio(first: float, second: float) -> JudgeSegment:
        result = SpeechAnalysisResult(
            SegmentKey("content", "line"),
            "calm blorf",
            (
                WordTiming("calm", first, first + 0.2),
                WordTiming("blorf", second, second + 0.3),
            ),
            3.0,
        )
        return speech_segment(matcher, result)

    initial = evaluate_filtering(
        FakeJudgeProvider(FakeJudge(0.9)),
        matcher.config,
        "content",
        (audio(1.0, 1.3),),
        source,
    )
    record = contextual_override(
        initial.result, initial.result.occurrences[0], censor=False
    )
    current = evaluate_filtering(
        FakeJudgeProvider(FakeJudge()),
        matcher.config,
        "content",
        (audio(1.5, 2.1),),
        source,
        previous=initial.result,
    )
    applied = apply_overrides(current, (record,))
    assert not applied.inactive
    assert applied.occurrences[0].effective.outcome == ModelDecision(False, 0.9, False)


def test_model_change_and_unresolved_retry_keep_matching_override() -> None:
    matcher = setup_matcher()
    source = {"line": {SourceAssetId("asset"): SourceFingerprint("v1")}}
    segment = native_text_segment(matcher, SegmentKey("content", "line"), "blorf")
    initial = evaluate_filtering(
        FakeJudgeProvider(FakeJudge(0.1)), matcher.config, "content", (segment,), source
    )
    record = contextual_override(
        initial.result, initial.result.occurrences[0], censor=True
    )
    assert record.judge == initial.classification.judge
    changed_identity = JudgeIdentity("changed", "2", "p", "2", "rule", 0.5, 0.7)
    changed = evaluate_filtering(
        FakeJudgeProvider(FakeJudge(0.2, identity=changed_identity)),
        matcher.config,
        "content",
        (segment,),
        source,
        previous=initial.result,
    )
    applied = apply_overrides(changed, (record,))
    assert applied.occurrences[0].provenance is OverrideProvenance.EARLIER
    assert applied.occurrences[0].original.outcome == ModelDecision(False, 0.8, False)
    assert applied.occurrences[0].effective.outcome == ModelDecision(True, 0.9, False)
    assert applied.occurrences[0].override == record
    assert not applied.inactive
    assert record.original == ModelDecision(False, 0.9, False)
    failed = evaluate_filtering(
        FakeJudgeProvider(
            FakeJudge(
                lambda _request: (_ for _ in ()).throw(JudgeInferenceError("offline")),
                identity=changed_identity,
            )
        ),
        matcher.config,
        "content",
        (segment,),
        source,
        previous=initial.result,
    )
    unresolved = apply_overrides(failed, (record,))
    assert unresolved.occurrences[0].provenance is OverrideProvenance.EARLIER
    assert isinstance(unresolved.occurrences[0].original.outcome, Unresolved)
    assert unresolved.occurrences[0].effective.outcome == ModelDecision(
        True, 0.9, False
    )


def test_prompt_only_change_reports_earlier_provenance() -> None:
    matcher = setup_matcher()
    source = {"line": {SourceAssetId("asset"): SourceFingerprint("v1")}}
    segment = native_text_segment(matcher, SegmentKey("content", "line"), "blorf")
    initial = evaluate_filtering(
        FakeJudgeProvider(FakeJudge(0.1)), matcher.config, "content", (segment,), source
    )
    record = contextual_override(
        initial.result, initial.result.occurrences[0], censor=True
    )
    prompt_identity = replace(initial.classification.judge, prompt_version="next")
    changed = evaluate_filtering(
        FakeJudgeProvider(FakeJudge(0.2, identity=prompt_identity)),
        matcher.config,
        "content",
        (segment,),
        source,
        previous=initial.result,
    )
    applied = apply_overrides(changed, (record,))
    assert applied.occurrences[0].provenance is OverrideProvenance.EARLIER
    assert applied.occurrences[0].effective.outcome == ModelDecision(True, 0.9, False)


def test_unresolved_occurrence_cannot_be_overridden() -> None:
    matcher = setup_matcher()
    segment = native_text_segment(matcher, SegmentKey("content", "line"), "blorf")
    failed = evaluate_filtering(
        FakeJudgeProvider(
            FakeJudge(
                lambda _request: (_ for _ in ()).throw(JudgeInferenceError("offline"))
            )
        ),
        matcher.config,
        "content",
        (segment,),
        {"line": {SourceAssetId("asset"): SourceFingerprint("v1")}},
    )
    with pytest.raises(ValueError):
        contextual_override(failed.result, failed.result.occurrences[0], censor=True)


def test_disabled_entry_has_no_occurrence_and_record_stays_inactive(
    tmp_path: Path,
) -> None:
    matcher = setup_matcher()
    source = {"line": {SourceAssetId("asset"): SourceFingerprint("v1")}}
    segment = native_text_segment(matcher, SegmentKey("content", "line"), "blorf")
    initial = evaluate_filtering(
        FakeJudgeProvider(FakeJudge(0.9)), matcher.config, "content", (segment,), source
    )
    record = contextual_override(
        initial.result, initial.result.occurrences[0], censor=False
    )
    set_override(tmp_path, record)
    disabled = Matcher(
        matcher.catalog,
        resolve(
            matcher.catalog.as_catalog(),
            GlobalSettings(entry_preferences={"context": Preference.DISABLE}),
        ),
    )
    current = evaluate_filtering(
        FakeJudgeProvider(FakeJudge()),
        disabled.config,
        "content",
        (native_text_segment(disabled, SegmentKey("content", "line"), "blorf"),),
        source,
    )
    applied = apply_overrides(current, load_overrides(tmp_path))
    assert not current.result.occurrences
    assert applied.inactive == (record,)
    assert load_overrides(tmp_path) == (record,)
    assert not plan_text_edits(
        SegmentKey("content", "line"),
        "blorf",
        applied.classified,
        _language(),
        enabled=True,
        style=TextStyle.ASTERISKS,
    ).edits


def test_overrides_do_not_propagate_between_occurrences_or_modalities() -> None:
    matcher = setup_matcher()
    source = {
        sid: {SourceAssetId("asset"): SourceFingerprint("v1")}
        for sid in ("line", "other")
    }
    line = native_text_segment(
        matcher, SegmentKey("content", "line"), "blorf then blorf"
    )
    other = native_text_segment(matcher, SegmentKey("content", "other"), "blorf")
    speech = speech_segment(
        matcher,
        SpeechAnalysisResult(
            SegmentKey("content", "line"),
            "blorf",
            (WordTiming("blorf", 1.0, 1.3),),
            2,
        ),
    )
    evaluation = evaluate_filtering(
        FakeJudgeProvider(FakeJudge(0.9)),
        matcher.config,
        "content",
        (line, other, speech),
        source,
    )
    record = contextual_override(
        evaluation.result, evaluation.result.occurrences[0], censor=False
    )
    applied = apply_overrides(evaluation, (record,))
    assert len(applied.occurrences) == 4
    assert applied.occurrences[0].effective.outcome == ModelDecision(False, 0.9, False)
    assert applied.occurrences[0].provenance is OverrideProvenance.CURRENT
    for item in applied.occurrences[1:]:
        assert item.override is None
        assert item.provenance is None
        assert (
            item.effective.outcome
            == item.original.outcome
            == ModelDecision(True, 0.9, False)
        )


@pytest.mark.parametrize(
    ("probability", "choice", "has_instruction"),
    [(0.9, False, False), (0.1, True, True)],
)
def test_audio_plan_uses_effective_contextual_override(
    probability: float, choice: bool, has_instruction: bool
) -> None:
    matcher = setup_matcher()
    speech = SpeechAnalysisResult(
        SegmentKey("content", "line"),
        "blorf",
        (WordTiming("blorf", 1.0, 1.3),),
        3.0,
    )
    segment = speech_segment(matcher, speech)
    source = {"line": {SourceAssetId("asset"): SourceFingerprint("source")}}
    evaluation = evaluate_filtering(
        FakeJudgeProvider(FakeJudge(probability)),
        matcher.config,
        "content",
        (segment,),
        source,
    )
    record = contextual_override(
        evaluation.result, evaluation.result.occurrences[0], censor=choice
    )
    application = apply_overrides(evaluation, (record,))
    plan = plan_audio_edits(
        speech,
        application.classified,
        config=matcher.config,
        pcm=PCMFormat(100, 1, "s16", 300),
        language=_language(),
    )
    assert (plan.instruction is not None) is has_instruction
    assert (plan.status is AudioPlanStatus.READY) is has_instruction
