"""Resolve immutable effective censorship configuration and stable fingerprints.

``policy_fingerprint`` is a filtering-input identity ingredient (D180), not
the actual effective-edit-outcome fingerprint (D19/D42/D44), which belongs to
a later issue.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass

from muteinous.core.filtering.catalog import Catalog
from muteinous.core.filtering.settings import (
    AudioSettings,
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
    enabled_entry_ids: tuple[str, ...]
    custom_entries: tuple[CustomEntry, ...]
    audio_enabled: bool
    text_enabled: bool
    audio: AudioSettings
    text: TextSettings

    @property
    def audio_fingerprint(self) -> str:
        return _fingerprint(
            {
                "kind": "audio",
                "schema": 1,
                "audio_enabled": self.audio_enabled,
                "before_ms": self.audio.before_ms,
                "after_ms": self.audio.after_ms,
                "fade_ms": self.audio.fade_ms,
                "curve": self.audio.curve,
                "style": self.audio.style.value,
            }
        )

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
                "schema": 1,
                "catalog_id": self.catalog_id,
                "catalog_version": self.catalog_version,
                "preset_id": self.preset_id,
                "enabled_entry_ids": self.enabled_entry_ids,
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


def _is_enabled(
    base: bool,
    entry_id: str,
    global_settings: GlobalSettings,
    content: ContentSettings | None,
) -> bool:
    enabled = base
    global_preference = global_settings.entry_preferences.get(entry_id)
    if global_preference is Preference.ENABLE:
        enabled = True
    elif global_preference is Preference.DISABLE:
        enabled = False
    content_preference = content.entry_preferences.get(entry_id) if content else None
    if content_preference is Preference.ENABLE:
        enabled = True
    elif content_preference is Preference.DISABLE:
        enabled = False
    return enabled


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
    if preset_id not in catalog.preset_ids:
        raise ConfigurationError("effective preset_id is not present in the catalog.")

    enabled = tuple(
        sorted(
            entry.entry_id
            for entry in catalog.entries
            if _is_enabled(
                preset_id in entry.preset_ids,
                entry.entry_id,
                global_settings,
                content,
            )
        )
    )
    custom = tuple(
        sorted(
            (
                entry
                for entry in global_settings.custom_entries
                if _is_enabled(True, entry.entry_id, global_settings, content)
            ),
            key=lambda entry: entry.entry_id,
        )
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
        enabled_entry_ids=enabled,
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
    )
