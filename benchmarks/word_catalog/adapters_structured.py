"""Structured catalog adapters.

Adapter rules v1
----------------
* Dsojevic: the upstream README's JSON-format description documents ``|`` as
  alternation and ``*`` as repetition of the previous character. Finite
  ``|`` alternatives are expanded; ``*`` repetition is unsupported and
  counted. All other characters are literal. The README says
  partial matching defaults to true, so single-token forms use explicit
  ``stem`` entries unless ``allow_partial=false``, when they use ``whole``.
  Any multi-token form uses ``phrase`` because the frozen matcher cannot
  whole-match whitespace-containing text. The README's severity table defines
  1/2/3/4 as Mild/Medium/Strong/Severe, so Medium maps to protocol
  ``moderate``.
  The README identifies ``racial`` as a racial tag and lgbtq/religious/
  sexual as other slur-like tags; other tags are retained in their native
  first-tag form. Exceptions are documented phrases with ``*`` as a
   placeholder; that wildcard cannot be faithfully applied by the reference
   matcher, so those exclusions are counted and ignored while records remain
   loaded. ``allow_partial=false`` disables stem matching as documented.
* Mod-tc: its README says text is the profanity, canonical forms are
  canonical forms (not alternate surface forms), and severity descriptions
  are the rounded labeler mean: Mild/Strong/Severe map directly to
  mild/strong/severe. It describes category groups, of which only racial /
  ethnic is mapped to ``slur-ethnic``; all other category labels stay native.
  Whitespace-separated text uses the harness phrase strategy; other text uses
  whole matching. The README describes no contextual, region, or variant
  labels, so those remain absent. Duplicate entries are intentionally kept.
* Hushpatch: the wordlist header documents the match kinds, forms, categories,
  levels, and ambiguity meaning; docs/pipeline.md says idioms are censored
  before the context model, innocent phrases are kept, and an allow list is
  present. Its flat tables become global exclusions; idioms become phrase
  entries. Native ``slur`` becomes ``slur-other`` because Hushpatch has no
  ethnic/other distinction (a lossy mapping). Other categories remain native.
  Regions are absent. IDs are file-order indices because the evaluation
  protocol says this catalog has no stable IDs. No severe level exists.
"""

from __future__ import annotations

import csv
import json
import tomllib
from collections import Counter
from dataclasses import replace
from pathlib import Path
from typing import Any

from model import Catalog, Entry

_TIERS = ("mild", "moderate", "strong", "severe")
_FIELDS = ("tier", "category", "contextual", "regions", "variants", "exclusions")
_DSONAME = "dsojevic"
_MODTCNAME = "mod-tc"
_HUSHPATCH_VERSION = "62c55c4d91fc"


def _report(
    entries: list[Entry],
    dropped: int,
    native_severity: Counter[str],
    limitations: Counter[str],
    *,
    source_records: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    presence = {
        field: sum(
            bool(getattr(entry, field))
            if field in {"variants", "exclusions"}
            else getattr(entry, field) is not None
            for entry in entries
        )
        for field in _FIELDS
    }
    mapped = Counter(entry.tier for entry in entries if entry.tier is not None)
    result: dict[str, Any] = {
        "entries_loaded": len(entries),
        "entries_dropped_unsupported": dropped,
        "field_presence": presence,
        "native_severity_counts": dict(sorted(native_severity.items())),
        "mapped_tier_counts": {tier: mapped.get(tier, 0) for tier in _TIERS},
        "limitations": [
            f"{name}: {count}" for name, count in sorted(limitations.items())
        ],
        **{
            key: limitations.get(key, 0)
            for key in (
                "stem_with_space_as_phrase",
                "forms_on_nonword_ignored",
                "forms_on_phrase_ignored",
                "empty_text_dropped",
                "blank_records",
                "duplicate_ids",
                "literal_nonword_forms",
                "nonword_edge_forms",
                "orphan_owner_exclusions",
                "severity_unrecognized",
            )
        },
    }
    if source_records is not None:
        result["duplicates"] = source_records.count("duplicate")
    return result


def _expand_dso_pattern(pattern: str) -> tuple[list[str], set[str]]:
    """Expand documented alternation without approximating wildcard syntax."""
    unsupported: set[str] = set()
    expanded = []
    for value in pattern.split("|"):
        if "*" in value:
            unsupported.add("wildcard/repetition")
            continue
        if value.strip():
            expanded.append(value.strip())
    expanded = list(dict.fromkeys(expanded))
    if len(expanded) > 64:
        unsupported.add("expansion cap")
        expanded = expanded[:64]
    return expanded, unsupported


def _dso_exception(value: str, limitations: Counter[str]) -> str | None:
    if "*" in value:
        limitations["exception wildcard"] += 1
        return None
    return value


def _unique_entry(entry: Entry, used: set[str], limitations: Counter[str]) -> Entry:
    if entry.id in used:
        limitations["duplicate_ids"] += 1
        occurrence = 2
        while f"{entry.id}#{occurrence}" in used:
            occurrence += 1
        entry = replace(entry, id=f"{entry.id}#{occurrence}")
    used.add(entry.id)
    return entry


def _nonword(char: str) -> bool:
    import unicodedata

    return unicodedata.category(char)[0] not in "LNM"


def _dso_tier(value: Any, limitations: Counter[str]) -> str | None:
    result = (
        {1: "mild", 2: "moderate", 3: "strong", 4: "severe"}.get(value)
        if type(value) is int
        else None
    )
    if result is None:
        limitations["severity_unrecognized"] += 1
        return None
    return result


def _load_dso(path: Path) -> tuple[Catalog, dict[str, Any]]:
    records = json.loads(path.read_text(encoding="utf-8-sig", errors="strict"))
    if not isinstance(records, list):
        raise ValueError("Dsojevic records must be a list")
    entries: list[Entry] = []
    dropped = 0
    native: Counter[str] = Counter()
    limitations: Counter[str] = Counter()
    used_ids: set[str] = set()
    for record in records:
        if not isinstance(record, dict):
            raise ValueError("Dsojevic records must be objects")
        if not isinstance(record.get("id"), (str, int)) or isinstance(
            record.get("id"), bool
        ):
            raise ValueError("Dsojevic id must be a string or integer")
        if not isinstance(record.get("match"), str):
            raise ValueError("Dsojevic match must be a string")
        exceptions_value = record.get("exceptions", [])
        if not isinstance(exceptions_value, list) or any(
            not isinstance(item, str) for item in exceptions_value
        ):
            raise ValueError("Dsojevic exceptions must be a list of strings")
        partial = record.get("allow_partial", True)
        if type(partial) is not bool:
            raise ValueError("allow_partial must be bool")
        tags = record.get("tags", [])
        if tags is None:
            tags = []
        if not isinstance(tags, list) or any(not isinstance(tag, str) for tag in tags):
            raise ValueError("tags must be a list of strings")
        severity = str(record.get("severity"))
        if severity not in {"1", "2", "3", "4"}:
            severity = "other"
        native[severity] += 1
        forms, unsupported = _expand_dso_pattern(record["match"])
        empty_alternatives = sum(
            not value.strip() for value in record["match"].split("|")
        )
        limitations["empty_text_dropped"] += empty_alternatives
        if not any(value.strip() for value in record["match"].split("|")):
            limitations["blank_records"] += 1
        for construct in unsupported:
            limitations[construct] += 1
        tier = _dso_tier(record.get("severity"), limitations)
        tags_lower = {tag.casefold() for tag in tags}
        category = (
            "slur-ethnic"
            if "racial" in tags_lower
            else "slur-other"
            if tags_lower.intersection({"lgbtq", "religious", "sexual"})
            else tags[0]
            if tags
            else None
        )
        strategy = "stem" if partial else "whole"
        exclusions = tuple(
            phrase
            for item in exceptions_value
            if (phrase := _dso_exception(item.strip(), limitations)) is not None
            and phrase.strip()
        )
        if unsupported and not forms:
            dropped += 1
            continue
        for index, form in enumerate(forms):
            form = form.strip()
            if not form:
                limitations["empty_text_dropped"] += 1
                continue
            item_strategy = "phrase" if any(c.isspace() for c in form) else strategy
            if strategy == "stem" and item_strategy == "phrase":
                limitations["stem_with_space_as_phrase"] += 1
            if any(_nonword(char) for char in form):
                limitations["literal_nonword_forms"] += 1
            if _nonword(form[0]) or _nonword(form[-1]):
                limitations["nonword_edge_forms"] += 1
            entries.append(
                _unique_entry(
                    Entry(
                        id=(
                            str(record["id"])
                            if index == 0
                            else f"{record['id']}:{index + 1}"
                        ),
                        text=form,
                        strategy=item_strategy,
                        tier=tier,
                        category=category,
                        contextual=None,
                        regions=None,
                        exclusions=exclusions,
                    ),
                    used_ids,
                    limitations,
                )
            )
    catalog = Catalog(_DSONAME, "c27924319aa9", tuple(entries))
    return catalog, _report(entries, dropped, native, limitations)


def load_dsojevic(path: Path) -> Catalog:
    """Load the pinned Dsojevic JSON format without executing candidate data."""
    return _load_dso(Path(path))[0]


def describe_dsojevic(path: Path) -> dict[str, Any]:
    """Return aggregate-only counts for Dsojevic."""
    return _load_dso(Path(path))[1]


def _csv_entry(row: dict[str, str], row_number: int) -> Entry:
    text = row["text"].strip()
    categories = [row.get(f"category_{index}", "").strip() for index in range(1, 4)]
    categories = [value for value in categories if value]
    ethnic = any(
        "racial" in value.casefold() or "ethnic" in value.casefold()
        for value in categories
    )
    description = row.get("severity_description", "").strip().casefold()
    tier = {"mild": "mild", "strong": "strong", "severe": "severe"}.get(description)
    category = "slur-ethnic" if ethnic else categories[0] if categories else None
    return Entry(
        id=f"modtc:{row_number}",
        text=text,
        strategy="phrase" if any(char.isspace() for char in text) else "whole",
        tier=tier,
        category=category,
        contextual=None,
        regions=None,
    )


def _load_modtc(path: Path) -> tuple[Catalog, dict[str, Any]]:
    entries: list[Entry] = []
    native: Counter[str] = Counter()
    limitations: Counter[str] = Counter()
    seen: set[str] = set()
    duplicates: list[str] = []
    used_ids: set[str] = set()
    with Path(path).open(encoding="utf-8-sig", errors="strict", newline="") as stream:
        for row_number, row in enumerate(csv.DictReader(stream), start=1):
            text = row["text"].strip()
            if not text:
                limitations["empty_text_dropped"] += 1
                continue
            native_value = row["severity_description"].strip()
            native[
                native_value
                if native_value in {"Mild", "Strong", "Severe"}
                else "other"
            ] += 1
            normalized = " ".join(text.casefold().split())
            duplicates.append("duplicate" if normalized in seen else "unique")
            seen.add(normalized)
            entry = _csv_entry(row, row_number)
            if entry.tier is None:
                limitations["unknown severity description"] += 1
            entries.append(_unique_entry(entry, used_ids, limitations))
    catalog = Catalog(_MODTCNAME, "db99278fc4c2", tuple(entries))
    return catalog, _report(entries, 0, native, limitations, source_records=duplicates)


def load_modtc(path: Path) -> Catalog:
    """Load the pinned mod-tc CSV format using the standard-library parser."""
    return _load_modtc(Path(path))[0]


def describe_modtc(path: Path) -> dict[str, Any]:
    """Return aggregate-only counts for mod-tc."""
    return _load_modtc(Path(path))[1]


def _table_phrases(value: Any) -> tuple[list[str], str, dict[str, list[str]]]:
    """Return phrase strings and whether the table is nested or flat."""
    if isinstance(value, list):
        if any(not isinstance(item, str) for item in value):
            raise ValueError("Hushpatch phrase table items must be strings")
        return value, "global", {}
    if isinstance(value, dict):
        # Hushpatch declares flat phrase/name lists as `phrases = [...]` and
        # `words = [...]`; other keys can identify owning-word entries.
        if value and set(value).issubset({"phrases", "words", "names"}):
            if any(not isinstance(nested, list) for nested in value.values()):
                raise ValueError("Hushpatch phrase table values must be lists")
            if any(
                not isinstance(item, str)
                for nested in value.values()
                for item in nested
            ):
                raise ValueError("Hushpatch phrase table items must be strings")
            phrases = [item for nested in value.values() for item in nested]
            return phrases, "global", {}
        if any(not isinstance(nested, list) for nested in value.values()):
            raise ValueError("Hushpatch phrase table values must be lists")
        if any(
            not isinstance(item, str) for nested in value.values() for item in nested
        ):
            raise ValueError("Hushpatch phrase table items must be strings")
        owners = {
            str(owner): [item for item in nested if isinstance(item, str)]
            for owner, nested in value.items()
            if isinstance(nested, list)
        }
        return (
            [item for phrases in owners.values() for item in phrases],
            "per-entry",
            owners,
        )
    return [], "unsupported", {}


def _load_hushpatch(path: Path) -> tuple[Catalog, dict[str, Any]]:
    data = tomllib.loads(Path(path).read_text(encoding="utf-8-sig", errors="strict"))
    if not isinstance(data, dict):
        raise ValueError("Hushpatch document must be a table")
    entries: list[Entry] = []
    native: Counter[str] = Counter()
    limitations: Counter[str] = Counter()
    dropped = 0
    used_ids: set[str] = set()
    words = data.get("word", [])
    if not isinstance(words, list):
        raise ValueError("Hushpatch word must be a list")
    for index, item in enumerate(words, start=1):
        if not isinstance(item, dict):
            raise ValueError("Hushpatch word items must be tables")
        if not isinstance(item.get("match"), str):
            raise ValueError("Hushpatch match must be a string")
        if item["match"] not in {"word", "stem", "phrase"}:
            raise ValueError("Hushpatch match must be word, stem, or phrase")
        if (
            "level" in item
            and item["level"] is not None
            and not isinstance(item["level"], str)
        ):
            raise ValueError("Hushpatch level must be a string")
        category = item.get("category")
        if category is not None and not isinstance(category, str):
            raise ValueError("category must be a string")
        ambiguous = item.get("ambiguous")
        if ambiguous is not None and type(ambiguous) is not bool:
            raise ValueError("ambiguous must be bool")
        forms = item.get("forms")
        if isinstance(forms, str):
            forms = [forms]
        elif forms is not None and (
            not isinstance(forms, list)
            or any(not isinstance(form, str) for form in forms)
        ):
            raise ValueError("forms must be a list of strings or a string")
        text = str(item.get("text", "")).strip()
        if not text:
            limitations["empty_text_dropped"] += 1
            continue
        match = item.get("match")
        strategy = {"word": "whole", "stem": "stem", "phrase": "phrase"}.get(match)
        if strategy is None:
            dropped += 1
            limitations["unsupported match kind"] += 1
            continue
        level = item.get("level")
        if level is not None:
            native[level if level in {"mild", "moderate", "strong"} else "other"] += 1
        tier = level if level in {"mild", "moderate", "strong"} else None
        if level is not None and tier is None:
            limitations["unsupported level"] += 1
        if category == "slur":
            category = "slur-other"
        if any(char.isspace() for char in text):
            if strategy == "stem":
                limitations["stem_with_space_as_phrase"] += 1
            strategy = "phrase"
        variants: tuple[str, ...] = ()
        if forms is not None:
            if match != "word":
                limitations["forms_on_nonword_ignored"] += 1
            elif strategy == "phrase":
                limitations["forms_on_phrase_ignored"] += 1
            else:
                variants_list = []
                for form in forms:
                    form = form.strip()
                    if form:
                        variants_list.append(form)
                    else:
                        limitations["empty_text_dropped"] += 1
                variants = tuple(variants_list)
        entries.append(
            _unique_entry(
                Entry(
                    id=f"hushpatch:{index}",
                    text=text,
                    strategy=strategy,
                    variants=variants,
                    tier=tier,
                    category=category,
                    contextual=ambiguous,
                    regions=None,
                    source_ref=None,
                ),
                used_ids,
                limitations,
            )
        )
    table_counts: dict[str, dict[str, Any]] = {}
    global_exclusions: list[str] = []
    entry_exclusions: dict[str, list[str]] = {}
    for table_name in ("innocent", "allow"):
        phrases, scope, owners = _table_phrases(data.get(table_name, []))
        table_counts[table_name] = {"phrases": len(phrases), "scope": scope}
        if scope == "global":
            global_exclusions.extend(phrases)
        elif scope == "per-entry":
            for owner, owner_phrases in owners.items():
                if owner.strip() in {
                    str(item.get("text", "")).strip()
                    for item in words
                    if str(item.get("text", "")).strip()
                }:
                    entry_exclusions.setdefault(owner.strip(), []).extend(owner_phrases)
                else:
                    limitations["orphan_owner_exclusions"] += len(owner_phrases)
    if entry_exclusions:
        entries = [
            Entry(
                id=entry.id,
                text=entry.text,
                strategy=entry.strategy,
                variants=entry.variants,
                exclusions=tuple(entry_exclusions.get(entry.text, ())),
                tier=entry.tier,
                category=entry.category,
                contextual=entry.contextual,
                regions=entry.regions,
                source_ref=entry.source_ref,
            )
            for entry in entries
        ]
    idioms, idiom_scope, _ = _table_phrases(data.get("idioms", []))
    table_counts["idioms"] = {"phrases": len(idioms), "scope": idiom_scope}
    for index, phrase in enumerate(idioms, start=1):
        phrase = phrase.strip()
        if not phrase:
            limitations["empty_text_dropped"] += 1
            continue
        entries.append(
            _unique_entry(
                Entry(
                    id=f"hushpatch:{len(words) + index}",
                    text=phrase,
                    strategy="phrase",
                    source_ref="idioms",
                ),
                used_ids,
                limitations,
            )
        )
    catalog = Catalog(
        "hushpatch",
        _HUSHPATCH_VERSION,
        tuple(entries),
        global_exclusions=tuple(global_exclusions),
    )
    report = _report(entries, dropped, native, limitations)
    report["global_exclusions"] = len(global_exclusions)
    report["table_counts"] = table_counts
    report["entries_loaded"] = len(entries)
    report["words"] = sum(entry.source_ref != "idioms" for entry in entries)
    report["idioms"] = sum(entry.source_ref == "idioms" for entry in entries)
    report["innocent_phrases"] = table_counts["innocent"]["phrases"]
    report["allow_entries"] = table_counts["allow"]["phrases"]
    report["no_severe_tier"] = True
    report["no_stable_ids"] = True
    return catalog, report


def load_hushpatch(path: Path) -> Catalog:
    """Load Hushpatch TOML without copying or executing candidate data."""
    return _load_hushpatch(Path(path))[0]


def describe_hushpatch(path: Path) -> dict[str, Any]:
    """Return aggregate-only counts for Hushpatch."""
    return _load_hushpatch(Path(path))[1]
