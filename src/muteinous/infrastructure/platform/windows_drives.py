"""Small Windows drive-type queries."""

from __future__ import annotations

import ctypes
from ctypes import wintypes


def is_network_drive(root: str) -> bool:
    """Return whether a drive root is reported as a remote Windows drive."""
    get_drive_type = ctypes.WinDLL("kernel32.dll").GetDriveTypeW
    get_drive_type.argtypes = [wintypes.LPCWSTR]
    get_drive_type.restype = wintypes.UINT
    drive_type: int = get_drive_type(root)
    return drive_type == 4
