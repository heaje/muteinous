import pytest

from muteinous.core.filtering.effective import resolve
from muteinous.core.filtering.judgment import (
    ClassifiedOccurrence,
    ModelDecision,
    Outcome,
    Unconditional,
    Unresolved,
    classify_occurrences,
    native_text_segment,
)
from muteinous.core.filtering.language.outcome import (
    CoverageStatus,
    Eligibility,
    EvidenceBasis,
    LanguageVerdict,
    SegmentLanguageOutcome,
)
from muteinous.core.filtering.matching import Match, Matcher, Occurrence
from muteinous.core.filtering.settings import GlobalSettings, TextStyle
from muteinous.core.filtering.text_edits import (
    TextEdit,
    TextEditPlan,
    TextPlanStatus,
    plan_text_edits,
)
from muteinous.core.filtering.word_catalog import load_word_catalog
from muteinous.models.segment import SegmentKey
from tests.support.context_judge import FakeJudge, FakeJudgeProvider

KEY = SegmentKey("synthetic", "line")


def language(
    verdict: LanguageVerdict = LanguageVerdict.ENGLISH,
    *,
    segment_id: str = KEY.segment_id,
    text: Eligibility = Eligibility.FULL,
    english: tuple[tuple[int, int], ...] = (),
    protected: tuple[tuple[int, int], ...] = (),
) -> SegmentLanguageOutcome:
    return SegmentLanguageOutcome(
        segment_id,
        verdict,
        EvidenceBasis.SEGMENT_METADATA,
        Eligibility.FULL,
        text,
        CoverageStatus.VERIFIED_ENGLISH,
        None,
        None,
        (),
        (),
        english,
        protected,
    )


def classified(
    start: int,
    end: int,
    outcome: Outcome = Unconditional(),
    *,
    modality: str = "text",
) -> ClassifiedOccurrence:
    match = Match("entry", "variant", start, end, start, end, (), False, False)
    occurrence = Occurrence(KEY, modality, start, end, "entry", "variant", match)
    return ClassifiedOccurrence(occurrence, outcome, None)


def apply(text: str, edits: tuple[TextEdit, ...]) -> str:
    result = text
    for edit in reversed(edits):
        result = result[: edit.start] + edit.replacement + result[edit.end :]
    return result


def plan(
    text: str,
    spans: tuple[tuple[int, int], ...],
    *,
    style: TextStyle = TextStyle.ASTERISKS,
    outcomes: tuple[ClassifiedOccurrence, ...] = (),
    lang: SegmentLanguageOutcome | None = None,
    enabled: bool = True,
    markup: tuple[tuple[int, int], ...] = (),
) -> TextEditPlan:
    return plan_text_edits(
        KEY,
        text,
        outcomes or tuple(classified(a, b) for a, b in spans),
        lang or language(),
        enabled=enabled,
        style=style,
        markup=markup,
    )


def test_exact_codepoint_offsets_repeated_targets_and_phrase_masking() -> None:
    text = "😀 damn it, damn it"
    spans = ((2, 9), (11, 18))
    result = plan(text, spans)
    assert [(edit.start, edit.end) for edit in result.edits] == [
        (2, 6),
        (7, 9),
        (11, 15),
        (16, 18),
    ]
    assert apply(text, result.edits) == "😀 **** **, **** **"


def test_real_matching_and_judgment_seam_to_effective_text_plan() -> None:
    catalog = load_word_catalog()
    effective = resolve(catalog.as_catalog(), GlobalSettings())
    matcher = Matcher(catalog, effective)
    cases = (
        (KEY, "Well, damn it!", ((6, 13),), "Well, **** **!"),
        (
            SegmentKey("synthetic", "overlap"),
            "God damn it.",
            ((0, 8), (4, 11)),
            "*** **** **.",
        ),
    )
    for key, text, expected_targets, expected_text in cases:
        segment = native_text_segment(matcher, key, text)
        classified = classify_occurrences(FakeJudgeProvider(FakeJudge()), (segment,))
        assert (
            tuple(
                (item.occurrence.match.target_start, item.occurrence.match.target_end)
                for item in classified.occurrences
            )
            == expected_targets
        )
        result = plan_text_edits(
            key,
            text,
            classified.occurrences,
            language(segment_id=key.segment_id),
            enabled=effective.text_enabled,
            style=effective.text.style,
        )
        assert apply(text, result.edits) == expected_text


@pytest.mark.parametrize(
    ("text", "span", "expected"),
    [
        ("e\u0301x", (1, 2), "*x"),
        ("\U0001f469\u200d\U0001f4bbx", (1, 2), "*x"),
        ("\U0001f1fa\U0001f1f8x", (1, 2), "*x"),
        ("\u1100\u1161\u11a8x", (1, 2), "*x"),
        ("\u0915\u094d\u093c\u0937x", (3, 4), "*x"),
    ],
)
def test_targets_widen_to_whole_grapheme_clusters(
    text: str, span: tuple[int, int], expected: str
) -> None:
    result = plan(text, (span,))
    assert apply(text, result.edits) == expected
    assert result.edits[0].start == 0


def test_markup_inside_target_and_punctuation_are_preserved() -> None:
    text = "a$$ <b>damn-it</b>!"
    result = plan(text, ((0, len(text)),), markup=((4, 7), (14, 18)))
    assert apply(text, result.edits) == "*** <b>****-**</b>!"
    assert all(not (edit.start < 18 and 14 < edit.end) for edit in result.edits)


def test_judgments_and_blocking_are_segment_atomic() -> None:
    assert not plan(
        "damn",
        ((0, 4),),
        outcomes=(classified(0, 4, ModelDecision(False, 0.9, False)),),
    ).edits
    assert (
        apply(
            "damn",
            plan(
                "damn",
                ((0, 4),),
                outcomes=(classified(0, 4, ModelDecision(True, 0.9, False)),),
            ).edits,
        )
        == "****"
    )
    assert (
        plan("damn", (), outcomes=(classified(0, 4, Unresolved("failed")),)).status
        is TextPlanStatus.UNRESOLVED
    )


def test_language_exclusion_and_isolation() -> None:
    mixed = language(
        LanguageVerdict.MIXED,
        text=Eligibility.PARTIAL,
        english=((0, 4),),
        protected=((5, 9),),
    )
    result = plan("damn word", ((0, 4), (5, 9)), lang=mixed)
    assert apply("damn word", result.edits) == "**** word"
    assert result.language_excluded == ((5, 9),)
    unsupported = language(LanguageVerdict.UNSUPPORTED, text=Eligibility.SKIPPED)
    assert plan("damn", ((0, 4),), lang=unsupported).status is TextPlanStatus.COMPLETE
    failed = language(LanguageVerdict.MIXED, text=Eligibility.SKIPPED)
    assert plan("damn", ((0, 4),), lang=failed).status is TextPlanStatus.NOT_ISOLATED


def test_disabled_styles_overlap_and_unmaskable_targets() -> None:
    assert plan("damn", ((0, 4),), enabled=False).status is TextPlanStatus.DISABLED
    assert (
        apply(
            "damn it",
            plan("damn it", ((0, 7),), style=TextStyle.FIRST_LETTER_VISIBLE).edits,
        )
        == "d*** i*"
    )
    assert (
        apply(
            "damn 'it",
            plan(
                "damn 'it",
                ((0, 8),),
                style=TextStyle.FIRST_LETTER_VISIBLE,
            ).edits,
        )
        == "d*** 'i*"
    )
    assert (
        apply(
            "a -damn",
            plan("a -damn", ((0, 7),), style=TextStyle.FIRST_LETTER_VISIBLE).edits,
        )
        == "a -d***"
    )
    assert apply("ab", plan("ab", ((0, 2),), style=TextStyle.GRAWLIX).edits) == "@#"
    assert (
        apply("ab cd", plan("ab cd", ((0, 5),), style=TextStyle.GRAWLIX).edits)
        == "@# @#"
    )
    markup_word = plan(
        "d<b>amn</b>",
        ((0, 11),),
        style=TextStyle.FIRST_LETTER_VISIBLE,
        markup=((1, 4), (7, 11)),
    )
    assert apply("d<b>amn</b>", markup_word.edits) == "d<b>***</b>"
    overlapping = plan(
        "God damn it", ((0, 7), (4, 11)), style=TextStyle.FIRST_LETTER_VISIBLE
    )
    assert apply("God damn it", overlapping.edits) == "G** d*** i*"
    assert (
        plan("a", ((0, 1),), style=TextStyle.FIRST_LETTER_VISIBLE).status
        is TextPlanStatus.UNMASKABLE
    )
    assert plan("!!!", ((0, 3),)).status is TextPlanStatus.UNMASKABLE


def test_markup_only_target_is_complete_and_audio_is_rejected() -> None:
    assert plan("<b>", ((0, 3),), markup=((0, 3),)).status is TextPlanStatus.COMPLETE
    with pytest.raises(ValueError):
        plan("damn", (), outcomes=(classified(0, 4, modality="audio"),))
