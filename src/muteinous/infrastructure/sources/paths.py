"""Shared path checks for ordinary source files and directories."""

import os
import stat
from pathlib import Path


class ScanCancelled(RuntimeError):
    """The scan was cancelled; no result may be published."""


def ordinary_path(path: Path, *, directory: bool) -> None:
    info = path.lstat()
    expected = stat.S_ISDIR if directory else stat.S_ISREG
    if (
        not expected(info.st_mode)
        or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    ):
        raise OSError("Not an ordinary source path")


def source_path(root: Path, relative: Path, *, directory: bool = False) -> Path:
    if relative.is_absolute() or relative.anchor or not relative.parts:
        raise OSError("Asset path must be relative to the original root")
    if ".." in relative.parts or any("\x00" in part for part in relative.parts):
        raise OSError("Asset path traverses outside the original root")
    ordinary_path(root, directory=True)
    path = root
    for index, part in enumerate(relative.parts):
        if os.name == "nt" and os.path.isreserved(part):
            raise OSError("Reserved source path")
        path = path / part
        ordinary_path(path, directory=directory or index < len(relative.parts) - 1)
    try:
        path.resolve(strict=True).relative_to(root.resolve(strict=True))
    except (ValueError, RuntimeError) as error:
        raise OSError("Invalid original source path") from error
    return path
