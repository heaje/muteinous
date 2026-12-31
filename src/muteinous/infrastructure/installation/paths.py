"""Filesystem path validation shared by apply, verify, and restore."""

from __future__ import annotations

import os
import stat
import sys
from dataclasses import dataclass
from pathlib import Path

from muteinous.infrastructure.installation.errors import (
    InstallationError,
    InstallBlocked,
)
from muteinous.infrastructure.installation.results import Block, BlockKind, GuardReport
from muteinous.infrastructure.platform.directory_entry import matching_names
from muteinous.infrastructure.platform.installation_volume import volume_problem
from muteinous.infrastructure.storage._filesystem import (
    StorageError,
    _reject_alternate_streams,
    safe_name,
)


@dataclass(frozen=True)
class Destination:
    relative: str
    path: Path
    exists: bool


def validate_root(game_root: Path, app_root: Path) -> tuple[Path, Path]:
    """Resolve and validate the game and application roots."""
    if not game_root.is_absolute():
        raise InstallationError("Game root must be absolute.")
    try:
        root = Path(os.path.realpath(game_root, strict=True))
        app = Path(os.path.realpath(app_root, strict=False))
    except OSError as exc:
        raise InstallationError(f"Cannot resolve installation root: {exc}") from exc
    if not root.is_dir() or root == Path(root.anchor):
        raise InstallationError("Game root must be a non-root directory.")
    if root == app or root in app.parents or app in root.parents:
        raise InstallationError("Game root and application root must be separate.")
    problem = volume_problem(root)
    if problem is not None:
        raise InstallBlocked(
            GuardReport(
                blocks=(
                    Block(
                        BlockKind.UNSUPPORTED_DRIVE,
                        (
                            "Muteinous can only change games on a local NTFS drive."
                            if sys.platform == "win32"
                            else "Muteinous can only change games on a supported local drive. "
                            + problem
                        ),
                    ),
                )
            )
        )
    for app_path in (app, app / "installations"):
        problem = volume_problem(app_path)
        if problem is not None:
            raise InstallationError(problem)
    return root, app


def validate_destination(destination: str) -> tuple[str, ...]:
    """Validate and return a relative, slash-separated destination."""
    if (
        not isinstance(destination, str)
        or not destination
        or destination.startswith("/")
        or "\\" in destination
    ):
        raise InstallationError(f"Invalid relative destination: {destination!r}")
    parts = tuple(destination.split("/"))
    try:
        for part in parts:
            safe_name(part)
    except (StorageError, UnicodeError) as exc:
        raise InstallationError(f"Unsafe destination: {destination!r}") from exc
    return parts


def validate_destinations(destinations: tuple[str, ...]) -> None:
    """Reject duplicate, case-ambiguous, or nested plan destinations."""
    parsed = [(value, validate_destination(value)) for value in destinations]
    folded = {tuple(part.casefold() for part in parts) for _, parts in parsed}
    if len(folded) != len(parsed):
        raise InstallationError("Installation plan contains duplicate destinations.")
    for current in folded:
        if any(current[:length] in folded for length in range(1, len(current))):
            raise InstallationError(
                "One installation destination is a parent of another."
            )


def walk_destination(root: Path, destination: str) -> Destination:
    """Validate a destination below root and return its path and existence."""
    parts = validate_destination(destination)
    root_info = root.lstat()
    if not stat.S_ISDIR(root_info.st_mode) or stat.S_ISLNK(root_info.st_mode):
        raise InstallationError("Game root is not an ordinary directory.")
    device = root_info.st_dev
    current = root
    for index, part in enumerate(parts):
        matches = matching_names(current, part)
        if matches and matches != [part]:
            raise InstallationError(f"Case-mismatched destination: {destination}")
        child = current / part
        if not matches and os.path.lexists(child):
            raise InstallationError(f"Ambiguous filesystem path: {destination}")
        final = index == len(parts) - 1
        if not final:
            if not matches:
                return Destination(destination, root.joinpath(*parts), False)
            info = child.lstat()
            if (
                not stat.S_ISDIR(info.st_mode)
                or stat.S_ISLNK(info.st_mode)
                or getattr(info, "st_file_attributes", 0)
                & stat.FILE_ATTRIBUTE_REPARSE_POINT
                or info.st_dev != device
            ):
                raise InstallationError(f"Unsafe destination parent: {destination}")
            current = child
            continue
        if not matches:
            return Destination(destination, child, False)
        info = child.lstat()
        if (
            not stat.S_ISREG(info.st_mode)
            or stat.S_ISLNK(info.st_mode)
            or getattr(info, "st_file_attributes", 0)
            & stat.FILE_ATTRIBUTE_REPARSE_POINT
            or info.st_nlink != 1
            or info.st_dev != device
        ):
            raise InstallationError(f"Unsafe destination file: {destination}")
        try:
            _reject_alternate_streams(child)
        except StorageError as exc:
            raise InstallationError(f"Unsafe destination file: {destination}") from exc
        return Destination(destination, child, True)
    raise InstallationError(f"Invalid destination: {destination}")
