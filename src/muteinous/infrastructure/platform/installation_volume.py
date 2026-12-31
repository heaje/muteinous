"""Checks that installation data resides on a supported local volume."""

from __future__ import annotations

import ctypes
import os
import sys
from ctypes import wintypes
from pathlib import Path


def volume_problem(path: Path) -> str | None:
    if sys.platform == "win32":
        value = os.fspath(path)
        if value.startswith("\\\\"):
            return "UNC and network paths are not supported for saved data."
        mount_point = ctypes.create_unicode_buffer(32768)
        get_volume_path = ctypes.WinDLL(
            "kernel32", use_last_error=True
        ).GetVolumePathNameW
        get_volume_path.argtypes = [wintypes.LPCWSTR, wintypes.LPWSTR, wintypes.DWORD]
        get_volume_path.restype = wintypes.BOOL
        if not get_volume_path(value, mount_point, len(mount_point)):
            return (
                "Cannot determine saved-data volume "
                f"(Windows error {ctypes.get_last_error()})."
            )
        from muteinous.infrastructure.platform.windows_drives import is_local_ntfs_drive

        try:
            if not is_local_ntfs_drive(mount_point.value):
                return "Saved data requires a fixed local NTFS volume."
        except OSError as exc:
            return f"Cannot verify saved-data volume: {exc}"
        return None
    try:
        resolved = Path(os.path.realpath(path))
        existing = resolved
        while not existing.exists():
            parent = existing.parent
            if parent == existing:
                raise OSError("no existing ancestor")
            existing = parent
        if sys.platform == "linux":
            from muteinous.infrastructure.platform.linux_volumes import (
                linux_volume_problem,
            )

            return linux_volume_problem(existing)
        if sys.platform == "darwin":
            from muteinous.infrastructure.platform.macos_volumes import (
                macos_volume_problem,
            )

            return macos_volume_problem(existing)
    except OSError:
        return "Cannot establish whether the saved-data volume is supported."
    return "Saved data requires a supported local volume."
