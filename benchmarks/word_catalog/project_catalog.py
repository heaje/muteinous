"""Research-only project catalog; not an admitted production catalog."""

from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

from matcher import _find_prepared, _normalized, _tokens
from model import Catalog, Entry

REGIONS = frozenset(("us", "ca", "uk-ie", "au-nz", "za"))
PRESETS = frozenset(("light", "moderate", "strict"))
TIERS = frozenset(("mild", "moderate", "strong", "severe"))
CATEGORIES = frozenset(("profanity", "slur", "deity", "crude", "sexual-anatomical"))
_ID = re.compile(r"[a-z0-9][a-z0-9._-]{0,63}\Z", re.ASCII)


def _id(value: str) -> bool:
    return bool(_ID.fullmatch(value)) and not value.startswith("custom.")


def _canonical_text(value: str) -> str:
    return unicodedata.normalize("NFC", value).casefold()


@dataclass(frozen=True)
class Profile:
    scope: str
    presets: frozenset[str]
    tier: str
    category: str
    contextual: bool
    exclusions: tuple[str, ...]
    source: str


@dataclass(frozen=True)
class Variant:
    id: str
    text: str
    strategy: str
    profiles: tuple[Profile, ...]
    target_token: int | None = None


@dataclass(frozen=True)
class ProjectEntry:
    id: str
    variants: tuple[Variant, ...]


@dataclass(frozen=True)
class ProjectCatalog:
    catalog_id: str
    version: str
    sha256: str
    entries: tuple[ProjectEntry, ...]
    retired_entry_ids: frozenset[str]
    retired_variant_ids: frozenset[str]
    entry_aliases: tuple[tuple[str, str], ...]
    variant_aliases: tuple[tuple[str, str], ...]


@dataclass(frozen=True)
class ProjectMatch:
    entry_id: str
    variant_id: str
    start: int
    end: int
    target_start: int
    target_end: int
    profiles: tuple[Profile, ...]
    conflict: bool = False
    equivalent_identities: tuple[tuple[str, str], ...] = ()

    @property
    def contextual(self) -> bool:
        return self.conflict or any(p.contextual for p in self.profiles) or len(
            {(p.category, p.tier) for p in self.profiles}
        ) > 1


def _profile(raw: dict[str, Any]) -> Profile:
    if set(raw) != {
        "scope", "presets", "tier", "category", "contextual", "exclusions", "source"
    }:
        raise ValueError("invalid profile fields")
    scope = raw["scope"]
    presets = raw["presets"]
    if scope not in REGIONS | {"core"}:
        raise ValueError("unknown scope")
    if (
        not isinstance(presets, list)
        or not presets
        or len(set(presets)) != len(presets)
        or not set(presets) <= PRESETS
        or "strict" not in presets
    ):
        raise ValueError("invalid explicit preset memberships")
    if raw["tier"] not in TIERS or raw["category"] not in CATEGORIES:
        raise ValueError("unknown classification")
    if type(raw["contextual"]) is not bool:
        raise ValueError("contextual must be boolean")
    exclusions = raw["exclusions"]
    if not isinstance(exclusions, list) or any(
        not isinstance(v, str) or not _tokens(_normalized(v)[0])
        for v in exclusions
    ):
        raise ValueError("invalid exclusions")
    if not isinstance(raw["source"], str) or not raw["source"].strip():
        raise ValueError("missing provenance reference")
    return Profile(
        scope, frozenset(presets), raw["tier"], raw["category"],
        raw["contextual"], tuple(exclusions), raw["source"]
    )


def _variant(raw: dict[str, Any]) -> Variant:
    if set(raw) != {"id", "text", "strategy", "profiles", "target_token"}:
        raise ValueError("invalid variant fields")
    vid, text, strategy = raw["id"], raw["text"], raw["strategy"]
    if not isinstance(vid, str) or not _id(vid):
        raise ValueError("invalid variant ID")
    if not isinstance(text, str) or not text or text != text.strip():
        raise ValueError("invalid variant text")
    norm = _normalized(text)[0]
    tokens = _tokens(norm)
    if (
        strategy not in ("whole", "stem", "phrase")
        or not tokens
        or not norm[0].isalnum()
        or not (
            unicodedata.category(norm[-1])[0] in "LNM"
            or (strategy == "whole" and norm[-1] in ("'", "\u2019")
                and len(norm) > 1 and norm[-2].isalnum())
        )
    ):
        raise ValueError("invalid strategy or text")
    if strategy == "stem" and (len(tokens) != 1 or tokens[0][0] != norm):
        raise ValueError("stem must be one word")
    if strategy == "phrase" and (
        len(tokens) < 2
        or not all(
            norm[a[2]:b[1]].isspace() for a, b in zip(tokens, tokens[1:])
        )
    ):
        raise ValueError("phrase requires whitespace-delimited words")
    if strategy == "whole" and any(c.isspace() for c in text):
        raise ValueError("use a phrase rule for whitespace")
    target = raw["target_token"]
    if target is not None and (
        strategy not in ("phrase", "whole") or len(tokens) < 2
        or type(target) is not int or not 0 <= target < len(tokens)
    ):
        raise ValueError("invalid target token")
    profiles = tuple(_profile(p) for p in raw["profiles"])
    if not profiles or len({p.scope for p in profiles}) != len(profiles):
        raise ValueError("profiles must have unique scopes")
    if _canonical_text(text) == "heavenly":
        raise ValueError("heavenly is not a standalone built-in entry")
    return Variant(vid, text, strategy, profiles, target)


def load_project_catalog(path: Path) -> ProjectCatalog:
    """Validate project data and bind exact raw bytes to its version identity."""
    data = path.read_bytes()
    def unique(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        result: dict[str, Any] = {}
        for key, value in pairs:
            if key in result:
                raise ValueError("duplicate JSON key")
            result[key] = value
        return result
    try:
        raw = json.loads(data, object_pairs_hook=unique)
        if set(raw) != {"catalog_id", "version", "entries", "retired_entry_ids", "retired_variant_ids", "entry_aliases", "variant_aliases"}:
            raise ValueError("invalid catalog fields")
        cid, version = raw["catalog_id"], raw["version"]
        if not isinstance(cid, str) or not _id(cid) or not isinstance(version, str) or not version:
            raise ValueError("invalid catalog identity")
        retired = raw["retired_entry_ids"]
        if not isinstance(retired, list) or any(
            not isinstance(v, str) or not _id(v) for v in retired
        ) or len(set(retired)) != len(retired):
            raise ValueError("invalid retired IDs")
        entries = []
        ids = set(retired)
        surfaces: set[str] = set()
        for entry in raw["entries"]:
            if set(entry) != {"id", "variants"}:
                raise ValueError("invalid entry fields")
            eid = entry["id"]
            if not isinstance(eid, str) or not _id(eid) or eid in ids:
                raise ValueError("duplicate, invalid or retired entry ID")
            ids.add(eid)
            variants = tuple(_variant(v) for v in entry["variants"])
            if not variants or len({v.id for v in variants}) != len(variants):
                raise ValueError("missing or duplicate variant ID")
            for v in variants:
                # The same normalized lexical form cannot have multiple
                # stable identities merely because its strategies differ.
                key = " ".join(_canonical_text(v.text).split())
                if key in surfaces:
                    raise ValueError("duplicate matching form; use one stable variant")
                surfaces.add(key)
            entries.append(ProjectEntry(eid, variants))
        if not entries:
            raise ValueError("empty catalog")
        active_ids = {e.id for e in entries}
        active_variants = {f"{e.id}/{v.id}" for e in entries for v in e.variants}
        retired_variants = raw["retired_variant_ids"]
        if not isinstance(retired_variants, list) or len(set(retired_variants)) != len(retired_variants) or any(
            not isinstance(v, str) or len(v.split("/")) != 2
            or not all(_id(part) for part in v.split("/"))
            or v.split("/")[0] not in ids or v in active_variants
            for v in retired_variants
        ):
            raise ValueError("invalid or reused retired variant ID")
        aliases = raw["entry_aliases"]
        variant_aliases = raw["variant_aliases"]
        if not isinstance(aliases, dict) or any(
            old not in retired or new not in active_ids for old, new in aliases.items()
        ):
            raise ValueError("invalid entry aliases")
        if not isinstance(variant_aliases, dict) or any(
            old in active_variants or new not in active_variants
            or len(old.split("/")) != 2
            or not all(_id(part) for part in old.split("/"))
            or old.split("/")[0] not in retired
            or aliases.get(old.split("/")[0]) != new.split("/")[0]
            for old, new in variant_aliases.items()
        ):
            raise ValueError("invalid variant aliases")
    except (KeyError, TypeError, AttributeError) as exc:
        raise ValueError("invalid catalog structure") from exc
    return ProjectCatalog(cid, version, hashlib.sha256(data).hexdigest(), tuple(entries), frozenset(retired), frozenset(retired_variants), tuple(sorted(aliases.items())), tuple(sorted(variant_aliases.items())))


def effective_regions(
    global_regions: frozenset[str], content_regions: frozenset[str] | None
) -> frozenset[str]:
    """None inherits the complete global set; empty replaces with core only."""
    if not global_regions <= REGIONS or (
        content_regions is not None and not content_regions <= REGIONS
    ):
        raise ValueError("unknown region")
    return global_regions if content_regions is None else content_regions


class ResearchMatcher:
    """Compile selected variants for one research configuration.

    Each applicable profile is matched with its own exclusions. A surviving
    profile cannot be suppressed merely by enabling an additional region.
    Equal-form cross-region classifications remain visible to the evaluator.
    """

    def __init__(
        self,
        catalog: ProjectCatalog,
        regions: frozenset[str],
        preset: str | None,
        global_preferences: dict[str, bool] | None = None,
        content_preferences: dict[str, bool] | None = None,
    ):
        if not regions <= REGIONS or (preset is not None and preset not in PRESETS):
            raise ValueError("unknown region or preset")
        def migrated(values: dict[str, bool]) -> dict[str, bool]:
            result = dict(values)
            for old, new in catalog.entry_aliases:
                if old in values and new not in values:
                    result[new] = values[old]
            return result

        preferences = migrated(global_preferences or {})
        preferences.update(migrated(content_preferences or {}))
        self.rules: list[tuple[str, Variant, Profile, Catalog]] = []
        for entry in catalog.entries:
            override = preferences.get(entry.id)
            if override is False:
                continue
            for variant in entry.variants:
                active = [p for p in variant.profiles if p.scope in regions | {"core"}]
                # Explicit enable of an otherwise inactive entry also enables its
                # declared forms under approved F1b, even without a preset.
                if override is True and not active:
                    active = list(variant.profiles)
                for profile in active:
                    if override is not True and preset not in profile.presets:
                        continue
                    adapted = Entry(
                        entry.id, variant.text, variant.strategy,
                        exclusions=profile.exclusions,
                    )
                    reference = Catalog(catalog.catalog_id, catalog.version, (adapted,))
                    self.rules.append((entry.id, variant, profile, reference))

    def find(self, text: str) -> list[ProjectMatch]:
        candidates: dict[tuple[str, str, int, int], tuple[Variant, list[Profile]]] = {}
        normalized, starts, ends = _normalized(text)
        tokens = _tokens(normalized)
        for eid, variant, profile, reference in self.rules:
            for match in _find_prepared(reference, normalized, starts, ends, tokens):
                key = eid, variant.id, match.start, match.end
                if key not in candidates:
                    candidates[key] = variant, []
                candidates[key][1].append(profile)
        ordered = sorted(
            candidates.items(), key=lambda item: (
                -(item[0][3] - item[0][2]), item[0][2], item[0][0], item[0][1]
            )
        )
        selected: list[ProjectMatch] = []
        for (eid, vid, start, end), (variant, profiles) in ordered:
            a, b = start, end
            if variant.target_token is not None:
                normalized, starts, ends = _normalized(text[start:end])
                _, token_start, token_end = _tokens(normalized)[variant.target_token]
                a, b = start + starts[token_start], start + ends[token_end - 1]
            candidate = ProjectMatch(eid, vid, start, end, a, b, tuple(profiles))
            same_target = next((i for i, old in enumerate(selected)
                                if (old.target_start, old.target_end) == (a, b)
                                or (old.entry_id == eid and old.target_start == a
                                    and old.target_end == b + 1
                                    and text[b:old.target_end] in ("'", "\u2019"))), None)
            if same_target is None:
                selected.append(candidate)
                continue
            old = selected[same_target]
            # Longer evidence for the same entry and target is the specific rule.
            # Equal-span/different-entry evidence must not erase its identity.
            # A longer unconditional phrase with the same classification also
            # disambiguates a shorter contextual form of the same target.
            old_span = old.end - old.start
            specific = (
                old_span > end - start
                and not old.conflict
                and not any(p.contextual for p in old.profiles)
                and {(p.category, p.tier) for p in old.profiles}
                == {(p.category, p.tier) for p in profiles}
            )
            classification_conflict = (
                {(p.category, p.tier) for p in old.profiles}
                != {(p.category, p.tier) for p in profiles}
            )
            conflict = old.conflict or (
                classification_conflict
                or (
                    not specific
                    and (old.entry_id != eid or old_span == end - start)
                    and {(p.category, p.tier, p.contextual) for p in old.profiles}
                    != {(p.category, p.tier, p.contextual) for p in profiles}
                )
            )
            selected[same_target] = replace(
                old, conflict=conflict,
                equivalent_identities=old.equivalent_identities + ((eid, vid),),
            )
        # Distinct exact targets survive, even when their evidence overlaps.
        # Two unconditional censor targets can safely coexist. Overlapping
        # targets require resolution only when both make contextual decisions.
        return sorted(
            (replace(m, conflict=True) if any(
                other is not m and m.target_start < other.target_end
                and other.target_start < m.target_end
                and m.contextual and other.contextual
                for other in selected
            ) else m for m in selected),
            key=lambda m: (m.start, m.entry_id, m.variant_id),
        )
