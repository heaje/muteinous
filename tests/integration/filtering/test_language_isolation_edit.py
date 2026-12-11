"""Integration contract between mixed-language isolation and the PCM editor."""

from collections.abc import Iterable

import pytest

from muteinous.core.audio.pcm import BLOCK_FRAMES, PCMFormat, censor_blocks
from muteinous.core.filtering.language import (
    CoverageStatus,
    EditGuard,
    LanguagePortion,
    TargetDisposition,
    assess_language,
    resolve_targets,
)
from muteinous.core.scan import AudioMetadata, ScanResult
from muteinous.models.segment import Segment


def _scan(rate: int, frames: int) -> ScanResult:
    pcm = PCMFormat(rate, 1, "s16", frames)
    return ScanResult(
        "content",
        "source",
        (Segment("s0"),),
        {"s0": AudioMetadata("synthetic", pcm, None)},
        {"s0": frozenset()},
        {},
        {},
        {},
    )


def _portions(duration: float, layout: str) -> tuple[LanguagePortion, ...]:
    boundary = 0.33333
    ranges: tuple[tuple[str, tuple[float, float]], ...]
    if layout == "english-at-start":
        ranges = (("en", (0.0, boundary)), ("ja", (boundary, duration)))
    elif layout == "english-at-end":
        ranges = (("ja", (0.0, boundary)), ("en", (boundary, duration)))
    else:
        ranges = (
            ("ja", (0.0, 0.25)),
            ("en", (0.25, 0.9)),
            ("ja", (0.9, duration)),
        )
    return tuple(LanguagePortion(tag, audio=audio) for tag, audio in ranges)


def _blocks(data: bytes, info: PCMFormat) -> Iterable[bytes]:
    size = BLOCK_FRAMES * info.frame_bytes
    return (data[start : start + size] for start in range(0, len(data), size))


def _modified_frames(before: bytes, after: bytes, frame_bytes: int) -> set[int]:
    return {
        frame
        for frame in range(len(before) // frame_bytes)
        if before[frame * frame_bytes : (frame + 1) * frame_bytes]
        != after[frame * frame_bytes : (frame + 1) * frame_bytes]
    }


@pytest.mark.parametrize("rate", [22050, 44100, 48000])
@pytest.mark.parametrize(
    "layout", ["english-at-start", "english-at-end", "english-interior"]
)
def test_permitted_mixed_audio_edits_stay_inside_english_frames(
    rate: int, layout: str
) -> None:
    info = PCMFormat(rate, 1, "s16", round(rate * 1.5))
    duration = info.frames / rate
    original = (1000).to_bytes(2, "little", signed=True) * info.frames
    outcome = assess_language(
        _scan(rate, info.frames), portions={"s0": _portions(duration, layout)}
    ).outcome("s0")
    assert outcome.english_audio_frames

    guards = (
        EditGuard(before=0.08, after=0.08, fade=0.008),
        EditGuard(before=0.01, after=0.01, fade=0.02),
        EditGuard(),
    )
    permitted_by_guard = [0] * len(guards)
    rejected_at_boundary = 0
    starts = [index / 100 for index in range(0, 145, 3)]
    for start in starts:
        for width in (0.02, 0.07):
            end = min(duration, start + width)
            if end <= start:
                continue
            for index, guard in enumerate(guards):
                disposition = outcome.classify_audio_target(start, end, guard)
                if disposition == TargetDisposition.NOT_ISOLATED:
                    rejected_at_boundary += 1
                    continue
                if disposition != TargetDisposition.PERMITTED:
                    continue
                edited = b"".join(
                    censor_blocks(
                        info,
                        _blocks(original, info),
                        [(start, end)],
                        before=guard.before,
                        after=guard.after,
                        fade=guard.fade,
                    )
                )
                changed = _modified_frames(original, edited, info.frame_bytes)
                assert changed
                assert all(
                    any(lo <= frame < hi for lo, hi in outcome.english_audio_frames)
                    for frame in changed
                )
                permitted_by_guard[index] += 1

    assert all(count > 0 for count in permitted_by_guard)
    assert rejected_at_boundary > 0

    # Negative control: classify without protection, then deliberately edit
    # with padding large enough to cross the non-English boundary.
    unsafe = 0
    for start in starts:
        end = min(duration, start + 0.05)
        if (
            end <= start
            or outcome.classify_audio_target(start, end, EditGuard())
            != TargetDisposition.PERMITTED
        ):
            continue
        edited = b"".join(
            censor_blocks(
                info,
                _blocks(original, info),
                [(start, end)],
                before=0.08,
                after=0.08,
                fade=0.008,
            )
        )
        changed = _modified_frames(original, edited, info.frame_bytes)
        if any(
            not (lo <= frame < hi)
            for frame in changed
            for lo, hi in outcome.english_audio_frames
        ):
            unsafe += 1
            break
    assert unsafe > 0


def test_required_not_isolated_target_skips_the_whole_occurrence() -> None:
    rate = 22050
    frames = round(rate * 1.5)
    outcome = assess_language(
        _scan(rate, frames),
        portions={
            "s0": (
                LanguagePortion("en", audio=(0.0, 0.5)),
                LanguagePortion("ja", audio=(0.5, 1.5)),
            )
        },
    ).outcome("s0")

    resolution = resolve_targets(
        outcome,
        EditGuard(),
        audio_targets=((0.1, 0.2), (0.49, 0.51)),
    )

    assert resolution.skipped
    assert resolution.coverage == CoverageStatus.SKIPPED_INCOMPLETE_ISOLATION
    assert (
        resolution.audio
        == resolution.text
        == resolution.excluded_audio
        == resolution.excluded_text
        == ()
    )


@pytest.mark.parametrize("rate", [22050, 44100, 48000])
def test_merged_adjacent_and_padded_edits_stay_inside_english_frames(rate: int) -> None:
    info = PCMFormat(rate, 1, "s16", round(rate * 1.5))
    duration = info.frames / rate
    outcome = assess_language(
        _scan(rate, info.frames),
        portions={"s0": _portions(duration, "english-interior")},
    ).outcome("s0")
    guard = EditGuard(before=0.01, after=0.01, fade=0.005)
    targets = ((0.4, 0.45), (0.45, 0.5), (0.505, 0.55))
    resolution = resolve_targets(outcome, guard, audio_targets=targets)
    assert not resolution.skipped
    original = (1000).to_bytes(2, "little", signed=True) * info.frames
    edited = b"".join(
        censor_blocks(
            info,
            _blocks(original, info),
            resolution.audio,
            before=guard.before,
            after=guard.after,
            fade=guard.fade,
        )
    )
    changed = _modified_frames(original, edited, info.frame_bytes)
    assert changed
    assert all(
        any(lo <= frame < hi for lo, hi in outcome.english_audio_frames)
        for frame in changed
    )
