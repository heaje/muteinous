"""Read-only enumeration of running Windows processes."""

from __future__ import annotations

import ctypes
import sys
from ctypes import wintypes
from dataclasses import dataclass


@dataclass(frozen=True)
class RunningProcess:
    pid: int
    name: str
    path: str | None


class _ProcessEntry32W(ctypes.Structure):
    _fields_ = [
        ("dwSize", wintypes.DWORD),
        ("cntUsage", wintypes.DWORD),
        ("th32ProcessID", wintypes.DWORD),
        ("th32DefaultHeapID", ctypes.c_size_t),
        ("th32ModuleID", wintypes.DWORD),
        ("cntThreads", wintypes.DWORD),
        ("th32ParentProcessID", wintypes.DWORD),
        ("pcPriClassBase", ctypes.c_long),
        ("dwFlags", wintypes.DWORD),
        ("szExeFile", wintypes.WCHAR * 260),
    ]


def running_processes() -> tuple[RunningProcess, ...]:
    """Return process ids, executable names, and available full image paths."""
    if sys.platform != "win32":
        raise OSError("Windows process enumeration is only available on Windows")

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    snapshot_fn = kernel32.CreateToolhelp32Snapshot
    snapshot_fn.argtypes = [wintypes.DWORD, wintypes.DWORD]
    snapshot_fn.restype = wintypes.HANDLE
    first_fn = kernel32.Process32FirstW
    first_fn.argtypes = [wintypes.HANDLE, ctypes.POINTER(_ProcessEntry32W)]
    first_fn.restype = wintypes.BOOL
    next_fn = kernel32.Process32NextW
    next_fn.argtypes = [wintypes.HANDLE, ctypes.POINTER(_ProcessEntry32W)]
    next_fn.restype = wintypes.BOOL
    open_fn = kernel32.OpenProcess
    open_fn.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    open_fn.restype = wintypes.HANDLE
    query_fn = kernel32.QueryFullProcessImageNameW
    query_fn.argtypes = [
        wintypes.HANDLE,
        wintypes.DWORD,
        wintypes.LPWSTR,
        ctypes.POINTER(wintypes.DWORD),
    ]
    query_fn.restype = wintypes.BOOL
    close_fn = kernel32.CloseHandle
    close_fn.argtypes = [wintypes.HANDLE]
    close_fn.restype = wintypes.BOOL

    snapshot = snapshot_fn(0x00000002, 0)  # TH32CS_SNAPPROCESS
    if snapshot == wintypes.HANDLE(-1).value:
        raise ctypes.WinError(ctypes.get_last_error())

    processes: list[RunningProcess] = []
    try:
        entry = _ProcessEntry32W()
        entry.dwSize = ctypes.sizeof(entry)
        if not first_fn(snapshot, ctypes.byref(entry)):
            error = ctypes.get_last_error()
            if error != 18:  # ERROR_NO_MORE_FILES
                raise ctypes.WinError(error)
            return ()

        while True:
            pid = int(entry.th32ProcessID)
            name = entry.szExeFile
            if pid != 0:
                handle = open_fn(
                    0x1000, False, pid
                )  # PROCESS_QUERY_LIMITED_INFORMATION
                if handle == wintypes.HANDLE(-1).value or not handle:
                    error = ctypes.get_last_error()
                    if error != 87:  # ERROR_INVALID_PARAMETER: process exited
                        processes.append(RunningProcess(pid, name, None))
                else:
                    path: str | None = None
                    try:
                        buffer = ctypes.create_unicode_buffer(32768)
                        length = wintypes.DWORD(len(buffer))
                        if query_fn(handle, 0, buffer, ctypes.byref(length)):
                            path = buffer.value
                    finally:
                        close_fn(handle)
                    processes.append(RunningProcess(pid, name, path))

            entry.dwSize = ctypes.sizeof(entry)
            if not next_fn(snapshot, ctypes.byref(entry)):
                error = ctypes.get_last_error()
                if error != 18:  # ERROR_NO_MORE_FILES
                    raise ctypes.WinError(error)
                break
    finally:
        close_fn(snapshot)
    return tuple(processes)
