"""Linux local ext4 and non-removable device checks."""

from __future__ import annotations

import os
from collections.abc import Callable
from pathlib import Path


def _matching_mounts(text: str, device: str) -> list[tuple[str, set[str]]]:
    matches: list[tuple[str, set[str]]] = []
    for line in text.splitlines():
        fields = line.split()
        if "-" not in fields:
            continue
        separator = fields.index("-")
        if separator < 6 or len(fields) <= separator + 3 or fields[2] != device:
            continue
        matches.append(
            (
                fields[separator + 1],
                set(fields[5].split(",")) | set(fields[separator + 3].split(",")),
            )
        )
    return matches


def _mount_problem(matches: list[tuple[str, set[str]]]) -> str | None:
    if not matches:
        return "Saved data needs a local ext4 drive; its filesystem could not be identified."
    types = {fstype for fstype, _options in matches}
    if len(types) != 1:
        return "Saved data needs a local ext4 drive; matching mounts disagree."
    fstype = next(iter(types))
    if fstype != "ext4":
        return f"Saved data needs a local ext4 drive; this folder is on a {fstype} filesystem."
    if any({"nobarrier", "barrier=0"} & options for _fstype, options in matches):
        return "Saved data needs ext4 with barriers enabled."
    return None


def _device_problem(
    device_directory: Path,
    resolve: Callable[[Path], Path] = lambda path: path.resolve(strict=True),
) -> str | None:
    """Check this device and all backing devices for removable media."""
    partition = (device_directory / "partition").exists()
    disk = device_directory.parent if partition else device_directory
    if (disk / "removable").read_text(encoding="ascii").strip() != "0":
        return "Saved data needs a non-removable local ext4 drive."
    slaves = disk / "slaves"
    for slave in slaves.iterdir():
        problem = _device_problem(resolve(slave), resolve)
        if problem is not None:
            return problem
    return None


def linux_volume_problem(path: Path) -> str | None:
    try:
        info = path.stat()
        major = getattr(os, "major", None)
        minor = getattr(os, "minor", None)
        if not callable(major) or not callable(minor):
            raise OSError("device numbers are unavailable")
        device = f"{major(info.st_dev)}:{minor(info.st_dev)}"
        matches = _matching_mounts(
            Path("/proc/self/mountinfo").read_text(encoding="utf-8", errors="replace"),
            device,
        )
        problem = _mount_problem(matches)
        if problem is not None:
            return problem
        problem = _device_problem(
            (Path("/sys/dev/block") / device).resolve(strict=True)
        )
        if problem is not None:
            return problem
        return None
    except OSError:
        return "Cannot establish whether the saved-data ext4 volume is non-removable."
