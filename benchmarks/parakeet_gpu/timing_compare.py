"""Aggregate word-timing agreement without retaining transcript content."""

from __future__ import annotations

import json
import unicodedata
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any


def _normalize(text: str) -> str:
    return "".join(
        character
        for character in unicodedata.normalize("NFKC", text).casefold()
        if character.isalnum()
    )


def load_timings(path: Path) -> dict[str, list[dict[str, Any]]]:
    segments: dict[str, list[dict[str, Any]]] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        row = json.loads(line)
        segments.setdefault(row["segment_id"], []).append(row)
    return segments


def match_words(
    left: list[dict[str, Any]], right: list[dict[str, Any]]
) -> tuple[list[tuple[dict[str, Any], dict[str, Any]]], int, int]:
    """Pair equal normalized tokens in transcript order, returning unmatched counts."""
    a = [_normalize(word["text"]) for word in left]
    b = [_normalize(word["text"]) for word in right]
    matcher = SequenceMatcher(a=a, b=b, autojunk=False)
    matches: list[tuple[dict[str, Any], dict[str, Any]]] = []
    for block in matcher.get_matching_blocks():
        matches.extend(
            (left[block.a + index], right[block.b + index])
            for index in range(block.size)
        )
    return matches, len(left) - len(matches), len(right) - len(matches)


def read_wordlist(path: Path) -> set[str]:
    """Read the TOML word list as normalized entries without exposing them."""
    import tomllib

    wordlist = tomllib.loads(path.read_text(encoding="utf-8"))
    words: set[str] = set()
    for entry in wordlist.get("word", []):
        for text in [entry["text"], *entry["forms"]]:
            normalized = _normalize(text)
            if normalized:
                words.add(normalized)
    return words
