"""Test adapter for the former word-catalog research test API."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from muteinous.core.filtering.effective import resolve
from muteinous.core.filtering.matching import Matcher
from muteinous.core.filtering.settings import (
    ContentSettings,
    GlobalSettings,
    Preference,
)
from muteinous.core.filtering.word_catalog import (
    Profile,
    WordCatalog,
    parse_word_catalog,
)

REGIONS = frozenset({"us", "ca", "uk-ie", "au-nz", "za"})
PROVENANCE = (
    Path(__file__).parents[4] / "benchmarks/word_catalog/project_data/provenance.json"
)


def load_project_catalog(path: Path) -> WordCatalog:
    return parse_word_catalog(path.read_bytes())


def effective_regions(
    catalog: WordCatalog,
    regions: frozenset[str],
    replacement: frozenset[str] | None,
) -> frozenset[str]:
    config = resolve(
        catalog.as_catalog(),
        GlobalSettings(regions=regions),
        ContentSettings(regions=replacement),
    )
    return frozenset(config.region_ids)


@dataclass(frozen=True, slots=True)
class ShippedMatch:
    entry_id: str
    variant_id: str
    start: int
    end: int
    target_start: int
    target_end: int
    contextual: bool
    conflict: bool
    equivalent_identities: tuple[tuple[str, str], ...]
    profiles: tuple[Profile, ...]


class ResearchMatcher:
    def __init__(
        self,
        catalog: WordCatalog,
        regions: frozenset[str],
        preset: str | None,
        global_prefs: dict[str, bool] | None = None,
        content_prefs: dict[str, bool] | None = None,
    ) -> None:
        global_preferences = {
            entry_id: Preference.ENABLE if enabled else Preference.DISABLE
            for entry_id, enabled in (global_prefs or {}).items()
        }
        content_preferences = {
            entry_id: Preference.ENABLE if enabled else Preference.DISABLE
            for entry_id, enabled in (content_prefs or {}).items()
        }
        global_settings = GlobalSettings(
            preset_id=preset or "none",
            regions=regions,
            entry_preferences=global_preferences,
        )
        content = (
            ContentSettings(entry_preferences=content_preferences)
            if content_prefs is not None
            else None
        )
        self.catalog = catalog
        self.matcher = Matcher(
            catalog, resolve(catalog.as_catalog(), global_settings, content)
        )

    def find(self, text: str) -> list[ShippedMatch]:
        results = []
        for match in self.matcher.find(text):
            results.append(
                ShippedMatch(
                    match.entry_id,
                    match.variant_id,
                    match.evidence_start,
                    match.evidence_end,
                    match.target_start,
                    match.target_end,
                    match.contextual,
                    match.conflict,
                    match.identities,
                    match.profiles,
                )
            )
        return results
