"""Persistence for installation-scoped Unreal archive keys."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import cast

from muteinous.core.archive_key import ArchiveKey
from muteinous.infrastructure.persistence.atomic_write import write_text_atomically

SETTINGS_FILENAME = "archive-keys.json"
SCHEMA_VERSION = 1


class ArchiveKeyError(ValueError):
    """Stored archive keys are invalid or cannot be safely persisted."""


def _installation_id(installation: Path) -> str:
    return os.path.normcase(str(installation.expanduser().resolve()))


def _read(path: Path) -> dict[str, str]:
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except OSError, ValueError:
        raise ArchiveKeyError("Cannot read archive key settings.") from None
    if (
        not isinstance(raw, dict)
        or set(raw) != {"schema_version", "keys"}
        or type(raw["schema_version"]) is not int
        or raw["schema_version"] != SCHEMA_VERSION
        or not isinstance(raw["keys"], dict)
        or any(
            not isinstance(name, str) or not isinstance(value, str)
            for name, value in cast(dict[object, object], raw["keys"]).items()
        )
    ):
        raise ArchiveKeyError("Archive key settings are invalid.")
    return cast(dict[str, str], raw["keys"])


def load_archive_key(app_root: Path, installation: Path) -> ArchiveKey | None:
    """Load the key associated with one canonical installation path."""
    path = Path(app_root) / SETTINGS_FILENAME
    if not path.exists():
        return None
    values = _read(path)
    encoded = values.get(_installation_id(installation))
    if encoded is None:
        return None
    try:
        return ArchiveKey.parse(encoded)
    except ValueError:
        raise ArchiveKeyError("Archive key settings are invalid.") from None


def save_archive_key(app_root: Path, installation: Path, key: ArchiveKey) -> None:
    """Atomically store one key for the canonical installation path."""
    path = Path(app_root) / SETTINGS_FILENAME
    values = _read(path) if path.exists() else {}
    values[_installation_id(installation)] = key.value.hex()
    path.parent.mkdir(parents=True, exist_ok=True)
    write_text_atomically(
        path,
        json.dumps({"schema_version": SCHEMA_VERSION, "keys": values}, sort_keys=True),
        write_error=lambda _exc: ArchiveKeyError("Cannot write archive key settings."),
    )
