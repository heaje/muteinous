"""Bounded single-walk game-folder survey and freshness stamps."""

from __future__ import annotations

import os
import stat
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

from muteinous.infrastructure.installation.errors import (
    InstallationError,
    InstallBlocked,
)
from muteinous.infrastructure.installation.paths import validate_destination
from muteinous.infrastructure.installation.results import Block, BlockKind, GuardReport

_FOLDERS = {
    name.casefold()
    for name in (
        "EasyAntiCheat",
        "EasyAntiCheat_EOS",
        "BattlEye",
        "GameGuard",
        "XIGNCODE",
        "XIGNCODE3",
        "AntiCheatExpert",
        "HShield",
    )
}
_FILES = {
    name.casefold()
    for name in (
        "EasyAntiCheat.exe",
        "EasyAntiCheat_x64.dll",
        "EasyAntiCheat_x86.dll",
        "EasyAntiCheat_Setup.exe",
        "EasyAntiCheat_EOS_Setup.exe",
        "start_protected_game.exe",
        "BEClient.dll",
        "BEClient_x64.dll",
        "BEService.exe",
        "BEService_x64.exe",
        "GameGuard.des",
        "x3.xem",
        "EhSvc.dll",
        "pbcl.dll",
        "pbsv.dll",
        "pbsvc.exe",
        "EAAntiCheat.GameServiceLauncher.exe",
        "EAAntiCheat.Installer.exe",
    )
}


@dataclass(frozen=True)
class StampedFile:
    path: str
    size: int
    modified_ns: int


@dataclass(frozen=True)
class GameStamp:
    programs: tuple[StampedFile, ...]
    sources: tuple[StampedFile, ...] = ()


@dataclass(frozen=True)
class GameSurvey:
    programs: tuple[StampedFile, ...]
    anti_cheat: tuple[str, ...]
    unreadable: tuple[str, ...]


def survey_game(root: Path) -> GameSurvey:
    programs: list[StampedFile] = []
    anti: list[str] = []
    unreadable: list[str] = []
    stack = [root]
    anti_roots: list[Path] = []
    while stack:
        folder = stack.pop()
        try:
            with os.scandir(folder) as scan:
                entries = list(scan)
        except OSError:
            unreadable.append(folder.relative_to(root).as_posix() or ".")
            continue
        for entry in entries:
            rel = Path(entry.path).relative_to(root).as_posix()
            try:
                info = entry.stat(follow_symlinks=False)
                if stat.S_ISLNK(info.st_mode) or getattr(
                    info, "st_file_attributes", 0
                ) & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0):
                    continue
                if stat.S_ISDIR(info.st_mode):
                    inside_anti = any(
                        Path(entry.path).is_relative_to(base) for base in anti_roots
                    )
                    if entry.name.casefold() in _FOLDERS:
                        if not inside_anti:
                            anti.append(rel)
                        anti_roots.append(Path(entry.path))
                    stack.append(Path(entry.path))
                elif stat.S_ISREG(info.st_mode):
                    path = Path(entry.path)
                    inside_anti = any(path.is_relative_to(base) for base in anti_roots)
                    if entry.name.casefold() in _FILES and not inside_anti:
                        anti.append(rel)
                    if entry.name.casefold().endswith((".exe", ".dll")):
                        programs.append(
                            StampedFile(rel, info.st_size, info.st_mtime_ns)
                        )
            except OSError:
                unreadable.append(rel)
    return GameSurvey(
        tuple(sorted(programs, key=lambda x: x.path.casefold())),
        tuple(sorted(set(anti), key=str.casefold)),
        tuple(sorted(set(unreadable), key=str.casefold)),
    )


def stamp_game(game_root: Path, sources: Iterable[str] = ()) -> GameStamp:
    survey = survey_game(game_root)
    if survey.unreadable:
        raise InstallBlocked(
            GuardReport(
                blocks=(
                    Block(
                        BlockKind.FOLDER_UNREADABLE,
                        "Some game files or folders could not be read.",
                        survey.unreadable,
                    ),
                )
            )
        )
    stamped = []
    for relative in sources:
        parts = validate_destination(relative)
        path = game_root.joinpath(*parts)
        try:
            info = path.lstat()
        except OSError as exc:
            raise InstallationError(f"Cannot stamp source {relative}: {exc}") from exc
        if not stat.S_ISREG(info.st_mode) or stat.S_ISLNK(info.st_mode):
            raise InstallationError(f"Invalid stamped source: {relative}")
        stamped.append(StampedFile(relative, info.st_size, info.st_mtime_ns))
    return GameStamp(survey.programs, tuple(stamped))
