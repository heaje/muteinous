"""Deterministic profile-aware matching and source occurrence adapters."""

from __future__ import annotations

import unicodedata
from dataclasses import dataclass, replace

from muteinous.core.filtering.effective import EffectiveConfiguration
from muteinous.core.filtering.word_catalog import (
    Entry,
    Profile,
    Variant,
    WordCatalog,
    _base_word,
    _normal,
    _tokens,
    _word,
)
from muteinous.models.segment import SegmentKey
from muteinous.models.speech import SpeechAnalysisResult

MATCH_RULES_IDENTITY = "match-rules-4"
# Bump when code changes can alter matching occurrences, targets, or
# classifications for the same catalog, configuration, and text.


@dataclass(frozen=True, slots=True)
class Match:
    entry_id: str
    variant_id: str
    evidence_start: int
    evidence_end: int
    target_start: int
    target_end: int
    classifications: tuple[tuple[str, str], ...]
    contextual: bool
    conflict: bool
    identities: tuple[tuple[str, str], ...] = ()
    profiles: tuple[Profile, ...] = ()

    @property
    def judge_categories(self) -> tuple[str, ...]:
        mapped = set()
        for category, tier in self.classifications:
            if category == "deity":
                mapped.add("deity")
            elif category == "slur":
                mapped.add("slur-ambiguous")
            else:
                mapped.add(
                    "profanity-mild"
                    if tier in {"mild", "moderate"}
                    else "profanity-strong"
                )
        return tuple(sorted(mapped))


@dataclass(frozen=True, slots=True)
class Occurrence:
    segment_key: SegmentKey
    modality: str
    start: int | float | None
    end: int | float | None
    entry_id: str
    variant_id: str
    match: Match


def _mapped(text: str) -> tuple[str, tuple[int, ...], tuple[int, ...]]:
    out: list[str] = []
    starts: list[int] = []
    ends: list[int] = []
    i = 0
    while i < len(text):
        j = i + 1
        while j < len(text) and unicodedata.combining(text[j]):
            j += 1
        folded = _normal(text[i:j])
        out.extend(folded)
        starts.extend([i] * len(folded))
        ends.extend([j] * len(folded))
        i = j
    return "".join(out), tuple(starts), tuple(ends)


def _hits(norm: str, wanted: tuple[str, ...], strategy: str) -> list[tuple[int, int]]:
    toks = _tokens(norm)
    if not wanted:
        return []
    found: list[tuple[int, int]] = []
    if strategy == "phrase":
        for i in range(len(toks) - len(wanted) + 1):
            group = toks[i : i + len(wanted)]
            if tuple(t[0] for t in group) == wanted and all(
                norm[a[2] : b[1]].isspace() for a, b in zip(group, group[1:])
            ):
                found.append((group[0][1], group[-1][2]))
    elif strategy == "stem":
        found.extend((a, b) for value, a, b in toks if value.startswith(wanted[0]))
    else:
        form = wanted[0]
        i = 0
        while (i := norm.find(form, i)) >= 0:
            end = i + len(form)
            if (i == 0 or not (_word(norm, i - 1) and _word(norm, i))) and (
                end == len(norm) or not (_word(norm, end - 1) and _word(norm, end))
            ):
                found.append((i, end))
            i += 1
    return found


def _equivalent_hits(norm: str, literal: str) -> list[tuple[int, int, bool]]:
    """Return literal phrase hits and approved space/hyphen/closed spellings."""
    words = tuple(t[0] for t in _tokens(_normal(literal)))
    if not words:
        return []
    results = [(a, b, True) for a, b in _hits(norm, words, "phrase")]
    if len(words) < 2:
        return results
    toks = _tokens(norm)
    # Space and hyphen spellings are equivalent; punctuation is not.
    for i in range(len(toks) - len(words) + 1):
        group = toks[i : i + len(words)]
        if tuple(t[0] for t in group) != words:
            continue
        gaps = tuple(norm[a[2] : b[1]] for a, b in zip(group, group[1:]))
        if not all(gap.isspace() or gap == "-" for gap in gaps):
            continue
        evidence = (group[0][1], group[-1][2])
        if evidence not in [(a, b) for a, b, _ in results]:
            results.append((*evidence, False))
    closed = "".join(words)
    cursor = 0
    while (cursor := norm.find(closed, cursor)) >= 0:
        end = cursor + len(closed)
        if (cursor == 0 or not (_word(norm, cursor - 1) and _word(norm, cursor))) and (
            end == len(norm) or not (_word(norm, end - 1) and _word(norm, end))
        ):
            if not any(a == cursor and b == end for a, b, _ in results):
                results.append((cursor, end, False))
        cursor += 1
    return results


def _spelling_hits(
    norm: str, variant: Variant
) -> list[tuple[int, int, int | None, bool]]:
    """Match a declaration and, for multi-part forms, equivalent spellings."""
    words = tuple(t[0] for t in _tokens(_normal(variant.text)))
    if variant.strategy == "stem":
        return [
            (a, b, variant.target_token, True) for a, b in _hits(norm, words, "stem")
        ]
    if variant.strategy == "whole":
        if len(words) > 1:
            return [
                (
                    a,
                    b,
                    None
                    if norm[a:b] != _normal(variant.text)
                    and len(_tokens(norm[a:b])) == 1
                    else variant.target_token,
                    norm[a:b] == _normal(variant.text),
                )
                for a, b, _declared in _equivalent_hits(norm, variant.text)
            ]
        return [
            (a, b, variant.target_token, True)
            for a, b in _hits(norm, (_normal(variant.text),), "whole")
        ]
    return [
        (
            a,
            b,
            None
            if not declared and len(_tokens(norm[a:b])) == 1
            else variant.target_token,
            declared,
        )
        for a, b, declared in _equivalent_hits(norm, variant.text)
    ]


def _possessive_view(norm: str) -> tuple[str, tuple[int, ...]]:
    """Replace possessive suffixes with spaces while preserving offsets."""
    chars = list(norm)
    positions = []
    for pos in range(len(norm) - 1):
        if (
            norm[pos] in {"'", "’"}
            and norm[pos + 1] == "s"
            and pos > 0
            and _base_word(norm[pos - 1])
            and (pos + 2 == len(norm) or not _word(norm, pos + 2))
        ):
            positions.append(pos)
            chars[pos : pos + 2] = [" ", " "]
    return "".join(chars), tuple(positions)


def _exclusion_intersects(
    norm: str, start: int, end: int, phrase: str, own_suffix: int | None
) -> bool:
    """Return whether an exact or equivalent exclusion phrase intersects evidence."""
    view, possessive_positions = _possessive_view(norm)
    if any(a < end and start < b for a, b, _ in _equivalent_hits(norm, phrase)):
        return True
    if _possessive_view(_normal(phrase))[1]:
        if any(
            a < end and start < b
            for suffix in ("'s", "’s")
            for a, b, _ in _equivalent_hits(norm, phrase + suffix)
            if b - 2 in possessive_positions
        ):
            return True
    return any(
        a < end
        and start < b
        and not any(a <= pos < b and pos != own_suffix for pos in possessive_positions)
        for a, b, _ in _equivalent_hits(view, phrase)
    )


def _custom_hits(
    norm: str,
    literal: str,
    possessive_view: str,
    possessive_positions: tuple[int, ...],
) -> list[tuple[int, int]]:
    """Find a custom literal, approved phrase spellings, and final 's possessives."""
    norm = norm.replace("\u2019", "'")
    wanted = _normal(literal).replace("\u2019", "'")
    words = tuple(t[0] for t in _tokens(wanted))
    if len(words) > 1 and all(_base_word(c) or c.isspace() or c == "-" for c in wanted):
        found = [(a, b) for a, b, _ in _equivalent_hits(norm, literal)]
        found.extend(
            (a, b + 2)
            for a, b, _ in _equivalent_hits(possessive_view, literal)
            if b in possessive_positions
            and not any(a <= pos < b for pos in possessive_positions)
        )
        return found
    found = []
    cursor = 0
    while (cursor := norm.find(wanted, cursor)) >= 0:
        end = cursor + len(wanted)
        left_ok = cursor == 0 or not (_word(norm, cursor - 1) and _word(norm, cursor))
        suffix = end in possessive_positions
        right_ok = end == len(norm) or not (_word(norm, end - 1) and _word(norm, end))
        if left_ok and (right_ok or suffix):
            found.append((cursor, end + 2 if suffix else end))
        cursor += 1
    return found


def _target(text: str, start: int, end: int, variant: Variant) -> tuple[int, int]:
    if variant.target_token is None:
        return start, end
    norm, starts, ends = _mapped(text[start:end])
    token = _tokens(norm)[variant.target_token]
    return start + starts[token[1]], start + ends[token[2] - 1]


class Matcher:
    """Compiled matcher for one immutable catalog and effective configuration."""

    def __init__(self, catalog: WordCatalog, config: EffectiveConfiguration):
        if (catalog.catalog_id, catalog.version) != (
            config.catalog_id,
            config.catalog_version,
        ):
            raise ValueError("configuration catalog identity does not match")
        self.catalog = catalog
        self.config = config
        enabled = set(config.enabled_entry_ids)
        explicit = set(config.explicitly_enabled_entry_ids)
        selected = set(config.region_ids)
        compiled: list[tuple[Entry, Variant, tuple[Profile, ...]]] = []
        for entry in catalog.entries:
            if entry.id not in enabled:
                continue
            by_text = {_normal(item.text): item for item in entry.variants}
            for variant in entry.variants:
                text = _normal(variant.text)
                base = by_text.get(text[:-2]) if text.endswith(("'s", "’s")) else None
                profiles = base.profiles if base is not None else variant.profiles
                applicable = tuple(
                    p for p in profiles if p.scope == "core" or p.scope in selected
                )
                if entry.id in explicit:
                    chosen = applicable or profiles
                else:
                    chosen = tuple(
                        p for p in applicable if config.preset_id in p.presets
                    )
                if chosen:
                    compiled.append((entry, variant, chosen))
        self._rules = tuple(compiled)

    def find(self, text: str) -> tuple[Match, ...]:
        norm, starts, ends = _mapped(text)
        possessive_view, possessive_positions = _possessive_view(norm)
        first_words = {
            word for text in (norm, possessive_view) for word, _, _ in _tokens(text)
        }
        candidates: dict[
            tuple[str, str, int, int],
            tuple[Variant, list[Profile], int | None, bool],
        ] = {}
        rule_candidates: dict[
            tuple[str, str, int, int],
            tuple[Variant, list[Profile], int | None, bool],
        ] = {}
        for entry, variant, profiles in self._rules:
            wanted = tuple(t[0] for t in _tokens(_normal(variant.text)))
            # The first-word index prevents scanning every catalog rule per text.
            if (
                wanted
                and variant.strategy != "stem"
                and wanted[0] not in first_words
                and not (len(wanted) > 1 and "".join(wanted) in norm)
            ):
                continue
            hits = [
                (a, b, target_token, is_declared, False)
                for a, b, target_token, is_declared in _spelling_hits(norm, variant)
            ]
            if possessive_positions:
                hits.extend(
                    (a, bare_end + 2, target_token, is_declared, True)
                    for a, bare_end, target_token, is_declared in _spelling_hits(
                        possessive_view, variant
                    )
                    if bare_end in possessive_positions
                    and not any(a <= pos < bare_end for pos in possessive_positions)
                )
                if _possessive_view(_normal(variant.text))[1]:
                    hits.extend(
                        (a, b, target_token, is_declared, True)
                        for suffix in ("'s", "’s")
                        for a, b, target_token, is_declared in _spelling_hits(
                            norm, replace(variant, text=variant.text + suffix)
                        )
                        if b - 2 in possessive_positions
                    )
            for a, b, target_token, is_declared, is_rule in hits:
                surviving = [
                    profile
                    for profile in profiles
                    if not any(
                        _exclusion_intersects(
                            norm,
                            a,
                            b,
                            exclusion,
                            b - 2
                            if norm[b - 2 : b].casefold() in {"'s", "’s"}
                            else None,
                        )
                        for exclusion in profile.exclusions
                    )
                ]
                if not surviving:
                    continue
                key = (entry.id, variant.id, starts[a], ends[b - 1])
                destination = rule_candidates if is_rule else candidates
                if key not in destination:
                    destination[key] = (variant, [], target_token, is_declared)
                elif is_declared:
                    previous_variant, previous_profiles, previous_target, _ = (
                        destination[key]
                    )
                    destination[key] = (
                        previous_variant,
                        previous_profiles,
                        previous_target,
                        True,
                    )
                destination[key][1].extend(surviving)
        direct_surfaces = {
            (entry_id, evidence_start, evidence_end)
            for entry_id, _variant_id, evidence_start, evidence_end in candidates
        }
        for key, rule_candidate in rule_candidates.items():
            entry_id, _, evidence_start, evidence_end = key
            if (entry_id, evidence_start, evidence_end) not in direct_surfaces:
                candidates[key] = rule_candidate
        for custom in self.config.custom_entries:
            for a, b in _custom_hits(
                norm, custom.text, possessive_view, possessive_positions
            ):
                key = (custom.entry_id, custom.entry_id, starts[a], ends[b - 1])
                # A lightweight synthetic variant marks an always-censor target.
                synthetic = Variant(custom.entry_id, custom.text, "whole", None, ())
                candidates[key] = (synthetic, [], None, True)
        declared_surfaces = {
            (entry_id, evidence_start, evidence_end)
            for (entry_id, _variant_id, evidence_start, evidence_end), (
                _variant,
                _profile_list,
                _target_token,
                is_declared,
            ) in candidates.items()
            if is_declared
        }
        results = []
        for (eid, vid, a, b), (
            variant,
            profile_list,
            target_token,
            is_declared,
        ) in candidates.items():
            if not is_declared and (eid, a, b) in declared_surfaces:
                continue
            unique = tuple(
                sorted(
                    set(profile_list),
                    key=lambda p: (p.scope, p.category, p.tier, p.contextual),
                )
            )
            ta, tb = (
                _target(text, a, b, variant)
                if target_token == variant.target_token
                else (a, b)
            )
            classes = tuple(sorted({(p.category, p.tier) for p in unique}))
            results.append(
                Match(
                    eid,
                    vid,
                    a,
                    b,
                    ta,
                    tb,
                    classes,
                    any(p.contextual for p in unique) or len(classes) > 1,
                    False,
                    profiles=unique,
                )
            )
        return _resolve_overlaps(results)


def _resolve_overlaps(matches: list[Match]) -> tuple[Match, ...]:
    """Resolve F2a target identity, specificity and contextual overlap conflicts."""
    grouped: dict[tuple[int, int], list[Match]] = {}
    for match in matches:
        grouped.setdefault((match.target_start, match.target_end), []).append(match)
    selected: list[Match] = []
    for target, group in grouped.items():
        group.sort(
            key=lambda m: (
                not m.entry_id.startswith("custom."),
                -(m.evidence_end - m.evidence_start),
                m.entry_id,
                m.variant_id,
            )
        )
        best = group[0]
        if best.entry_id.startswith("custom."):
            identities = tuple(
                sorted(
                    {(m.entry_id, m.variant_id) for m in group[1:]}
                    | set(best.identities)
                )
            )
            selected.append(
                Match(
                    best.entry_id,
                    best.variant_id,
                    best.evidence_start,
                    best.evidence_end,
                    *target,
                    (),
                    False,
                    False,
                    identities,
                )
            )
            continue
        classes = {c for m in group for c in m.classifications}
        profiles = tuple(
            sorted(
                {p for member in group for p in member.profiles},
                key=lambda p: (p.scope, p.category, p.tier, p.contextual),
            )
        )
        winner_classes = set(best.classifications)
        classes_differ = any(
            set(member.classifications) != winner_classes for member in group[1:]
        )
        equal_length_context_differs = any(
            member.evidence_end - member.evidence_start
            == best.evidence_end - best.evidence_start
            and member.contextual != best.contextual
            for member in group[1:]
        )
        unconditional_inner = any(
            not member.contextual
            and best.evidence_start <= member.evidence_start
            and member.evidence_end <= best.evidence_end
            and (member.evidence_start, member.evidence_end)
            != (best.evidence_start, best.evidence_end)
            for member in group
        )
        conflict = not unconditional_inner and (
            classes_differ or equal_length_context_differs
        )
        classifications = tuple(sorted(classes)) if conflict else best.classifications
        identities = tuple(
            sorted({(m.entry_id, m.variant_id) for m in group if m is not best})
        )
        selected.append(
            Match(
                best.entry_id,
                best.variant_id,
                best.evidence_start,
                best.evidence_end,
                *target,
                classifications,
                (False if unconditional_inner else best.contextual or conflict),
                conflict,
                identities,
                profiles,
            )
        )
    # Longest targets own strictly nested targets, except an unconditional
    # inner target must remain independently actionable under contextual review.
    selected.sort(
        key=lambda m: (
            -(m.target_end - m.target_start),
            m.target_start,
            m.entry_id,
            m.variant_id,
        )
    )
    kept: list[Match] = []
    for item in selected:
        containers = [
            old
            for old in kept
            if old.target_start <= item.target_start
            and item.target_end <= old.target_end
            and (old.target_start, old.target_end)
            != (item.target_start, item.target_end)
        ]
        container = next(
            (old for old in containers if not old.contextual),
            None,
        )
        if container is not None or (containers and item.contextual):
            container = container or containers[0]
            index = kept.index(container)
            identities = tuple(
                sorted(
                    set(
                        container.identities
                        + ((item.entry_id, item.variant_id),)
                        + item.identities
                    )
                )
            )
            kept[index] = Match(
                container.entry_id,
                container.variant_id,
                container.evidence_start,
                container.evidence_end,
                container.target_start,
                container.target_end,
                container.classifications,
                container.contextual,
                container.conflict,
                identities,
                container.profiles,
            )
        else:
            kept.append(item)
    selected = kept
    marked = []
    for item in selected:
        conflict = item.conflict or any(
            item is not other
            and item.target_start < other.target_end
            and other.target_start < item.target_end
            and item.contextual
            and other.contextual
            for other in selected
        )
        marked.append(
            Match(
                item.entry_id,
                item.variant_id,
                item.evidence_start,
                item.evidence_end,
                item.target_start,
                item.target_end,
                item.classifications,
                item.contextual or conflict,
                conflict,
                item.identities,
                item.profiles,
            )
        )
    return tuple(
        sorted(
            marked,
            key=lambda m: (
                m.evidence_start,
                m.evidence_end,
                m.entry_id,
                m.variant_id,
                m.target_start,
            ),
        )
    )


def native_text_occurrences(
    matcher: Matcher, segment_key: SegmentKey, text: str
) -> tuple[Occurrence, ...]:
    return tuple(
        Occurrence(
            segment_key,
            "text",
            m.target_start,
            m.target_end,
            m.entry_id,
            m.variant_id,
            m,
        )
        for m in matcher.find(text)
    )


def speech_occurrences(
    matcher: Matcher, result: SpeechAnalysisResult
) -> tuple[Occurrence, ...]:
    text = speech_text(result)
    output = []
    offsets = []
    cursor = 0
    for word in result.words:
        offsets.append((cursor, cursor + len(word.text)))
        cursor += len(word.text) + 1
    for match in matcher.find(text):
        covering = speech_word_indices(result, match, offsets=offsets)
        if not covering:
            continue
        words = [result.words[i] for i in covering]
        aligned = all(w.start is not None and w.end is not None for w in words)
        output.append(
            Occurrence(
                result.segment_key,
                "audio",
                words[0].start if aligned else None,
                words[-1].end if aligned else None,
                match.entry_id,
                match.variant_id,
                match,
            )
        )
    return tuple(output)


def speech_word_indices(
    result: SpeechAnalysisResult,
    match: Match,
    *,
    offsets: list[tuple[int, int]] | None = None,
) -> tuple[int, ...]:
    """Return recognized-word indices intersecting a match's target text."""
    if offsets is None:
        offsets = []
        cursor = 0
        for word in result.words:
            offsets.append((cursor, cursor + len(word.text)))
            cursor += len(word.text) + 1
    return tuple(
        i
        for i, (start, end) in enumerate(offsets)
        if match.target_start < end and start < match.target_end
    )


def speech_text(result: SpeechAnalysisResult) -> str:
    return " ".join(word.text for word in result.words)
