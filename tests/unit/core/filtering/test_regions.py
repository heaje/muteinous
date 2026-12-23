"""Regional selection, preset union and individual-only resolution contracts."""

from __future__ import annotations

from dataclasses import replace

import pytest

from muteinous.core.filtering.catalog import (
    BUILTIN_PRESET_IDS,
    NO_PRESET_ID,
    Catalog,
    CatalogEntry,
    CatalogError,
    RegionalMembership,
)
from muteinous.core.filtering.effective import EffectiveConfiguration, resolve
from muteinous.core.filtering.regions import REGION_IDS, initial_region_ids
from muteinous.core.filtering.settings import (
    ConfigurationError,
    ContentSettings,
    CustomEntry,
    GlobalSettings,
    Preference,
)


def _member(region_id: str, *presets: str) -> RegionalMembership:
    return RegionalMembership(region_id, frozenset(presets))


def _catalog() -> Catalog:
    return Catalog(
        "test.catalog",
        "1",
        BUILTIN_PRESET_IDS,
        (
            CatalogEntry("entry.core", frozenset({"strict"})),
            CatalogEntry(
                "entry.shared",
                frozenset(),
                (_member("us", "strict"), _member("za", "light", "strict")),
            ),
            CatalogEntry("entry.ca", frozenset(), (_member("ca", "strict"),)),
            # A region adds membership; it never removes the core one.
            CatalogEntry(
                "entry.widened", frozenset({"strict"}), (_member("us", "light"),)
            ),
            CatalogEntry("entry.solo", frozenset()),
        ),
    )


def _global(*regions: str, preset_id: str = "strict") -> GlobalSettings:
    return GlobalSettings(preset_id=preset_id, regions=frozenset(regions))


def _resolve(
    global_settings: GlobalSettings, content: ContentSettings | None = None
) -> EffectiveConfiguration:
    return resolve(_catalog(), global_settings, content)


def test_effective_membership_is_the_union_of_core_and_selected_regions() -> None:
    assert _resolve(_global()).enabled_entry_ids == ("entry.core", "entry.widened")
    assert _resolve(_global("us", "ca", "za")).enabled_entry_ids == (
        "entry.ca",
        "entry.core",
        "entry.shared",
        "entry.widened",
    )
    assert _resolve(_global("za", preset_id="light")).enabled_entry_ids == (
        "entry.shared",
    )
    assert _resolve(_global("us", preset_id="light")).enabled_entry_ids == (
        "entry.widened",
    )


def test_content_inherits_or_replaces_the_whole_region_set() -> None:
    global_settings = _global("us")

    inherited = _resolve(global_settings, ContentSettings(audio_enabled=False))
    assert inherited.region_ids == ("us",)

    replaced = _resolve(global_settings, ContentSettings(regions=frozenset({"ca"})))
    assert replaced.region_ids == ("ca",)
    assert replaced.enabled_entry_ids == ("entry.ca", "entry.core", "entry.widened")

    core_only = _resolve(global_settings, ContentSettings(regions=frozenset()))
    assert core_only.region_ids == ()
    assert core_only.enabled_entry_ids == ("entry.core", "entry.widened")


def test_explicit_preferences_override_presets_and_regions() -> None:
    global_settings = replace(
        _global("us"),
        entry_preferences={
            "entry.ca": Preference.ENABLE,
            "entry.shared": Preference.DISABLE,
            "entry.core": Preference.DISABLE,
        },
    )
    resolved = _resolve(global_settings)
    assert resolved.enabled_entry_ids == ("entry.ca", "entry.widened")

    # Content preferences still win over global ones, whatever its regions.
    content = ContentSettings(
        regions=frozenset(),
        entry_preferences={
            "entry.ca": Preference.DISABLE,
            "entry.shared": Preference.ENABLE,
        },
    )
    assert _resolve(global_settings, content).enabled_entry_ids == (
        "entry.shared",
        "entry.widened",
    )


def test_no_preset_selects_only_individual_entries() -> None:
    custom = CustomEntry("custom.example", "example-term")
    global_settings = replace(
        _global("us", "ca", preset_id=NO_PRESET_ID), custom_entries=(custom,)
    )
    baseline = _resolve(global_settings)
    assert baseline.enabled_entry_ids == ()
    assert baseline.custom_entries == (custom,)

    chosen = _resolve(
        global_settings,
        ContentSettings(entry_preferences={"entry.solo": Preference.ENABLE}),
    )
    assert chosen.enabled_entry_ids == ("entry.solo",)
    assert chosen.explicitly_enabled_entry_ids == ("entry.solo",)

    # Content can also choose no preset while the global set keeps one.
    assert (
        _resolve(_global("us"), ContentSettings(preset_id=NO_PRESET_ID))
    ).enabled_entry_ids == ()


def test_unknown_region_ids_are_kept_but_inert() -> None:
    settings = _global("us", "retired-region")
    assert settings.regions == {"us", "retired-region"}
    resolved = _resolve(settings)
    assert resolved.region_ids == ("us",)
    assert resolved.fingerprint == _resolve(_global("us")).fingerprint

    # A content set of only unknown IDs is still a replacement: core only.
    content = ContentSettings(regions=frozenset({"retired-region"}))
    assert _resolve(_global("us"), content).region_ids == ()


@pytest.mark.parametrize("regions", [{"Bad Region"}, "us", ["us"], {1}])
def test_invalid_region_selections_are_rejected(regions: object) -> None:
    with pytest.raises(ConfigurationError):
        GlobalSettings(regions=regions)  # type: ignore[arg-type]
    with pytest.raises(ConfigurationError):
        ContentSettings(regions=regions)  # type: ignore[arg-type]


def test_effective_regions_are_part_of_filtering_input_identity() -> None:
    us = _resolve(_global("us"))
    # No entry differs between these selections, but the filtering input does.
    widened = _resolve(_global("us", "uk-ie"))
    assert widened.enabled_entry_ids == us.enabled_entry_ids
    assert widened.policy_fingerprint != us.policy_fingerprint
    assert widened.fingerprint != us.fingerprint
    assert widened.audio_fingerprint == us.audio_fingerprint
    assert widened.text_fingerprint == us.text_fingerprint

    same = _resolve(_global("za"), ContentSettings(regions=frozenset({"us"})))
    assert same == us
    assert same.fingerprint == us.fingerprint


def test_catalog_identity_and_explicit_enablement_change_the_policy_identity() -> None:
    data = _catalog()
    settings = _global("us")
    baseline = resolve(data, settings)
    for changed in (
        replace(data, catalog_id="other.catalog"),
        replace(data, version="2"),
    ):
        assert resolve(changed, settings).policy_fingerprint != (
            baseline.policy_fingerprint
        )

    explicit = resolve(
        data,
        replace(settings, entry_preferences={"entry.core": Preference.ENABLE}),
    )
    assert explicit.enabled_entry_ids == baseline.enabled_entry_ids
    assert explicit.policy_fingerprint != baseline.policy_fingerprint


@pytest.mark.parametrize(
    "regional",
    [
        (_member("mars", "strict"),),
        (_member("us", "strict"), _member("us", "light")),
        (_member("us", "unknown"),),
    ],
)
def test_catalog_rejects_invalid_regional_membership(
    regional: tuple[RegionalMembership, ...],
) -> None:
    entry = CatalogEntry("entry.alpha", frozenset(), regional)
    with pytest.raises(CatalogError):
        Catalog("test.catalog", "1", BUILTIN_PRESET_IDS, (entry,))


def test_catalog_cannot_define_the_reserved_no_preset_id() -> None:
    with pytest.raises(CatalogError):
        Catalog("test.catalog", "1", (*BUILTIN_PRESET_IDS, NO_PRESET_ID), ())


@pytest.mark.parametrize(
    ("country_code", "region_id"),
    [
        ("US", "us"),
        ("CA", "ca"),
        ("GB", "uk-ie"),
        ("IE", "uk-ie"),
        ("AU", "au-nz"),
        ("NZ", "au-nz"),
        ("ZA", "za"),
        ("FR", "us"),
        ("001", "us"),
        (None, "us"),
    ],
)
def test_first_setup_region_for_country(
    country_code: str | None, region_id: str
) -> None:
    assert initial_region_ids(country_code) == {region_id}
    assert region_id in REGION_IDS
