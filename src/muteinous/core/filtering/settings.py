"""Validated immutable global and per-content censorship settings."""

from __future__ import annotations

import unicodedata
from collections.abc import Set as AbstractSet
from dataclasses import dataclass, field
from enum import Enum
from types import MappingProxyType
from typing import Mapping

from muteinous.core.filtering.catalog import CUSTOM_ID_PREFIX, is_valid_id
from muteinous.core.filtering.regions import DEFAULT_REGION_ID

MAX_MARGIN_MS = 1000  # Provisional pending M3.8 qualification.
MAX_FADE_MS = 500  # Provisional pending M3.8 qualification.
CURVES = ("linear", "cosine", "equal_power")
# Unqualified placeholders; #246 decides qualified values.
PROVISIONAL_BEEP_HZ = 1000.0
PROVISIONAL_BEEP_LEVEL = 0.25


class ConfigurationError(ValueError):
    """Configuration contains invalid user input or persisted data."""


class Preference(str, Enum):
    INHERIT = "inherit"
    ENABLE = "enable"
    DISABLE = "disable"


class AudioStyle(str, Enum):
    SILENCE = "silence"
    BEEP = "beep"
    REVERSED = "reversed"


class TextStyle(str, Enum):
    ASTERISKS = "asterisks"
    FIRST_LETTER_VISIBLE = "first_letter_visible"
    GRAWLIX = "grawlix"


SELECTABLE_AUDIO_STYLES = frozenset({AudioStyle.SILENCE})
SELECTABLE_TEXT_STYLES = frozenset({TextStyle.ASTERISKS})


def _milliseconds(value: object, maximum: int, name: str) -> int:
    if (
        isinstance(value, bool)
        or not isinstance(value, int)
        or not 0 <= value <= maximum
    ):
        raise ConfigurationError(f"{name} must be an integer from 0 to {maximum} ms.")
    return value


def _audio_style(value: object) -> AudioStyle:
    if not isinstance(value, AudioStyle):
        raise ConfigurationError("audio style must be an AudioStyle.")
    if value not in SELECTABLE_AUDIO_STYLES:
        raise ConfigurationError(f"Audio style {value.value!r} is not qualified yet.")
    return value


def _text_style(value: object) -> TextStyle:
    if not isinstance(value, TextStyle):
        raise ConfigurationError("text style must be a TextStyle.")
    if value not in SELECTABLE_TEXT_STYLES:
        raise ConfigurationError(f"Text style {value.value!r} is not qualified yet.")
    return value


def _curve(value: object) -> str:
    if not isinstance(value, str) or value not in CURVES:
        raise ConfigurationError("curve must be linear, cosine, or equal_power.")
    return value


def _enabled(value: object, name: str) -> bool:
    if not isinstance(value, bool):
        raise ConfigurationError(f"{name} must be a boolean.")
    return value


def _regions(value: object) -> frozenset[str]:
    # Unknown or retired IDs are kept; resolution ignores them.
    if not isinstance(value, AbstractSet) or not all(map(is_valid_id, value)):
        raise ConfigurationError("regions must be a set of valid identifiers.")
    return frozenset(value)


def _preferences(value: object, name: str) -> Mapping[str, Preference]:
    if not isinstance(value, Mapping):
        raise ConfigurationError(f"{name} must be a mapping.")
    normalized: dict[str, Preference] = {}
    for entry_id, preference in value.items():
        if not is_valid_id(entry_id):
            raise ConfigurationError(f"{name} contains an invalid entry ID.")
        if not isinstance(preference, Preference):
            raise ConfigurationError(f"{name} values must be Preference values.")
        if preference is not Preference.INHERIT:
            normalized[entry_id] = preference
    return MappingProxyType(dict(sorted(normalized.items())))


@dataclass(frozen=True, slots=True)
class AudioSettings:
    before_ms: int = 80
    after_ms: int = 80
    fade_ms: int = 8
    curve: str = "cosine"
    style: AudioStyle = AudioStyle.SILENCE

    def __post_init__(self) -> None:
        _milliseconds(self.before_ms, MAX_MARGIN_MS, "before_ms")
        _milliseconds(self.after_ms, MAX_MARGIN_MS, "after_ms")
        _milliseconds(self.fade_ms, MAX_FADE_MS, "fade_ms")
        _curve(self.curve)
        _audio_style(self.style)

    @property
    def before_seconds(self) -> float:
        return self.before_ms / 1000

    @property
    def after_seconds(self) -> float:
        return self.after_ms / 1000

    @property
    def fade_seconds(self) -> float:
        return self.fade_ms / 1000


@dataclass(frozen=True, slots=True)
class TextSettings:
    style: TextStyle = TextStyle.ASTERISKS

    def __post_init__(self) -> None:
        _text_style(self.style)


@dataclass(frozen=True, slots=True)
class AudioOverrides:
    before_ms: int | None = None
    after_ms: int | None = None
    fade_ms: int | None = None
    curve: str | None = None
    style: AudioStyle | None = None

    def __post_init__(self) -> None:
        for name, value, maximum in (
            ("before_ms", self.before_ms, MAX_MARGIN_MS),
            ("after_ms", self.after_ms, MAX_MARGIN_MS),
            ("fade_ms", self.fade_ms, MAX_FADE_MS),
        ):
            if value is not None:
                _milliseconds(value, maximum, name)
        if self.curve is not None:
            _curve(self.curve)
        if self.style is not None:
            _audio_style(self.style)


@dataclass(frozen=True, slots=True)
class TextOverrides:
    style: TextStyle | None = None

    def __post_init__(self) -> None:
        if self.style is not None:
            _text_style(self.style)


@dataclass(frozen=True, slots=True)
class CustomEntry:
    entry_id: str
    text: str

    def __post_init__(self) -> None:
        if (
            not is_valid_id(self.entry_id)
            or not self.entry_id.startswith(CUSTOM_ID_PREFIX)
            or not is_valid_id(self.entry_id[len(CUSTOM_ID_PREFIX) :])
        ):
            raise ConfigurationError(
                "custom entry ID must use the custom. prefix and valid syntax."
            )
        if (
            not isinstance(self.text, str)
            or not self.text
            or self.text != self.text.strip()
            or len(self.text) > 128
            or any(unicodedata.category(character) == "Cc" for character in self.text)
        ):
            raise ConfigurationError("custom entry text is invalid.")


def _custom_entries(value: object) -> tuple[CustomEntry, ...]:
    if not isinstance(value, tuple) or any(
        not isinstance(item, CustomEntry) for item in value
    ):
        raise ConfigurationError(
            "custom_entries must be a tuple of CustomEntry values."
        )
    ids = [item.entry_id for item in value]
    if len(set(ids)) != len(ids):
        raise ConfigurationError("custom entry IDs must be unique.")
    return tuple(sorted(value, key=lambda item: item.entry_id))


@dataclass(frozen=True, slots=True)
class GlobalSettings:
    preset_id: str = "strict"
    audio_enabled: bool = True
    text_enabled: bool = True
    audio: AudioSettings = field(default_factory=AudioSettings)
    text: TextSettings = field(default_factory=TextSettings)
    entry_preferences: Mapping[str, Preference] = field(default_factory=dict)
    custom_entries: tuple[CustomEntry, ...] = ()
    regions: frozenset[str] = frozenset({DEFAULT_REGION_ID})

    def __post_init__(self) -> None:
        if not is_valid_id(self.preset_id):
            raise ConfigurationError("preset_id must be a valid identifier.")
        _enabled(self.audio_enabled, "audio_enabled")
        _enabled(self.text_enabled, "text_enabled")
        if not isinstance(self.audio, AudioSettings) or not isinstance(
            self.text, TextSettings
        ):
            raise ConfigurationError("audio and text must be settings values.")
        object.__setattr__(
            self,
            "entry_preferences",
            _preferences(self.entry_preferences, "entry_preferences"),
        )
        object.__setattr__(self, "custom_entries", _custom_entries(self.custom_entries))
        object.__setattr__(self, "regions", _regions(self.regions))

    def __hash__(self) -> int:
        return hash(
            (
                self.preset_id,
                self.audio_enabled,
                self.text_enabled,
                self.audio,
                self.text,
                tuple(self.entry_preferences.items()),
                self.custom_entries,
                self.regions,
            )
        )


@dataclass(frozen=True, slots=True)
class ContentSettings:
    preset_id: str | None = None
    audio_enabled: bool | None = None
    text_enabled: bool | None = None
    audio: AudioOverrides = field(default_factory=AudioOverrides)
    text: TextOverrides = field(default_factory=TextOverrides)
    entry_preferences: Mapping[str, Preference] = field(default_factory=dict)
    # None inherits the whole global set; any set, even empty, replaces it.
    regions: frozenset[str] | None = None

    def __post_init__(self) -> None:
        if self.preset_id is not None and not is_valid_id(self.preset_id):
            raise ConfigurationError("preset_id must be a valid identifier or None.")
        if self.audio_enabled is not None:
            _enabled(self.audio_enabled, "audio_enabled")
        if self.text_enabled is not None:
            _enabled(self.text_enabled, "text_enabled")
        if not isinstance(self.audio, AudioOverrides) or not isinstance(
            self.text, TextOverrides
        ):
            raise ConfigurationError("audio and text must be override values.")
        object.__setattr__(
            self,
            "entry_preferences",
            _preferences(self.entry_preferences, "entry_preferences"),
        )
        if self.regions is not None:
            object.__setattr__(self, "regions", _regions(self.regions))

    def __hash__(self) -> int:
        return hash(
            (
                self.preset_id,
                self.audio_enabled,
                self.text_enabled,
                self.audio,
                self.text,
                tuple(self.entry_preferences.items()),
                self.regions,
            )
        )

    @property
    def is_empty(self) -> bool:
        return (
            self.preset_id is None
            and self.audio_enabled is None
            and self.text_enabled is None
            and self.audio == AudioOverrides()
            and self.text == TextOverrides()
            and not self.entry_preferences
            and self.regions is None
        )
