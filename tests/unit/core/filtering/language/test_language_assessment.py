"""Contract tests for shared language assessment."""

import inspect
import json
from collections.abc import Sequence
from dataclasses import replace
from typing import Any, cast

import pytest

from muteinous.core.audio.pcm import PCMFormat
from muteinous.core.filtering.language import (
    CoverageStatus,
    EditGuard,
    Eligibility,
    EvidenceBasis,
    LanguageAssessment,
    LanguagePortion,
    LanguageVerdict,
    TargetDisposition,
    assess_language,
    classify_tag,
    language_rules_signature,
    resolve_targets,
)
from muteinous.core.scan import AudioMetadata, ScanResult
from muteinous.models.segment import Segment
from muteinous.models.source import SourceAssetId


def make_scan(
    paths: Sequence[str] = ("voice/line.wav",),
    *,
    rates: Sequence[int] | None = None,
    frames: int | None = None,
    order: Sequence[int] | None = None,
) -> ScanResult:
    rates = rates or (22050,) * len(paths)
    order = order or tuple(range(len(paths)))
    segments = tuple(Segment(f"s{i}") for i in order)
    audio = {}
    dependencies = {}
    for index, (path, rate) in enumerate(zip(paths, rates)):
        sid = f"s{index}"
        pcm_frames = frames if frames is not None else rate
        audio[sid] = AudioMetadata("wav", PCMFormat(rate, 1, "s16", pcm_frames), None)
        dependencies[sid] = frozenset({SourceAssetId(path)})
    return ScanResult("content", "source", segments, audio, dependencies, {}, {}, {})


def _mappings(**values: Any) -> dict[str, Any]:
    return values


def _assess(
    scan: ScanResult, mappings: dict[str, Any] | None = None
) -> LanguageAssessment:
    return assess_language(scan, **(mappings or {}))


@pytest.mark.parametrize(
    ("tag", "expected"),
    [
        ("en", LanguageVerdict.ENGLISH),
        ("en-US", LanguageVerdict.ENGLISH),
        ("EN_us", LanguageVerdict.ENGLISH),
        ("eng", LanguageVerdict.ENGLISH),
        ("cmn", LanguageVerdict.UNSUPPORTED),
        ("yue", LanguageVerdict.UNSUPPORTED),
        ("fil", LanguageVerdict.UNSUPPORTED),
        ("ja", LanguageVerdict.UNSUPPORTED),
        ("jpn", LanguageVerdict.UNSUPPORTED),
        ("zh-Hant", LanguageVerdict.UNSUPPORTED),
        ("de-DE", LanguageVerdict.UNSUPPORTED),
    ],
)
def test_recognized_language_tags(tag: str, expected: LanguageVerdict) -> None:
    classified = classify_tag(tag)
    assert classified is not None
    assert LanguageVerdict(classified.value) == expected


@pytest.mark.parametrize(
    "tag",
    [
        "und",
        "mul",
        "zxx",
        "mis",
        "",
        "xx",
        "jp",
        "latin",
        "english",
        "123",
        "qaa",
        123,
        None,
        b"en",
    ],
)
def test_weak_or_invalid_language_tags_are_insufficient(tag: object) -> None:
    assert classify_tag(tag) is None


def test_metadata_precedence_and_explicit_conflicts() -> None:
    result = make_scan(("voice/ja/x.wav",))
    assert (
        _assess(
            result,
            _mappings(
                segment_hints={"s0": "en"},
                asset_hints={SourceAssetId("voice/ja/x.wav"): "ja"},
            ),
        )
        .outcome("s0")
        .verdict
        == LanguageVerdict.ENGLISH
    )
    assert (
        _assess(
            result,
            _mappings(
                segment_hints={"s0": "und"},
                asset_hints={SourceAssetId("voice/ja/x.wav"): "en"},
            ),
        )
        .outcome("s0")
        .verdict
        == LanguageVerdict.ENGLISH
    )
    conflicted = make_scan(("voice/ja/a.wav", "voice/ja/b.wav"))
    conflicted = ScanResult(
        conflicted.content_id,
        conflicted.source_id,
        conflicted.segments[:1],
        {"s0": conflicted.audio["s0"]},
        {
            "s0": frozenset(
                {SourceAssetId("voice/ja/a.wav"), SourceAssetId("voice/ja/b.wav")}
            )
        },
        conflicted.fingerprints,
        conflicted.failures,
        conflicted.enumeration_failures,
    )
    outcome = _assess(
        conflicted,
        _mappings(
            asset_hints={
                SourceAssetId("voice/ja/a.wav"): "en",
                SourceAssetId("voice/ja/b.wav"): "ja",
            }
        ),
    ).outcome("s0")
    assert (outcome.verdict, outcome.basis) == (
        LanguageVerdict.UNKNOWN,
        EvidenceBasis.CONFLICT,
    )
    assert (
        _assess(result, _mappings(segment_hints={"s0": "en"})).outcome("s0").verdict
        == LanguageVerdict.ENGLISH
    )
    assert (
        _assess(result, _mappings(segment_hints={"s0": "garbage"}))
        .outcome("s0")
        .verdict
        == LanguageVerdict.UNSUPPORTED
    )
    mixed_signals = _assess(
        make_scan(("voice/english/x.wav",)),
        _mappings(source_texts={"s0": "こんにちは世界"}),
    ).outcome("s0")
    assert (mixed_signals.verdict, mixed_signals.basis) == (
        LanguageVerdict.UNKNOWN,
        EvidenceBasis.CONFLICT,
    )


def test_segment_scoped_hint_overrides_asset_scoped_hint() -> None:
    result = make_scan(("voice/ja/x.wav",))
    outcome = _assess(
        result,
        _mappings(
            segment_hints={"s0": "en"},
            asset_hints={SourceAssetId("voice/ja/x.wav"): "ja"},
        ),
    ).outcome("s0")
    assert (outcome.verdict, outcome.basis) == (
        LanguageVerdict.ENGLISH,
        EvidenceBasis.SEGMENT_METADATA,
    )


def test_en_with_unclassified_portion_cannot_verify_english() -> None:
    result = _assess(
        make_scan(),
        _mappings(
            portions={
                "s0": (
                    LanguagePortion("en"),
                    LanguagePortion("und"),
                )
            }
        ),
    )
    outcome = result.outcome("s0")
    assert (outcome.verdict, outcome.basis) == (
        LanguageVerdict.UNKNOWN,
        EvidenceBasis.CONFLICT,
    )
    assert outcome.coverage == CoverageStatus.UNVERIFIED
    assert not result.coverage.verified_complete


def test_unclassified_portions_block_lower_tiers() -> None:
    asset_unsupported = _assess(
        make_scan(),
        _mappings(
            portions={"s0": (LanguagePortion("und"),)},
            asset_hints={SourceAssetId("voice/line.wav"): "ja"},
        ),
    ).outcome("s0")
    assert (asset_unsupported.verdict, asset_unsupported.basis) == (
        LanguageVerdict.UNSUPPORTED,
        EvidenceBasis.ASSET_METADATA,
    )

    heuristic_unsupported = _assess(
        make_scan(("voice/ja/x.wav",)),
        _mappings(portions={"s0": (object(),)}),
    ).outcome("s0")
    assert (heuristic_unsupported.verdict, heuristic_unsupported.basis) == (
        LanguageVerdict.UNSUPPORTED,
        EvidenceBasis.HEURISTIC,
    )

    asset_english = _assess(
        make_scan(),
        _mappings(
            portions={"s0": (LanguagePortion("und"),)},
            asset_hints={SourceAssetId("voice/line.wav"): "en"},
        ),
    ).outcome("s0")
    assert (asset_english.verdict, asset_english.basis) == (
        LanguageVerdict.UNKNOWN,
        EvidenceBasis.CONFLICT,
    )

    for scan, evidence in (
        (
            make_scan(("voice/en/x.wav",)),
            _mappings(portions={"s0": (LanguagePortion("xx"),)}),
        ),
        (
            make_scan(),
            _mappings(portions={"s0": (LanguagePortion("und"),)}),
        ),
    ):
        result = _assess(scan, evidence)
        assert (result.outcome("s0").verdict, result.outcome("s0").basis) == (
            LanguageVerdict.UNKNOWN,
            EvidenceBasis.CONFLICT,
        )
        assert not result.coverage.verified_complete

    conflicted_scan = make_scan(("voice/a.wav", "voice/b.wav"))
    conflicted_scan = ScanResult(
        conflicted_scan.content_id,
        conflicted_scan.source_id,
        conflicted_scan.segments[:1],
        {"s0": conflicted_scan.audio["s0"]},
        {"s0": frozenset({SourceAssetId("voice/a.wav"), SourceAssetId("voice/b.wav")})},
        conflicted_scan.fingerprints,
        conflicted_scan.failures,
        conflicted_scan.enumeration_failures,
    )
    conflict = _assess(
        conflicted_scan,
        _mappings(
            portions={"s0": (LanguagePortion("und"),)},
            asset_hints={
                SourceAssetId("voice/a.wav"): "en",
                SourceAssetId("voice/b.wav"): "ja",
            },
        ),
    ).outcome("s0")
    assert (conflict.verdict, conflict.basis) == (
        LanguageVerdict.UNKNOWN,
        EvidenceBasis.CONFLICT,
    )

    unsupported = _assess(
        make_scan(), _mappings(portions={"s0": (LanguagePortion("cmn"),)})
    ).outcome("s0")
    assert unsupported.verdict == LanguageVerdict.UNSUPPORTED


def test_classified_non_english_portions_are_protected_in_mixed_isolation() -> None:
    overlap = _assess(
        make_scan(),
        _mappings(
            portions={
                "s0": (
                    LanguagePortion("en", audio=(0.0, 0.6)),
                    LanguagePortion("ja", audio=(0.6, 0.8)),
                    LanguagePortion("cmn", audio=(0.5, 0.7)),
                )
            }
        ),
    ).outcome("s0")
    assert overlap.verdict == LanguageVerdict.MIXED
    assert overlap.audio == Eligibility.SKIPPED

    disjoint = _assess(
        make_scan(),
        _mappings(
            portions={
                "s0": (
                    LanguagePortion("en", audio=(0.0, 0.3), text=(0, 3)),
                    LanguagePortion("ja", audio=(0.3, 0.6), text=(3, 6)),
                    LanguagePortion("cmn", audio=(0.6, 1.0), text=(6, 9)),
                )
            },
            source_texts={"s0": "hellojapa"},
        ),
    ).outcome("s0")
    assert disjoint.audio == Eligibility.PARTIAL
    assert disjoint.classify_audio_target(0.7, 0.8, EditGuard()) == (
        TargetDisposition.LANGUAGE_EXCLUDED
    )
    assert (
        disjoint.classify_audio_target(0.29, 0.31, EditGuard(after=0.02))
        == TargetDisposition.NOT_ISOLATED
    )


@pytest.mark.parametrize(
    "bad_portion",
    [
        None,
        object(),
        LanguagePortion(cast(str, None), audio=(0.0, 1.0), text=(0, 8)),
    ],
)
def test_malformed_portion_entries_fail_closed_per_modality(
    bad_portion: object,
) -> None:
    outcome = _assess(
        make_scan(),
        _mappings(
            portions={
                "s0": (
                    LanguagePortion("en", audio=(0.0, 0.5), text=(0, 4)),
                    LanguagePortion("ja", audio=(0.5, 1.0), text=(4, 8)),
                    bad_portion,
                )
            }
        ),
    ).outcome("s0")
    assert outcome.verdict == LanguageVerdict.MIXED
    assert outcome.audio == outcome.text == Eligibility.SKIPPED


def test_non_sequence_portions_value_is_one_malformed_portion() -> None:
    outcome = _assess(
        make_scan(("voice/english/x.wav",)),
        _mappings(
            portions={"s0": "not-a-portion-sequence"},
        ),
    ).outcome("s0")
    assert (outcome.verdict, outcome.basis) == (
        LanguageVerdict.UNKNOWN,
        EvidenceBasis.CONFLICT,
    )
    assert outcome.coverage == CoverageStatus.UNVERIFIED


@pytest.mark.parametrize(
    "path",
    [
        "voice/no/x.wav",
        "voice/it/x.wav",
        "sfx/cat/meow.wav",
        "art/bg/x.wav",
        "ui/hi/x.wav",
        "fx/sun/x.wav",
        "data/it/x.wav",
        "locations/spa/x.wav",
        "data/pol/x.wav",
        "IS_OK.wav",
        "NO_UI.wav",
        "DA_TA.wav",
        "voice/polish/x.wav",
        "voice/ja.wav",
        "voice/jp.wav",
        "voice/jp",
        "voice/kr/x.wav",
        "voice/cn/x.wav",
        "voice/he_llo.wav",
        "x/ja_extra_stuff",
    ],
)
def test_heuristic_traps_remain_unknown(path: str) -> None:
    assert _assess(make_scan((path,))).outcome("s0").verdict == LanguageVerdict.UNKNOWN


@pytest.mark.parametrize(
    ("path", "expected"),
    [
        ("voice/ja/x.wav", LanguageVerdict.UNSUPPORTED),
        ("voice/JA/x.wav", LanguageVerdict.UNSUPPORTED),
        ("voice/jp/x.wav", LanguageVerdict.UNSUPPORTED),
        ("voice/JP/x.wav", LanguageVerdict.UNSUPPORTED),
        ("voice/Jp/x.wav", LanguageVerdict.UNSUPPORTED),
        ("voice/jpn/x.wav", LanguageVerdict.UNSUPPORTED),
        ("voice/de/x.wav", LanguageVerdict.UNSUPPORTED),
        ("line_de_DE.wav", LanguageVerdict.UNSUPPORTED),
        ("voice/de_DE_take.wav", LanguageVerdict.UNSUPPORTED),
        ("voice/english/x.wav", LanguageVerdict.ENGLISH),
        ("voice/Japanese_Voice/x.wav", LanguageVerdict.UNSUPPORTED),
        ("en_gb/x.wav", LanguageVerdict.ENGLISH),
    ],
)
def test_path_language_signals(path: str, expected: LanguageVerdict) -> None:
    assert _assess(make_scan((path,))).outcome("s0").verdict == expected


def test_jp_directory_conflicts_with_english_path_signal() -> None:
    outcome = _assess(make_scan(("voice/jp/english/line.wav",))).outcome("s0")
    assert (outcome.verdict, outcome.basis) == (
        LanguageVerdict.UNKNOWN,
        EvidenceBasis.CONFLICT,
    )
    hinted = _assess(
        make_scan(("voice/jp/line.wav",)),
        _mappings(segment_hints={"s0": "en"}),
    ).outcome("s0")
    assert (hinted.verdict, hinted.basis) == (
        LanguageVerdict.ENGLISH,
        EvidenceBasis.SEGMENT_METADATA,
    )


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("hello world", LanguageVerdict.UNKNOWN),
        ("こんにちは世界", LanguageVerdict.UNSUPPORTED),
        ("Привет мир", LanguageVerdict.UNSUPPORTED),
        ("مرحبا بالعالم", LanguageVerdict.UNSUPPORTED),
        ("안녕하세요 세계", LanguageVerdict.UNSUPPORTED),
        ("你好", LanguageVerdict.UNKNOWN),
        ("hello αβ", LanguageVerdict.UNKNOWN),
    ],
)
def test_source_text_heuristic_never_establishes_english(
    text: str, expected: LanguageVerdict
) -> None:
    assessment = _assess(make_scan(), _mappings(source_texts={"s0": text}))
    assert assessment.outcome("s0").verdict == expected
    if expected == LanguageVerdict.UNKNOWN:
        assert assessment.outcome("s0").coverage == CoverageStatus.UNVERIFIED
        assert not assessment.coverage.verified_complete


def test_outcomes_and_coverage_summary_include_all_statuses() -> None:
    scan = make_scan(
        ("voice/english/a.wav", "voice/ja/b.wav", "voice/line.wav", "voice/other.wav")
    )
    result = _assess(scan)
    assert result.outcome("s0").audio == result.outcome("s0").text == Eligibility.FULL
    assert result.outcome("s0").coverage == CoverageStatus.VERIFIED_ENGLISH
    assert [item.coverage for item in result.outcomes] == [
        CoverageStatus.VERIFIED_ENGLISH,
        CoverageStatus.SKIPPED_UNSUPPORTED,
        CoverageStatus.UNVERIFIED,
        CoverageStatus.UNVERIFIED,
    ]
    assert all(status in result.coverage.counts for status in CoverageStatus)
    assert result.coverage.counts[CoverageStatus.PARTIAL] == 0
    assert result.coverage.warnings == (
        CoverageStatus.UNVERIFIED,
        CoverageStatus.SKIPPED_UNSUPPORTED,
    )
    assert result.coverage.segments_by_status[CoverageStatus.UNVERIFIED] == ("s2", "s3")
    assert not result.coverage.verified_complete
    assert "voice" not in repr(result.coverage)


def mixed_evidence(
    en_audio: tuple[float, float] | None = (0.0, 0.5),
    ja_audio: tuple[float, float] | None = (0.5, 1.0),
    en_text: tuple[int, int] | None = (0, 4),
    ja_text: tuple[int, int] | None = (4, 8),
    text: str | None = "hellojapa",
) -> dict[str, Any]:
    return _mappings(
        portions={
            "s0": (
                LanguagePortion("en", audio=en_audio, text=en_text),
                LanguagePortion("ja", audio=ja_audio, text=ja_text),
            )
        },
        source_texts={} if text is None else {"s0": text},
    )


def test_mixed_modalities_are_independent_and_hint_only_is_not_isolated() -> None:
    outcome = _assess(make_scan(), mixed_evidence()).outcome("s0")
    assert outcome.verdict == LanguageVerdict.MIXED
    assert outcome.audio == outcome.text == Eligibility.PARTIAL
    audio_missing = _assess(
        make_scan(), mixed_evidence(en_audio=None, ja_audio=None)
    ).outcome("s0")
    assert audio_missing.audio == Eligibility.SKIPPED
    assert audio_missing.text == Eligibility.PARTIAL
    assert audio_missing.coverage == CoverageStatus.PARTIAL
    hint_only = _assess(
        make_scan(),
        _mappings(
            segment_hints={"s0": "en"},
            portions={"s0": (LanguagePortion("ja"),)},
        ),
    ).outcome("s0")
    assert hint_only.audio == Eligibility.SKIPPED
    assert hint_only.coverage == CoverageStatus.SKIPPED_INCOMPLETE_ISOLATION


@pytest.mark.parametrize(
    "invalid",
    [
        (0.0, 2.0),
        (0.0, float("nan")),
        (0.0, float("inf")),
        (False, 0.5),
        ("0", 0.5),
    ],
)
def test_invalid_mixed_ranges_are_not_isolated(invalid: tuple[object, object]) -> None:
    evidence = _mappings(
        portions={
            "s0": (
                LanguagePortion("en", audio=cast(tuple[float, float], invalid)),
                LanguagePortion("ja", audio=(0.5, 1.0)),
            )
        }
    )
    outcome = _assess(make_scan(), evidence).outcome("s0")
    assert outcome.audio == Eligibility.SKIPPED


def test_mixed_overlap_text_bounds_unsupported_and_subframe_ranges() -> None:
    overlap = _assess(
        make_scan(),
        mixed_evidence(en_audio=(0.0, 0.6), ja_audio=(0.5, 1.0)),
    ).outcome("s0")
    assert overlap.audio == Eligibility.SKIPPED
    out_of_bounds_text = _assess(
        make_scan(), mixed_evidence(text="short", en_text=(0, 4), ja_text=(4, 8))
    ).outcome("s0")
    assert out_of_bounds_text.text == Eligibility.SKIPPED
    unsupported = _assess(
        make_scan(),
        _mappings(portions={"s0": (LanguagePortion("ja"),)}),
    ).outcome("s0")
    assert unsupported.verdict == LanguageVerdict.UNSUPPORTED
    short = _assess(
        make_scan(),
        mixed_evidence(en_audio=(0.1, 0.10001), ja_audio=(0.5, 1.0)),
    ).outcome("s0")
    assert short.audio == Eligibility.SKIPPED


@pytest.mark.parametrize("rate", [22050, 44100, 48000])
def test_audio_guard_math_at_multiple_rates(rate: int) -> None:
    edge = 0.33333
    portions = _mappings(
        portions={
            "s0": (
                LanguagePortion("en", audio=(0.0, edge)),
                LanguagePortion("ja", audio=(edge, 1.0)),
            )
        }
    )
    outcome = _assess(make_scan(rates=(rate,)), portions).outcome("s0")
    assert (
        outcome.classify_audio_target(edge - 0.02, edge - 0.01, EditGuard(after=0.02))
        == TargetDisposition.NOT_ISOLATED
    )
    assert (
        outcome.classify_audio_target(edge - 0.05, edge - 0.04, EditGuard(after=0.01))
        == TargetDisposition.PERMITTED
    )
    assert (
        outcome.classify_audio_target(edge - 0.03, edge - 0.02, EditGuard(fade=0.02))
        == TargetDisposition.NOT_ISOLATED
    )
    interior = _assess(
        make_scan(rates=(rate,)),
        _mappings(
            portions={
                "s0": (
                    LanguagePortion("ja", audio=(0.0, 0.3)),
                    LanguagePortion("en", audio=(0.3, 0.6)),
                    LanguagePortion("ja", audio=(0.6, 1.0)),
                )
            }
        ),
    ).outcome("s0")
    assert (
        interior.classify_audio_target(0.31, 0.32, EditGuard(before=0.01, fade=0.03))
        == TargetDisposition.NOT_ISOLATED
    )
    assert (
        outcome.classify_audio_target(0.0, 0.1, EditGuard())
        == TargetDisposition.PERMITTED
    )
    assert (
        outcome.classify_audio_target(0.7, 0.8, EditGuard())
        == TargetDisposition.LANGUAGE_EXCLUDED
    )
    assert (
        outcome.classify_audio_target(0.4, 0.45, EditGuard())
        == TargetDisposition.LANGUAGE_EXCLUDED
    )
    assert (
        outcome.classify_audio_target(0.3, 0.4, EditGuard())
        == TargetDisposition.NOT_ISOLATED
    )


def test_segment_edge_english_and_audio_resolution() -> None:
    evidence = _mappings(
        portions={
            "s0": (
                LanguagePortion("en", audio=(0.0, 0.5)),
                LanguagePortion("ja", audio=(0.5, 1.0)),
            )
        }
    )
    outcome = _assess(make_scan(), evidence).outcome("s0")
    assert (
        outcome.classify_audio_target(0.0, 0.1, EditGuard())
        == TargetDisposition.PERMITTED
    )
    rejected = resolve_targets(
        outcome, EditGuard(), audio_targets=((0.1, 0.2), (0.49, 0.51))
    )
    assert rejected.skipped and rejected.audio == rejected.text == ()
    assert rejected.coverage == CoverageStatus.SKIPPED_INCOMPLETE_ISOLATION
    resolved = resolve_targets(
        outcome, EditGuard(), audio_targets=((0.1, 0.2), (0.7, 0.8))
    )
    assert not resolved.skipped
    assert resolved.coverage == outcome.coverage
    assert resolved.audio == ((0.1, 0.2),)
    assert resolved.excluded_audio == ((0.7, 0.8),)


def test_unlabeled_gap_is_not_permitted_or_language_excluded() -> None:
    evidence = _mappings(
        portions={
            "s0": (
                LanguagePortion("en", audio=(0.0, 0.3)),
                LanguagePortion("ja", audio=(0.5, 1.0)),
            )
        }
    )
    outcome = _assess(make_scan(), evidence).outcome("s0")
    assert outcome.classify_audio_target(0.4, 0.45, EditGuard()) == (
        TargetDisposition.NOT_ISOLATED
    )


@pytest.mark.parametrize("field", ["before", "after", "fade"])
@pytest.mark.parametrize("bad", [-1.0, float("nan"), float("inf")])
def test_edit_guard_rejects_invalid_values(field: str, bad: float) -> None:
    with pytest.raises(ValueError):
        EditGuard(**{field: bad})


def test_text_target_resolution_is_atomic() -> None:
    outcome = _assess(make_scan(), mixed_evidence()).outcome("s0")
    assert outcome.classify_text_target(0, 2) == TargetDisposition.PERMITTED
    assert outcome.classify_text_target(4, 6) == TargetDisposition.LANGUAGE_EXCLUDED
    assert outcome.classify_text_target(3, 5) == TargetDisposition.NOT_ISOLATED
    assert resolve_targets(outcome, EditGuard(), text_targets=((0, 2), (3, 5))).skipped
    resolved = resolve_targets(outcome, EditGuard(), text_targets=((0, 2), (4, 6)))
    assert not resolved.skipped
    assert resolved.audio == ()
    assert resolved.text == ((0, 2),)
    assert resolved.excluded_text == ((4, 6),)


def test_transcript_is_not_an_assessment_input() -> None:
    assert "transcript" not in inspect.signature(assess_language).parameters
    outcome = _assess(
        make_scan(), _mappings(source_texts={"s0": "hello there"})
    ).outcome("s0")
    assert outcome.verdict == LanguageVerdict.UNKNOWN
    assert outcome.coverage == CoverageStatus.UNVERIFIED


def test_rules_signature_tracks_thresholds(monkeypatch: pytest.MonkeyPatch) -> None:
    from muteinous.core.filtering.language import rules

    first = language_rules_signature()
    assert first == language_rules_signature()
    monkeypatch.setattr(rules, "TEXT_NON_LATIN_SHARE", 0.7)
    assert language_rules_signature() != first
    monkeypatch.setattr(rules, "TEXT_MIN_LETTERS", rules.TEXT_MIN_LETTERS + 1)
    assert language_rules_signature() != first


def test_rules_signature_tracks_country_code_directory_aliases(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from muteinous.core.filtering.language import rules

    first = language_rules_signature()
    monkeypatch.setitem(rules._COUNTRY_CODE_DIRECTORY_ALIASES, "jp", "ko")
    assert language_rules_signature() != first


def test_fingerprint_is_ordered_by_id_and_excludes_evidence_basis_and_text() -> None:
    first_scan = make_scan(("voice/english/a.wav", "voice/line.wav"))
    reverse_scan = make_scan(("voice/english/a.wav", "voice/line.wav"), order=(1, 0))
    evidence_a = _mappings(segment_hints={"s0": "en"})
    evidence_b = _mappings(segment_hints={"s0": "eng"})
    one = _assess(first_scan, evidence_a)
    two = _assess(first_scan, evidence_b)
    assert one.fingerprint == two.fingerprint
    assert one.fingerprint == _assess(first_scan, evidence_a).fingerprint
    assert json.loads(one.fingerprint.canonical_json)["schema"] == 1
    assert "voice" not in one.fingerprint.canonical_json
    text_assessment = _assess(
        first_scan,
        _mappings(
            segment_hints={"s0": "en"},
            source_texts={"s0": "private source string"},
        ),
    )
    assert "private source string" not in text_assessment.fingerprint.canonical_json
    assert _assess(reverse_scan, evidence_a).fingerprint == one.fingerprint
    ordered_a = _assess(first_scan, _mappings(segment_hints={"s0": "en", "s1": "ja"}))
    ordered_b = _assess(first_scan, _mappings(segment_hints={"s1": "ja", "s0": "en"}))
    assert ordered_a.fingerprint == ordered_b.fingerprint


def test_fingerprint_changes_with_mixed_ranges_eligibility_and_coverage() -> None:
    scan = make_scan()
    base = _assess(scan, mixed_evidence()).fingerprint
    changed_audio = _assess(scan, mixed_evidence(en_audio=(0.0, 0.4))).fingerprint
    changed_text = _assess(
        scan, mixed_evidence(en_text=(0, 3), ja_text=(4, 8))
    ).fingerprint
    unsupported = _assess(scan, _mappings(segment_hints={"s0": "ja"})).fingerprint
    assert len({base, changed_audio, changed_text, unsupported}) == 4


def test_outcome_lookup_is_by_segment_id_and_rejects_unknown_ids() -> None:
    paths = ("voice/en/a.wav", "voice/line.wav", "voice/ja/c.wav")
    assessment = _assess(make_scan(paths, order=(2, 0, 1)))
    for index in range(len(paths)):
        sid = f"s{index}"
        assert assessment.outcome(sid).segment_id == sid
    with pytest.raises(KeyError):
        assessment.outcome("missing")


def test_outcome_index_is_not_part_of_identity_or_replacement() -> None:
    scan = make_scan(("voice/en/a.wav", "voice/line.wav"))
    assessment = _assess(scan)
    rebuilt = _assess(scan)
    assert assessment == rebuilt
    assert "_by_id" not in repr(assessment)
    reordered = replace(assessment, outcomes=tuple(reversed(assessment.outcomes)))
    assert reordered.outcome("s0") is assessment.outcome("s0")
    assert reordered.outcome("s1") is assessment.outcome("s1")
    assert reordered.outcomes == tuple(reversed(assessment.outcomes))
