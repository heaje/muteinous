import math
import struct
from dataclasses import replace
from typing import Any

import pytest

from muteinous.core.audio.pcm import PCMFormat, censor_spans
from muteinous.core.filtering.audio_edits import (
    AudioPlanStatus,
    plan_audio_edits,
    render_audio_instruction,
)
from muteinous.core.filtering.effective import EffectiveConfiguration, resolve
from muteinous.core.filtering.judgment import (
    ClassifiedOccurrence,
    classify_occurrences,
    speech_segment,
)
from muteinous.core.filtering.language import (
    LanguagePortion,
    SegmentLanguageOutcome,
    assess_language,
)
from muteinous.core.filtering.matching import Matcher
from muteinous.core.filtering.settings import (
    PROVISIONAL_BEEP_HZ,
    PROVISIONAL_BEEP_LEVEL,
    AudioSettings,
    AudioStyle,
    GlobalSettings,
)
from muteinous.core.scan import AudioMetadata, ScanResult
from muteinous.models.segment import Segment, SegmentKey
from muteinous.models.speech import SpeechAnalysisResult, WordTiming
from tests.support.context_judge import FakeJudge, FakeJudgeProvider
from tests.unit.core.filtering.test_matching import make_catalog


def _segment_fixture(
    *,
    mixed: bool = False,
) -> tuple[
    SpeechAnalysisResult,
    tuple[ClassifiedOccurrence, ...],
    EffectiveConfiguration,
    PCMFormat,
    SegmentLanguageOutcome,
]:
    words = (
        WordTiming("blorf", 0.215, 0.385),
        WordTiming("later", 0.7, 0.8),
    )
    key = SegmentKey("synthetic", "cut")
    result = SpeechAnalysisResult(key, "blorf later", words, 1.0)
    variants: dict[
        str, list[tuple[str, str, str, int | None, dict[str, Any] | None]]
    ] = {"bad": [("bad-v", "blorf", "whole", None, None)]}
    catalog = make_catalog(variants)
    config = resolve(
        catalog.as_catalog(),
        GlobalSettings(audio=AudioSettings(before_ms=100, after_ms=80, fade_ms=20)),
    )
    matcher = Matcher(catalog, config)
    classified = classify_occurrences(
        FakeJudgeProvider(FakeJudge()), (speech_segment(matcher, result),)
    ).occurrences
    pcm = PCMFormat(100, 1, "s16", 100)
    scan = ScanResult(
        "synthetic",
        "source",
        (Segment("cut"),),
        {"cut": AudioMetadata("synthetic", pcm, None)},
        {"cut": frozenset()},
        {},
        {},
        {},
    )
    portions = (
        (
            LanguagePortion("en", audio=(0.0, 0.6)),
            LanguagePortion("ja", audio=(0.6, 1.0)),
        )
        if mixed
        else None
    )
    language = assess_language(
        scan,
        segment_hints={} if mixed else {"cut": "en"},
        portions={"cut": portions} if portions is not None else None,
    ).outcome("cut")
    return result, classified, config, pcm, language


def test_instruction_renderer_honors_each_style() -> None:
    result, classified, config, pcm, language = _segment_fixture()
    plan = plan_audio_edits(
        result, classified, config=config, pcm=pcm, language=language
    )
    assert plan.instruction is not None
    pcm = PCMFormat(5000, 1, "s16", 5000)
    values = [1000 + frame for frame in range(pcm.frames)]
    original = b"".join(struct.pack("<h", value) for value in values)
    rendered = {
        style: b"".join(
            render_audio_instruction(
                pcm,
                [original[:5000], original[5000:]],
                replace(plan.instruction, style=style),
                read_frames=lambda start, count: original[
                    start * pcm.frame_bytes : (start + count) * pcm.frame_bytes
                ],
            )
        )
        for style in AudioStyle
    }
    cut = plan.instruction.cuts[0]
    start = math.floor(cut.start * pcm.rate)
    end = math.ceil(cut.end * pcm.rate)
    down = min(
        math.floor(plan.instruction.fade * pcm.rate),
        math.floor(cut.word_start * pcm.rate) - start,
    )
    up = min(
        math.floor(plan.instruction.fade * pcm.rate),
        end - math.ceil(cut.word_end * pcm.rate),
    )
    core_start, core_end = start + down, end - up
    silence_frames = [
        struct.unpack("<h", rendered[AudioStyle.SILENCE][i * 2 : i * 2 + 2])[0]
        for i in range(core_start, core_end)
    ]
    assert silence_frames == [0] * len(silence_frames)
    reverse_frames = [
        struct.unpack("<h", rendered[AudioStyle.REVERSED][i * 2 : i * 2 + 2])[0]
        for i in range(core_start, core_end)
    ]
    assert (
        reverse_frames
        == list(reversed(values[start:end]))[down : len(values[start:end]) - up]
    )
    probe = core_start + 17
    beep = struct.unpack("<h", rendered[AudioStyle.BEEP][probe * 2 : probe * 2 + 2])[0]
    expected_beep = round(
        PROVISIONAL_BEEP_LEVEL
        * math.sin(2 * math.pi * PROVISIONAL_BEEP_HZ * (probe - start) / pcm.rate)
        * 32767
    )
    assert beep == expected_beep
    assert beep != values[probe]
    assert beep != values[start + end - 1 - probe]


def test_ready_instruction_edits_only_padded_cuts_with_outward_rounding() -> None:
    result, classified, config, pcm, language = _segment_fixture()
    plan = plan_audio_edits(
        result, classified, config=config, pcm=pcm, language=language
    )
    assert plan.status == AudioPlanStatus.READY
    assert plan.instruction is not None
    cut = plan.instruction.cuts[0]
    assert (cut.start, cut.word_start, cut.word_end, cut.end) == pytest.approx(
        (0.115, 0.215, 0.385, 0.525)
    )
    original = struct.pack("<h", 12000) * pcm.frames
    edited = b"".join(
        censor_spans(
            pcm,
            (original,),
            plan.instruction.cuts,
            fade=plan.instruction.fade,
            curve=plan.instruction.curve,  # type: ignore[arg-type]
        )
    )
    frames = [edited[index : index + 2] for index in range(0, len(edited), 2)]
    source = [original[index : index + 2] for index in range(0, len(original), 2)]
    assert frames[:11] == source[:11]
    assert frames[11] == source[11] and frames[12] != source[12]
    assert frames[21:51] == [bytes(2)] * 30
    assert frames[51] != source[51] and frames[52] == source[52]
    assert frames[53:] == source[53:]


def test_permitted_mixed_segment_instruction_stays_inside_english_frames() -> None:
    result, classified, config, pcm, language = _segment_fixture(mixed=True)
    plan = plan_audio_edits(
        result, classified, config=config, pcm=pcm, language=language
    )
    assert plan.status == AudioPlanStatus.READY
    assert plan.instruction is not None
    original = struct.pack("<h", 8000) * pcm.frames
    edited = b"".join(
        censor_spans(
            pcm,
            (original,),
            plan.instruction.cuts,
            fade=plan.instruction.fade,
            curve=plan.instruction.curve,  # type: ignore[arg-type]
        )
    )
    changed = {
        index
        for index in range(pcm.frames)
        if edited[index * 2 : index * 2 + 2] != original[index * 2 : index * 2 + 2]
    }
    assert changed
    assert all(
        any(start <= frame < end for start, end in language.english_audio_frames)
        for frame in changed
    )


def test_merged_instruction_has_no_internal_fade_between_targets() -> None:
    key = SegmentKey("synthetic", "merged")
    result = SpeechAnalysisResult(
        key,
        "blorf plonk",
        (WordTiming("blorf", 0.5, 0.6), WordTiming("plonk", 0.68, 0.78)),
        1.0,
    )
    catalog = make_catalog(
        {
            "first": [("first-v", "blorf", "whole", None, None)],
            "second": [("second-v", "plonk", "whole", None, None)],
        }
    )
    config = resolve(
        catalog.as_catalog(),
        GlobalSettings(audio=AudioSettings(before_ms=80, after_ms=80, fade_ms=20)),
    )
    classified = classify_occurrences(
        FakeJudgeProvider(FakeJudge()),
        (speech_segment(Matcher(catalog, config), result),),
    ).occurrences
    pcm = PCMFormat(100, 1, "s16", 100)
    scan = ScanResult(
        "synthetic",
        "source",
        (Segment("merged"),),
        {"merged": AudioMetadata("synthetic", pcm, None)},
        {"merged": frozenset()},
        {},
        {},
        {},
    )
    language = assess_language(scan, segment_hints={"merged": "en"}).outcome("merged")
    plan = plan_audio_edits(
        result, classified, config=config, pcm=pcm, language=language
    )
    assert plan.instruction is not None
    assert len(plan.instruction.cuts) == 1
    original = struct.pack("<h", 10000) * pcm.frames
    edited = b"".join(
        censor_spans(
            pcm,
            (original,),
            plan.instruction.cuts,
            fade=plan.instruction.fade,
            curve=plan.instruction.curve,  # type: ignore[arg-type]
        )
    )
    frames = [edited[index : index + 2] for index in range(0, len(edited), 2)]
    assert frames[60:68] == [bytes(2)] * 8
