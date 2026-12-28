"""Persistence for user-configurable audio limits."""

import json
from dataclasses import asdict
from pathlib import Path

from muteinous.core.audio.limits import DEFAULT_LIMITS, AudioLimits
from muteinous.infrastructure.persistence.atomic_write import write_text_atomically

SETTINGS_FILENAME = "limit-settings.json"
SCHEMA_VERSION = 1


class LimitSettingsError(ValueError):
    """Stored limits are invalid or cannot be safely persisted."""


def _path(root: Path) -> Path:
    return Path(root) / SETTINGS_FILENAME


def _decode(path: Path) -> AudioLimits:
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise LimitSettingsError(f"Cannot read limit settings: {exc}") from exc
    if not isinstance(raw, dict) or set(raw) != {"schema_version", "limits"}:
        raise LimitSettingsError("Limit settings have invalid fields.")
    version = raw["schema_version"]
    if (
        isinstance(version, bool)
        or not isinstance(version, int)
        or version != SCHEMA_VERSION
    ):
        raise LimitSettingsError(
            "Limit settings have an invalid or unknown schema version."
        )
    values = raw["limits"]
    if not isinstance(values, dict):
        raise LimitSettingsError("Limit settings limits must be an object.")
    defaults = asdict(DEFAULT_LIMITS)
    if set(values) - set(defaults):
        raise LimitSettingsError("Limit settings contain unknown limit keys.")
    defaults.update(values)
    try:
        return AudioLimits(**defaults)
    except (TypeError, ValueError) as exc:
        raise LimitSettingsError(f"Invalid audio limits: {exc}") from exc


def load_limits(root: Path) -> AudioLimits:
    path = _path(root)
    return _decode(path) if path.exists() else DEFAULT_LIMITS


def save_limits(root: Path, limits: AudioLimits) -> None:
    path = _path(root)
    if path.exists():
        _decode(path)
    values = {
        name: value
        for name, value in asdict(limits).items()
        if value != getattr(DEFAULT_LIMITS, name)
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    write_text_atomically(
        path,
        json.dumps(
            {"schema_version": SCHEMA_VERSION, "limits": values}, sort_keys=True
        ),
        write_error=lambda exc: LimitSettingsError(
            f"Cannot write limit settings: {exc}"
        ),
    )
