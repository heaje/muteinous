"""Adapter rules v1

* ``ldnoobw``: the native README sentence in ``README.md`` §1 describing a
  list used to filter suggestions supports treating its English file as a flat
  list; the protocol's adapter-rule paragraph (``docs/word-catalog-evaluation.md``
  §Task contract and reference matcher) supplies whole/phrase matching and
  absent metadata semantics. IDs derive from physical line order.
* ``monkeyplug``: README.md sentence 9 says the linked file is a list checked
  word by word. The README does not document pipe-delimited records, so use
  text before the first pipe and ignore the remainder; whole/phrase strategy
  follows the protocol's adapter-rule paragraph. IDs derive from line order.
* ``cuss``: readme.md sentences 103–110 say ratings concern certainty of
  profanity use depending on context: rating 1 (“maybe”) maps to contextual,
  rating 2 (“likely”) maps to non-contextual, and rating 0 (“unlikely”) has no
  documented contextual Boolean. Duplicate object keys are retained; repeated
  occurrences receive ``#2``, ``#3``, etc. ID suffixes, and reports count the
  repeated occurrences as ``duplicate_keys``. The protocol's adapter-rule
  paragraph supplies whole/phrase strategy and absent metadata semantics.

Reports contain counts and limitation labels only, never entry text.
"""

from __future__ import annotations

import re
from pathlib import Path

from model import Catalog, Entry

_VERSION = {
    "ldnoobw": "5faf2ba42d7b",
    "monkeyplug": "f35546846eed",
    "cuss": "6bab3fef2504",
}
_FIELDS = ("tier", "category", "contextual", "regions", "variants", "exclusions")
_CUSS_LINE = re.compile(
    r"""^\s*(?:(?P<quote>")(?P<double>[^"\\]*)"|(?P<quote_single>')(?P<single>[^'\\]*)'|(?P<bare>[A-Za-z_$][A-Za-z0-9_$]*))"""
    r"""\s*:\s*(?P<rating>[012])\s*,?\s*(?://.*)?$"""
)
_CUSS_START = re.compile(r"\s*export\s+const\s+cuss\s*=\s*\{\s*")


def _strategy(text: str) -> str:
    return "phrase" if any(char.isspace() for char in text) else "whole"


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8-sig", errors="strict")


def _unique_id(entry_id: str, used: set[str]) -> tuple[str, bool]:
    if entry_id not in used:
        used.add(entry_id)
        return entry_id, False
    occurrence = 2
    while f"{entry_id}#{occurrence}" in used:
        occurrence += 1
    unique_id = f"{entry_id}#{occurrence}"
    used.add(unique_id)
    return unique_id, True


def _report(
    entries: tuple[Entry, ...],
    *,
    lines_skipped: int,
    lines_unparsed: int,
    limitations: tuple[str, ...],
    duplicate_ids: int = 0,
    empty_text_dropped: int = 0,
) -> dict[str, object]:
    presence = {
        field: sum(
            getattr(entry, field) is not None and getattr(entry, field) != ()
            for entry in entries
        )
        for field in _FIELDS
    }
    return {
        "entries_loaded": len(entries),
        "lines_skipped": lines_skipped,
        "lines_unparsed_unsupported": lines_unparsed,
        "duplicate_ids": duplicate_ids,
        "empty_text_dropped": empty_text_dropped,
        "field_presence": presence,
        "limitations": list(limitations),
    }


def _flat_entries(text: str, name: str, *, pipes: bool = False) -> tuple[Entry, ...]:
    entries = []
    used: set[str] = set()
    for number, source_line in enumerate(
        text.replace("\r\n", "\n").replace("\r", "\n").split("\n"), 1
    ):
        line = source_line.strip()
        if not line:
            continue
        if pipes and "|" in line:
            line = line.split("|", 1)[0].strip()
        if line:
            entry_id, _ = _unique_id(f"{name}:{number}", used)
            entries.append(
                Entry(
                    id=entry_id,
                    text=line,
                    strategy=_strategy(line),
                )
            )
    return tuple(entries)


def load_ldnoobw(path: Path) -> Catalog:
    """Load a flat English list; entry identifiers encode source line numbers."""
    return Catalog(
        "ldnoobw", _VERSION["ldnoobw"], _flat_entries(_read(path), "ldnoobw")
    )


def describe_ldnoobw(path: Path) -> dict[str, object]:
    text = _read(path)
    entries = _flat_entries(text, "ldnoobw")
    return _report(
        entries,
        lines_skipped=sum(
            not line.strip()
            for line in text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
        ),
        lines_unparsed=0,
        limitations=("ids derived from line order", "no native metadata"),
    )


def load_monkeyplug(path: Path) -> Catalog:
    """Load the documented text-list format, using the protocol pipe fallback."""
    return Catalog(
        "monkeyplug",
        _VERSION["monkeyplug"],
        _flat_entries(_read(path), "monkeyplug", pipes=True),
    )


def describe_monkeyplug(path: Path) -> dict[str, object]:
    text = _read(path)
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    entries = _flat_entries(text, "monkeyplug", pipes=True)
    return _report(
        entries,
        lines_skipped=sum(
            not line.strip() or "|" in line and not line.split("|", 1)[0].strip()
            for line in lines
        ),
        lines_unparsed=0,
        limitations=(
            "ids derived from line order",
            "pipe suffix ignored because its format is undocumented",
            "no native metadata",
        ),
    ) | {"pipe_lines": sum("|" in line for line in lines)}


def _parse_cuss(text: str) -> tuple[tuple[Entry, ...], int, int, int, int, int]:
    entries: list[Entry] = []
    skipped = 0
    unparsed = 0
    duplicate_keys = 0
    key_counts: dict[str, int] = {}
    used_ids: set[str] = set()
    duplicate_ids = 0
    empty_text_dropped = 0
    in_object = False
    for number, source_line in enumerate(
        text.replace("\r\n", "\n").replace("\r", "\n").split("\n"), 1
    ):
        line = source_line.strip()
        if not line:
            skipped += 1
            continue
        if not in_object and _CUSS_START.fullmatch(line):
            in_object = True
            skipped += 1
            continue
        if in_object and line in ("}", "};"):
            in_object = False
            skipped += 1
            continue
        match = _CUSS_LINE.fullmatch(line) if in_object else None
        if match is None:
            unparsed += 1
            continue
        key = (
            match.group("double")
            if match.group("quote")
            else match.group("single")
            if match.group("quote_single")
            else match.group("bare")
        )
        key = key.strip()
        if not key:
            empty_text_dropped += 1
            continue
        rating = int(match.group("rating"))
        occurrence = key_counts.get(key, 0) + 1
        key_counts[key] = occurrence
        duplicate_keys += occurrence > 1
        duplicate_ids += occurrence > 1
        entry_id, duplicated = _unique_id(
            f"cuss:{key}" if occurrence == 1 else f"cuss:{key}#{occurrence}",
            used_ids,
        )
        duplicate_ids += duplicated
        entries.append(
            Entry(
                id=entry_id,
                text=key,
                strategy=_strategy(key),
                contextual=True if rating == 1 else False if rating == 2 else None,
            )
        )
    return (
        tuple(entries),
        skipped,
        unparsed,
        duplicate_keys,
        duplicate_ids,
        empty_text_dropped,
    )


def load_cuss(path: Path) -> Catalog:
    """Parse the cuss object with a line regex; JavaScript is never evaluated."""
    entries, _, _, _, _, _ = _parse_cuss(_read(path))
    return Catalog("cuss", _VERSION["cuss"], entries)


def describe_cuss(path: Path) -> dict[str, object]:
    (
        entries,
        skipped,
        unparsed,
        duplicate_keys,
        duplicate_ids,
        empty_text_dropped,
    ) = _parse_cuss(_read(path))
    return _report(
        entries,
        lines_skipped=skipped,
        lines_unparsed=unparsed,
        limitations=(
            "rating 0 does not document a contextual Boolean",
            "ratings do not encode severity",
            "unrecognized JavaScript lines are not interpreted",
        ),
        duplicate_ids=duplicate_ids,
        empty_text_dropped=empty_text_dropped,
    ) | {"duplicate_keys": duplicate_keys}
