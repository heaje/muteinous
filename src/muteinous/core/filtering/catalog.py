"""Catalog interface for research issue #92.

Entry IDs are stable and never reused, and preset membership is explicit for
the shared core and for each region. ``catalog_id`` plus ``version`` identify
the catalog (D180 filtering-input identity). No catalog has been admitted yet.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from muteinous.core.filtering.regions import REGION_IDS

BUILTIN_PRESET_IDS = ("light", "moderate", "strict")
NO_PRESET_ID = "none"  # Settings choice for individual entries only.
CUSTOM_ID_PREFIX = "custom."
_ID_PATTERN = re.compile(r"^[a-z0-9][a-z0-9._-]{0,63}$", re.ASCII)


class CatalogError(ValueError):
    """A catalog violates the catalog interface."""


def is_valid_id(value: object) -> bool:
    """Return whether value uses the stable lowercase ASCII identifier syntax."""
    return isinstance(value, str) and _ID_PATTERN.fullmatch(value) is not None


def validate_id(value: object, name: str = "id") -> str:
    """Validate and return an identifier."""
    if not isinstance(value, str) or not is_valid_id(value):
        raise CatalogError(f"{name} must be a valid lowercase ASCII identifier.")
    return value


@dataclass(frozen=True, slots=True)
class RegionalMembership:
    region_id: str
    preset_ids: frozenset[str]


@dataclass(frozen=True, slots=True)
class CatalogEntry:
    """One stable entry; ``preset_ids`` is its shared-core membership."""

    entry_id: str
    preset_ids: frozenset[str]
    regional: tuple[RegionalMembership, ...] = ()


@dataclass(frozen=True, slots=True)
class Catalog:
    catalog_id: str
    version: str
    preset_ids: tuple[str, ...]
    entries: tuple[CatalogEntry, ...]
    entry_aliases: tuple[tuple[str, str], ...] = ()
    content_hash: str | None = None

    def __post_init__(self) -> None:
        validate_id(self.catalog_id, "catalog_id")
        if not isinstance(self.version, str) or not self.version:
            raise CatalogError("version must be a non-empty string.")
        if not isinstance(self.preset_ids, tuple) or any(
            not is_valid_id(preset_id) for preset_id in self.preset_ids
        ):
            raise CatalogError("preset_ids must contain valid identifiers.")
        if len(set(self.preset_ids)) != len(self.preset_ids):
            raise CatalogError("preset_ids must be unique.")
        if not set(BUILTIN_PRESET_IDS).issubset(self.preset_ids):
            raise CatalogError("preset_ids must include all built-in presets.")
        if NO_PRESET_ID in self.preset_ids:
            raise CatalogError(f"preset_ids cannot use the reserved {NO_PRESET_ID!r}.")
        if not isinstance(self.entries, tuple):
            raise CatalogError("entries must be a tuple.")
        seen: set[str] = set()
        available = set(self.preset_ids)
        for entry in self.entries:
            if not isinstance(entry, CatalogEntry):
                raise CatalogError("entries must contain CatalogEntry values.")
            entry_id = validate_id(entry.entry_id, "entry_id")
            if entry_id.startswith(CUSTOM_ID_PREFIX):
                raise CatalogError("Catalog entry IDs cannot use the custom prefix.")
            if entry_id in seen:
                raise CatalogError("entry IDs must be unique.")
            seen.add(entry_id)
            if not isinstance(entry.regional, tuple) or any(
                not isinstance(item, RegionalMembership)
                or item.region_id not in REGION_IDS
                for item in entry.regional
            ):
                raise CatalogError("entry regions must be supported region IDs.")
            if len({item.region_id for item in entry.regional}) != len(entry.regional):
                raise CatalogError("entry regions must be unique.")
            for preset_ids in (
                entry.preset_ids,
                *(item.preset_ids for item in entry.regional),
            ):
                if not isinstance(preset_ids, frozenset) or not preset_ids <= available:
                    raise CatalogError(
                        "entry preset_ids must be a subset of catalog presets."
                    )
        if not isinstance(self.entry_aliases, tuple) or any(
            not isinstance(pair, tuple)
            or len(pair) != 2
            or not all(is_valid_id(value) for value in pair)
            for pair in self.entry_aliases
        ):
            raise CatalogError("entry_aliases must contain identifier pairs.")
        if self.content_hash is not None and (
            not isinstance(self.content_hash, str)
            or len(self.content_hash) != 64
            or any(c not in "0123456789abcdef" for c in self.content_hash)
        ):
            raise CatalogError("content_hash must be a lowercase SHA-256 digest.")
