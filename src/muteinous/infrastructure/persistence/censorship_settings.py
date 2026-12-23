"""Durable user-authored censorship settings, separate from derived results."""

from __future__ import annotations

import json
import os
import tempfile
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from types import MappingProxyType
from typing import Mapping

from muteinous.core.filtering.regions import initial_region_ids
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
from muteinous.infrastructure.platform.region import detect_country_code

SETTINGS_FILENAME = "censorship-settings.json"
SCHEMA_VERSION = 2
# Schema 1 has no region selections; loading it migrates the file.
_PRE_REGION_SCHEMA_VERSION = 1


class CensorshipSettingsError(ValueError):
    """Censorship settings could not be safely read or written."""


def _content_id(value: object) -> str:
    if (
        not isinstance(value, str)
        or not value
        or len(value) > 256
        or any(unicodedata.category(character) == "Cc" for character in value)
    ):
        raise CensorshipSettingsError("Invalid content ID.")
    return value


@dataclass(frozen=True, slots=True)
class UserConfiguration:
    global_settings: GlobalSettings = field(default_factory=GlobalSettings)
    content: Mapping[str, ContentSettings] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not isinstance(self.global_settings, GlobalSettings):
            raise CensorshipSettingsError("Invalid global settings.")
        if not isinstance(self.content, Mapping):
            raise CensorshipSettingsError("Invalid content settings.")
        normalized: dict[str, ContentSettings] = {}
        try:
            for key, settings in self.content.items():
                content_id = _content_id(key)
                if not isinstance(settings, ContentSettings):
                    raise CensorshipSettingsError("Invalid content settings.")
                if not settings.is_empty:
                    normalized[content_id] = settings
        except (ConfigurationError, ValueError) as exc:
            if isinstance(exc, CensorshipSettingsError):
                raise
            raise CensorshipSettingsError("Invalid configuration.") from exc
        object.__setattr__(
            self, "content", MappingProxyType(dict(sorted(normalized.items())))
        )


def _object(
    value: object, keys: set[str], *, sparse: bool = False
) -> dict[str, object]:
    if not isinstance(value, dict):
        raise CensorshipSettingsError("Invalid settings structure.")
    if not (set(value) <= keys and (sparse or set(value) == keys)):
        raise CensorshipSettingsError("Invalid settings keys.")
    return value


def _str(value: object) -> str:
    if not isinstance(value, str):
        raise CensorshipSettingsError("Invalid settings value type.")
    return value


def _bool(value: object) -> bool:
    if not isinstance(value, bool):
        raise CensorshipSettingsError("Invalid settings value type.")
    return value


def _int(value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise CensorshipSettingsError("Invalid settings value type.")
    return value


def _enum(enum_type: type[AudioStyle] | type[TextStyle], value: object) -> object:
    try:
        return enum_type(_str(value))
    except ValueError as exc:
        raise CensorshipSettingsError("Invalid settings value.") from exc


def _preferences(value: object) -> dict[str, Preference]:
    if not isinstance(value, dict):
        raise CensorshipSettingsError("Invalid settings structure.")
    result: dict[str, Preference] = {}
    for entry_id, preference in value.items():
        if not isinstance(entry_id, str):
            raise CensorshipSettingsError("Invalid entry preference.")
        try:
            result[entry_id] = Preference(_str(preference))
        except ValueError as exc:
            raise CensorshipSettingsError("Invalid entry preference.") from exc
    return result


def _regions(value: object) -> frozenset[str]:
    if not isinstance(value, list):
        raise CensorshipSettingsError("Invalid regions.")
    regions = frozenset(_str(item) for item in value)
    if len(regions) != len(value):
        raise CensorshipSettingsError("Invalid regions.")
    return regions


def _decode_global(
    value: object, migrated_regions: frozenset[str] | None
) -> GlobalSettings:
    keys = {
        "preset_id",
        "audio_enabled",
        "text_enabled",
        "audio",
        "text",
        "entry_preferences",
        "custom_entries",
    }
    if migrated_regions is None:
        keys.add("regions")
    raw = _object(value, keys)
    audio = _object(
        raw["audio"], {"before_ms", "after_ms", "fade_ms", "curve", "style"}
    )
    text = _object(raw["text"], {"style"})
    entries = raw["custom_entries"]
    if not isinstance(entries, list):
        raise CensorshipSettingsError("Invalid custom entries.")
    custom: list[CustomEntry] = []
    for entry in entries:
        item = _object(entry, {"entry_id", "text"})
        custom.append(CustomEntry(_str(item["entry_id"]), _str(item["text"])))
    return GlobalSettings(
        preset_id=_str(raw["preset_id"]),
        audio_enabled=_bool(raw["audio_enabled"]),
        text_enabled=_bool(raw["text_enabled"]),
        audio=AudioSettings(
            before_ms=_int(audio["before_ms"]),
            after_ms=_int(audio["after_ms"]),
            fade_ms=_int(audio["fade_ms"]),
            curve=_str(audio["curve"]),
            style=_enum(AudioStyle, audio["style"]),  # type: ignore[arg-type]
        ),
        text=TextSettings(style=_enum(TextStyle, text["style"])),  # type: ignore[arg-type]
        entry_preferences=_preferences(raw["entry_preferences"]),
        custom_entries=tuple(custom),
        regions=_regions(raw["regions"])
        if migrated_regions is None
        else migrated_regions,
    )


def _decode_content(value: object, *, has_regions: bool) -> ContentSettings:
    keys = {
        "preset_id",
        "audio_enabled",
        "text_enabled",
        "audio",
        "text",
        "entry_preferences",
    }
    if has_regions:
        keys.add("regions")
    raw = _object(value, keys, sparse=True)
    audio_raw = _object(
        raw.get("audio", {}),
        {"before_ms", "after_ms", "fade_ms", "curve", "style"},
        sparse=True,
    )
    text_raw = _object(raw.get("text", {}), {"style"}, sparse=True)
    audio_types: dict[str, object] = {}
    for key in ("before_ms", "after_ms", "fade_ms"):
        if key in audio_raw:
            audio_types[key] = _int(audio_raw[key])
    if "curve" in audio_raw:
        audio_types["curve"] = _str(audio_raw["curve"])
    if "style" in audio_raw:
        audio_types["style"] = _enum(AudioStyle, audio_raw["style"])
    text_style = _enum(TextStyle, text_raw["style"]) if "style" in text_raw else None
    return ContentSettings(
        preset_id=_str(raw["preset_id"]) if "preset_id" in raw else None,
        audio_enabled=_bool(raw["audio_enabled"]) if "audio_enabled" in raw else None,
        text_enabled=_bool(raw["text_enabled"]) if "text_enabled" in raw else None,
        audio=AudioOverrides(**audio_types),  # type: ignore[arg-type]
        text=TextOverrides(style=text_style),  # type: ignore[arg-type]
        entry_preferences=_preferences(raw["entry_preferences"])
        if "entry_preferences" in raw
        else {},
        regions=_regions(raw["regions"]) if "regions" in raw else None,
    )


def _decode(
    path: Path, detect_country: Callable[[], str | None]
) -> tuple[UserConfiguration, bool]:
    """Return the configuration and whether it was migrated from schema 1."""
    try:
        raw: object = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError) as exc:
        raise CensorshipSettingsError("Cannot read censorship settings.") from exc
    try:
        top = _object(raw, {"schema_version", "global", "content"})
        version = top["schema_version"]
        if (
            isinstance(version, bool)
            or not isinstance(version, int)
            or version not in (_PRE_REGION_SCHEMA_VERSION, SCHEMA_VERSION)
        ):
            raise CensorshipSettingsError("Unknown censorship settings schema version.")
        if not isinstance(top["content"], dict):
            raise CensorshipSettingsError("Invalid content settings.")
        migrate = version == _PRE_REGION_SCHEMA_VERSION
        content = {
            _content_id(content_id): _decode_content(value, has_regions=not migrate)
            for content_id, value in top["content"].items()
        }
        regions = initial_region_ids(detect_country()) if migrate else None
        return UserConfiguration(
            _decode_global(top["global"], regions), content
        ), migrate
    except CensorshipSettingsError:
        raise
    except (ConfigurationError, ValueError, TypeError, KeyError) as exc:
        raise CensorshipSettingsError("Invalid censorship settings.") from exc


def _global_data(settings: GlobalSettings) -> dict[str, object]:
    return {
        "preset_id": settings.preset_id,
        "audio_enabled": settings.audio_enabled,
        "text_enabled": settings.text_enabled,
        "audio": {
            "before_ms": settings.audio.before_ms,
            "after_ms": settings.audio.after_ms,
            "fade_ms": settings.audio.fade_ms,
            "curve": settings.audio.curve,
            "style": settings.audio.style.value,
        },
        "text": {"style": settings.text.style.value},
        "entry_preferences": {
            key: value.value for key, value in settings.entry_preferences.items()
        },
        "custom_entries": [
            {"entry_id": entry.entry_id, "text": entry.text}
            for entry in settings.custom_entries
        ],
        "regions": sorted(settings.regions),
    }


def _content_data(settings: ContentSettings) -> dict[str, object]:
    result: dict[str, object] = {}
    for key in ("preset_id", "audio_enabled", "text_enabled"):
        value = getattr(settings, key)
        if value is not None:
            result[key] = value
    audio: dict[str, object] = {}
    for key in ("before_ms", "after_ms", "fade_ms", "curve", "style"):
        value = getattr(settings.audio, key)
        if value is not None:
            audio[key] = value.value if isinstance(value, AudioStyle) else value
    if audio:
        result["audio"] = audio
    if settings.text.style is not None:
        result["text"] = {"style": settings.text.style.value}
    preferences = {
        key: value.value for key, value in settings.entry_preferences.items()
    }
    if preferences:
        result["entry_preferences"] = preferences
    if settings.regions is not None:
        result["regions"] = sorted(settings.regions)
    return result


def _write(path: Path, configuration: UserConfiguration) -> None:
    try:
        data = {
            "schema_version": SCHEMA_VERSION,
            "global": _global_data(configuration.global_settings),
            "content": {
                key: _content_data(value)
                for key, value in configuration.content.items()
            },
        }
        serialized = json.dumps(data, sort_keys=True, ensure_ascii=True)
    except (TypeError, ValueError, AttributeError) as exc:
        raise CensorshipSettingsError("Cannot serialize censorship settings.") from exc
    temporary: str | None = None
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(
            "w", encoding="utf-8", dir=path.parent, delete=False
        ) as stream:
            temporary = stream.name
            stream.write(serialized)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    except OSError as exc:
        raise CensorshipSettingsError("Cannot write censorship settings.") from exc
    finally:
        if temporary is not None and os.path.exists(temporary):
            os.unlink(temporary)


def load_configuration(
    root: Path, *, detect_country: Callable[[], str | None] = detect_country_code
) -> UserConfiguration:
    """Load settings, persisting first-setup defaults or a schema migration.

    The OS region is read only when no region selection is stored yet. Because
    this can write, callers must provide one writer.
    """
    path = Path(root) / SETTINGS_FILENAME
    try:
        path.stat()
    except FileNotFoundError:
        configuration = UserConfiguration(
            GlobalSettings(regions=initial_region_ids(detect_country()))
        )
    except OSError as exc:
        raise CensorshipSettingsError("Cannot read censorship settings.") from exc
    else:
        configuration, migrated = _decode(path, detect_country)
        if not migrated:
            return configuration
    save_configuration(root, configuration)
    return configuration


def save_configuration(root: Path, configuration: UserConfiguration) -> None:
    """Save settings using atomic replacement; callers must provide one writer."""
    if not isinstance(configuration, UserConfiguration):
        raise CensorshipSettingsError("Invalid configuration.")
    _write(Path(root) / SETTINGS_FILENAME, configuration)


def set_global_settings(
    root: Path, global_settings: GlobalSettings
) -> UserConfiguration:
    """Replace global settings while preserving content records (single writer)."""
    current = load_configuration(root)
    updated = UserConfiguration(global_settings, current.content)
    save_configuration(root, updated)
    return updated


def set_content_settings(
    root: Path, content_id: str, content_settings: ContentSettings
) -> UserConfiguration:
    """Replace one content record; callers must provide one writer."""
    key = _content_id(content_id)
    if not isinstance(content_settings, ContentSettings):
        raise CensorshipSettingsError("Invalid content settings.")
    current = load_configuration(root)
    updated_content = dict(current.content)
    if content_settings.is_empty:
        updated_content.pop(key, None)
    else:
        updated_content[key] = content_settings
    updated = UserConfiguration(current.global_settings, updated_content)
    save_configuration(root, updated)
    return updated


def clear_content_settings(root: Path, content_id: str) -> UserConfiguration:
    """Remove one content record; callers must provide one writer."""
    key = _content_id(content_id)
    current = load_configuration(root)
    updated_content = dict(current.content)
    updated_content.pop(key, None)
    updated = UserConfiguration(current.global_settings, updated_content)
    save_configuration(root, updated)
    return updated
