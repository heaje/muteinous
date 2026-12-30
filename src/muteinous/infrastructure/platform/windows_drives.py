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


def is_local_ntfs_drive(root: str) -> bool:
    """Return whether root is a fixed local NTFS volume."""
    kernel32 = ctypes.WinDLL("kernel32.dll")
    get_drive_type = kernel32.GetDriveTypeW
    get_drive_type.argtypes = [wintypes.LPCWSTR]
    get_drive_type.restype = wintypes.UINT
    if get_drive_type(root) != 3:
        return False
    filesystem = ctypes.create_unicode_buffer(32)
    get_volume_information = kernel32.GetVolumeInformationW
    get_volume_information.argtypes = [
        wintypes.LPCWSTR,
        wintypes.LPWSTR,
        wintypes.DWORD,
        ctypes.POINTER(wintypes.DWORD),
        ctypes.POINTER(wintypes.DWORD),
        ctypes.POINTER(wintypes.DWORD),
        wintypes.LPWSTR,
        wintypes.DWORD,
    ]
    get_volume_information.restype = wintypes.BOOL
    return bool(
        get_volume_information(
            root, None, 0, None, None, None, filesystem, len(filesystem)
        )
        and filesystem.value.upper() == "NTFS"
    )
