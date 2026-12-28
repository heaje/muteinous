"""Concrete native-text edit planning from classified occurrences."""

from __future__ import annotations

import unicodedata
from collections.abc import Iterable
from dataclasses import dataclass
from enum import StrEnum

from muteinous.core.filtering.judgment import (
    ClassifiedOccurrence,
    ModelDecision,
    Unconditional,
    Unresolved,
)
from muteinous.core.filtering.language.isolation import EditGuard
from muteinous.core.filtering.language.outcome import (
    SegmentLanguageOutcome,
    resolve_targets,
)
from muteinous.core.filtering.settings import TextStyle
from muteinous.models.segment import SegmentKey


class TextPlanStatus(StrEnum):
    COMPLETE = "complete"
    DISABLED = "disabled"
    UNRESOLVED = "unresolved"
    UNMASKABLE = "unmaskable"
    NOT_ISOLATED = "not-isolated"


@dataclass(frozen=True, slots=True)
class TextEdit:
    segment_key: SegmentKey
    start: int
    end: int
    replacement: str


@dataclass(frozen=True, slots=True)
class TextEditPlan:
    segment_key: SegmentKey
    status: TextPlanStatus
    edits: tuple[TextEdit, ...] = ()
    language_excluded: tuple[tuple[int, int], ...] = ()


def _prepend(char: str) -> bool:
    cp = ord(char)
    return (
        0x0600 <= cp <= 0x0605
        or cp
        in {
            0x06DD,
            0x070F,
            0x0890,
            0x0891,
            0x08E2,
            0x0D4E,
            0x110BD,
            0x110CD,
            0x11D46,
            0x11F02,
            0x111C2,
            0x111C3,
            0x1193F,
            0x11941,
            0x11A3A,
            0x113D1,
        }
        or 0x11A84 <= cp <= 0x11A89
    )


def _hangul(char: str) -> str | None:
    cp = ord(char)
    if 0x1100 <= cp <= 0x115F or 0xA960 <= cp <= 0xA97C:
        return "L"
    if 0x1160 <= cp <= 0x11A7 or 0xD7B0 <= cp <= 0xD7C6:
        return "V"
    if 0x11A8 <= cp <= 0x11FF or 0xD7CB <= cp <= 0xD7FB:
        return "T"
    if 0xAC00 <= cp <= 0xD7A3:
        return "LV" if (cp - 0xAC00) % 28 == 0 else "LVT"
    return None


def _joins(text: str, current: int) -> bool:
    prev, char = text[current - 1], text[current]
    a, b = unicodedata.category(prev), unicodedata.category(char)
    if prev == "\r" and char == "\n":
        return True
    if a == "Cc" or b == "Cc":
        return False
    cp = ord(char)
    if (
        b.startswith("M")
        or cp in {0x200C, 0x200D, 0xFF9E, 0xFF9F, 0x0E33, 0x0EB3}
        or 0x1F3FB <= cp <= 0x1F3FF
        or 0xE0020 <= cp <= 0xE007F
    ):
        return True
    if prev == "\u200d" or _prepend(prev):
        return True
    if b.startswith("L"):
        i = current - 1
        while i >= 0 and (
            unicodedata.category(text[i]).startswith("M") or text[i] == "\u200d"
        ):
            if unicodedata.combining(text[i]) == 9:
                return True
            i -= 1
    left, right = _hangul(prev), _hangul(char)
    if left == "L" and right in {"L", "V", "LV", "LVT"}:
        return True
    if left in {"LV", "V"} and right in {"V", "T"}:
        return True
    if left in {"LVT", "T"} and right == "T":
        return True
    if 0x1F1E6 <= ord(prev) <= 0x1F1FF and 0x1F1E6 <= cp <= 0x1F1FF:
        count = 0
        i = current - 1
        while i >= 0 and 0x1F1E6 <= ord(text[i]) <= 0x1F1FF:
            count += 1
            i -= 1
        return count % 2 == 1
    return False


def _clusters(text: str) -> tuple[tuple[int, int], ...]:
    if not text:
        return ()
    starts = [0]
    for i in range(1, len(text)):
        if not _joins(text, i):
            starts.append(i)
    return tuple(
        (a, starts[i + 1] if i + 1 < len(starts) else len(text))
        for i, a in enumerate(starts)
    )


def _covered(a: int, b: int, ranges: tuple[tuple[int, int], ...]) -> bool:
    return any(lo <= a and b <= hi for lo, hi in ranges)


def plan_text_edits(
    segment_key: SegmentKey,
    text: str,
    occurrences: Iterable[ClassifiedOccurrence],
    language: SegmentLanguageOutcome,
    *,
    enabled: bool,
    style: TextStyle,
    markup: Iterable[tuple[int, int]] = (),
) -> TextEditPlan:
    items = tuple(occurrences)
    if language.segment_id != segment_key.segment_id or any(
        item.occurrence.modality != "text" or item.occurrence.segment_key != segment_key
        for item in items
    ):
        raise ValueError("text occurrences and language outcome must match segment")
    if not enabled:
        return TextEditPlan(segment_key, TextPlanStatus.DISABLED)
    if any(isinstance(item.outcome, Unresolved) for item in items):
        return TextEditPlan(segment_key, TextPlanStatus.UNRESOLVED)

    clusters = _clusters(text)
    required: list[tuple[int, int]] = []
    for item in items:
        if isinstance(item.outcome, Unconditional) or (
            isinstance(item.outcome, ModelDecision) and item.outcome.censor
        ):
            start, end = (
                item.occurrence.match.target_start,
                item.occurrence.match.target_end,
            )
            required.append(
                (
                    next((a for a, b in clusters if a <= start < b), start),
                    next((b for a, b in clusters if a < end <= b), end),
                )
            )
    resolution = resolve_targets(language, EditGuard(), text_targets=tuple(required))
    if resolution.skipped:
        return TextEditPlan(segment_key, TextPlanStatus.NOT_ISOLATED)
    permitted = resolution.text
    excluded = resolution.excluded_text
    markup_ranges = tuple(markup)
    masked: list[tuple[int, int, str]] = []
    grawlix = "@#$%&!"
    grawlix_index = 0
    word_started = False
    for a, b in clusters:
        inside_markup = any(lo < b and a < hi for lo, hi in markup_ranges)
        if inside_markup:
            if style is TextStyle.GRAWLIX:
                grawlix_index = 0
            continue
        covered = _covered(a, b, permitted)
        base = text[a]
        category = unicodedata.category(base)
        maskable = category[0] not in {"P", "Z", "C"} and not base.isspace()
        if style is TextStyle.FIRST_LETTER_VISIBLE and (not covered or base.isspace()):
            word_started = False
        if covered and maskable:
            if style is TextStyle.FIRST_LETTER_VISIBLE:
                if not word_started:
                    word_started = True
                else:
                    masked.append((a, b, "*"))
            elif style is TextStyle.GRAWLIX:
                masked.append((a, b, grawlix[grawlix_index % len(grawlix)]))
                grawlix_index += 1
            else:
                masked.append((a, b, "*"))
        if style is TextStyle.GRAWLIX and (not covered or not maskable):
            grawlix_index = 0

    if any(
        any(
            start <= a
            and b <= end
            and not any(lo < b and a < hi for lo, hi in markup_ranges)
            and not text[a].isspace()
            for a, b in clusters
        )
        and not any(start <= a and b <= end for a, b, _ in masked)
        for start, end in permitted
    ):
        return TextEditPlan(segment_key, TextPlanStatus.UNMASKABLE)

    edits: list[TextEdit] = []
    for a, b, replacement in masked:
        if edits and edits[-1].end == a:
            previous = edits.pop()
            edits.append(
                TextEdit(
                    segment_key, previous.start, b, previous.replacement + replacement
                )
            )
        else:
            edits.append(TextEdit(segment_key, a, b, replacement))
    return TextEditPlan(
        segment_key, TextPlanStatus.COMPLETE, tuple(edits), tuple(excluded)
    )
