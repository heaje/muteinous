"""Frozen reference matcher. Offsets are original Unicode code-point offsets."""

from __future__ import annotations

import unicodedata
from dataclasses import dataclass

from model import Catalog, Entry, Match


def _normalized(text: str) -> tuple[str, list[int], list[int]]:
    """NFC/casefold text and map each output position back to source clusters."""
    out: list[str] = []
    starts: list[int] = []
    ends: list[int] = []
    i = 0
    while i < len(text):
        j = i + 1
        while j < len(text) and unicodedata.combining(text[j]):
            j += 1
        folded = unicodedata.normalize("NFC", text[i:j]).casefold()
        out.extend(folded)
        starts.extend([i] * len(folded))
        ends.extend([j] * len(folded))
        i = j
    return "".join(out), starts, ends


def _base_word(c: str) -> bool:
    return unicodedata.category(c)[0] in "LNM"


def _word(text: str, pos: int) -> bool:
    c = text[pos]
    if c in ("'", "\u2019"):
        return (
            pos > 0
            and pos + 1 < len(text)
            and _base_word(text[pos - 1])
            and _base_word(text[pos + 1])
        )
    return _base_word(c)


def _boundary(text: str, pos: int) -> bool:
    return (
        pos <= 0 or pos >= len(text) or not (_word(text, pos - 1) and _word(text, pos))
    )


def _tokens(text: str) -> list[tuple[str, int, int]]:
    result = []
    i = 0
    while i < len(text):
        if not _word(text, i):
            i += 1
            continue
        start = i
        i += 1
        while i < len(text) and _word(text, i):
            i += 1
        result.append((text[start:i], start, i))
    return result


def _phrase_hits(text: str, phrase: str) -> list[tuple[int, int]]:
    return _phrase_hits_tokens(
        text, tuple(t[0] for t in _tokens(_normalized(phrase)[0]))
    )


def _phrase_hits_tokens(text: str, wanted: tuple[str, ...]) -> list[tuple[int, int]]:
    if not wanted:
        return []
    return _phrase_hits_pre_tokenized(text, wanted, _tokens(text))


def _phrase_hits_pre_tokenized(
    text: str, wanted: tuple[str, ...], toks: list[tuple[str, int, int]]
) -> list[tuple[int, int]]:
    if not wanted:
        return []
    found = []
    for i in range(len(toks) - len(wanted) + 1):
        group = toks[i : i + len(wanted)]
        if tuple(t[0] for t in group) != wanted:
            continue
        if all(
            text[group[j][2] : group[j + 1][1]].isspace() for j in range(len(group) - 1)
        ):
            found.append((group[0][1], group[-1][2]))
    return found


@dataclass(frozen=True)
class _Pattern:
    entry: Entry
    declared: str
    normalized: str
    phrase_tokens: tuple[str, ...]
    kind: str
    order: int


class _Index:
    def __init__(self, catalog: Catalog):
        self.patterns = []
        for order, entry in enumerate(catalog.entries):
            terms = (
                (entry.text, *entry.variants)
                if entry.strategy == "whole"
                else (entry.text,)
            )
            self.patterns.extend(
                _Pattern(
                    entry,
                    value,
                    normalized := _normalized(value)[0],
                    tuple(token[0] for token in _tokens(normalized)),
                    entry.strategy,
                    order,
                )
                for value in terms
            )
        exclusions = [
            (entry.id, phrase)
            for entry in catalog.entries
            for phrase in entry.exclusions
        ] + [(None, phrase) for phrase in catalog.global_exclusions]
        self.exclusions = tuple(
            (
                owner,
                tuple(token[0] for token in _tokens(_normalized(phrase)[0])),
            )
            for owner, phrase in exclusions
        )


_INDEXES: dict[int, tuple[Catalog, _Index]] = {}


def _index(catalog: Catalog) -> _Index:
    saved = _INDEXES.get(id(catalog))
    if saved is None or saved[0] is not catalog:
        saved = (catalog, _Index(catalog))
        _INDEXES[id(catalog)] = saved
    return saved[1]


def _find_prepared(
    catalog: Catalog,
    norm: str,
    starts: list[int],
    ends: list[int],
    tokens: list[tuple[str, int, int]],
) -> list[Match]:
    raw: list[tuple[int, int, int, Match]] = []
    index = _index(catalog)
    for pattern in index.patterns:
        term = pattern.normalized
        hits: list[tuple[int, int]] = []
        if pattern.kind == "phrase":
            hits = _phrase_hits_pre_tokenized(norm, pattern.phrase_tokens, tokens)
        elif pattern.kind == "stem":
            if term:
                for token, a, b in tokens:
                    if token.startswith(term):
                        hits.append((a, b))
        else:
            if term:
                cursor = 0
                while (a := norm.find(term, cursor)) >= 0:
                    b = a + len(term)
                    if _boundary(norm, a) and _boundary(norm, b):
                        hits.append((a, b))
                    cursor = a + 1
        for a, b in hits:
            raw.append(
                (
                    a,
                    b,
                    pattern.order,
                    Match(pattern.entry.id, pattern.declared, starts[a], ends[b - 1]),
                )
            )
    blocked = [
        (owner, a, b)
        for owner, phrase_tokens in index.exclusions
        for a, b in _phrase_hits_pre_tokenized(norm, phrase_tokens, tokens)
    ]
    raw = [
        x
        for x in raw
        if not any(
            (owner is None or owner == x[3].entry_id) and x[0] < b and a < x[1]
            for owner, a, b in blocked
        )
    ]
    raw.sort(key=lambda x: (-(x[3].end - x[3].start), x[0], x[2]))
    selected: list[tuple[int, int, int, Match]] = []
    for candidate in raw:
        if not any(
            candidate[0] < prior[1] and prior[0] < candidate[1] for prior in selected
        ):
            selected.append(candidate)
    return [x[3] for x in sorted(selected, key=lambda x: (x[0], x[2]))]


def find(catalog: Catalog, text: str) -> list[Match]:
    """Find matches using whole boundaries, word-prefix stems and token phrases.

    Apostrophes are word characters only as part of word runs; hyphens and all
    other punctuation split runs. Exclusions suppress any intersecting evidence.
    """
    norm, starts, ends = _normalized(text)
    return _find_prepared(catalog, norm, starts, ends, _tokens(norm))
