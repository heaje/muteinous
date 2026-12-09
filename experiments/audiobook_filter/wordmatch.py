"""Deterministic word matching for local audiobook transcript review.

Forms match as complete normalized forms, either within one ASR token (hyphens
preserved) or across consecutive tokens. Ass compounds use an explicit list:
unhyphenated tokens are not auto-inflected or matched by arbitrary suffix.
Hyphenated tokens match when any component is a listed ass form/compound.
Stems of four characters or fewer match only at the start or end of a token or
hyphen component, except the explicitly retained ``fuck``/``shit`` stems;
longer stems retain substring matching. ``allow`` entries and the innocent-word
stop lists override these matching rules.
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
_ASS_COMPOUNDS = {
    "dumbass",
    "dumbasses",
    "jackass",
    "jackasses",
    "badass",
    "badasses",
    "smartass",
    "smartasses",
    "hardass",
    "hardasses",
    "fatass",
    "fatasses",
    "lardass",
    "kickass",
    "kickasses",
    "lazyass",
    "tightass",
    "wiseass",
    "wiseasses",
    "candyass",
    "hotass",
    "sexyass",
    "asshole",
    "assholes",
    "asswipe",
    "asshat",
    "assclown",
    "assface",
    "asskicker",
    "asskicking",
    "assed",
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
_INNOCENT_STEM_CONTAINERS = {
    "saltwater",
    "scunthorpe",
    "shitake",
    "shiitake",
    "cockpit",
    "cockroach",
    "peacock",
    "hancock",
    "dickens",
    "dickinson",
    "hellenic",
    "hello",
    "shellfish",
    "seashell",
    "assassin",
}
_SHORT_SUBSTRING_STEM_EXCEPTIONS = {"fuck", "shit"}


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
    hyphenated = "-" in full
    matched = (
        any(part in _ASS_FORMS or part in _ASS_COMPOUNDS for part in parts)
        if hyphenated
        else full in _ASS_FORMS or full in _ASS_COMPOUNDS
    )
    if not matched:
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
    normalized_tokens = tuple(
        _normal(token).strip(_EDGE_PUNCTUATION) for token in original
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
        if entry.match == "stem":
            stem = _normal(entry.text).strip(_EDGE_PUNCTUATION)
            for index, token in enumerate(normalized_tokens):
                if token in wordlist.allow or token in _INNOCENT_STEM_CONTAINERS:
                    continue
                if not any(
                    _stem_component_matches(stem, component)
                    for component in normalized[index]
                ):
                    continue
                key = (index, index, entry.text)
                if key not in seen:
                    found.append(
                        Match(
                            (index, index),
                            entry.text,
                            entry.category,
                            entry.level,
                            entry.ambiguous,
                            original[index],
                            (index,),
                        )
                    )
                    seen.add(key)
            continue
        forms = (entry.text, *entry.forms)
        sequences: set[tuple[str, ...]] = set()
        for form in forms:
            sequences.add(
                tuple(_normal(part).strip(_EDGE_PUNCTUATION) for part in form.split())
            )
            if "-" in form:
                sequences.add(tuple(_parts(form)))
        sequences.discard(())
        for sequence in sequences:
            width = len(sequence)
            for first in range(len(original) - width + 1):
                last = first + width - 1
                if normalized_tokens[first : last + 1] != sequence:
                    continue
                if any(
                    token in wordlist.allow
                    for token in normalized_tokens[first : last + 1]
                ):
                    continue
                target = tuple(range(first, last + 1))
                # A complete multi-token ass compound targets only its ass token.
                if width > 1 and sequence[-1] in _ASS_FORMS:
                    target = (last,)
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
                            target,
                        )
                    )
                    seen.add(key)
    selected = [
        match
        for match in found
        if match.entry_text != "ass"
        or not any(
            other.entry_text != "ass" and set(other.target) & set(match.target)
            for other in found
        )
    ]
    return sorted(selected, key=lambda item: (item.token_range, item.entry_text))


def _stem_component_matches(stem: str, component: str) -> bool:
    if len(stem) <= 4 and stem not in _SHORT_SUBSTRING_STEM_EXCEPTIONS:
        return component.startswith(stem) or component.endswith(stem)
    return stem in component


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
