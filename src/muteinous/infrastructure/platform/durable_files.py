"""Small filesystem operations with explicit durability semantics."""

from __future__ import annotations

import ctypes
import os
import sys
from pathlib import Path


def _extended_path(path: Path) -> str:
    value = os.path.abspath(os.fspath(path))
    if value.startswith("\\\\?\\"):
        return value
    if value.startswith("\\\\"):
        return "\\\\?\\UNC\\" + value[2:]
    return "\\\\?\\" + value


def sync_file(fileno: int) -> None:
    if sys.platform == "darwin":
        import fcntl

        try:
            fcntl.fcntl(fileno, fcntl.F_FULLFSYNC)
            return
        except OSError:
            pass
    os.fsync(fileno)


def sync_directory(path: Path) -> None:
    if sys.platform == "win32":
        return
    descriptor = os.open(path, os.O_RDONLY)
    try:
        if sys.platform == "darwin":
            import fcntl

            try:
                fcntl.fcntl(descriptor, fcntl.F_FULLFSYNC)
                return
            except OSError:
                pass
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def replace(source: Path, destination: Path) -> None:
    if sys.platform == "win32":
        move_file = ctypes.WinDLL("kernel32", use_last_error=True).MoveFileExW
        move_file.argtypes = [ctypes.c_wchar_p, ctypes.c_wchar_p, ctypes.c_uint]
        move_file.restype = ctypes.c_int
        if not move_file(
            _extended_path(source), _extended_path(destination), 0x1 | 0x8
        ):
            raise ctypes.WinError(ctypes.get_last_error())
    else:
        os.replace(source, destination)
        sync_directory(destination.parent)


def rename_new(source: Path, destination: Path) -> None:
    if sys.platform == "win32":
        move_file = ctypes.WinDLL("kernel32", use_last_error=True).MoveFileExW
        move_file.argtypes = [ctypes.c_wchar_p, ctypes.c_wchar_p, ctypes.c_uint]
        move_file.restype = ctypes.c_int
        if not move_file(_extended_path(source), _extended_path(destination), 0x8):
            error = ctypes.get_last_error()
            if error == 183:
                raise FileExistsError(error, os.strerror(error), destination)
            raise ctypes.WinError(error)
    else:
        os.link(source, destination, follow_symlinks=False)
        os.unlink(source)
        sync_directory(destination.parent)


def remove(path: Path) -> None:
    path.unlink()
    if sys.platform != "win32":
        sync_directory(path.parent)


def make_directory(path: Path) -> None:
    path.mkdir()
    if sys.platform != "win32":
        sync_directory(path.parent)


def remove_directory(path: Path) -> None:
    path.rmdir()
    if sys.platform != "win32":
        sync_directory(path.parent)
