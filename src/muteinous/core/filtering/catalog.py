"""Catalog interface for research issue #92.

Entry IDs are stable and never reused, and preset membership is explicit.
``catalog_id`` plus ``version`` identify the catalog (D180 filtering-input
identity). No catalog has been admitted yet.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

BUILTIN_PRESET_IDS = ("light", "moderate", "strict")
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
class CatalogEntry:
    entry_id: str
    preset_ids: frozenset[str]


@dataclass(frozen=True, slots=True)
class Catalog:
    catalog_id: str
    version: str
    preset_ids: tuple[str, ...]
    entries: tuple[CatalogEntry, ...]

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
            if (
                not isinstance(entry.preset_ids, frozenset)
                or not entry.preset_ids <= available
            ):
                raise CatalogError(
                    "entry preset_ids must be a subset of catalog presets."
                )
