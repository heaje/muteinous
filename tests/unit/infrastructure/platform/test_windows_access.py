from __future__ import annotations

import os
import subprocess
from pathlib import Path

from muteinous.infrastructure.platform.windows_access import (
    Access,
    directory_access,
    file_access,
)


def test_access_allows_ordinary_file_and_directory_without_modifying_file(
    tmp_path: Path,
) -> None:
    file = tmp_path / "ordinary.txt"
    file.write_text("unchanged", encoding="utf-8")
    before = file.stat()

    assert file_access(file) is Access.ALLOWED
    assert directory_access(tmp_path) is Access.ALLOWED

    after = file.stat()
    assert file.read_text(encoding="utf-8") == "unchanged"
    assert after.st_size == before.st_size
    assert after.st_mtime_ns == before.st_mtime_ns


def test_access_reports_in_use_for_file_without_share_access(tmp_path: Path) -> None:
    import ctypes
    from ctypes import wintypes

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
    path = tmp_path / "locked.txt"
    path.write_text("held", encoding="utf-8")
    handle = create_file(str(path), 0x80000000, 0, None, 3, 0, None)
    try:
        assert handle != wintypes.HANDLE(-1).value
        assert file_access(path) is Access.IN_USE
    finally:
        close_handle(handle)


def test_access_denies_read_only_file(tmp_path: Path) -> None:
    file = tmp_path / "read-only.txt"
    file.write_text("retained", encoding="utf-8")
    os.chmod(file, 0o444)
    try:
        assert file_access(file) is Access.DENIED
    finally:
        os.chmod(file, 0o666)


def test_access_denies_directory_with_add_acl_and_removes_deny(
    tmp_path: Path,
) -> None:
    directory = tmp_path / "restricted"
    directory.mkdir()
    icacls = Path(os.environ["SystemRoot"]) / "System32" / "icacls.exe"
    subprocess.run(
        [str(icacls), str(directory), "/deny", "*S-1-1-0:(WD,AD)"],
        check=True,
        capture_output=True,
    )
    try:
        assert directory_access(directory) is Access.DENIED
    finally:
        subprocess.run(
            [str(icacls), str(directory), "/remove:d", "*S-1-1-0"],
            check=True,
            capture_output=True,
        )
