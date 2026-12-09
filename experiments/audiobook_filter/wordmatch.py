"""Deterministic word matching for local audiobook transcript review.

The ``ass`` rule targets standalone ``ass``, ``asses``, ``ass's``, ``assed``
and ``assing`` tokens, plus compounds ending in one of those components.
Compounds beginning with ``ass`` are targeted only for the listed profanity
compounds. An explicit stop list prevents ordinary words containing ``ass``
from being treated as compounds; it is intentionally a principled
final-component/profanity-compound rule rather than a general substring rule.
"""

from __future__ import annotations

import string
import tomllib
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any

_TRANSLATION = str.maketrans({"’": "'", "‘": "'", "ʼ": "'"})
_EDGE_PUNCTUATION = string.punctuation + "“”‘’…—–"
_ASS_FORMS = {"ass", "asses", "ass's", "assed", "assing"}
_ASS_START_COMPOUNDS = {
    "asshole",
    "assholes",
    "asswipe",
    "asskicking",
    "ass-kicking",
    "assface",
    "assclown",
    "asshat",
}
_ASS_STOP = {
    "class",
    "classic",
    "classical",
    "classy",
    "pass",
    "passage",
    "passing",
    "passenger",
    "passion",
    "passive",
    "passport",
    "password",
    "mass",
    "massive",
    "massage",
    "glass",
    "glasses",
    "bass",
    "grass",
    "brass",
    "harass",
    "harassed",
    "harassment",
    "embarrass",
    "embarrassed",
    "embarrassing",
    "compass",
    "bypass",
    "trespass",
    "surpass",
    "assassin",
    "assassinate",
    "assault",
    "assay",
    "assemble",
    "assembly",
    "assert",
    "assess",
    "assessment",
    "asset",
    "assign",
    "assignment",
    "assist",
    "assistant",
    "assume",
    "assumption",
    "assure",
    "assurance",
    "cassette",
    "cassie",
    "cassidy",
    "lassie",
    "sassy",
    "sass",
    "amass",
    "molasses",
    "morass",
    "hassle",
    "tassel",
    "wassail",
    "passé",
    "bassoon",
}


@dataclass(frozen=True, slots=True)
class WordEntry:
    text: str
    match: str
    category: str
    level: str
    ambiguous: bool
    forms: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class Wordlist:
    entries: tuple[WordEntry, ...]
    allow: frozenset[str]
    preset: str
    rules: tuple[str, ...]
    strict_rules: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class Match:
    token_range: tuple[int, int]
    entry_text: str
    category: str
    level: str
    ambiguous: bool
    surface: str
    target: tuple[int, ...]


def _normal(value: str) -> str:
    return value.translate(_TRANSLATION).casefold()


def _parts(token: str) -> tuple[str, ...]:
    normalized = _normal(token).strip(_EDGE_PUNCTUATION)
    return tuple(
        part.strip(_EDGE_PUNCTUATION)
        for part in normalized.split("-")
        if part.strip(_EDGE_PUNCTUATION)
    )


def _is_selected(entry: WordEntry, rules: tuple[str, ...]) -> bool:
    return any(
        rule == f"{entry.category}:{entry.level}" or (rule == f"{entry.category}:*")
        for rule in rules
    )


def load_wordlist(path: str | Path, preset: str = "moderate") -> Wordlist:
    """Read entries and preset rules from a TOML wordlist."""
    with Path(path).open("rb") as source:
        raw: dict[str, Any] = tomllib.load(source)
    presets = raw.get("presets", {})
    if preset not in presets:
        raise ValueError(f"Unknown wordlist preset: {preset}")
    entries = tuple(
        WordEntry(
            text=item["text"],
            match=item["match"],
            category=item["category"],
            level=item["level"],
            ambiguous=bool(item.get("ambiguous", False)),
            forms=tuple(item.get("forms", ())),
        )
        for item in raw.get("word", ())
    )
    if any(entry.match not in {"word", "stem", "phrase"} for entry in entries):
        raise ValueError("Wordlist match must be word, stem, or phrase")
    raw_allow = raw.get("allow", ())
    allow_values = list(raw_allow) if isinstance(raw_allow, dict) else raw_allow
    if not isinstance(allow_values, (list, tuple)) or not all(
        isinstance(word, str) for word in allow_values
    ):
        raise ValueError("Wordlist allow must contain words")
    allow = frozenset(_normal(word) for word in allow_values)
    rules_value = presets[preset].get("include", ())
    strict_rules = tuple(presets.get("strict", {}).get("include", ()))
    return Wordlist(entries, allow, preset, tuple(rules_value), strict_rules)


def _ass_match(
    tokens: tuple[tuple[str, ...], ...], index: int, token: str
) -> Match | None:
    full = _normal(token).strip(_EDGE_PUNCTUATION)
    if full in _ASS_STOP or not full:
        return None
    parts = tokens[index]
    standalone = full in _ASS_FORMS
    final_component = (len(parts) > 1 and parts[-1] in _ASS_FORMS) or any(
        full.endswith(form) and full != form for form in _ASS_FORMS
    )
    starts_known = full in _ASS_START_COMPOUNDS
    if not (standalone or final_component or starts_known):
        return None
    surface = token
    return Match(
        (index, index), "ass", "profanity", "moderate", False, surface, (index,)
    )


def find_matches(
    tokens: list[str] | tuple[str, ...], wordlist: Wordlist
) -> list[Match]:
    """Find selected targets while retaining original ASR-token coordinates."""
    original = tuple(tokens)
    normalized = tuple(_parts(token) for token in original)
    flattened = tuple(
        (part, index) for index, parts in enumerate(normalized) for part in parts
    )
    found: list[Match] = []
    seen: set[tuple[int, int, str]] = set()

    for index, token in enumerate(original):
        special = _ass_match(normalized, index, token)
        if (
            special is not None
            and _normal(token).strip(_EDGE_PUNCTUATION) not in wordlist.allow
        ):
            found.append(special)
            seen.add((index, index, "ass"))

    for entry in wordlist.entries:
        if not _is_selected(entry, wordlist.rules):
            continue
        needle = tuple(part for word in entry.text.split() for part in _parts(word))
        forms = {part for form in entry.forms for part in _parts(form)}
        forms.add(_normal(entry.text).strip(_EDGE_PUNCTUATION))
        if not needle:
            continue
        if entry.match in {"word", "stem"}:
            for part, token_index in flattened:
                if (
                    _normal(original[token_index]).strip(_EDGE_PUNCTUATION)
                    in wordlist.allow
                ):
                    continue
                matched = (
                    part in forms
                    if entry.match == "word"
                    else (_normal(entry.text).strip(_EDGE_PUNCTUATION) in part)
                )
                if matched:
                    key = (token_index, token_index, entry.text)
                    if key not in seen:
                        found.append(
                            Match(
                                (token_index, token_index),
                                entry.text,
                                entry.category,
                                entry.level,
                                entry.ambiguous,
                                original[token_index],
                                (token_index,),
                            )
                        )
                        seen.add(key)
        else:
            for start in range(len(flattened) - len(needle) + 1):
                sequence = tuple(
                    part for part, _ in flattened[start : start + len(needle)]
                )
                if sequence != needle:
                    continue
                indices = tuple(
                    dict.fromkeys(
                        token_index
                        for _, token_index in flattened[start : start + len(needle)]
                    )
                )
                if any(
                    _normal(original[token_index]).strip(_EDGE_PUNCTUATION)
                    in wordlist.allow
                    for token_index in indices
                ):
                    continue
                first, last = indices[0], indices[-1]
                key = (first, last, entry.text)
                if key not in seen:
                    found.append(
                        Match(
                            (first, last),
                            entry.text,
                            entry.category,
                            entry.level,
                            entry.ambiguous,
                            " ".join(original[first : last + 1]),
                            indices,
                        )
                    )
                    seen.add(key)
    return sorted(found, key=lambda item: (item.token_range, item.entry_text))


def explain_unmatched_ass_like(tokens: list[str] | tuple[str, ...]) -> tuple[int, ...]:
    """Return indices containing ``ass`` that the explicit rule does not target."""
    result = []
    for index, token in enumerate(tokens):
        if "ass" not in _normal(token):
            continue
        if _ass_match(tuple(_parts(item) for item in tokens), index, token) is None:
            result.append(index)
    return tuple(result)


def strict_only_counts(
    tokens: list[str] | tuple[str, ...], wordlist: Wordlist
) -> dict[str, int]:
    """Count entries selected by ``strict`` but absent from the chosen preset."""
    strict = Wordlist(
        wordlist.entries,
        wordlist.allow,
        "strict",
        wordlist.strict_rules,
        wordlist.strict_rules,
    )
    current = find_matches(tokens, wordlist)
    strict_matches = find_matches(tokens, strict)
    current_matches = {
        (match.entry_text, match.token_range, match.target) for match in current
    }
    counts = Counter(
        match.entry_text
        for match in strict_matches
        if (match.entry_text, match.token_range, match.target) not in current_matches
    )
    return dict(sorted(counts.items()))
