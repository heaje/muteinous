from __future__ import annotations

import math
import struct
from dataclasses import replace

import pytest

from muteinous.core.audio.pcm import PCMFormat, censor_blocks
from muteinous.core.filtering.catalog import (
    BUILTIN_PRESET_IDS,
    CUSTOM_ID_PREFIX,
    Catalog,
    CatalogEntry,
    CatalogError,
)
from muteinous.core.filtering.effective import resolve
from muteinous.core.filtering.settings import (
    AudioOverrides,
    AudioSettings,
    AudioStyle,
    ConfigurationError,
    ContentSettings,
    CustomEntry,
    GlobalSettings,
    Preference,
    TextOverrides,
    TextSettings,
    TextStyle,
)


def catalog(
    entries: tuple[CatalogEntry, ...] = (
        CatalogEntry("entry.alpha", frozenset({"light"})),
        CatalogEntry("entry.beta", frozenset({"strict"})),
    ),
) -> Catalog:
    return Catalog("test.catalog", "1", BUILTIN_PRESET_IDS, entries)


def test_catalog_rejects_invalid_contract_values() -> None:
    with pytest.raises(CatalogError):
        catalog(
            (
                CatalogEntry("entry.alpha", frozenset({"light"})),
                CatalogEntry("entry.alpha", frozenset()),
            )
        )
    with pytest.raises(CatalogError):
        catalog((CatalogEntry("entry.alpha", frozenset({"unknown"})),))
    with pytest.raises(CatalogError):
        Catalog("test.catalog", "1", ("light", "moderate"), ())
    with pytest.raises(CatalogError):
        Catalog("Bad", "1", BUILTIN_PRESET_IDS, ())
    with pytest.raises(CatalogError):
        catalog((CatalogEntry(f"{CUSTOM_ID_PREFIX}term", frozenset()),))
    with pytest.raises(CatalogError):
        Catalog("test.catalog", "", BUILTIN_PRESET_IDS, ())


def test_preset_membership_override_and_unknown_preset() -> None:
    data = catalog()
    assert resolve(data, GlobalSettings(preset_id="light")).enabled_entry_ids == (
        "entry.alpha",
    )
    assert resolve(
        data, GlobalSettings(preset_id="light"), ContentSettings(preset_id="strict")
    ).enabled_entry_ids == ("entry.beta",)
    with pytest.raises(ConfigurationError):
        resolve(data, GlobalSettings(preset_id="unknown"))


def test_entry_preference_precedence_and_unrelated_global_propagation() -> None:
    data = catalog()
    baseline = GlobalSettings(preset_id="light")
    content = ContentSettings(
        entry_preferences={
            "entry.alpha": Preference.DISABLE,
            "entry.beta": Preference.INHERIT,
        }
    )
    assert resolve(data, baseline, content).enabled_entry_ids == ()
    # Global explicit choice overrides preset membership; content wins thereafter.
    global_change = replace(
        baseline,
        entry_preferences={"entry.beta": Preference.ENABLE},
    )
    resolved = resolve(data, global_change, content)
    assert resolved.enabled_entry_ids == ("entry.beta",)
    assert resolve(data, global_change).enabled_entry_ids == (
        "entry.alpha",
        "entry.beta",
    )
    pinned_content = ContentSettings(
        entry_preferences={"entry.beta": Preference.DISABLE}
    )
    assert resolve(data, global_change, pinned_content).enabled_entry_ids == (
        "entry.alpha",
    )
    assert (
        resolve(
            data,
            replace(baseline, entry_preferences={"entry.alpha": Preference.DISABLE}),
        ).enabled_entry_ids
        == ()
    )


def test_custom_entries_and_unknown_preferences() -> None:
    data = catalog()
    entry = CustomEntry("custom.example", "example-term")
    settings = GlobalSettings(
        custom_entries=(entry,),
        entry_preferences={"entry.retired": Preference.ENABLE},
    )
    assert resolve(data, settings).custom_entries == (entry,)
    assert (
        resolve(
            data,
            replace(settings, entry_preferences={"custom.example": Preference.DISABLE}),
        ).custom_entries
        == ()
    )
    assert (
        resolve(
            data,
            settings,
            ContentSettings(entry_preferences={"custom.example": Preference.DISABLE}),
        ).custom_entries
        == ()
    )
    assert ContentSettings().is_empty


def test_per_field_audio_and_text_inheritance_and_independent_enablement() -> None:
    assert GlobalSettings().audio_enabled and GlobalSettings().text_enabled
    inherited = ContentSettings(audio=AudioOverrides(before_ms=20))
    global_settings = GlobalSettings(audio=AudioSettings(after_ms=100))
    resolved = resolve(catalog(), global_settings, inherited)
    assert (resolved.audio.before_ms, resolved.audio.after_ms) == (20, 100)
    resolved = resolve(
        catalog(),
        replace(global_settings, audio=AudioSettings(after_ms=200)),
        inherited,
    )
    assert (resolved.audio.before_ms, resolved.audio.after_ms) == (20, 200)
    text_content = ContentSettings(text=TextOverrides(style=TextStyle.ASTERISKS))
    assert (
        resolve(
            catalog(), replace(GlobalSettings(), text=TextSettings()), text_content
        ).text.style
        is TextStyle.ASTERISKS
    )
    modality = resolve(
        catalog(),
        GlobalSettings(audio_enabled=False, text_enabled=True),
        ContentSettings(audio_enabled=True),
    )
    assert modality.audio_enabled and modality.text_enabled
    assert resolve(
        catalog(), GlobalSettings(), ContentSettings(text_enabled=False)
    ).audio_enabled
    assert not resolve(
        catalog(), GlobalSettings(), ContentSettings(text_enabled=False)
    ).text_enabled


def test_defaults_and_pcm_editor_integration() -> None:
    settings = resolve(catalog(), GlobalSettings())
    assert settings.preset_id == "strict"
    assert settings.audio == AudioSettings(80, 80, 8, "cosine", AudioStyle.SILENCE)
    assert settings.text == TextSettings(TextStyle.ASTERISKS)

    info = PCMFormat(rate=100, channels=1, representation="f32", frames=100)
    source = struct.pack("<100f", *([1.0] * 100))
    edited = b"".join(
        censor_blocks(
            info,
            [source],
            [(0.3, 0.5)],
            before=settings.audio.before_seconds,
            after=settings.audio.after_seconds,
            fade=settings.audio.fade_seconds,
            curve=settings.audio.curve,  # type: ignore[arg-type]
        )
    )
    samples = struct.unpack("<100f", edited)
    assert samples[30:50] == (0.0,) * 20
    assert samples[20] == 1.0 and samples[60] == 1.0


@pytest.mark.parametrize(
    "kwargs",
    [
        {"before_ms": -1},
        {"before_ms": True},
        {"before_ms": 1.0},
        {"before_ms": 1001},
        {"after_ms": math.nan},
        {"after_ms": None},
        {"fade_ms": math.inf},
        {"fade_ms": 501},
        {"fade_ms": "8"},
        {"curve": "unknown"},
        {"style": AudioStyle.BEEP},
        {"style": AudioStyle.REVERSED},
    ],
)
def test_invalid_audio_settings_rejected(kwargs: dict[str, object]) -> None:
    with pytest.raises(ConfigurationError):
        AudioSettings(**kwargs)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    "style",
    [TextStyle.FIRST_LETTER_VISIBLE, TextStyle.GRAWLIX],
)
def test_unqualified_text_styles_rejected(style: TextStyle) -> None:
    with pytest.raises(ConfigurationError):
        TextSettings(style)


@pytest.mark.parametrize(
    "text",
    ["", " padded ", "bad\ntext", "x" * 129],
)
def test_invalid_custom_entry_text_rejected(text: str) -> None:
    with pytest.raises(ConfigurationError):
        CustomEntry("custom.example", text)


def test_invalid_ids_custom_entries_and_replace_are_rejected() -> None:
    for entry_id in ("Bad", "entry space"):
        with pytest.raises(ConfigurationError):
            GlobalSettings(entry_preferences={entry_id: Preference.ENABLE})
    with pytest.raises(ConfigurationError):
        CustomEntry("entry.alpha", "example-term")
    entry = CustomEntry("custom.example", "example-term")
    with pytest.raises(ConfigurationError):
        GlobalSettings(custom_entries=(entry, entry))
    with pytest.raises(ConfigurationError):
        replace(GlobalSettings(), audio=AudioSettings(before_ms=1001))
    with pytest.raises(ConfigurationError):
        replace(AudioSettings(), after_ms=True)
    with pytest.raises(ConfigurationError):
        replace(ContentSettings(), audio=AudioOverrides(fade_ms=501))


def test_fingerprints_are_effective_value_based_and_dimension_specific() -> None:
    data = catalog()
    default = resolve(data, GlobalSettings())
    same_values = resolve(
        data,
        GlobalSettings(),
        ContentSettings(audio=AudioOverrides(before_ms=80)),
    )
    assert default.fingerprint == same_values.fingerprint
    assert default.fingerprint == resolve(data, GlobalSettings()).fingerprint
    audio_change = resolve(
        data, GlobalSettings(), ContentSettings(audio=AudioOverrides(before_ms=81))
    )
    assert audio_change.audio_fingerprint != default.audio_fingerprint
    assert audio_change.text_fingerprint == default.text_fingerprint
    assert audio_change.policy_fingerprint == default.policy_fingerprint
    text_change = resolve(data, GlobalSettings(), ContentSettings(text_enabled=False))
    assert text_change.text_fingerprint != default.text_fingerprint
    assert text_change.audio_fingerprint == default.audio_fingerprint
    assert text_change.policy_fingerprint == default.policy_fingerprint
    policy_change = resolve(data, GlobalSettings(), ContentSettings(preset_id="light"))
    assert policy_change.policy_fingerprint != default.policy_fingerprint
    assert policy_change.audio_fingerprint == default.audio_fingerprint
    assert policy_change.text_fingerprint == default.text_fingerprint
    assert (
        resolve(data, GlobalSettings(audio_enabled=False)).policy_fingerprint
        == default.policy_fingerprint
    )


def test_policy_identity_changes_only_policy_and_combined_fingerprints() -> None:
    data = catalog()
    default = resolve(data, GlobalSettings())
    custom_entry = CustomEntry("custom.example", "example-term")
    cases = (
        resolve(
            Catalog(data.catalog_id, "2", data.preset_ids, data.entries),
            GlobalSettings(),
        ),
        resolve(
            data,
            GlobalSettings(entry_preferences={"entry.beta": Preference.DISABLE}),
        ),
        resolve(
            data,
            GlobalSettings(custom_entries=(replace(custom_entry, text="other-term"),)),
        ),
    )

    for changed in cases:
        assert changed.policy_fingerprint != default.policy_fingerprint
        assert changed.fingerprint != default.fingerprint
        assert changed.audio_fingerprint == default.audio_fingerprint
        assert changed.text_fingerprint == default.text_fingerprint


def test_resolve_does_not_mutate_inputs() -> None:
    source_preferences = {"entry.alpha": Preference.DISABLE}
    settings = GlobalSettings(entry_preferences=source_preferences)
    before = dict(settings.entry_preferences)
    resolve(catalog(), settings, ContentSettings())
    assert dict(settings.entry_preferences) == before
    source_preferences["entry.beta"] = Preference.ENABLE
    assert dict(settings.entry_preferences) == before
    assert hash(settings) == hash(GlobalSettings(entry_preferences=before))
