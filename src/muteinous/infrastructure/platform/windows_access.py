"""Read-only checks of Windows replacement and directory-add access."""

from __future__ import annotations

import ctypes
import os
import sys
from ctypes import wintypes
from enum import StrEnum
from pathlib import Path


class Access(StrEnum):
    ALLOWED = "ALLOWED"
    DENIED = "DENIED"
    IN_USE = "IN_USE"
    UNKNOWN = "UNKNOWN"


def _extended_path(path: Path) -> str:
    value = os.path.abspath(os.fspath(path))
    if value.startswith("\\\\?\\"):
        return value
    if value.startswith("\\\\"):
        return "\\\\?\\UNC\\" + value[2:]
    return "\\\\?\\" + value


def _access(path: Path, desired_access: int, directory: bool) -> Access:
    if sys.platform != "win32":
        return Access.UNKNOWN

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    create_file = kernel32.CreateFileW
    create_file.argtypes = [
        wintypes.LPCWSTR,
        wintypes.DWORD,
        wintypes.DWORD,
        ctypes.c_void_p,
        wintypes.DWORD,
        wintypes.DWORD,
        wintypes.HANDLE,
    ]
    create_file.restype = wintypes.HANDLE
    close_handle = kernel32.CloseHandle
    close_handle.argtypes = [wintypes.HANDLE]
    close_handle.restype = wintypes.BOOL

    flags = 0x00200000  # FILE_FLAG_OPEN_REPARSE_POINT
    if directory:
        flags |= 0x02000000  # FILE_FLAG_BACKUP_SEMANTICS
    handle = create_file(
        _extended_path(path),
        desired_access,
        0x1 | 0x2 | 0x4,  # share read, write, and delete
        None,
        3,  # OPEN_EXISTING
        flags,
        None,
    )
    if handle == wintypes.HANDLE(-1).value:
        error = ctypes.get_last_error()
        if error == 5:  # ERROR_ACCESS_DENIED
            return Access.DENIED
        if error in {32, 33}:  # sharing or lock violation
            return Access.IN_USE
        return Access.UNKNOWN
    close_handle(handle)
    return Access.ALLOWED


def file_access(path: Path) -> Access:
    """Check whether an existing file grants replacement/deletion access."""
    return _access(path, 0x40000000 | 0x00010000, False)  # GENERIC_WRITE | DELETE


def directory_access(path: Path) -> Access:
    """Check whether an existing directory grants creation access."""
    return _access(path, 0x2 | 0x4, True)  # FILE_ADD_FILE | FILE_ADD_SUBDIRECTORY
