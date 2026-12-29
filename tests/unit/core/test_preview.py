from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path

import pytest

from muteinous.core.audio.pcm import PCMFormat
from muteinous.core.filtering import settings
from muteinous.core.filtering.audio_edits import AudioPlanStatus
from muteinous.core.filtering.effective import resolve
from muteinous.core.filtering.judgment import (
    ClassifiedOccurrence,
    JudgeIdentity,
    ModelDecision,
    Unconditional,
    Unresolved,
    classify_occurrences,
    native_text_segment,
    speech_segment,
)
from muteinous.core.filtering.language import LanguagePortion, assess_language
from muteinous.core.filtering.matching import Matcher
from muteinous.core.filtering.overrides import contextual_override
from muteinous.core.filtering.reevaluation import recalculate_filtering
from muteinous.core.filtering.results import evaluate_filtering
from muteinous.core.filtering.settings import (
    AudioSettings,
    AudioStyle,
    CustomEntry,
    GlobalSettings,
)
from muteinous.core.filtering.word_catalog import load_word_catalog
from muteinous.core.preview import (
    OpenOriginal,
    PreviewService,
    PreviewUnavailableError,
    StalePreviewError,
)
from muteinous.core.scan import AudioMetadata, ScanResult
from muteinous.core.speech.analysis import SpeechAssessment, SpeechAssessmentKind
from muteinous.core.speech.results import SpeechScanResult
from muteinous.core.speech.signature import AnalysisSignature
from muteinous.models.segment import Segment, SegmentKey
from muteinous.models.source import SourceAssetId, SourceFingerprint
from muteinous.models.speech import SpeechAnalysisResult, WordTiming
from tests.support.context_judge import FakeJudge, FakeJudgeProvider

ASSET = SourceAssetId("asset")
OTHER_ASSET = SourceAssetId("other-asset")
PCM = PCMFormat(1000, 1, "s16", 2000)
IDENTITY = JudgeIdentity("fake", "1", "p", "1", "rule", 0.5, 0.7)


def _setup(
    *,
    texts: Mapping[str, str] | None = None,
    classified: tuple[ClassifiedOccurrence, ...] | None = None,
    speech_text: str = "damn",
    bounded: bool = False,
    scan: ScanResult | None = None,
    matcher: Matcher | None = None,
) -> tuple[
    PreviewService,
    SpeechScanResult,
    SpeechAnalysisResult,
    Matcher,
    tuple[ClassifiedOccurrence, ...],
]:
    scan = scan or ScanResult(
        "content",
        "source",
        (Segment("line"), Segment("other")),
        {
            "line": AudioMetadata("synthetic", PCM, None),
            "other": AudioMetadata("synthetic", PCM, None),
        },
        {"line": frozenset({ASSET}), "other": frozenset({OTHER_ASSET})},
        {
            ASSET: SourceFingerprint("fingerprint"),
            OTHER_ASSET: SourceFingerprint("other-fingerprint"),
        },
        {},
        {},
        segment_language_hints={"line": "en", "other": "en"},
    )
    if matcher is None:
        catalog = load_word_catalog()
        config = resolve(
            catalog.as_catalog(), GlobalSettings(audio=AudioSettings(fade_ms=0))
        )
        matcher = Matcher(catalog, config)
    key = SegmentKey("content", "line")
    result = SpeechAnalysisResult(
        key, speech_text, (WordTiming("damn", 1.0, 1.2),), 2.0
    )
    occurrences = classify_occurrences(
        FakeJudgeProvider(FakeJudge(0.9)), (speech_segment(matcher, result),)
    ).occurrences
    text_items = classify_occurrences(
        FakeJudgeProvider(FakeJudge(0.9)),
        (native_text_segment(matcher, key, (texts or {}).get("line", "damn")),),
    ).occurrences
    all_classified = occurrences + text_items if classified is None else classified
    speech = SpeechScanResult(
        "content",
        "source",
        AnalysisSignature("{}", "digest"),
        {"line": result},
        {
            "line": SpeechAssessment(
                SpeechAssessmentKind.SPEECH_RECOGNIZED, bounded_output=bounded
            )
        },
        {ASSET: SourceFingerprint("fingerprint")},
    )
    service = PreviewService(
        scan,
        assess_language(scan),
        matcher,
        speech=speech,
        classified=all_classified,
        source_texts=texts or {"line": "damn"},
    )
    return service, speech, result, matcher, all_classified


class _Provider:
    def __init__(
        self,
        info: PCMFormat = PCM,
        fingerprint: SourceFingerprint = SourceFingerprint("fingerprint"),
    ) -> None:
        self.info = info
        self.fingerprints: Mapping[SourceAssetId, SourceFingerprint] = {
            ASSET: fingerprint
        }

    def blocks(self) -> Iterator[bytes]:
        yield b"\x01\x00" * self.info.frames

    def read_frames(self, start: int, count: int) -> bytes:
        data = b"\x01\x00" * self.info.frames
        return data[
            start * self.info.frame_bytes : (start + count) * self.info.frame_bytes
        ]


class _LineProvider(_Provider):
    def __init__(self, fingerprints: Mapping[SourceAssetId, SourceFingerprint]) -> None:
        super().__init__()
        self.fingerprints = fingerprints


def _provider_for(service: PreviewService) -> OpenOriginal:
    @contextmanager
    def open_original(key: SegmentKey) -> Iterator[_LineProvider]:
        dependencies = service.scan.dependencies[key.segment_id]
        yield _LineProvider(
            {asset: service.scan.fingerprints[asset] for asset in dependencies}
        )

    return open_original


@contextmanager
def _open(_key: SegmentKey) -> Iterator[_Provider]:
    yield _Provider()


def test_ready_preview_streams_padded_cut_without_padding_twice() -> None:
    service, _, _, _, _ = _setup()
    preview = service.line("line")
    with service.open_audio(preview, _open, censored=True) as audio:
        rendered = b"".join(audio.blocks)
    expected = bytearray(b"\x01\x00" * PCM.frames)
    expected[920 * 2 : 1340 * 2] = b"\0" * (420 * 2)
    assert rendered == bytes(expected)


@pytest.mark.parametrize("rate,available", ((2000, False), (2001, True)))
def test_beep_preview_availability_matches_renderability(
    monkeypatch: pytest.MonkeyPatch, rate: int, available: bool
) -> None:
    monkeypatch.setattr(settings, "SELECTABLE_AUDIO_STYLES", frozenset(AudioStyle))
    base_service, _, _, _, _ = _setup()
    pcm = PCMFormat(rate, 1, "s16", rate * 2)
    audio_metadata = dict(base_service.scan.audio)
    audio_metadata["line"] = AudioMetadata("synthetic", pcm, None)
    scan = replace(base_service.scan, audio=audio_metadata)
    catalog = load_word_catalog()
    config = resolve(
        catalog.as_catalog(),
        GlobalSettings(audio=AudioSettings(fade_ms=0, style=AudioStyle.BEEP)),
    )
    service, _, _, _, _ = _setup(scan=scan, matcher=Matcher(catalog, config))
    preview = service.line("line")

    @contextmanager
    def open_matching(_key: SegmentKey) -> Iterator[_Provider]:
        assert preview.pcm is not None
        yield _Provider(preview.pcm)

    assert preview.censored_audio_available is available
    assert preview.audio is not None
    if not available:
        assert preview.audio.status is AudioPlanStatus.RATE_TOO_LOW_FOR_BEEP
        with pytest.raises(PreviewUnavailableError):
            with service.open_audio(preview, open_matching, censored=True):
                pass
        with service.open_audio(preview, open_matching) as audio:
            assert b"".join(audio.blocks)
        assert preview not in service.suggestions()
    else:
        with service.open_audio(preview, open_matching, censored=True) as audio:
            censored = b"".join(audio.blocks)
        assert censored != b"\x01\x00" * pcm.frames


def test_unaligned_english_annotation_is_not_language_excluded() -> None:
    service, speech, _, matcher, _ = _setup()
    result = SpeechAnalysisResult(
        SegmentKey("content", "line"),
        "damn",
        (WordTiming("damn", None, None),),
        2.0,
    )
    item = speech_segment(matcher, result).occurrences[0]
    preview = PreviewService(
        service.scan,
        service.language,
        matcher,
        speech=replace(speech, analyses={"line": result}),
        classified=(ClassifiedOccurrence(item, Unconditional(), None),),
    ).line("line")
    assert preview.transcript is not None
    assert preview.transcript.annotations[0].language_excluded is False


def test_incomplete_lines_are_original_only_and_never_suggested() -> None:
    ids = ("ready", "unresolved", "unaligned", "mixed")
    assets = {sid: SourceAssetId(f"asset-{sid}") for sid in ids}
    fingerprints = {
        asset: SourceFingerprint(f"fingerprint-{sid}") for sid, asset in assets.items()
    }
    scan = ScanResult(
        "content",
        "source",
        tuple(Segment(sid) for sid in ids),
        {sid: AudioMetadata("synthetic", PCM, None) for sid in ids},
        {sid: frozenset({assets[sid]}) for sid in ids},
        fingerprints,
        {},
        {},
        segment_language_hints={sid: "en" for sid in ids},
    )
    catalog = load_word_catalog()
    matcher = Matcher(
        catalog,
        resolve(catalog.as_catalog(), GlobalSettings(audio=AudioSettings(fade_ms=0))),
    )
    texts = {
        "ready": "damn",
        "unresolved": "damn",
        "unaligned": "damn",
        "mixed": "damn hell",
    }
    results: dict[str, SpeechAnalysisResult] = {}
    classified: list[ClassifiedOccurrence] = []
    assessments = {}
    for sid, text in texts.items():
        words = (
            (WordTiming("damn", 1.0, 1.2), WordTiming("hell", 1.4, 1.6))
            if sid == "mixed"
            else (WordTiming("damn", 1.0, 1.2),)
        )
        if sid == "unaligned":
            words = (WordTiming("damn", None, None),)
        result = SpeechAnalysisResult(SegmentKey("content", sid), text, words, 2.0)
        results[sid] = result
        assessments[sid] = SpeechAssessment(SpeechAssessmentKind.SPEECH_RECOGNIZED)
        for index, occurrence in enumerate(speech_segment(matcher, result).occurrences):
            is_unresolved = sid == "unresolved" or (sid == "mixed" and index == 1)
            classified.append(
                ClassifiedOccurrence(
                    occurrence,
                    Unresolved("uncertain")
                    if is_unresolved
                    else ModelDecision(True, 0.9, False),
                    None,
                )
            )
    speech = SpeechScanResult(
        "content",
        "source",
        AnalysisSignature("{}", "digest"),
        results,
        assessments,
        fingerprints,
    )
    service = PreviewService(
        scan,
        assess_language(scan),
        matcher,
        speech=speech,
        classified=tuple(classified),
    )
    provider = _provider_for(service)
    for sid in ("unresolved", "unaligned", "mixed"):
        preview = service.line(sid)
        assert not preview.censored_audio_available
        with pytest.raises(PreviewUnavailableError):
            with service.open_audio(preview, provider, censored=True):
                pass
        with service.open_audio(preview, provider) as original:
            assert b"".join(original.blocks) == b"\x01\x00" * PCM.frames
    ready = service.line("ready")
    assert ready.censored_audio_available
    with service.open_audio(ready, provider, censored=True) as censored:
        rendered = b"".join(censored.blocks)
    expected = bytearray(b"\x01\x00" * PCM.frames)
    expected[920 * 2 : 1340 * 2] = b"\0" * (420 * 2)
    assert rendered == bytes(expected)
    assert tuple(item.segment_key.segment_id for item in service.suggestions()) == (
        "ready",
    )


def test_missing_classification_and_bounded_output_withhold_censored_audio() -> None:
    service, _, _, _, _ = _setup(classified=())
    preview = service.line("line")
    assert not preview.censored_audio_available
    with pytest.raises(PreviewUnavailableError):
        with service.open_audio(preview, _open, censored=True):
            pass
    bounded, _, _, _, _ = _setup(bounded=True)
    assert not bounded.line("line").censored_audio_available


def test_newly_enabled_unclassified_word_blocks_with_literal_reason() -> None:
    service, speech, _, matcher, _ = _setup()
    result = SpeechAnalysisResult(
        SegmentKey("content", "line"),
        "damn heck",
        (WordTiming("damn", 1.0, 1.2), WordTiming("heck", 1.3, 1.5)),
        2.0,
    )
    saved = classify_occurrences(
        FakeJudgeProvider(FakeJudge(0.9)), (speech_segment(matcher, result),)
    ).occurrences
    speech = replace(speech, analyses={"line": result})
    baseline = PreviewService(
        service.scan,
        service.language,
        matcher,
        speech=speech,
        classified=saved,
    )
    baseline_preview = baseline.line("line")
    assert baseline_preview.censored_audio_available
    catalog = matcher.catalog
    enabled_matcher = Matcher(
        catalog,
        resolve(
            catalog.as_catalog(),
            GlobalSettings(
                audio=AudioSettings(fade_ms=0),
                custom_entries=(CustomEntry("custom.heck", "heck"),),
            ),
        ),
    )
    enabled = PreviewService(
        service.scan,
        service.language,
        enabled_matcher,
        speech=speech,
        classified=saved,
    )
    preview = enabled.line("line")
    assert not preview.censored_audio_available
    assert preview.transcript is not None
    heck = next(
        annotation
        for annotation in preview.transcript.annotations
        if annotation.entry_id == "custom.heck"
    )
    assert heck.outcome == Unresolved("not classified")


@pytest.mark.parametrize("mismatch", ("fingerprint", "pcm"))
def test_current_preview_rejects_mismatched_provider(mismatch: str) -> None:
    service, _, _, _, _ = _setup()
    preview = service.line("line")
    assert service.is_current(preview)

    @contextmanager
    def mismatched(_key: SegmentKey) -> Iterator[_Provider]:
        if mismatch == "fingerprint":
            yield _Provider(fingerprint=SourceFingerprint("changed"))
        else:
            yield _Provider(info=PCMFormat(1000, 1, "s16", 1999))

    with pytest.raises(StalePreviewError):
        with service.open_audio(preview, mismatched):
            pass


@pytest.mark.parametrize(
    "change",
    (
        "none",
        "margin",
        "keep",
        "timing",
        "transcript",
        "native-text",
        "source-fingerprint",
    ),
)
def test_each_current_line_change_stales_only_that_preview(change: str) -> None:
    old, speech, result, matcher, original_classified = _setup()
    source_map = {"line": {ASSET: old.scan.fingerprints[ASSET]}}
    old_service = old
    new_scan = old.scan
    new_matcher = matcher
    new_speech = speech
    new_classified = original_classified
    new_texts = {"line": "damn"}

    if change == "keep":
        segments = (
            speech_segment(matcher, result),
            native_text_segment(matcher, result.segment_key, "damn"),
        )
        evaluation = evaluate_filtering(
            FakeJudgeProvider(FakeJudge(0.9)),
            matcher.config,
            "content",
            segments,
            source_map,
        )
        without_override = recalculate_filtering(
            IDENTITY,
            matcher.config,
            "content",
            segments,
            source_map,
            previous=evaluation.result,
        )
        keep = contextual_override(
            evaluation.result, evaluation.result.occurrences[0], censor=False
        )
        with_override = recalculate_filtering(
            IDENTITY,
            matcher.config,
            "content",
            segments,
            source_map,
            previous=evaluation.result,
            overrides=(keep,),
        )
        old_service = PreviewService(
            old.scan,
            old.language,
            matcher,
            speech=speech,
            classified=without_override.classified,
            source_texts=new_texts,
        )
        new_classified = with_override.classified
    elif change == "margin":
        catalog = matcher.catalog
        new_matcher = Matcher(
            catalog,
            resolve(
                catalog.as_catalog(),
                GlobalSettings(audio=AudioSettings(before_ms=120, fade_ms=0)),
            ),
        )
    elif change in {"timing", "transcript"}:
        changed_result = SpeechAnalysisResult(
            SegmentKey("content", "line"),
            "damn!" if change == "transcript" else result.transcript,
            (
                WordTiming(
                    "damn",
                    1.1 if change == "timing" else 1.0,
                    1.3 if change == "timing" else 1.2,
                ),
            ),
            2.0,
        )
        changed_audio = classify_occurrences(
            FakeJudgeProvider(FakeJudge(0.9)),
            (speech_segment(matcher, changed_result),),
        ).occurrences
        new_speech = replace(speech, analyses={"line": changed_result})
        new_classified = changed_audio + tuple(
            item for item in original_classified if item.occurrence.modality == "text"
        )
    elif change == "native-text":
        new_text = "oh damn"
        changed_text = classify_occurrences(
            FakeJudgeProvider(FakeJudge(0.9)),
            (native_text_segment(matcher, result.segment_key, new_text),),
        ).occurrences
        new_classified = (
            tuple(
                item
                for item in original_classified
                if item.occurrence.modality == "audio"
            )
            + changed_text
        )
        new_texts = {"line": new_text}
    elif change == "source-fingerprint":
        fingerprint = SourceFingerprint("new-fingerprint")
        new_scan = replace(
            old.scan,
            fingerprints={**old.scan.fingerprints, ASSET: fingerprint},
        )
        new_speech = replace(
            speech,
            source_fingerprints={**speech.source_fingerprints, ASSET: fingerprint},
        )

    new_service = PreviewService(
        new_scan,
        assess_language(new_scan),
        new_matcher,
        speech=new_speech,
        classified=new_classified,
        source_texts=new_texts,
    )
    old_line = old_service.line("line")
    old_other = old_service.line("other")
    assert old_service.is_current(old_line)
    assert old_service.is_current(old_other)
    if change == "none":
        assert new_service.is_current(old_line)
        with new_service.open_audio(old_line, _provider_for(old_service)):
            pass
        return

    assert not new_service.is_current(old_line)
    assert new_service.is_current(old_other)
    if change == "keep":
        current = new_service.line("line")
        assert current.audio is not None
        assert current.audio.status.value == "no-edit"
        assert current.transcript is not None
        assert current.transcript.annotations[0].outcome == ModelDecision(
            False, 0.9, False
        )
    with pytest.raises(StalePreviewError):
        with new_service.open_audio(old_line, _provider_for(old_service)):
            pass


def test_transcript_and_native_text_remain_separate() -> None:
    service, speech, result, matcher, _ = _setup(
        speech_text="damn", texts={"line": "Oh, damn it!"}
    )
    audio_occurrence = speech_segment(matcher, result).occurrences[0]
    text_occurrence = native_text_segment(
        matcher, result.segment_key, "Oh, damn it!"
    ).occurrences[0]
    service = PreviewService(
        service.scan,
        service.language,
        matcher,
        speech=speech,
        classified=(
            ClassifiedOccurrence(
                audio_occurrence, ModelDecision(False, 0.9, False), None
            ),
            ClassifiedOccurrence(text_occurrence, Unconditional(), None),
        ),
        source_texts={"line": "Oh, damn it!"},
    )
    preview = service.line("line")
    assert preview.transcript is not None and preview.text is not None
    assert preview.audio is not None
    assert preview.audio.status.value == "no-edit"
    assert preview.text.original == "Oh, damn it!"
    assert preview.text.proposed == "Oh, **** **!"
    assert preview.transcript.text == "damn"
    assert preview.transcript.transcript == "damn"
    assert preview.transcript.annotations[0].start == 0
    assert preview.transcript.annotations[0].end == 4
    assert preview.text.annotations[0].start == 4
    assert preview.text.annotations[0].end == 11

    excluded = replace(
        service.scan,
        language_portions={
            "line": (
                LanguagePortion("en", audio=(0.0, 2.0), text=(0, 4)),
                LanguagePortion("ja", audio=(0.0, 2.0), text=(4, 12)),
            )
        },
    )
    excluded_service = PreviewService(
        excluded,
        assess_language(excluded),
        matcher,
        speech=speech,
        classified=(
            ClassifiedOccurrence(
                audio_occurrence, ModelDecision(False, 0.9, False), None
            ),
        ),
        source_texts={"line": "Oh, damn it!"},
    )
    excluded_preview = excluded_service.line("line")
    assert excluded_preview.text is not None
    assert excluded_preview.text.proposed == "Oh, damn it!"
    assert excluded_preview.text.annotations[0].language_excluded


def test_foreign_classification_is_rejected() -> None:
    service, _, result, matcher, _ = _setup()
    occurrence = speech_segment(matcher, result).occurrences[0]
    with pytest.raises(ValueError):
        PreviewService(
            service.scan,
            service.language,
            matcher,
            classified=(
                ClassifiedOccurrence(
                    replace(occurrence, segment_key=SegmentKey("elsewhere", "line")),
                    Unresolved("x"),
                    None,
                ),
            ),
        )


def test_stale_speech_retains_original_only_audio() -> None:
    service, speech, _, _, _ = _setup()
    stale_speech = replace(speech, source_fingerprints={})
    stale = PreviewService(
        service.scan,
        service.language,
        service.matcher,
        speech=stale_speech,
        classified=(),
        source_texts={"line": "damn"},
    ).line("line")
    assert stale.speech is not None
    assert stale.speech.kind is SpeechAssessmentKind.STALE_SOURCE
    assert stale.original_audio_available
    assert not stale.censored_audio_available


def test_suggestions_are_stable_and_preview_does_not_modify_source(
    tmp_path: Path,
) -> None:
    source = tmp_path / "original.pcm"
    content = b"\x01\x00" * PCM.frames
    source.write_bytes(content)
    before = {
        path: (path.read_bytes(), path.stat().st_mtime_ns)
        for path in tmp_path.iterdir()
    }
    service, _, _, _, _ = _setup()
    preview = service.line("line")
    first = service.suggestions()
    second = service.suggestions()
    assert tuple(item.segment_key.segment_id for item in first) == ("line",)
    assert first == second

    @contextmanager
    def file_provider(_key: SegmentKey) -> Iterator[_Provider]:
        class FileProvider(_Provider):
            def blocks(self) -> Iterator[bytes]:
                yield source.read_bytes()

            def read_frames(self, start: int, count: int) -> bytes:
                raw = source.read_bytes()
                return raw[
                    start * self.info.frame_bytes : (start + count)
                    * self.info.frame_bytes
                ]

        yield FileProvider()

    with service.open_audio(preview, file_provider) as original:
        b"".join(original.blocks)
    with service.open_audio(preview, file_provider, censored=True) as censored:
        b"".join(censored.blocks)
    after = {
        path: (path.read_bytes(), path.stat().st_mtime_ns)
        for path in tmp_path.iterdir()
    }
    assert after == before


def test_suggestions_greedily_diversify_words_independent_of_input_order() -> None:
    ids = ("a", "b", "c")
    asset_by_line = {sid: SourceAssetId(f"asset-{sid}") for sid in ids}
    fingerprints = {
        asset: SourceFingerprint(f"fp-{sid}") for sid, asset in asset_by_line.items()
    }
    scan = ScanResult(
        "content",
        "source",
        tuple(Segment(sid) for sid in ids),
        {sid: AudioMetadata("synthetic", PCM, None) for sid in ids},
        {sid: frozenset({asset_by_line[sid]}) for sid in ids},
        fingerprints,
        {},
        {},
        segment_language_hints={sid: "en" for sid in ids},
    )
    catalog = load_word_catalog()
    matcher = Matcher(
        catalog,
        resolve(catalog.as_catalog(), GlobalSettings(audio=AudioSettings(fade_ms=0))),
    )
    results = {}
    classified: list[ClassifiedOccurrence] = []
    for sid, word in (("a", "damn"), ("b", "damn"), ("c", "hell")):
        result = SpeechAnalysisResult(
            SegmentKey("content", sid), word, (WordTiming(word, 1.0, 1.2),), 2.0
        )
        results[sid] = result
        classified.extend(
            classify_occurrences(
                FakeJudgeProvider(FakeJudge(0.9)),
                (speech_segment(matcher, result),),
            ).occurrences
        )
    speech = SpeechScanResult(
        "content",
        "source",
        AnalysisSignature("{}", "digest"),
        results,
        {sid: SpeechAssessment(SpeechAssessmentKind.SPEECH_RECOGNIZED) for sid in ids},
        fingerprints,
    )

    def make_service(
        segments: tuple[str, ...], items: tuple[ClassifiedOccurrence, ...]
    ) -> PreviewService:
        reordered_scan = replace(scan, segments=tuple(Segment(sid) for sid in segments))
        return PreviewService(
            reordered_scan,
            assess_language(reordered_scan),
            matcher,
            speech=speech,
            classified=items,
        )

    first_service = make_service(ids, tuple(classified))
    second_service = make_service(tuple(reversed(ids)), tuple(reversed(classified)))
    first = first_service.suggestions(2)
    second = second_service.suggestions(2)
    assert tuple(item.segment_key.segment_id for item in first) == ("a", "c")
    assert tuple(item.segment_key.segment_id for item in second) == ("a", "c")
    assert tuple(
        item.transcript.text for item in first if item.transcript is not None
    ) == (
        "damn",
        "hell",
    )


def test_mixed_language_preview_keeps_each_safe_modality_suggestible() -> None:
    ids = ("audio-safe", "text-safe")
    assets = {sid: SourceAssetId(f"asset-{sid}") for sid in ids}
    fingerprints = {
        asset: SourceFingerprint(f"fp-{sid}") for sid, asset in assets.items()
    }
    scan = ScanResult(
        "content",
        "source",
        tuple(Segment(sid) for sid in ids),
        {sid: AudioMetadata("synthetic", PCM, None) for sid in ids},
        {sid: frozenset({assets[sid]}) for sid in ids},
        fingerprints,
        {},
        {},
        language_portions={
            "audio-safe": (
                LanguagePortion("ja", audio=(0.0, 0.4), text=(2, 9)),
                LanguagePortion("en", audio=(0.4, 2.0), text=(0, 2)),
            ),
            "text-safe": (
                LanguagePortion("ja", audio=(0.0, 1.1), text=(4, 9)),
                LanguagePortion("en", audio=(1.1, 2.0), text=(0, 4)),
            ),
        },
    )
    catalog = load_word_catalog()
    matcher = Matcher(
        catalog,
        resolve(catalog.as_catalog(), GlobalSettings(audio=AudioSettings(fade_ms=0))),
    )
    classified: list[ClassifiedOccurrence] = []
    results = {}
    for sid in ids:
        key = SegmentKey("content", sid)
        result = SpeechAnalysisResult(key, "damn", (WordTiming("damn", 1.0, 1.2),), 2.0)
        results[sid] = result
        classified.extend(
            classify_occurrences(
                FakeJudgeProvider(FakeJudge(0.9)),
                (
                    speech_segment(matcher, result),
                    native_text_segment(matcher, key, "damn xxxx"),
                ),
            ).occurrences
        )
    speech = SpeechScanResult(
        "content",
        "source",
        AnalysisSignature("{}", "digest"),
        results,
        {sid: SpeechAssessment(SpeechAssessmentKind.SPEECH_RECOGNIZED) for sid in ids},
        fingerprints,
    )
    service = PreviewService(
        scan,
        assess_language(scan),
        matcher,
        speech=speech,
        classified=tuple(classified),
        source_texts={"audio-safe": "damn xxxx", "text-safe": "damn xxxx"},
    )
    audio_safe = service.line("audio-safe")
    text_safe = service.line("text-safe")
    assert audio_safe.censored_audio_available
    assert audio_safe.text is not None
    assert audio_safe.text.plan.status.value == "not-isolated"
    assert text_safe.audio is not None
    assert text_safe.audio.status.value == "skipped-incomplete-isolation"
    assert text_safe.text is not None and text_safe.text.proposed is not None
    assert text_safe.text.proposed == "**** xxxx"
    with service.open_audio(
        audio_safe, _provider_for(service), censored=True
    ) as censored:
        rendered = b"".join(censored.blocks)
    expected = bytearray(b"\x01\x00" * PCM.frames)
    expected[920 * 2 : 1340 * 2] = b"\0" * (420 * 2)
    assert rendered == bytes(expected)
    assert audio_safe.coverage.value == text_safe.coverage.value == "partial"
    assert {item.segment_key.segment_id for item in service.suggestions(2)} == set(ids)
