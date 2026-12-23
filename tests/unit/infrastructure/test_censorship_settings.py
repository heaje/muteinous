"""Durable censorship configuration contracts."""

from __future__ import annotations

import json
import os
from dataclasses import replace
from pathlib import Path
from typing import Any, Callable

import pytest

from muteinous.core.filtering.settings import (
    AudioOverrides,
    AudioSettings,
    ContentSettings,
    CustomEntry,
    GlobalSettings,
    Preference,
)
from muteinous.infrastructure.persistence import censorship_settings as persistence
from muteinous.infrastructure.persistence.censorship_settings import (
    CensorshipSettingsError,
    UserConfiguration,
    clear_content_settings,
    load_configuration,
    save_configuration,
    set_content_settings,
    set_global_settings,
)


def _rich_configuration() -> UserConfiguration:
    return UserConfiguration(
        global_settings=GlobalSettings(
            preset_id="moderate",
            audio_enabled=False,
            audio=AudioSettings(before_ms=35, after_ms=46, fade_ms=12),
            entry_preferences={
                "entry.alpha": Preference.DISABLE,
                "retired.entry": Preference.ENABLE,
            },
            custom_entries=(CustomEntry("custom.one", "example-term"),),
            regions=frozenset({"za", "ca", "us"}),
        ),
        content={
            "content-a": ContentSettings(
                audio=AudioOverrides(after_ms=120),
                entry_preferences={"entry.alpha": Preference.ENABLE},
            ),
            "content-b": ContentSettings(preset_id="light"),
        },
    )


@pytest.mark.portable
def test_first_setup_persists_the_os_region_and_keeps_it(tmp_path: Path) -> None:
    first = load_configuration(tmp_path, detect_country=lambda: "NZ")
    assert first == UserConfiguration(GlobalSettings(regions=frozenset({"au-nz"})))
    stored = (tmp_path / persistence.SETTINGS_FILENAME).read_bytes()

    later = load_configuration(tmp_path, detect_country=lambda: "CA")

    assert later == first
    assert (tmp_path / persistence.SETTINGS_FILENAME).read_bytes() == stored


@pytest.mark.portable
@pytest.mark.parametrize("country_code", ["FR", None])
def test_first_setup_falls_back_to_us(tmp_path: Path, country_code: str | None) -> None:
    loaded = load_configuration(tmp_path, detect_country=lambda: country_code)
    assert loaded.global_settings.regions == {"us"}


@pytest.mark.portable
def test_region_selections_round_trip_including_empty_and_unknown(
    tmp_path: Path,
) -> None:
    expected = UserConfiguration(
        GlobalSettings(regions=frozenset({"za", "retired-region", "ca"})),
        {
            "content-core": ContentSettings(regions=frozenset()),
            "content-own": ContentSettings(regions=frozenset({"uk-ie", "au-nz"})),
        },
    )
    save_configuration(tmp_path, expected)

    assert load_configuration(tmp_path, detect_country=lambda: "US") == expected
    raw = json.loads((tmp_path / persistence.SETTINGS_FILENAME).read_text("utf-8"))
    assert raw["global"]["regions"] == ["ca", "retired-region", "za"]
    assert raw["content"] == {
        "content-core": {"regions": []},
        "content-own": {"regions": ["au-nz", "uk-ie"]},
    }


def _schema_1_json() -> dict[str, Any]:
    value = _valid_json()
    value["schema_version"] = 1
    del value["global"]["regions"]
    return value


@pytest.mark.portable
def test_schema_1_migrates_without_losing_preferences(tmp_path: Path) -> None:
    raw = _schema_1_json()
    raw["global"].update(
        preset_id="moderate",
        audio_enabled=False,
        entry_preferences={"entry.alpha": "disable", "retired.entry": "enable"},
        custom_entries=[{"entry_id": "custom.one", "text": "example-term"}],
    )
    raw["global"]["audio"].update(before_ms=35, after_ms=46, fade_ms=12)
    raw["content"] = {
        "content-a": {
            "audio": {"after_ms": 120},
            "entry_preferences": {"entry.alpha": "enable"},
        },
        "content-b": {"preset_id": "light", "text_enabled": False},
    }
    path = tmp_path / persistence.SETTINGS_FILENAME
    path.write_text(json.dumps(raw), "utf-8")

    migrated = load_configuration(tmp_path, detect_country=lambda: "IE")

    settings = migrated.global_settings
    assert settings.regions == {"uk-ie"}
    assert settings.preset_id == "moderate" and not settings.audio_enabled
    assert settings.audio == AudioSettings(before_ms=35, after_ms=46, fade_ms=12)
    assert settings.entry_preferences == {
        "entry.alpha": Preference.DISABLE,
        "retired.entry": Preference.ENABLE,
    }
    assert settings.custom_entries == (CustomEntry("custom.one", "example-term"),)
    assert migrated.content == {
        "content-a": ContentSettings(
            audio=AudioOverrides(after_ms=120),
            entry_preferences={"entry.alpha": Preference.ENABLE},
        ),
        "content-b": ContentSettings(preset_id="light", text_enabled=False),
    }
    # The migration is stored, so a later OS change has no effect.
    assert json.loads(path.read_text("utf-8"))["schema_version"] == 2
    assert load_configuration(tmp_path, detect_country=lambda: "ZA") == migrated


@pytest.mark.portable
@pytest.mark.parametrize(
    "mutator",
    [
        lambda raw: raw["global"].update(regions=["us"]),
        lambda raw: raw["content"].update({"content-a": {"regions": []}}),
        lambda raw: raw["global"].update(audio_enabled=1),
    ],
)
def test_invalid_schema_1_is_refused_without_migration(
    tmp_path: Path, mutator: Callable[[dict[str, Any]], None]
) -> None:
    raw = _schema_1_json()
    mutator(raw)
    path = tmp_path / persistence.SETTINGS_FILENAME
    payload = json.dumps(raw).encode()
    path.write_bytes(payload)

    with pytest.raises(CensorshipSettingsError):
        load_configuration(tmp_path)

    assert path.read_bytes() == payload


@pytest.mark.portable
def test_stat_permission_error_is_wrapped(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail_stat(self: Path, *args: object, **kwargs: object) -> os.stat_result:
        raise PermissionError("access denied")

    monkeypatch.setattr(Path, "stat", fail_stat)

    with pytest.raises(
        CensorshipSettingsError, match="Cannot read censorship settings"
    ):
        load_configuration(tmp_path)


@pytest.mark.portable
def test_rich_configuration_round_trips_through_fresh_load(tmp_path: Path) -> None:
    expected = _rich_configuration()
    save_configuration(tmp_path, expected)

    restarted = load_configuration(tmp_path)

    assert restarted == expected
    assert restarted.content["content-a"].audio == AudioOverrides(after_ms=120)
    raw = json.loads((tmp_path / persistence.SETTINGS_FILENAME).read_text("utf-8"))
    assert raw["content"]["content-a"] == {
        "audio": {"after_ms": 120},
        "entry_preferences": {"entry.alpha": "enable"},
    }
    assert raw["content"]["content-b"] == {"preset_id": "light"}


@pytest.mark.portable
def test_empty_content_is_normalized_away_and_not_persisted(tmp_path: Path) -> None:
    config = UserConfiguration(content={"content-a": ContentSettings()})
    assert not config.content
    save_configuration(tmp_path, config)
    raw = json.loads((tmp_path / persistence.SETTINGS_FILENAME).read_text("utf-8"))
    assert raw["content"] == {}


@pytest.mark.portable
def test_set_empty_and_clear_remove_content_records(tmp_path: Path) -> None:
    set_content_settings(tmp_path, "content-a", ContentSettings(preset_id="light"))
    assert not set_content_settings(tmp_path, "content-a", ContentSettings()).content
    set_content_settings(tmp_path, "content-a", ContentSettings(preset_id="light"))
    assert not clear_content_settings(tmp_path, "content-a").content


@pytest.mark.portable
def test_retired_entry_preferences_round_trip_untouched(tmp_path: Path) -> None:
    settings = GlobalSettings(entry_preferences={"retired.entry": Preference.DISABLE})
    save_configuration(tmp_path, UserConfiguration(settings))
    assert load_configuration(tmp_path).global_settings.entry_preferences == {
        "retired.entry": Preference.DISABLE
    }


@pytest.mark.portable
def test_equal_configurations_have_deterministic_bytes(tmp_path: Path) -> None:
    first = tmp_path / "first"
    second = tmp_path / "second"
    configuration = _rich_configuration()
    save_configuration(first, configuration)
    save_configuration(second, configuration)
    assert (first / persistence.SETTINGS_FILENAME).read_bytes() == (
        second / persistence.SETTINGS_FILENAME
    ).read_bytes()


@pytest.mark.portable
def test_setting_one_scope_preserves_the_other(tmp_path: Path) -> None:
    initial = _rich_configuration()
    save_configuration(tmp_path, initial)
    changed_global = set_global_settings(
        tmp_path, replace(initial.global_settings, preset_id="strict")
    )
    assert changed_global.content == initial.content
    changed_content = set_content_settings(
        tmp_path, "content-c", ContentSettings(text_enabled=False)
    )
    assert changed_content.global_settings == changed_global.global_settings
    assert changed_content.content["content-a"] == initial.content["content-a"]


def _valid_json() -> dict[str, Any]:
    return {
        "schema_version": 2,
        "global": {
            "preset_id": "strict",
            "audio_enabled": True,
            "text_enabled": True,
            "audio": {
                "before_ms": 80,
                "after_ms": 80,
                "fade_ms": 8,
                "curve": "cosine",
                "style": "silence",
            },
            "text": {"style": "asterisks"},
            "entry_preferences": {},
            "custom_entries": [],
            "regions": ["us"],
        },
        "content": {},
    }


@pytest.mark.portable
@pytest.mark.parametrize(
    "payload",
    [
        b"{broken",
        b"\xff",
        b"[]",
        b'{"schema_version":0}',
        b'{"schema_version":3}',
        b'{"schema_version":true}',
        b'{"schema_version":"1"}',
        b'{"global":{},"content":{}}',
    ],
)
def test_invalid_json_and_schema_refused_without_modification(
    tmp_path: Path, payload: bytes
) -> None:
    path = tmp_path / persistence.SETTINGS_FILENAME
    path.write_bytes(payload)
    with pytest.raises(CensorshipSettingsError):
        load_configuration(tmp_path)
    assert path.read_bytes() == payload


def _mutated_payload(mutator: Callable[[dict[str, Any]], Any]) -> bytes:
    value = _valid_json()
    mutator(value)
    return json.dumps(value).encode("utf-8")


@pytest.mark.portable
@pytest.mark.parametrize(
    "version_change",
    [
        lambda raw: raw.update(schema_version=0),
        lambda raw: raw.update(schema_version=3),
        lambda raw: raw.update(schema_version=True),
        lambda raw: raw.update(schema_version="1"),
        lambda raw: raw.pop("schema_version"),
    ],
)
def test_schema_version_refused_without_modification(
    tmp_path: Path, version_change: Callable[[dict[str, Any]], Any]
) -> None:
    payload = _mutated_payload(version_change)
    path = tmp_path / persistence.SETTINGS_FILENAME
    path.write_bytes(payload)

    with pytest.raises(CensorshipSettingsError):
        load_configuration(tmp_path)

    assert path.read_bytes() == payload


@pytest.mark.portable
@pytest.mark.parametrize("operation", ["global", "content", "clear"])
@pytest.mark.parametrize(
    "invalid_payload",
    [
        b"{broken",
        _mutated_payload(lambda raw: raw.update(schema_version=3)),
    ],
)
def test_setters_refuse_invalid_existing_file_without_modification(
    tmp_path: Path, operation: str, invalid_payload: bytes
) -> None:
    path = tmp_path / persistence.SETTINGS_FILENAME
    path.write_bytes(invalid_payload)

    with pytest.raises(CensorshipSettingsError):
        if operation == "global":
            set_global_settings(tmp_path, GlobalSettings(preset_id="light"))
        elif operation == "content":
            set_content_settings(
                tmp_path, "content-a", ContentSettings(preset_id="light")
            )
        else:
            clear_content_settings(tmp_path, "content-a")

    assert path.read_bytes() == invalid_payload


@pytest.mark.portable
@pytest.mark.parametrize(
    "payload",
    [
        b'{"schema_version":' + b"9" * 5000 + b"}",
        b"[" * 100000 + b"]" * 100000,
    ],
)
def test_pathological_json_refused_as_settings_error(
    tmp_path: Path, payload: bytes
) -> None:
    path = tmp_path / persistence.SETTINGS_FILENAME
    path.write_bytes(payload)

    with pytest.raises(CensorshipSettingsError):
        load_configuration(tmp_path)


@pytest.mark.portable
@pytest.mark.parametrize(
    "mutator",
    [
        lambda raw: raw.update(extra=True),
        lambda raw: raw["global"].update(extra=True),
        lambda raw: raw["global"].update(audio_enabled=1),
        lambda raw: raw["global"]["audio"].update(before_ms=1001),
        lambda raw: raw["global"]["audio"].update(before_ms=1.5),
        lambda raw: raw["global"]["audio"].update(style="beep"),
        lambda raw: raw["global"]["audio"].update(curve="unknown"),
        lambda raw: raw["global"].update(entry_preferences={"Malformed ID": "enable"}),
        lambda raw: raw["content"].update({"bad\u0001id": {}}),
        lambda raw: raw["global"].pop("regions"),
        lambda raw: raw["global"].update(regions="us"),
        lambda raw: raw["global"].update(regions=["us", "us"]),
        lambda raw: raw["global"].update(regions=["Bad Region"]),
        lambda raw: raw["content"].update({"content-a": {"regions": None}}),
        lambda raw: raw["global"].update(
            custom_entries=[
                {"entry_id": "custom.one", "text": "example-term"},
                {"entry_id": "custom.one", "text": "private-term"},
            ]
        ),
    ],
)
def test_malformed_configuration_refused_without_modification(
    tmp_path: Path, mutator: Callable[[dict[str, Any]], None]
) -> None:
    payload = _mutated_payload(mutator)
    path = tmp_path / persistence.SETTINGS_FILENAME
    path.write_bytes(payload)
    with pytest.raises(CensorshipSettingsError):
        load_configuration(tmp_path)
    assert path.read_bytes() == payload


@pytest.mark.portable
def test_content_ids_must_be_nonempty_at_most_256_and_without_controls() -> None:
    for invalid in ("", "x" * 257, "bad\nid"):
        with pytest.raises(CensorshipSettingsError):
            UserConfiguration(content={invalid: ContentSettings(preset_id="light")})


@pytest.mark.portable
def test_refusal_messages_never_expose_custom_text(tmp_path: Path) -> None:
    raw = _valid_json()
    raw["global"]["custom_entries"] = [
        {"entry_id": "custom.one", "text": "private-example-term"}
    ]
    raw["global"]["audio"]["style"] = "beep"
    path = tmp_path / persistence.SETTINGS_FILENAME
    payload = json.dumps(raw).encode()
    path.write_bytes(payload)
    with pytest.raises(CensorshipSettingsError) as error:
        load_configuration(tmp_path)
    assert "private-example-term" not in str(error.value)
    assert path.read_bytes() == payload


@pytest.mark.portable
def test_failed_atomic_replace_preserves_previous_file_and_cleans_temp(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    save_configuration(tmp_path, UserConfiguration())
    path = tmp_path / persistence.SETTINGS_FILENAME
    original = path.read_bytes()

    def fail_replace(source: str, target: Path) -> None:
        raise OSError("replace failed")

    monkeypatch.setattr(os, "replace", fail_replace)
    with pytest.raises(CensorshipSettingsError):
        save_configuration(tmp_path, _rich_configuration())
    assert path.read_bytes() == original
    assert list(tmp_path.iterdir()) == [path]
