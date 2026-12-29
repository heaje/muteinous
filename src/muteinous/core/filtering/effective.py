"""Resolve immutable effective censorship configuration and stable fingerprints.

``policy_fingerprint`` is a filtering-input identity ingredient (D180), not
the actual effective-edit-outcome fingerprint (D19/D42/D44), which belongs to
a later issue.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from typing import Mapping

from muteinous.core.filtering.catalog import NO_PRESET_ID, Catalog, CatalogEntry
from muteinous.core.filtering.regions import REGION_IDS
from muteinous.core.filtering.settings import (
    PROVISIONAL_BEEP_HZ,
    PROVISIONAL_BEEP_LEVEL,
    AudioSettings,
    AudioStyle,
    ConfigurationError,
    ContentSettings,
    CustomEntry,
    GlobalSettings,
    Preference,
    TextSettings,
)


def _fingerprint(payload: dict[str, object]) -> str:
    encoded = json.dumps(
        payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True
    ).encode("ascii")
    return hashlib.sha256(encoded).hexdigest()


@dataclass(frozen=True, slots=True)
class EffectiveConfiguration:
    catalog_id: str
    catalog_version: str
    preset_id: str
    region_ids: tuple[str, ...]
    enabled_entry_ids: tuple[str, ...]
    # Catalog entries turned on by preference rather than preset membership
    # alone; F1b gives them wider form coverage in matching.
    explicitly_enabled_entry_ids: tuple[str, ...]
    custom_entries: tuple[CustomEntry, ...]
    audio_enabled: bool
    text_enabled: bool
    audio: AudioSettings
    text: TextSettings
    catalog_content_hash: str | None = None
    inactive_entry_ids: tuple[str, ...] = ()

    @property
    def audio_fingerprint(self) -> str:
        payload: dict[str, object] = {
            "kind": "audio",
            "schema": 1,
            "audio_enabled": self.audio_enabled,
            "before_ms": self.audio.before_ms,
            "after_ms": self.audio.after_ms,
            "fade_ms": self.audio.fade_ms,
            "curve": self.audio.curve,
            "style": self.audio.style.value,
        }
        if self.audio_enabled and self.audio.style is AudioStyle.BEEP:
            payload["beep_hz"] = PROVISIONAL_BEEP_HZ
            payload["beep_level"] = PROVISIONAL_BEEP_LEVEL
        return _fingerprint(payload)

    @property
    def text_fingerprint(self) -> str:
        return _fingerprint(
            {
                "kind": "text",
                "schema": 1,
                "text_enabled": self.text_enabled,
                "style": self.text.style.value,
            }
        )

    @property
    def policy_fingerprint(self) -> str:
        return _fingerprint(
            {
                "kind": "policy",
                "schema": 3,
                "catalog_id": self.catalog_id,
                "catalog_version": self.catalog_version,
                "catalog_content_hash": self.catalog_content_hash,
                "preset_id": self.preset_id,
                "region_ids": self.region_ids,
                "enabled_entry_ids": self.enabled_entry_ids,
                "explicitly_enabled_entry_ids": self.explicitly_enabled_entry_ids,
                "custom_entries": [
                    {"entry_id": entry.entry_id, "text": entry.text}
                    for entry in self.custom_entries
                ],
            }
        )

    @property
    def fingerprint(self) -> str:
        return _fingerprint(
            {
                "kind": "configuration",
                "schema": 1,
                "audio_fingerprint": self.audio_fingerprint,
                "text_fingerprint": self.text_fingerprint,
                "policy_fingerprint": self.policy_fingerprint,
            }
        )


def _preference(
    entry_id: str,
    global_settings: GlobalSettings,
    content: ContentSettings | None,
) -> Preference:
    """Return the winning explicit choice: content, then global."""
    if content is not None and entry_id in content.entry_preferences:
        return content.entry_preferences[entry_id]
    return global_settings.entry_preferences.get(entry_id, Preference.INHERIT)


def _in_preset(
    entry: CatalogEntry, preset_id: str, region_ids: tuple[str, ...]
) -> bool:
    return preset_id in entry.preset_ids or any(
        item.region_id in region_ids and preset_id in item.preset_ids
        for item in entry.regional
    )


def resolve(
    catalog: Catalog,
    global_settings: GlobalSettings,
    content: ContentSettings | None = None,
) -> EffectiveConfiguration:
    """Resolve effective settings without changing any supplied value."""
    preset_id = (
        content.preset_id
        if content is not None and content.preset_id is not None
        else global_settings.preset_id
    )
    if preset_id != NO_PRESET_ID and preset_id not in catalog.preset_ids:
        raise ConfigurationError("effective preset_id is not present in the catalog.")
    selected = (
        content.regions
        if content is not None and content.regions is not None
        else global_settings.regions
    )
    region_ids = tuple(sorted(selected.intersection(REGION_IDS)))

    enabled: list[str] = []
    explicit: list[str] = []
    aliases = dict(catalog.entry_aliases)
    active_ids = {entry.entry_id for entry in catalog.entries}
    custom_ids = {entry.entry_id for entry in global_settings.custom_entries}

    def level_choice(
        entry_id: str, preferences: Mapping[str, Preference]
    ) -> Preference:
        own = preferences.get(entry_id, Preference.INHERIT)
        if own is not Preference.INHERIT:
            return own
        for old, replacement in sorted(aliases.items()):
            if replacement == entry_id:
                inherited = preferences.get(old, Preference.INHERIT)
                if inherited is not Preference.INHERIT:
                    return inherited
        return Preference.INHERIT

    for entry in catalog.entries:
        global_choice = level_choice(entry.entry_id, global_settings.entry_preferences)
        content_choice = (
            level_choice(entry.entry_id, content.entry_preferences)
            if content is not None
            else Preference.INHERIT
        )
        preference = (
            content_choice
            if content_choice is not Preference.INHERIT
            else global_choice
        )
        if preference is Preference.ENABLE:
            explicit.append(entry.entry_id)
            enabled.append(entry.entry_id)
        elif preference is Preference.INHERIT and _in_preset(
            entry, preset_id, region_ids
        ):
            enabled.append(entry.entry_id)
    # Custom entries are individual choices: on unless disabled, with any preset.
    custom = tuple(
        sorted(
            (
                entry
                for entry in global_settings.custom_entries
                if _preference(entry.entry_id, global_settings, content)
                is not Preference.DISABLE
            ),
            key=lambda entry: entry.entry_id,
        )
    )
    inactive: set[str] = set()
    for old, replacement in aliases.items():
        global_values = global_settings.entry_preferences
        content_values = content.entry_preferences if content is not None else {}
        if old in global_values and (
            global_values.get(replacement, Preference.INHERIT) is not Preference.INHERIT
            or content_values.get(replacement, Preference.INHERIT)
            is not Preference.INHERIT
        ):
            inactive.add(old)
        if old in content_values and (
            content_values.get(replacement, Preference.INHERIT)
            is not Preference.INHERIT
        ):
            inactive.add(old)
    known_ids = active_ids | custom_ids | set(aliases)
    inactive.update(
        key
        for key, value in global_settings.entry_preferences.items()
        if value is not Preference.INHERIT and key not in known_ids
    )
    if content is not None:
        inactive.update(
            key
            for key, value in content.entry_preferences.items()
            if value is not Preference.INHERIT and key not in known_ids
        )

    global_audio = global_settings.audio
    audio_overrides = content.audio if content is not None else None
    audio = AudioSettings(
        before_ms=(
            audio_overrides.before_ms
            if audio_overrides is not None and audio_overrides.before_ms is not None
            else global_audio.before_ms
        ),
        after_ms=(
            audio_overrides.after_ms
            if audio_overrides is not None and audio_overrides.after_ms is not None
            else global_audio.after_ms
        ),
        fade_ms=(
            audio_overrides.fade_ms
            if audio_overrides is not None and audio_overrides.fade_ms is not None
            else global_audio.fade_ms
        ),
        curve=(
            audio_overrides.curve
            if audio_overrides is not None and audio_overrides.curve is not None
            else global_audio.curve
        ),
        style=(
            audio_overrides.style
            if audio_overrides is not None and audio_overrides.style is not None
            else global_audio.style
        ),
    )
    text_style = (
        content.text.style
        if content is not None and content.text.style is not None
        else global_settings.text.style
    )
    text = TextSettings(text_style)
    return EffectiveConfiguration(
        catalog_id=catalog.catalog_id,
        catalog_version=catalog.version,
        preset_id=preset_id,
        region_ids=region_ids,
        enabled_entry_ids=tuple(sorted(enabled)),
        explicitly_enabled_entry_ids=tuple(sorted(explicit)),
        custom_entries=custom,
        audio_enabled=(
            content.audio_enabled
            if content is not None and content.audio_enabled is not None
            else global_settings.audio_enabled
        ),
        text_enabled=(
            content.text_enabled
            if content is not None and content.text_enabled is not None
            else global_settings.text_enabled
        ),
        audio=audio,
        text=text,
        catalog_content_hash=catalog.content_hash,
        inactive_entry_ids=tuple(sorted(inactive)),
    )
