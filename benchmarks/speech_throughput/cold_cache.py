"""Windows cold-file-cache evidence helpers for speech-throughput runs."""

from __future__ import annotations

import argparse
import ctypes
import json
import os
import subprocess
import sys
from ctypes import wintypes
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import psutil

STANDBY_COUNTERS = (
    r"\Memory\Standby Cache Normal Priority Bytes",
    r"\Memory\Standby Cache Core Bytes",
    r"\Memory\Standby Cache Reserve Bytes",
)
GIB = 1024**3


def standby_cache_bytes() -> int:
    """Read English typeperf counter names; names are locale-dependent, so non-English systems fail closed."""
    if os.name != "nt":
        raise OSError("Windows performance counters are available only on Windows")
    command = ["typeperf", *STANDBY_COUNTERS, "-sc", "1"]
    completed = subprocess.run(
        command, capture_output=True, text=True, check=True, timeout=10
    )
    rows = [line for line in completed.stdout.splitlines() if line.startswith('"')]
    if len(rows) < 2:
        raise RuntimeError("typeperf returned no counter sample")
    values = next(
        (row for row in reversed(rows) if row.count(",") >= len(STANDBY_COUNTERS)),
        None,
    )
    if values is None:
        raise RuntimeError("typeperf returned malformed counter data")
    fields = [field.strip().strip('"') for field in values.split(",")]
    numbers = [int(float(value)) for value in fields[-len(STANDBY_COUNTERS) :]]
    return sum(numbers)


def status_evidence(
    counter_reader: Any = standby_cache_bytes,
    available_reader: Any = lambda: psutil.virtual_memory().available,
) -> dict[str, Any]:
    standby: int | None
    try:
        standby = int(counter_reader())
    except OSError, RuntimeError, ValueError, subprocess.SubprocessError:
        standby = None
    return {
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "standby_cache_bytes": standby,
        "available_memory_bytes": int(available_reader()),
    }


def purge_succeeded(before: int, after: int, threshold_fraction: float = 0.1) -> bool:
    if before < 0 or after < 0 or not 0 <= threshold_fraction <= 1:
        raise ValueError("cache sizes and threshold must be nonnegative")
    return after < max(0.5 * GIB, threshold_fraction * before)


def purge_evidence(
    counter_reader: Any = standby_cache_bytes,
    privilege_enabler: Any | None = None,
    purge: Any | None = None,
) -> dict[str, Any]:
    """Purge standby lists and return aggregate evidence, including failures."""
    evidence: dict[str, Any] = {
        "before_standby_cache_bytes": None,
        "after_standby_cache_bytes": None,
        "success": False,
    }
    try:
        before = int(counter_reader())
        evidence["before_standby_cache_bytes"] = before
        (privilege_enabler or enable_profile_privilege)()
        if purge is None:
            ntdll = ctypes.WinDLL("ntdll", use_last_error=True)

            def purge() -> None:
                purge_lists(ntdll)

        purge()
        after = int(counter_reader())
        evidence["after_standby_cache_bytes"] = after
        evidence["success"] = purge_succeeded(before, after)
        if not evidence["success"]:
            evidence["error"] = (
                "Standby cache did not fall below the purge success threshold"
            )
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as error:
        evidence["error"] = str(error)
    return evidence


def _windows_error(message: str) -> RuntimeError:
    return RuntimeError(message)


def _declare(fn: Any, argtypes: list[Any], restype: Any) -> None:
    """Declare a ctypes signature when the callable supports ctypes metadata."""
    if fn is None:
        return
    try:
        fn.argtypes = argtypes
        fn.restype = restype
    except AttributeError, TypeError:
        # Test doubles and other wrapped callables may not expose writable
        # ctypes metadata. Real WinDLL functions do.
        pass


class _LUID(ctypes.Structure):
    _fields_ = [("LowPart", wintypes.DWORD), ("HighPart", wintypes.LONG)]


class _LUID_AND_ATTRIBUTES(ctypes.Structure):
    _fields_ = [("Luid", _LUID), ("Attributes", wintypes.DWORD)]


class _TOKEN_PRIVILEGES(ctypes.Structure):
    _fields_ = [
        ("PrivilegeCount", wintypes.DWORD),
        ("Privileges", _LUID_AND_ATTRIBUTES),
    ]


def enable_profile_privilege(
    advapi: Any | None = None,
    kernel: Any | None = None,
) -> None:
    if os.name != "nt" and (advapi is None or kernel is None):
        raise _windows_error("cold-cache purge requires elevated Windows")
    advapi = advapi or ctypes.WinDLL("Advapi32", use_last_error=True)
    kernel = kernel or ctypes.WinDLL("Kernel32", use_last_error=True)
    handle = wintypes.HANDLE
    dword = wintypes.DWORD
    _declare(kernel.GetCurrentProcess, [], handle)
    _declare(
        advapi.OpenProcessToken, [handle, dword, ctypes.POINTER(handle)], wintypes.BOOL
    )

    _declare(
        getattr(advapi, "LookupPrivilegeValueW", None),
        [wintypes.LPCWSTR, wintypes.LPCWSTR, ctypes.POINTER(_LUID)],
        wintypes.BOOL,
    )

    _declare(
        getattr(advapi, "AdjustTokenPrivileges", None),
        [
            handle,
            wintypes.BOOL,
            ctypes.POINTER(_TOKEN_PRIVILEGES),
            dword,
            ctypes.c_void_p,
            ctypes.c_void_p,
        ],
        wintypes.BOOL,
    )
    _declare(getattr(kernel, "CloseHandle", None), [handle], wintypes.BOOL)

    token = handle()
    token_access = 0x0020 | 0x0008
    if not advapi.OpenProcessToken(
        kernel.GetCurrentProcess(), token_access, ctypes.byref(token)
    ):
        raise _windows_error(
            f"OpenProcessToken failed (Windows error {ctypes.get_last_error()})"
        )
    try:
        luid = _LUID()
        if not advapi.LookupPrivilegeValueW(
            None, "SeProfileSingleProcessPrivilege", ctypes.byref(luid)
        ):
            raise _windows_error("Unable to look up SeProfileSingleProcessPrivilege")

        privileges = _TOKEN_PRIVILEGES(1, _LUID_AND_ATTRIBUTES(luid, 0x00000002))
        ctypes.set_last_error(0)
        adjusted = advapi.AdjustTokenPrivileges(
            token, False, ctypes.byref(privileges), 0, None, None
        )
        error = ctypes.get_last_error()
        if not adjusted or error != 0:
            if error == 1300:
                raise _windows_error("privilege not held (run elevated)")
            raise _windows_error(
                f"Unable to enable SeProfileSingleProcessPrivilege (Windows error {error})"
            )
    finally:
        kernel.CloseHandle(token)


def purge_lists(ntdll: Any) -> None:
    command = wintypes.ULONG()
    set_info = ntdll.NtSetSystemInformation
    _declare(
        set_info,
        [ctypes.c_int, ctypes.c_void_p, ctypes.c_ulong],
        wintypes.LONG,
    )
    for value in (3, 4):
        command.value = value
        status = (
            int(set_info(80, ctypes.byref(command), ctypes.sizeof(command)))
            & 0xFFFFFFFF
        )
        if status:
            names = {
                0xC0000061: "STATUS_PRIVILEGE_NOT_HELD",
                0xC0000022: "STATUS_ACCESS_DENIED",
            }
            label = names.get(status, f"NTSTATUS 0x{status:08X}")
            raise _windows_error(
                f"NtSetSystemInformation command {value} failed: {label}"
            )


def probe(root: Path, sample: int, seed: int) -> dict[str, Any]:
    import random
    import wave

    if sample < 0:
        raise ValueError("sample must be nonnegative")
    files = sorted(path for path in root.rglob("*.wav") if path.is_file())
    chosen = sorted(random.Random(seed).sample(files, min(sample, len(files))))

    def read_all() -> tuple[int, float]:
        total = 0
        started = __import__("time").perf_counter()
        for path in chosen:
            with path.open("rb", buffering=0) as stream:
                while block := stream.read(1024**2):
                    total += len(block)
        return total, __import__("time").perf_counter() - started

    # Validate selected files as WAVs without adding names to output.
    for path in chosen:
        with wave.open(str(path), "rb"):
            pass
    byte_count, first_seconds = read_all()
    second_bytes, second_seconds = read_all()
    if second_bytes != byte_count:
        raise RuntimeError("file set changed between probe reads")
    return {
        "files": len(chosen),
        "bytes": byte_count,
        "first_seconds": first_seconds,
        "second_seconds": second_seconds,
        "first_mb_per_second": byte_count / 1_000_000 / first_seconds
        if first_seconds
        else None,
        "second_mb_per_second": byte_count / 1_000_000 / second_seconds
        if second_seconds
        else None,
        "first_to_second_seconds_ratio": first_seconds / second_seconds
        if second_seconds
        else None,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    subparsers = parser.add_subparsers(dest="action", required=True)
    subparsers.add_parser("status")
    subparsers.add_parser("purge")
    probe_parser = subparsers.add_parser("probe")
    probe_parser.add_argument("--root", type=Path, required=True)
    probe_parser.add_argument("--sample", type=int, required=True)
    probe_parser.add_argument("--seed", type=int, default=1)
    args = parser.parse_args()
    try:
        if args.action == "status":
            print(json.dumps(status_evidence()))
        elif args.action == "probe":
            print(json.dumps(probe(args.root, args.sample, args.seed), allow_nan=False))
        else:
            evidence = purge_evidence()
            print(json.dumps(evidence))
            if not evidence["success"]:
                print(
                    evidence.get("error", "Standby cache purge failed"),
                    file=sys.stderr,
                )
                return 1
        return 0
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as error:
        print(str(error), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
