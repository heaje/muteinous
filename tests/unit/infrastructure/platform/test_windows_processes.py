from __future__ import annotations

import os
import shutil
import subprocess
import time
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from muteinous.infrastructure.platform import windows_processes
from muteinous.infrastructure.platform.windows_processes import RunningProcess


class _Function:
    def __init__(self, function: Any) -> None:
        self.function = function

    def __call__(self, *args: Any) -> Any:
        return self.function(*args)


class _Kernel32:
    def __init__(self, functions: dict[str, Any]) -> None:
        for name, function in functions.items():
            setattr(self, name, _Function(function))


def _controlled_kernel(monkeypatch: pytest.MonkeyPatch, error: int) -> None:
    monkeypatch.setattr(
        "muteinous.infrastructure.platform.windows_processes.sys",
        SimpleNamespace(platform="win32"),
    )
    monkeypatch.setattr(
        "muteinous.infrastructure.platform.windows_processes.ctypes.get_last_error",
        lambda: error,
    )
    monkeypatch.setattr(
        "muteinous.infrastructure.platform.windows_processes.ctypes.WinDLL",
        lambda *_args, **_kwargs: _Kernel32(
            {
                "CreateToolhelp32Snapshot": lambda *_args: 123,
                "Process32FirstW": lambda *_args: 0,
                "Process32NextW": lambda *_args: 0,
                "OpenProcess": lambda *_args: 0,
                "QueryFullProcessImageNameW": lambda *_args: 0,
                "CloseHandle": lambda *_args: 1,
            }
        ),
    )


def test_running_processes_includes_current_process_with_existing_path() -> None:
    current_pid = os.getpid()

    processes = windows_processes.running_processes()

    process = next(item for item in processes if item.pid == current_pid)
    assert process.path is not None
    assert Path(process.path).exists()


def test_running_processes_reports_executable_started_from_temp_path(
    tmp_path: Path,
) -> None:
    system_ping = Path(os.environ["SystemRoot"]) / "System32" / "PING.EXE"
    copied_ping = tmp_path / "local-ping.exe"
    shutil.copy2(system_ping, copied_ping)
    process = subprocess.Popen(
        [str(copied_ping), "-n", "30", "127.0.0.1"],
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    try:
        deadline = time.monotonic() + 5
        found: RunningProcess | None = None
        while time.monotonic() < deadline:
            found = next(
                (
                    item
                    for item in windows_processes.running_processes()
                    if item.pid == process.pid
                ),
                None,
            )
            if found is not None:
                break
            time.sleep(0.05)
        assert found is not None
        assert found.path is not None
        assert Path(found.path).parent == tmp_path
    finally:
        if process.poll() is None:
            process.kill()
        process.wait(timeout=10)


def test_snapshot_failure_raises_oserror(monkeypatch: pytest.MonkeyPatch) -> None:
    _controlled_kernel(monkeypatch, 5)
    monkeypatch.setattr(
        "muteinous.infrastructure.platform.windows_processes.ctypes.WinDLL",
        lambda *_args, **_kwargs: _Kernel32(
            {
                "CreateToolhelp32Snapshot": lambda *_args: -1,
                "Process32FirstW": lambda *_args: 0,
                "Process32NextW": lambda *_args: 0,
                "OpenProcess": lambda *_args: 0,
                "QueryFullProcessImageNameW": lambda *_args: 0,
                "CloseHandle": lambda *_args: 1,
            }
        ),
    )
    with pytest.raises(OSError):
        windows_processes.running_processes()


def test_unqueryable_process_keeps_entry_without_path(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        "muteinous.infrastructure.platform.windows_processes.sys",
        SimpleNamespace(platform="win32"),
    )
    errors = iter([18])
    monkeypatch.setattr(
        "muteinous.infrastructure.platform.windows_processes.ctypes.get_last_error",
        lambda: next(errors),
    )

    def first(_snapshot: Any, pointer: Any) -> int:
        entry = pointer._obj
        entry.th32ProcessID = 4242
        entry.szExeFile = "example.exe"
        return 1

    kernel32 = _Kernel32(
        {
            "CreateToolhelp32Snapshot": lambda *_args: 123,
            "Process32FirstW": first,
            "Process32NextW": lambda *_args: 0,
            "OpenProcess": lambda *_args: 456,
            "QueryFullProcessImageNameW": lambda *_args: 0,
            "CloseHandle": lambda *_args: 1,
        }
    )
    monkeypatch.setattr(
        "muteinous.infrastructure.platform.windows_processes.ctypes.WinDLL",
        lambda *_args, **_kwargs: kernel32,
    )

    assert windows_processes.running_processes() == (
        RunningProcess(4242, "example.exe", None),
    )
