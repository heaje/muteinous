"""Bound runaway or pathological speech-recognition output."""

from __future__ import annotations

import math
import string

from .pieces import (
    MAXIMUM_CLIP_SECONDS,
    PIECE_SECONDS,
    QUIET_SEARCH_STEP_SECONDS,
    QUIET_WINDOW_SECONDS,
)
from .stages import Recognition

WORDS_PER_SECOND_CAP = 8
MINIMUM_WORD_CAP = 8
REPEATED_PATTERN_MINIMUM = 8
REPEATED_PATTERN_MAXIMUM_WORDS = 4
LIMITS_IDENTITY = {
    "words_per_second": WORDS_PER_SECOND_CAP,
    "minimum_words": MINIMUM_WORD_CAP,
    "repeat_minimum": REPEATED_PATTERN_MINIMUM,
    "repeat_pattern_max_words": REPEATED_PATTERN_MAXIMUM_WORDS,
    "piece_seconds": PIECE_SECONDS,
    "maximum_clip_seconds": MAXIMUM_CLIP_SECONDS,
    "piece_cut": "lowest-energy-window-center",
    "quiet_window_seconds": QUIET_WINDOW_SECONDS,
    "quiet_search_step_seconds": QUIET_SEARCH_STEP_SECONDS,
    "version": 2,
}


def _key(word: str) -> str:
    return word.strip(string.punctuation).casefold()


def _repeat_limit(words: tuple[str, ...]) -> int | None:
    keys = tuple(_key(word) for word in words)
    for start in range(len(keys)):
        for width in range(1, REPEATED_PATTERN_MAXIMUM_WORDS + 1):
            end = start + width * REPEATED_PATTERN_MINIMUM
            if end > len(keys):
                continue
            pattern = keys[start : start + width]
            if all(keys[i : i + width] == pattern for i in range(start, end, width)):
                return start + width
    return None


def bound_recognition(
    recognition: Recognition, duration_seconds: float
) -> tuple[Recognition, bool]:
    if not math.isfinite(duration_seconds) or duration_seconds < 0:
        raise ValueError("duration must be finite and nonnegative")
    cap = max(MINIMUM_WORD_CAP, math.ceil(duration_seconds * WORDS_PER_SECOND_CAP))
    repeat = _repeat_limit(recognition.words)
    keep = min(cap, repeat if repeat is not None else len(recognition.words))
    if keep == len(recognition.words):
        return recognition, False
    words = recognition.words[:keep]
    return Recognition(" ".join(words), words), True
