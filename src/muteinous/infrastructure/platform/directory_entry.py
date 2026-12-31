"""Fast lookup of a stored directory entry name without weakening path checks."""

from __future__ import annotations

import ctypes
import os
import sys
from ctypes import wintypes
from pathlib import Path


class _FileTime(ctypes.Structure):
    _fields_ = [("low", wintypes.DWORD), ("high", wintypes.DWORD)]


class _FindData(ctypes.Structure):
    _fields_ = [
        ("attributes", wintypes.DWORD),
        ("creation", _FileTime),
        ("access", _FileTime),
        ("write", _FileTime),
        ("size_high", wintypes.DWORD),
        ("size_low", wintypes.DWORD),
        ("reserved0", wintypes.DWORD),
        ("reserved1", wintypes.DWORD),
        ("filename", wintypes.WCHAR * 260),
        ("alternate", wintypes.WCHAR * 14),
    ]


class _CaseSensitiveInfo(ctypes.Structure):
    _fields_ = [("flags", wintypes.ULONG)]


def _extended_path(path: Path) -> str:
    absolute = os.path.abspath(os.fspath(path))
    if absolute.startswith("\\\\?\\"):
        return absolute
    if absolute.startswith("\\\\"):
        return "\\\\?\\UNC\\" + absolute[2:]
    return "\\\\?\\" + absolute


def _case_sensitive_directory(directory: Path) -> bool | None:
    """Return the Windows case-sensitive flag, or None when it cannot be queried."""
    if sys.platform != "win32":
        return None
    try:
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
        get_info = kernel32.GetFileInformationByHandleEx
        get_info.argtypes = [
            wintypes.HANDLE,
            ctypes.c_int,
            ctypes.c_void_p,
            wintypes.DWORD,
        ]
        get_info.restype = wintypes.BOOL
        close_handle = kernel32.CloseHandle
        close_handle.argtypes = [wintypes.HANDLE]
        close_handle.restype = wintypes.BOOL

        handle = create_file(
            _extended_path(directory),
            0x80,  # FILE_READ_ATTRIBUTES
            0x1 | 0x2 | 0x4,  # share read, write, and delete
            None,
            3,  # OPEN_EXISTING
            0x02000000 | 0x00200000,  # backup semantics and open reparse point
            None,
        )
        if handle == wintypes.HANDLE(-1).value:
            return None
        try:
            info = _CaseSensitiveInfo()
            if not get_info(handle, 23, ctypes.byref(info), ctypes.sizeof(info)):
                return None
            return bool(info.flags & 1)
        finally:
            close_handle(handle)
    except Exception:
        return None


def matching_names(directory: Path, name: str) -> list[str]:
    """Return stored names that could refer to name in directory."""
    if sys.platform == "win32" and _case_sensitive_directory(directory) is False:
        # safe_name excludes wildcards, so this lookup names one literal entry.
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

        find_first = kernel32.FindFirstFileW
        find_first.argtypes = [wintypes.LPCWSTR, ctypes.POINTER(_FindData)]
        find_first.restype = wintypes.HANDLE
        find_close = kernel32.FindClose
        find_close.argtypes = [wintypes.HANDLE]
        find_close.restype = wintypes.BOOL
        data = _FindData()
        handle = find_first(_extended_path(directory / name), ctypes.byref(data))
        if handle == wintypes.HANDLE(-1).value:
            error = ctypes.get_last_error()
            if error in {2, 3}:  # ERROR_FILE_NOT_FOUND / ERROR_PATH_NOT_FOUND
                return []
            raise ctypes.WinError(error)
        try:
            return [data.filename]
        finally:
            if not find_close(handle):
                raise ctypes.WinError(ctypes.get_last_error())

    return [
        entry.name
        for entry in directory.iterdir()
        if entry.name.casefold() == name.casefold()
    ]
