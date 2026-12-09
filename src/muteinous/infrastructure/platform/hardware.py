"""Standard-library hardware detection used for performance defaults."""

from __future__ import annotations

import ctypes
import os
import sys
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True, slots=True)
class HardwareInfo:
    logical_cpu_count: int | None
    physical_memory_bytes: int | None
    physical_cpu_count: int | None = None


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


def _parse_windows_physical_cpu_count(buffer: bytes) -> int | None:
    count = 0
    offset = 0
    while offset < len(buffer):
        if offset + 8 > len(buffer):
            return None
        relation = int.from_bytes(buffer[offset : offset + 4], "little")
        size = int.from_bytes(buffer[offset + 4 : offset + 8], "little")
        if size < 8 or offset + size > len(buffer):
            return None
        if relation == 0:  # RelationProcessorCore
            count += 1
        offset += size
    return count or None


def _windows_physical_cpu_count() -> int | None:
    try:
        kernel32 = ctypes.windll.kernel32
        get_information = kernel32.GetLogicalProcessorInformationEx
        required = ctypes.c_ulong()
        if get_information(0, None, ctypes.byref(required)) or required.value <= 0:
            return None
        buffer = ctypes.create_string_buffer(required.value)
        if not get_information(0, buffer, ctypes.byref(required)):
            return None
        return _parse_windows_physical_cpu_count(buffer.raw[: required.value])
    except AttributeError, OSError, TypeError, ValueError:
        return None


def _linux_physical_cpu_count(
    sysfs_root: Path = Path("/sys/devices/system/cpu"),
) -> int | None:
    cores: set[str | tuple[str, str]] = set()
    for topology in sysfs_root.glob("cpu[0-9]*/topology"):
        try:
            siblings = (topology / "thread_siblings_list").read_text().strip()
        except OSError, UnicodeError:
            siblings = ""
        if siblings:
            cores.add(siblings)
            continue
        try:
            package = (topology / "physical_package_id").read_text().strip()
            core = (topology / "core_id").read_text().strip()
        except OSError, UnicodeError:
            continue
        if package and core:
            cores.add((package, core))
    return len(cores) or None


def _macos_physical_cpu_count() -> int | None:
    try:
        value = ctypes.c_int32()
        length = ctypes.c_size_t(ctypes.sizeof(value))
        libc = ctypes.CDLL(None)
        if (
            libc.sysctlbyname(
                b"hw.physicalcpu",
                ctypes.byref(value),
                ctypes.byref(length),
                None,
                0,
            )
            == 0
            and value.value > 0
        ):
            return int(value.value)
    except AttributeError, OSError, TypeError, ValueError:
        return None
    return None


def detect_hardware() -> HardwareInfo:
    """Return detected logical CPUs, physical CPU cores and physical RAM.

    Each unavailable value is returned as None. The physical core count is
    never above the logical CPU count.
    """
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
    physical_cpus = (
        _windows_physical_cpu_count()
        if sys.platform == "win32"
        else _linux_physical_cpu_count()
        if sys.platform.startswith("linux")
        else _macos_physical_cpu_count()
        if sys.platform == "darwin"
        else None
    )
    if physical_cpus is not None and cpu_count is not None:
        physical_cpus = min(physical_cpus, cpu_count)
    return HardwareInfo(cpu_count, memory, physical_cpus)
