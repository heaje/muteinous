"""Platform-specific application data root."""

from __future__ import annotations

import os
from pathlib import Path

from muteinous.infrastructure.platform.environment import CURRENT_OS, OperatingSystem


def default_app_root() -> Path:
    """Return Muteinous' per-user application data directory."""
    home = Path.home()
    if CURRENT_OS is OperatingSystem.WINDOWS:
        value = os.environ.get("LOCALAPPDATA")
        base = (
            Path(value)
            if value and Path(value).is_absolute()
            else home / "AppData" / "Local"
        )
        return base / "Muteinous"
    if CURRENT_OS is OperatingSystem.MACOS:
        return home / "Library" / "Application Support" / "Muteinous"
    value = os.environ.get("XDG_DATA_HOME")
    base = (
        Path(value)
        if value and Path(value).is_absolute()
        else home / ".local" / "share"
    )
    return base / "muteinous"
