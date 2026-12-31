"""Bounded single-walk game-folder survey and freshness stamps."""

from __future__ import annotations

import json
import os
import stat
from dataclasses import dataclass, field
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
    files: tuple[StampedFile, ...] | None = field(default=None, compare=False)


def serialize_game_stamp(stamp: GameStamp) -> bytes:
    """Serialize a game stamp in a canonical, versioned representation."""
    value: dict[str, object] = {
        "schema": 1 if stamp.files is None else 2,
        "programs": [_stamped_file_value(item) for item in stamp.programs],
        "sources": [_stamped_file_value(item) for item in stamp.sources],
    }
    if stamp.files is not None:
        value["files"] = [_stamped_file_value(item) for item in stamp.files]
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8", "surrogatepass")


def deserialize_game_stamp(raw: bytes) -> GameStamp:
    """Decode a strictly validated game stamp."""
    try:
        value = json.loads(raw)
        schema = value.get("schema") if isinstance(value, dict) else None
        expected = (
            {"schema", "programs", "sources"}
            if schema == 1
            else {"schema", "programs", "sources", "files"}
        )
        if (
            not isinstance(value, dict)
            or set(value) != expected
            or type(value["schema"]) is not int
            or value["schema"] not in {1, 2}
        ):
            raise ValueError("Invalid game stamp")
        programs = _decode_stamped_files(value["programs"], validate_paths=False)
        sources = _decode_stamped_files(value["sources"], validate_paths=True)
        files = (
            _decode_stamped_files(
                value["files"], validate_paths=False, validate_mtime=False
            )
            if schema == 2
            else None
        )
        stamp = GameStamp(programs, sources, files)
        if serialize_game_stamp(stamp) != raw:
            raise ValueError("Noncanonical game stamp")
        return stamp
    except (UnicodeError, json.JSONDecodeError, KeyError, TypeError, ValueError) as exc:
        raise InstallationError("Invalid serialized game stamp") from exc


def _stamped_file_value(item: StampedFile) -> dict[str, object]:
    return {"path": item.path, "size": item.size, "modified_ns": item.modified_ns}


def _decode_stamped_files(
    value: object, *, validate_paths: bool, validate_mtime: bool = True
) -> tuple[StampedFile, ...]:
    if not isinstance(value, list):
        raise ValueError("Invalid stamped file list")
    result = []
    for item in value:
        if (
            not isinstance(item, dict)
            or set(item) != {"path", "size", "modified_ns"}
            or not isinstance(item["path"], str)
            or not item["path"]
            or type(item["size"]) is not int
            or item["size"] < 0
            or type(item["modified_ns"]) is not int
            or (validate_mtime and item["modified_ns"] < 0)
        ):
            raise ValueError("Invalid stamped file")
        if validate_paths:
            validate_destination(item["path"])
        result.append(StampedFile(item["path"], item["size"], item["modified_ns"]))
    return tuple(result)


@dataclass(frozen=True)
class GameSurvey:
    programs: tuple[StampedFile, ...]
    anti_cheat: tuple[str, ...]
    unreadable: tuple[str, ...]
    files: tuple[StampedFile, ...] = ()


def survey_game(root: Path) -> GameSurvey:
    programs: list[StampedFile] = []
    anti: list[str] = []
    unreadable: list[str] = []
    files: list[StampedFile] = []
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
                    files.append(StampedFile(rel, info.st_size, info.st_mtime_ns))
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
        tuple(sorted(files, key=lambda x: x.path.casefold())),
    )


def stamp_game(game_root: Path, sources: Iterable[str] = ()) -> GameStamp:
    return _stamp_game_from_survey(game_root, sources, survey_game(game_root))


def _stamp_game_from_survey(
    game_root: Path, sources: Iterable[str], survey: GameSurvey
) -> GameStamp:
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


def stamp_survey(
    game_root: Path, sources: Iterable[str], survey: GameSurvey
) -> GameStamp:
    """Create a stamp using an already captured survey."""
    return _stamp_game_from_survey(game_root, sources, survey)
