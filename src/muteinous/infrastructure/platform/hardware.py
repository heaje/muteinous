"""Standard-library hardware detection used for performance defaults."""

from __future__ import annotations

import ctypes
import os
import sys
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class HardwareInfo:
    logical_cpu_count: int | None
    physical_memory_bytes: int | None


class _MemoryStatus(ctypes.Structure):
    _fields_ = [
        ("dwLength", ctypes.c_ulong),
        ("dwMemoryLoad", ctypes.c_ulong),
        ("ullTotalPhys", ctypes.c_ulonglong),
        ("ullAvailPhys", ctypes.c_ulonglong),
        ("ullTotalPageFile", ctypes.c_ulonglong),
        ("ullAvailPageFile", ctypes.c_ulonglong),
        ("ullTotalVirtual", ctypes.c_ulonglong),
        ("ullAvailVirtual", ctypes.c_ulonglong),
        ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
    ]


def _windows_memory_bytes() -> int | None:
    try:
        status = _MemoryStatus()
        status.dwLength = ctypes.sizeof(status)
        if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
            return None
        return int(status.ullTotalPhys) or None
    except AttributeError, OSError, TypeError, ValueError:
        return None


def _sysconf_memory_bytes() -> int | None:
    try:
        sysconf = getattr(os, "sysconf", None)
        if sysconf is None:
            return None
        pages = sysconf("SC_PHYS_PAGES")
        page_size = sysconf("SC_PAGE_SIZE")
    except AttributeError, OSError, ValueError:
        return None
    if not isinstance(pages, int) or not isinstance(page_size, int):
        return None
    value = pages * page_size
    return value if value > 0 else None


def detect_hardware() -> HardwareInfo:
    """Return detected logical CPUs and physical RAM, or None when unavailable."""
    cpus = os.cpu_count()
    cpu_count = cpus if isinstance(cpus, int) and cpus > 0 else None
    memory = (
        _windows_memory_bytes() if sys.platform == "win32" else _sysconf_memory_bytes()
    )
    if memory is None and sys.platform == "darwin":
        try:
            value = ctypes.c_size_t()
            length = ctypes.c_size_t(ctypes.sizeof(value))
            libc = ctypes.CDLL(None)
            if (
                libc.sysctlbyname(
                    b"hw.memsize", ctypes.byref(value), ctypes.byref(length), None, 0
                )
                == 0
                and value.value > 0
            ):
                memory = int(value.value)
        except AttributeError, OSError, TypeError, ValueError:
            memory = None
    return HardwareInfo(cpu_count, memory)
