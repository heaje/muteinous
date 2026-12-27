"""Shared discovery validation, accounting and cancellation."""

from __future__ import annotations

import ntpath
import os
import stat
from collections.abc import Iterator
from dataclasses import dataclass, field, replace
from pathlib import Path

from muteinous.infrastructure.platform.environment import CURRENT_OS, OperatingSystem

from .models import Cancel, Candidate, DiscoveryCancelled, Source

if CURRENT_OS == OperatingSystem.WINDOWS:
    from muteinous.infrastructure.platform import windows_drives

_MAX_ENTRIES = 4096
_MAX_METADATA = 1024 * 1024
_MAX_TOTAL_METADATA = 16 * _MAX_METADATA
_MAX_LINK_REDIRECTS = 16


class _LimitReached(Exception):
    pass


def _never_cancel() -> bool:
    return False


def _is_unc(value: str) -> bool:
    value = value.replace("/", "\\")
    if value.startswith(("\\\\?\\", "\\\\.\\")):
        inner = value[4:]
        return not (
            (len(inner) >= 2 and inner[0].isalpha() and inner[1] == ":")
            or inner.casefold().startswith("volume{")
        )
    drive, _ = ntpath.splitdrive(value)
    return drive.startswith(("\\\\", "//"))


def _network_location(value: str) -> bool:
    if _is_unc(value):
        return True
    drive, _ = ntpath.splitdrive(value)
    return (
        len(drive) == 2
        and drive[1] == ":"
        and drive[0].isalpha()
        and windows_drives.is_network_drive(drive + "\\")
    )


def _normalize_link_target(target: str, parent: Path) -> str:
    target = target.replace("/", "\\")
    lowered = target.casefold()
    if lowered.startswith("\\\\?\\unc\\"):
        target = "\\\\" + target[8:]
    elif lowered.startswith("\\??\\unc\\"):
        target = "\\\\" + target[8:]
    elif lowered.startswith("\\??\\"):
        target = "\\\\?\\" + target[4:]
    if target.startswith(("\\\\?\\", "\\\\.\\")) and len(target) >= 6:
        drive = target[4:6]
        if drive[0].isalpha() and drive[1] == ":":
            target = target[4:]
    drive, _ = ntpath.splitdrive(target)
    if not drive and target.startswith("\\"):
        parent_drive, _ = ntpath.splitdrive(str(parent))
        target = (
            ntpath.join(parent_drive, target)
            if parent_drive
            else ntpath.join(str(parent), target)
        )
    elif not ntpath.isabs(target) and not drive:
        target = ntpath.join(str(parent), target)
    return ntpath.normpath(target)


def _link_target(path: Path) -> str | None:
    try:
        return os.readlink(path)
    except OSError, ValueError:
        return None


def _path_prefixes(path: Path) -> Iterator[Path]:
    parts = path.parts
    if not parts:
        return
    prefix = Path(parts[0])
    for part in parts[1:]:
        prefix /= part
        yield prefix


def _check(cancelled: Cancel) -> None:
    if cancelled():
        raise DiscoveryCancelled


@dataclass
class DiscoveryContext:
    cancelled: Cancel
    os: OperatingSystem = CURRENT_OS
    allow_network: bool = False
    candidates: list[Candidate] = field(default_factory=list)
    issues: list[str] = field(default_factory=list)
    identities: dict[str, int] = field(default_factory=dict)
    entries: int = 0
    bytes_read: int = 0
    truncated: bool = False

    def allows_location(self, path: Path) -> bool:
        if self.allow_network or os.name != "nt":
            return True
        if _network_location(str(path)):
            self.issue(
                path, "refused as a network location; use manual folder selection"
            )
            return False

        current = path
        redirects = 0
        while True:
            parts = current.parts
            for index, prefix in enumerate(_path_prefixes(current)):
                try:
                    info = os.lstat(prefix)
                except FileNotFoundError, NotADirectoryError:
                    return True
                except OSError as error:
                    self.issue(
                        path,
                        f"could not safely inspect path ancestor {prefix}: {error}",
                    )
                    return False
                if not (
                    stat.S_ISLNK(info.st_mode)
                    or getattr(info, "st_file_attributes", 0)
                    & stat.FILE_ATTRIBUTE_REPARSE_POINT
                ):
                    continue
                target = _link_target(prefix)
                if target is None:
                    continue
                normalized = _normalize_link_target(target, prefix.parent)
                if _network_location(normalized):
                    self.issue(
                        path,
                        "refused as a network location (link target); "
                        "use manual folder selection",
                    )
                    return False
                redirects += 1
                if redirects > _MAX_LINK_REDIRECTS:
                    self.issue(path, "refused: too many links")
                    return False
                remainder = parts[index + 2 :]
                current = Path(ntpath.join(normalized, *remainder))
                break
            else:
                return True

    def step(self) -> None:
        _check(self.cancelled)
        if self.entries >= _MAX_ENTRIES:
            raise _LimitReached
        self.entries += 1

    def issue(self, location: object, detail: str) -> None:
        self.issues.append(f"{location}: {detail}")

    def add(self, location: object, name: object, source: Source) -> None:
        _check(self.cancelled)
        if not isinstance(location, (str, Path)) or not str(location).strip():
            self.issue(source, "missing or invalid installation path")
            return
        path = Path(location)
        if not _valid_path(path):
            self.issue(source, "invalid installation path")
            return
        if not self.allows_location(path):
            return
        label = path.name
        if isinstance(name, str) and name.strip():
            if _valid_text(name):
                label = name
            else:
                self.issue(source, "invalid installation display name")
        candidate, identity = _candidate(path, label, source)
        if identity is not None and identity in self.identities:
            index = self.identities[identity]
            previous = self.candidates[index]
            if source not in previous.sources:
                self.candidates[index] = replace(
                    previous, sources=(*previous.sources, source)
                )
        else:
            if identity is not None:
                self.identities[identity] = len(self.candidates)
            self.candidates.append(candidate)

    def read(self, path: Path) -> str:
        _check(self.cancelled)
        remaining = _MAX_TOTAL_METADATA - self.bytes_read
        if remaining <= 0:
            raise _LimitReached
        limit = min(remaining, _MAX_METADATA)
        parent = path.parent.lstat()
        if not _ordinary(parent) or not stat.S_ISDIR(parent.st_mode):
            raise ValueError("metadata parent is not an ordinary directory")
        info = path.lstat()
        if not _ordinary(info) or not stat.S_ISREG(info.st_mode):
            raise ValueError("metadata is not an ordinary file")
        if info.st_size > limit:
            self.truncated = True
            raise ValueError("metadata exceeds read limit")
        with path.open("rb", buffering=0) as stream:
            raw = stream.read(limit + 1)
        self.bytes_read += len(raw)
        _check(self.cancelled)
        if len(raw) > limit:
            self.truncated = True
            raise ValueError("metadata exceeds read limit")
        return raw.decode("utf-8-sig")

    def files(self, directory: Path) -> Iterator[Path]:
        _check(self.cancelled)
        try:
            info = directory.lstat()
            if not _ordinary(info) or not stat.S_ISDIR(info.st_mode):
                raise ValueError("metadata directory is not an ordinary directory")
            with os.scandir(directory) as entries:
                for entry in entries:
                    self.step()
                    yield Path(entry.path)
        except (OSError, ValueError) as error:
            self.issue(directory, str(error))


def _ordinary(info: os.stat_result) -> bool:
    # Do not follow symlinks or Windows junctions/reparse points during probes.
    return not (
        stat.S_ISLNK(info.st_mode)
        or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    )


def _valid_text(value: str) -> bool:
    return "\x00" not in value and not any(
        0xD800 <= ord(char) <= 0xDFFF for char in value
    )


def _valid_component(value: str) -> bool:
    """Accept one ordinary host-filesystem path component, not a path."""
    if (
        not value.strip()
        or value in (".", "..")
        or "/" in value
        or not _valid_text(value)
    ):
        return False
    if os.name == "nt":
        return "\\" not in value and ":" not in value and not ntpath.isreserved(value)
    return True


def _valid_path(path: Path) -> bool:
    if not path.is_absolute() or ".." in path.parts or not _valid_text(str(path)):
        return False
    if os.name == "nt":
        if path.anchor.startswith(("\\\\?\\", "\\\\.\\")):
            return False
        if any(ntpath.isreserved(part) for part in path.parts[1:]):
            return False
    return True


def _candidate(path: Path, name: str, source: Source) -> tuple[Candidate, str | None]:
    try:
        identity = path.resolve(strict=True)
        if not stat.S_ISDIR(identity.stat().st_mode):
            return Candidate(path, name, (source,), "missing"), None
    except FileNotFoundError, NotADirectoryError:
        return Candidate(path, name, (source,), "missing"), None
    except OSError, RuntimeError, ValueError:
        return Candidate(path, name, (source,), "inaccessible"), None
    return Candidate(path, name, (source,), "available"), str(identity)


def _object(value: object) -> dict[str, object]:
    if not isinstance(value, dict):
        raise ValueError("expected metadata object")
    return value
