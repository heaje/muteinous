"""Immutable, validated representation of the v1 word catalog."""

from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from dataclasses import dataclass
from importlib.resources import files
from typing import Any

from muteinous.core.filtering.catalog import Catalog, CatalogEntry, RegionalMembership
from muteinous.core.filtering.regions import REGION_IDS

PRESETS = frozenset({"light", "moderate", "strict"})
TIERS = frozenset({"mild", "moderate", "strong", "severe"})
CATEGORIES = frozenset({"profanity", "slur", "deity", "crude", "sexual-anatomical"})
_ID = re.compile(r"[a-z0-9][a-z0-9._-]{0,63}\Z", re.ASCII)


class WordCatalogError(ValueError):
    """Raw catalog data is malformed or violates stable-identity rules."""


def _valid_id(value: object) -> bool:
    return (
        isinstance(value, str)
        and bool(_ID.fullmatch(value))
        and not value.startswith("custom.")
    )


def _normal(text: str) -> str:
    return unicodedata.normalize("NFC", text).casefold()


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


def _tokens(text: str) -> tuple[tuple[str, int, int], ...]:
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
    return tuple(result)


@dataclass(frozen=True, slots=True)
class Profile:
    scope: str
    presets: frozenset[str]
    tier: str
    category: str
    contextual: bool
    exclusions: tuple[str, ...]
    source: str


@dataclass(frozen=True, slots=True)
class Variant:
    id: str
    text: str
    strategy: str
    target_token: int | None
    profiles: tuple[Profile, ...]


@dataclass(frozen=True, slots=True)
class Entry:
    id: str
    variants: tuple[Variant, ...]


@dataclass(frozen=True, slots=True)
class WordCatalog:
    catalog_id: str
    version: str
    sha256: str
    entries: tuple[Entry, ...]
    retired_entry_ids: frozenset[str]
    retired_variant_ids: frozenset[str]
    entry_aliases: tuple[tuple[str, str], ...]
    variant_aliases: tuple[tuple[str, str], ...]

    def as_catalog(self) -> Catalog:
        entries = []
        for entry in self.entries:
            core = frozenset(
                preset
                for v in entry.variants
                for p in v.profiles
                if p.scope == "core"
                for preset in p.presets
            )
            regional = tuple(
                RegionalMembership(
                    region,
                    frozenset(
                        preset
                        for v in entry.variants
                        for p in v.profiles
                        if p.scope == region
                        for preset in p.presets
                    ),
                )
                for region in REGION_IDS
                if any(p.scope == region for v in entry.variants for p in v.profiles)
            )
            entries.append(CatalogEntry(entry.id, core, regional))
        return Catalog(
            self.catalog_id,
            self.version,
            ("light", "moderate", "strict"),
            tuple(entries),
            tuple((old, new) for old, new in self.entry_aliases),
            self.sha256,
        )


def load_word_catalog() -> WordCatalog:
    """Load the packaged v1 catalog using the resource API."""
    resource = files("muteinous.core.filtering").joinpath(
        "data/word_catalog/catalog.json"
    )
    return parse_word_catalog(resource.read_bytes())


def _unique_pairs(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise WordCatalogError("duplicate JSON key")
        result[key] = value
    return result


def _profile(raw: object) -> Profile:
    fields = {
        "scope",
        "presets",
        "tier",
        "category",
        "contextual",
        "exclusions",
        "source",
    }
    if not isinstance(raw, dict) or set(raw) != fields:
        raise WordCatalogError("invalid profile fields")
    scope, presets, tier, category = (
        raw[k] for k in ("scope", "presets", "tier", "category")
    )
    if scope not in set(REGION_IDS) | {"core"}:
        raise WordCatalogError("unknown profile scope")
    if (
        not isinstance(presets, list)
        or not presets
        or any(not isinstance(x, str) for x in presets)
        or len(set(presets)) != len(presets)
        or not set(presets) <= PRESETS
        or "strict" not in presets
    ):
        raise WordCatalogError("invalid explicit preset memberships")
    if (
        tier not in TIERS
        or category not in CATEGORIES
        or type(raw["contextual"]) is not bool
    ):
        raise WordCatalogError("invalid profile classification")
    exclusions = raw["exclusions"]
    if not isinstance(exclusions, list) or any(
        not isinstance(x, str) or not _tokens(_normal(x)) for x in exclusions
    ):
        raise WordCatalogError("invalid exclusions")
    if not isinstance(raw["source"], str) or not raw["source"].strip():
        raise WordCatalogError("missing provenance reference")
    return Profile(
        scope,
        frozenset(presets),
        tier,
        category,
        raw["contextual"],
        tuple(exclusions),
        raw["source"],
    )


def _variant(raw: object) -> Variant:
    if not isinstance(raw, dict) or set(raw) != {
        "id",
        "text",
        "strategy",
        "target_token",
        "profiles",
    }:
        raise WordCatalogError("invalid variant fields")
    vid, text, strategy = raw["id"], raw["text"], raw["strategy"]
    if (
        not _valid_id(vid)
        or not isinstance(text, str)
        or not text
        or text != text.strip()
        or strategy not in {"whole", "stem", "phrase"}
    ):
        raise WordCatalogError("invalid variant identity or text")
    norm = _normal(text)
    tokens = _tokens(norm)
    if (
        not tokens
        or not _base_word(norm[0])
        or not (
            _base_word(norm[-1])
            or (
                strategy == "whole"
                and norm[-1] in ("'", "\u2019")
                and len(norm) > 1
                and _base_word(norm[-2])
            )
        )
    ):
        raise WordCatalogError("invalid matching text")
    if strategy == "whole" and any(c.isspace() for c in text):
        raise WordCatalogError("whole form cannot contain whitespace")
    if strategy == "stem" and (len(tokens) != 1 or tokens[0][0] != norm):
        raise WordCatalogError("stem must be one word")
    if strategy == "phrase" and (
        len(tokens) < 2
        or any(not norm[a[2] : b[1]].isspace() for a, b in zip(tokens, tokens[1:]))
    ):
        raise WordCatalogError("phrase requires whitespace-delimited words")
    target = raw["target_token"]
    if target is not None and (
        strategy not in {"whole", "phrase"}
        or len(tokens) < 2
        or type(target) is not int
        or not 0 <= target < len(tokens)
    ):
        raise WordCatalogError("invalid target_token")
    profiles = raw["profiles"]
    if not isinstance(profiles, list):
        raise WordCatalogError("invalid profiles")
    parsed = tuple(_profile(p) for p in profiles)
    if not parsed or len({p.scope for p in parsed}) != len(parsed):
        raise WordCatalogError("profiles must have unique scopes")
    return Variant(vid, text, strategy, target, parsed)


def parse_word_catalog(data: bytes) -> WordCatalog:
    """Strictly parse v1 JSON bytes and bind identity to their exact digest."""
    try:
        if not isinstance(data, bytes):
            raise WordCatalogError("catalog input must be bytes")
        raw = json.loads(data, object_pairs_hook=_unique_pairs)
        required = {
            "catalog_id",
            "version",
            "entries",
            "retired_entry_ids",
            "retired_variant_ids",
            "entry_aliases",
            "variant_aliases",
        }
        if not isinstance(raw, dict) or set(raw) != required:
            raise WordCatalogError("invalid catalog fields")
        cid, version = raw["catalog_id"], raw["version"]
        if not _valid_id(cid) or not isinstance(version, str) or not version:
            raise WordCatalogError("invalid catalog identity")
        retired = raw["retired_entry_ids"]
        if (
            not isinstance(retired, list)
            or any(not _valid_id(x) for x in retired)
            or len(set(retired)) != len(retired)
        ):
            raise WordCatalogError("invalid retired entry IDs")
        used = set(retired)
        surfaces: set[str] = set()
        entries = []
        if not isinstance(raw["entries"], list):
            raise WordCatalogError("invalid entries")
        for item in raw["entries"]:
            if not isinstance(item, dict) or set(item) != {"id", "variants"}:
                raise WordCatalogError("invalid entry fields")
            eid = item["id"]
            if not _valid_id(eid) or eid in used:
                raise WordCatalogError("duplicate, invalid or retired entry ID")
            used.add(eid)
            if not isinstance(item["variants"], list):
                raise WordCatalogError("invalid variants")
            variants = tuple(_variant(v) for v in item["variants"])
            if not variants or len({v.id for v in variants}) != len(variants):
                raise WordCatalogError("missing or duplicate variant ID")
            for v in variants:
                key = " ".join(_normal(v.text).split())
                if key in surfaces:
                    raise WordCatalogError("duplicate matching form")
                surfaces.add(key)
            entries.append(Entry(eid, variants))
        if not entries:
            raise WordCatalogError("empty catalog")
        active = {f"{e.id}/{v.id}" for e in entries for v in e.variants}
        retired_variants = raw["retired_variant_ids"]
        if (
            not isinstance(retired_variants, list)
            or any(
                not isinstance(x, str)
                or len(x.split("/")) != 2
                or any(not _valid_id(y) for y in x.split("/"))
                or x.split("/")[0] not in used
                or x in active
                for x in retired_variants
            )
            or len(set(retired_variants)) != len(retired_variants)
        ):
            raise WordCatalogError("invalid or reused retired variant ID")
        aliases, valiases = raw["entry_aliases"], raw["variant_aliases"]
        active_entries = {e.id for e in entries}
        if not isinstance(aliases, dict) or any(
            old not in retired or new not in active_entries
            for old, new in aliases.items()
        ):
            raise WordCatalogError("invalid entry aliases")
        if not isinstance(valiases, dict) or any(
            not isinstance(old, str)
            or old in active
            or len(old.split("/")) != 2
            or old.split("/")[0] not in retired
            or new not in active
            or aliases.get(old.split("/")[0]) != new.split("/")[0]
            for old, new in valiases.items()
        ):
            raise WordCatalogError("invalid variant aliases")
        return WordCatalog(
            cid,
            version,
            hashlib.sha256(data).hexdigest(),
            tuple(entries),
            frozenset(retired),
            frozenset(retired_variants),
            tuple(sorted(aliases.items())),
            tuple(sorted(valiases.items())),
        )
    except WordCatalogError:
        raise
    except (
        UnicodeDecodeError,
        json.JSONDecodeError,
        KeyError,
        TypeError,
        AttributeError,
    ) as exc:
        raise WordCatalogError("invalid catalog structure") from exc
