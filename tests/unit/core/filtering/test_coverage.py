from collections.abc import Mapping
from dataclasses import replace

import pytest

from muteinous.core.audio.pcm import PCMFormat
from muteinous.core.filtering.audio_edits import (
    AudioPlan,
    AudioPlanStatus,
    BlockReason,
    plan_audio_edits,
)
from muteinous.core.filtering.coverage import FilteringCoverage, filtering_coverage
from muteinous.core.filtering.effective import EffectiveConfiguration, resolve
from muteinous.core.filtering.judgment import (
    Cancelled,
    ClassifiedOccurrence,
    JudgeInferenceError,
    JudgeRequest,
    ModelDecision,
    Unresolved,
    classify_occurrences,
    native_text_segment,
    speech_segment,
)
from muteinous.core.filtering.language import (
    CoverageStatus,
    LanguageAssessment,
    LanguagePortion,
    LanguageVerdict,
    assess_language,
)
from muteinous.core.filtering.matching import Matcher
from muteinous.core.filtering.overrides import apply_overrides, contextual_override
from muteinous.core.filtering.results import evaluate_filtering
from muteinous.core.filtering.settings import ContentSettings, GlobalSettings
from muteinous.core.filtering.text_edits import (
    TextEditPlan,
    TextPlanStatus,
    plan_text_edits,
)
from muteinous.core.filtering.word_catalog import load_word_catalog
from muteinous.core.scan import AudioMetadata, ScanFailure, ScanFailureKind, ScanResult
from muteinous.core.speech.analysis import SpeechAssessment, SpeechAssessmentKind
from muteinous.core.speech.results import SpeechScanResult, speech_coverage
from muteinous.core.speech.signature import AnalysisSignature
from muteinous.models.segment import Segment, SegmentKey
from muteinous.models.source import SourceAssetId, SourceFingerprint
from muteinous.models.speech import SpeechAnalysisResult, WordTiming
from tests.support.context_judge import FakeJudge, FakeJudgeProvider


def _scan(
    ids: tuple[str, ...] = ("one", "two"),
    *,
    audio_ids: tuple[str, ...] = (),
    segment_hints: Mapping[str, str] | None = None,
    portions: Mapping[str, tuple[LanguagePortion, ...]] | None = None,
    skipped: bool = False,
) -> ScanResult:
    asset = SourceAssetId("asset")
    return ScanResult(
        "content",
        "source",
        tuple(Segment(sid) for sid in ids),
        {
            sid: AudioMetadata("synthetic", PCMFormat(100, 1, "s16", 300), None)
            for sid in audio_ids
        },
        {sid: frozenset({asset}) for sid in ids},
        {asset: SourceFingerprint("fingerprint")},
        {asset: ScanFailure(ScanFailureKind.MALFORMED, "synthetic")},
        {"enumeration": ScanFailure(ScanFailureKind.INACCESSIBLE, "synthetic")},
        segment_language_hints=segment_hints or {},
        language_portions=portions or {},
        skipped=(
            {SourceAssetId("not-an-archive"): "not an Unreal pak archive"}
            if skipped
            else {}
        ),
    )


def _inputs(
    scan: ScanResult, *, content: ContentSettings | None = None
) -> tuple[
    EffectiveConfiguration, LanguageAssessment, tuple[ClassifiedOccurrence, ...]
]:
    catalog = load_word_catalog()
    config = resolve(catalog.as_catalog(), GlobalSettings(), content)
    language = assess_language(scan)
    matcher = Matcher(catalog, config)
    segments = tuple(
        native_text_segment(matcher, SegmentKey(scan.content_id, item.id), "damn")
        for item in scan.segments
    )
    model = classify_occurrences(
        FakeJudgeProvider(FakeJudge(0.9)), segments
    ).occurrences
    return config, language, model


def test_partial_evidence_uses_separate_grounded_denominators() -> None:
    scan = _scan(("one", "two", "three"), skipped=True)
    config, language, model = _inputs(scan)
    report = filtering_coverage(scan, config=config, language=language, model=model)
    assert report.inspection.inspected_segments == 3
    assert report.inspection.skipped == 1
    assert report.inspection.failures[ScanFailureKind.MALFORMED] == 1
    assert report.inspection.enumeration_failures[ScanFailureKind.INACCESSIBLE] == 1
    assert sum(report.inspection.failures.values()) == 1
    assert report.speech is None
    assert report.required_edits.audio.not_planned == 0
    assert report.required_edits.text.source_segments is None
    text_plan = plan_text_edits(
        SegmentKey(scan.content_id, "one"),
        "damn",
        tuple(
            item for item in model if item.occurrence.segment_key.segment_id == "one"
        ),
        language.outcome("one"),
        enabled=config.text_enabled,
        style=config.text.style,
    )
    report_with_text = filtering_coverage(
        scan,
        config=config,
        language=language,
        model=model,
        text_plans=(text_plan,),
        source_texts={"one": "damn", "two": "clear", "three": ""},
    )
    assert report_with_text.required_edits.text.source_segments == 3
    assert report_with_text.required_edits.text.not_planned == 2
    assert report.classification is not None
    assert report.classification.text.matched == 3
    empty = filtering_coverage(
        scan, config=config, language=language, model=(), source_texts={}
    )
    assert empty.classification is not None and empty.classification.text.matched == 0
    assert empty.required_edits.text.not_planned == 0


def test_speech_coverage_counts_skips_only_when_present() -> None:
    signature = AnalysisSignature("{}", "fingerprint")
    scan = _scan(("one",), skipped=True)
    speech = SpeechScanResult("content", "source", signature, {}, {}, {})
    assert speech_coverage(scan, speech)["skipped"] == 1
    without_skips = _scan(("one",))
    assert "skipped" not in speech_coverage(without_skips, speech)


@pytest.mark.parametrize(
    ("global_audio", "global_text", "content_audio", "content_text"),
    [(True, True, False, True), (False, False, True, False)],
)
def test_independent_modality_settings_are_reported(
    global_audio: bool, global_text: bool, content_audio: bool, content_text: bool
) -> None:
    scan = _scan(("one",))
    catalog = load_word_catalog()
    config = resolve(
        catalog.as_catalog(),
        GlobalSettings(audio_enabled=global_audio, text_enabled=global_text),
        ContentSettings(audio_enabled=content_audio, text_enabled=content_text),
    )
    report = filtering_coverage(
        scan, config=config, language=assess_language(scan), model=()
    )
    assert (
        report.user_exclusion.audio_enabled,
        report.user_exclusion.text_enabled,
    ) == (
        content_audio,
        content_text,
    )


def test_model_and_effective_views_count_model_censor_or_unresolved_kept() -> None:
    scan = _scan(("one",), audio_ids=("one",), segment_hints={"one": "en"})
    catalog = load_word_catalog()
    config = resolve(catalog.as_catalog(), GlobalSettings())
    language = assess_language(scan)
    key = SegmentKey("content", "one")
    speech_result = SpeechAnalysisResult(
        key,
        "damn damn damn damn damn damn",
        tuple(
            WordTiming("damn", start, start + 0.1)
            for start in (0.2, 0.7, 1.2, 1.7, 2.2, 2.7)
        ),
        3.0,
    )
    matcher = Matcher(catalog, config)
    provider = FakeJudgeProvider(FakeJudge(0.9))
    audio_occurrences = classify_occurrences(
        provider, (speech_segment(matcher, speech_result),)
    ).occurrences
    text_occurrences = classify_occurrences(
        provider,
        (native_text_segment(matcher, key, "damn damn damn damn damn damn"),),
    ).occurrences
    audio_model_outcomes: list[ModelDecision | Unresolved] = [
        ModelDecision(True, 0.6, True),
        ModelDecision(False, 0.9, False),
        ModelDecision(True, 0.9, False),
        ModelDecision(False, 0.9, False),
        Unresolved("inference failed"),
        Unresolved("inference failed"),
    ]
    text_model_outcomes: list[ModelDecision | Unresolved] = [
        ModelDecision(True, 0.6, True),
        ModelDecision(True, 0.9, False),
        ModelDecision(True, 0.9, False),
        ModelDecision(False, 0.9, False),
        Unresolved("inference failed"),
        Unresolved("inference failed"),
    ]
    audio_model = [
        ClassifiedOccurrence(item.occurrence, outcome, item.request)
        for item, outcome in zip(audio_occurrences, audio_model_outcomes, strict=True)
    ]
    text_model = [
        ClassifiedOccurrence(item.occurrence, outcome, item.request)
        for item, outcome in zip(text_occurrences, text_model_outcomes, strict=True)
    ]
    model = tuple(audio_model + text_model)
    audio_effective_outcomes: list[ModelDecision | Unresolved] = [
        ModelDecision(False, 1.0, False),
        ModelDecision(False, 1.0, False),
        ModelDecision(True, 1.0, False),
        ModelDecision(True, 1.0, False),
        Unresolved("inference failed"),
        ModelDecision(False, 1.0, False),
    ]
    text_effective_outcomes: list[ModelDecision | Unresolved] = [
        ModelDecision(False, 1.0, False),
        ModelDecision(False, 1.0, False),
        ModelDecision(True, 1.0, False),
        ModelDecision(True, 1.0, False),
        Unresolved("inference failed"),
        ModelDecision(False, 1.0, False),
    ]
    effective = tuple(
        [
            ClassifiedOccurrence(item.occurrence, outcome, item.request)
            for item, outcome in zip(
                audio_model,
                audio_effective_outcomes,
                strict=True,
            )
        ]
        + [
            ClassifiedOccurrence(item.occurrence, outcome, item.request)
            for item, outcome in zip(
                text_model,
                text_effective_outcomes,
                strict=True,
            )
        ]
    )
    asset = next(iter(scan.dependencies["one"]))
    speech = SpeechScanResult(
        "content",
        "source",
        AnalysisSignature("{}", "digest"),
        {},
        {"one": SpeechAssessment(SpeechAssessmentKind.SPEECH_RECOGNIZED)},
        {asset: scan.fingerprints[asset]},
    )
    report = filtering_coverage(
        scan,
        config=config,
        language=language,
        speech=speech,
        model=model,
        effective=effective,
    )
    assert report.classification is not None
    assert report.classification.audio.matched == 6
    assert report.classification.audio.decided == 4
    assert report.classification.audio.low_confidence == 1
    assert report.classification.audio.unresolved == 2
    assert report.classification.text.matched == 6
    assert report.classification.text.decided == 4
    assert report.classification.text.unresolved == 2
    assert report.user_exclusion.audio_kept == 2
    assert report.user_exclusion.text_kept == 3


def test_saved_keep_over_unresolved_model_counts_as_audio_kept() -> None:
    scan, config, language, speech, results, _, _ = _audio_fixture()
    matcher = Matcher(load_word_catalog(), config)
    segment = speech_segment(matcher, results["ready"])
    sources = {
        "ready": {
            asset: scan.fingerprints[asset] for asset in scan.dependencies["ready"]
        }
    }
    initial = evaluate_filtering(
        FakeJudgeProvider(FakeJudge(0.9)),
        config,
        scan.content_id,
        (segment,),
        sources,
    )
    keep = contextual_override(
        initial.result, initial.result.occurrences[0], censor=False
    )
    evaluation = evaluate_filtering(
        FakeJudgeProvider(_FailingJudge()),
        config,
        scan.content_id,
        (segment,),
        sources,
    )
    application = apply_overrides(evaluation, (keep,))
    plan = plan_audio_edits(
        results["ready"],
        application.classified,
        config=config,
        pcm=scan.audio["ready"].pcm,
        language=language.outcome("ready"),
    )
    report = filtering_coverage(
        scan,
        config=config,
        language=language,
        speech=speech,
        model=evaluation.classification.occurrences,
        effective=application.classified,
        audio_plans=(plan,),
    )
    assert report.classification is not None
    assert report.classification.audio.unresolved == 1
    assert report.user_exclusion.audio_kept == 1
    assert report.user_exclusion.text_kept == 0
    assert report.required_edits.audio.plans[AudioPlanStatus.NO_EDIT] == 1


def test_language_coverage_preserves_all_verdict_classes() -> None:
    scan = _scan(
        ("english", "unknown", "mixed", "unsupported"),
        segment_hints={"english": "en", "unsupported": "ja"},
        portions={
            "mixed": (
                LanguagePortion("en", text=(0, 4)),
                LanguagePortion("ja", text=(4, 6)),
            )
        },
    )
    language = assess_language(
        scan,
        source_texts={
            "english": "clean",
            "unknown": "clean",
            "mixed": "damn世界",
            "unsupported": "clean",
        },
    )
    config = resolve(load_word_catalog().as_catalog(), GlobalSettings())
    report = filtering_coverage(scan, config=config, language=language, model=())
    assert report.language is language.coverage
    assert report.language.total == 4
    assert report.language.counts[CoverageStatus.VERIFIED_ENGLISH] == 1
    assert report.language.counts[CoverageStatus.UNVERIFIED] == 1
    assert report.language.counts[CoverageStatus.PARTIAL] == 1
    assert report.language.counts[CoverageStatus.SKIPPED_UNSUPPORTED] == 1


def test_rejects_inconsistent_inputs_and_non_disabled_plan_before_classification() -> (
    None
):
    scan = _scan(("one",))
    config, language, model = _inputs(scan)
    with pytest.raises(ValueError):
        filtering_coverage(scan, config=config, language=language, effective=())
    bad_plan = AudioPlan(
        SegmentKey("content", "one"), AudioPlanStatus.NO_EDIT, None, ()
    )
    with pytest.raises(ValueError):
        filtering_coverage(
            scan, config=config, language=language, model=None, audio_plans=(bad_plan,)
        )


def test_stale_speech_evidence_is_not_current_analysis() -> None:
    scan = _scan(("one",), audio_ids=("one",))
    config, language, _ = _inputs(scan)
    speech = SpeechScanResult(
        scan.content_id,
        scan.source_id,
        AnalysisSignature("{}", "digest"),
        {},
        {
            "one": SpeechAssessment(
                SpeechAssessmentKind.SPEECH_RECOGNIZED, bounded_output=True
            )
        },
        {},
    )
    report = filtering_coverage(scan, config=config, language=language, speech=speech)
    assert report.speech is not None
    assert report.speech.assessments[SpeechAssessmentKind.STALE_SOURCE] == 1
    assert report.speech.bounded_output == 0


class _FailingJudge(FakeJudge):
    def judge(self, request: JudgeRequest, cancelled: Cancelled) -> float:
        raise JudgeInferenceError("synthetic failure")


def _audio_fixture() -> tuple[
    ScanResult,
    EffectiveConfiguration,
    LanguageAssessment,
    SpeechScanResult,
    dict[str, SpeechAnalysisResult],
    tuple[ClassifiedOccurrence, ...],
    dict[str, AudioPlan],
]:
    ids = (
        "ready",
        "unaligned",
        "unresolved",
        "empty",
        "stale",
        "failed",
        "missing",
        "no-audio",
    )
    assets = {sid: SourceAssetId(f"asset-{sid}") for sid in ids}
    fingerprints = {
        asset: SourceFingerprint(f"fingerprint-{sid}") for sid, asset in assets.items()
    }
    pcm = PCMFormat(100, 1, "s16", 300)
    scan = ScanResult(
        "content",
        "source",
        tuple(Segment(sid) for sid in ids),
        {
            sid: AudioMetadata("synthetic", pcm, None)
            for sid in ids
            if sid != "no-audio"
        },
        {sid: frozenset({assets[sid]}) for sid in ids},
        fingerprints,
        {
            SourceAssetId("failed-asset"): ScanFailure(
                ScanFailureKind.MALFORMED, "synthetic"
            )
        },
        {"failed-enumeration": ScanFailure(ScanFailureKind.INACCESSIBLE, "synthetic")},
        segment_language_hints={sid: "en" for sid in ids},
    )
    config = resolve(load_word_catalog().as_catalog(), GlobalSettings())
    language = assess_language(scan)
    matcher = Matcher(load_word_catalog(), config)
    results = {
        "ready": SpeechAnalysisResult(
            SegmentKey("content", "ready"), "damn", (WordTiming("damn", 0.5, 0.7),), 3.0
        ),
        "unaligned": SpeechAnalysisResult(
            SegmentKey("content", "unaligned"), "damn", (WordTiming("damn"),), 3.0
        ),
        "unresolved": SpeechAnalysisResult(
            SegmentKey("content", "unresolved"),
            "damn",
            (WordTiming("damn", 0.5, 0.7),),
            3.0,
        ),
    }
    classified: dict[str, tuple[ClassifiedOccurrence, ...]] = {}
    for sid, result in results.items():
        provider = (
            FakeJudgeProvider(_FailingJudge())
            if sid == "unresolved"
            else FakeJudgeProvider(FakeJudge(0.6 if sid == "ready" else 0.9))
        )
        classified[sid] = classify_occurrences(
            provider, (speech_segment(matcher, result),)
        ).occurrences
    speech_assessments = {
        "ready": SpeechAssessment(
            SpeechAssessmentKind.SPEECH_RECOGNIZED,
            bounded_output=True,
            language=LanguageVerdict.UNKNOWN,
        ),
        "unaligned": SpeechAssessment(SpeechAssessmentKind.SPEECH_RECOGNIZED),
        "unresolved": SpeechAssessment(SpeechAssessmentKind.SPEECH_RECOGNIZED),
        "empty": SpeechAssessment(SpeechAssessmentKind.NO_SPEECH_RECOGNIZED),
        "stale": SpeechAssessment(
            SpeechAssessmentKind.SPEECH_RECOGNIZED,
            bounded_output=True,
            language=LanguageVerdict.UNKNOWN,
        ),
        "failed": SpeechAssessment(SpeechAssessmentKind.FAILED),
    }
    speech_fingerprints = dict(fingerprints)
    speech_fingerprints[assets["stale"]] = SourceFingerprint("old-fingerprint")
    speech = SpeechScanResult(
        "content",
        "source",
        AnalysisSignature("{}", "digest"),
        {},
        speech_assessments,
        speech_fingerprints,
    )
    plans = {
        sid: plan_audio_edits(
            result,
            classified[sid],
            config=config,
            pcm=pcm,
            language=language.outcome(sid),
        )
        for sid, result in results.items()
    }
    model = tuple(item for sid in results for item in classified[sid])
    return scan, config, language, speech, results, model, plans


def test_partial_audio_results_keep_denominators_and_current_speech_kinds() -> None:
    scan, config, language, speech, _, model, plans = _audio_fixture()
    report = filtering_coverage(
        scan,
        config=config,
        language=language,
        speech=speech,
        model=model,
        audio_plans=(plans["ready"], plans["unaligned"], plans["unresolved"]),
    )
    assert report.inspection.inspected_segments == 8
    assert report.inspection.failures[ScanFailureKind.MALFORMED] == 1
    assert report.inspection.enumeration_failures[ScanFailureKind.INACCESSIBLE] == 1
    assert report.speech is not None
    assert report.speech.assessments[SpeechAssessmentKind.SPEECH_RECOGNIZED] == 3
    assert report.speech.assessments[SpeechAssessmentKind.NO_SPEECH_RECOGNIZED] == 1
    assert report.speech.assessments[SpeechAssessmentKind.STALE_SOURCE] == 1
    assert report.speech.assessments[SpeechAssessmentKind.FAILED] == 1
    assert report.speech.not_assessed == 1
    assert report.speech.language_unverified == 1
    assert report.speech.bounded_output == 1
    assert report.classification is not None
    assert report.classification.audio.matched == 3
    assert report.classification.audio.decided == 2
    assert report.classification.audio.low_confidence == 1
    assert report.classification.audio.unresolved == 1
    assert report.required_edits.audio.plans[AudioPlanStatus.READY] == 1
    assert report.required_edits.audio.plans[AudioPlanStatus.BLOCKED] == 2
    assert report.required_edits.audio.not_planned == 4
    assert report.required_edits.audio.blocked_targets[BlockReason.UNALIGNED] == 1
    assert (
        report.required_edits.audio.blocked_targets[BlockReason.JUDGMENT_UNRESOLVED]
        == 1
    )


def test_real_planners_keep_audio_and_text_settings_independent() -> None:
    scan, _, language, _, results, model, _ = _audio_fixture()
    catalog = load_word_catalog()
    matcher = Matcher(catalog, resolve(catalog.as_catalog(), GlobalSettings()))
    key = SegmentKey("content", "ready")
    text_result = classify_occurrences(
        FakeJudgeProvider(FakeJudge(0.9)),
        (native_text_segment(matcher, key, "damn"),),
    ).occurrences
    audio_result = results["ready"]

    def make_report(
        content: ContentSettings, global_settings: GlobalSettings
    ) -> tuple[TextEditPlan, AudioPlan, FilteringCoverage]:
        config = resolve(catalog.as_catalog(), global_settings, content)
        text_plan = plan_text_edits(
            key,
            "damn",
            text_result,
            language.outcome("ready"),
            enabled=config.text_enabled,
            style=config.text.style,
        )
        audio_plan = plan_audio_edits(
            audio_result,
            tuple(item for item in model if item.occurrence.segment_key == key),
            config=config,
            pcm=scan.audio["ready"].pcm,
            language=language.outcome("ready"),
        )
        return (
            text_plan,
            audio_plan,
            filtering_coverage(
                scan,
                config=config,
                language=language,
                speech=_audio_fixture()[3],
                model=tuple(
                    item for item in model if item.occurrence.segment_key == key
                )
                + text_result,
                audio_plans=(audio_plan,),
                text_plans=(text_plan,),
                source_texts={"ready": "damn"},
            ),
        )

    text_complete_audio_disabled = make_report(
        ContentSettings(audio_enabled=False, text_enabled=True), GlobalSettings()
    )
    assert text_complete_audio_disabled[1].status is AudioPlanStatus.DISABLED
    assert text_complete_audio_disabled[0].status is TextPlanStatus.COMPLETE
    assert (
        text_complete_audio_disabled[2].required_edits.audio.plans[
            AudioPlanStatus.DISABLED
        ]
        == 1
    )

    audio_ready_text_disabled = make_report(
        ContentSettings(audio_enabled=True, text_enabled=False),
        GlobalSettings(audio_enabled=False, text_enabled=True),
    )
    assert audio_ready_text_disabled[1].status is AudioPlanStatus.READY
    assert audio_ready_text_disabled[0].status is TextPlanStatus.DISABLED
    assert (
        audio_ready_text_disabled[2].required_edits.text.plans[TextPlanStatus.DISABLED]
        == 1
    )


def test_rejects_stale_audio_evidence_duplicate_and_foreign_inputs() -> None:
    scan, config, language, speech, results, model, plans = _audio_fixture()
    with pytest.raises(ValueError, match="current speech"):
        filtering_coverage(scan, config=config, language=language, model=model)
    stale_result = SpeechAnalysisResult(
        SegmentKey("content", "stale"),
        results["ready"].transcript,
        results["ready"].words,
        3.0,
    )
    matcher = Matcher(load_word_catalog(), config)
    stale_occurrences = classify_occurrences(
        FakeJudgeProvider(FakeJudge(0.9)), (speech_segment(matcher, stale_result),)
    ).occurrences
    with pytest.raises(ValueError, match="current speech"):
        filtering_coverage(
            scan,
            config=config,
            language=language,
            speech=speech,
            model=stale_occurrences,
        )
    stale_plan = plan_audio_edits(
        stale_result,
        stale_occurrences,
        config=config,
        pcm=scan.audio["stale"].pcm,
        language=language.outcome("stale"),
    )
    with pytest.raises(ValueError, match="current speech"):
        filtering_coverage(
            scan,
            config=config,
            language=language,
            speech=speech,
            model=(),
            audio_plans=(stale_plan,),
        )
    with pytest.raises(ValueError, match="duplicate"):
        filtering_coverage(
            scan,
            config=config,
            language=language,
            speech=speech,
            model=model,
            audio_plans=(plans["ready"], plans["ready"]),
        )
    foreign_plan = replace(
        plans["ready"], segment_key=SegmentKey("other-content", "ready")
    )
    with pytest.raises(ValueError, match="plan"):
        filtering_coverage(
            scan,
            config=config,
            language=language,
            speech=speech,
            model=model,
            audio_plans=(foreign_plan,),
        )
    foreign_occurrence = replace(
        model[0],
        occurrence=replace(
            model[0].occurrence,
            segment_key=SegmentKey("other-content", "ready"),
        ),
    )
    with pytest.raises(ValueError, match="occurrence"):
        filtering_coverage(
            scan,
            config=config,
            language=language,
            speech=speech,
            model=(foreign_occurrence,),
        )
    with pytest.raises(ValueError, match="speech result"):
        filtering_coverage(
            scan,
            config=config,
            language=language,
            speech=replace(speech, content_id="other-content"),
        )
