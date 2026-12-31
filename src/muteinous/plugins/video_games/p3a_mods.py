"""Recognise the P3A mod-archive route from the files in a game folder."""

from __future__ import annotations

import os
import stat
from collections import Counter
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

from muteinous.plugins.video_games.formats.containers.p3a import P3ADirectory, read_p3a
from muteinous.plugins.video_games.formats.errors import (
    MalformedFormat,
    UnsupportedFormat,
)

ARCHIVE_TOOL = "p3a_tool.exe"
MOD_FOLDER = "mods"
MOD_FILE = "muteinous.p3a"


class ModProblem(StrEnum):
    UNUSABLE = "unusable-archive"
    CONFLICT = "mod-conflict"


@dataclass(frozen=True, slots=True)
class ModCheck:
    destination: str | None
    problems: Mapping[str, ModProblem]
    rewrites: frozenset[str] = frozenset()


def _read_archive(path: Path) -> P3ADirectory | None:
    errors = (OSError, MalformedFormat, UnsupportedFormat)
    try:
        with path.open("rb") as stream:
            return read_p3a(stream, os.fstat(stream.fileno()).st_size)
    except errors:
        return None


def _entry_counts(directory: P3ADirectory) -> Counter[str]:
    names = [entry.name for entry in directory.entries]
    names.extend(name for name, _ in directory.problems)
    return Counter(name.replace("\\", "/").casefold() for name in names)


def _is_link_or_reparse(entry: os.DirEntry[str]) -> bool:
    info = entry.stat(follow_symlinks=False)
    return stat.S_ISLNK(info.st_mode) or bool(
        getattr(info, "st_file_attributes", 0)
        & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
    )


def _walk_files(game: Path) -> tuple[dict[str, Path], bool]:
    files: dict[str, Path] = {}
    complete = True

    def visit(folder: Path, relative: str) -> None:
        nonlocal complete
        try:
            with os.scandir(folder) as iterator:
                entries = list(iterator)
        except OSError:
            complete = False
            return
        for entry in entries:
            child_relative = f"{relative}/{entry.name}" if relative else entry.name
            try:
                item_stat = entry.stat(follow_symlinks=False)
                linked = _is_link_or_reparse(entry)
                if linked:
                    target_stat = entry.stat(follow_symlinks=True)
                    if stat.S_ISDIR(target_stat.st_mode):
                        complete = False
                    elif stat.S_ISREG(target_stat.st_mode):
                        files[child_relative] = Path(entry.path)
                    continue
                if stat.S_ISDIR(item_stat.st_mode):
                    visit(Path(entry.path), child_relative)
                elif stat.S_ISREG(item_stat.st_mode):
                    files[child_relative] = Path(entry.path)
            except OSError:
                complete = False

    visit(game, "")
    return files, complete


def check_mod_route(
    game: Path,
    lines: Mapping[str, tuple[str, str]],
    *,
    managed: Callable[[str], bool] = lambda _relative: False,
) -> ModCheck:
    if not lines:
        return ModCheck(None, {})

    try:
        game_items = list(game.iterdir())
    except OSError:
        return ModCheck(None, {line_id: ModProblem.UNUSABLE for line_id in lines})

    tool_found = any(
        item.name.casefold() == ARCHIVE_TOOL.casefold() and _is_regular_file(item)
        for item in game_items
    )
    folders = [
        item for item in game_items if item.name.casefold() == MOD_FOLDER.casefold()
    ]
    folder_name: str | None = None
    folder_usable = False
    if not folders:
        folder_usable = True
        folder_name = MOD_FOLDER
    elif len(folders) == 1:
        folder = folders[0]
        try:
            info = folder.lstat()
            if stat.S_ISDIR(info.st_mode) and not (
                getattr(info, "st_file_attributes", 0)
                & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
            ):
                list(folder.iterdir())  # Ensure the existing folder is listable.
                folder_usable = True
                folder_name = folder.name
        except OSError:
            pass
    destination = f"{folder_name}/{MOD_FILE}" if tool_found and folder_usable else None

    files, complete = _walk_files(game)
    folded_files = {relative.casefold() for relative in files}
    directories: dict[str, P3ADirectory | None] = {
        relative: _read_archive(path)
        for relative, path in files.items()
        if not managed(relative) and Path(relative).suffix.casefold() == ".p3a"
    }
    counts = {
        key: _entry_counts(directory)
        for key, directory in directories.items()
        if directory is not None
    }
    mod_file_exists = any(
        relative.casefold() == f"{MOD_FOLDER}/{MOD_FILE}" for relative in directories
    )

    problems: dict[str, ModProblem] = {}
    rewrites: set[str] = set()
    for line_id, (archive, entry_name) in lines.items():
        source_dir = directories.get(archive)
        if source_dir is None:
            problems[line_id] = ModProblem.UNUSABLE
            continue
        mod_route = (
            destination is not None
            and "/" not in archive
            and source_dir.version == 1200
        )
        name = entry_name.replace("\\", "/").casefold()
        parent = str(Path(archive).parent).replace("\\", "/").casefold()
        if parent == ".":
            parent = ""
        loose = (
            name in folded_files
            or f"mods/{name}" in folded_files
            or (f"{parent}/{name}" if parent else name) in folded_files
        )
        conflict = (
            not complete
            or any(
                value is None for key, value in directories.items() if key != archive
            )
            or counts[archive][name] > 1
            or any(
                key != archive and counts.get(key, Counter())[name]
                for key in directories
            )
            or loose
            or (mod_route and mod_file_exists)
        )
        if conflict:
            problems[line_id] = ModProblem.CONFLICT
        elif not mod_route:
            rewrites.add(line_id)

    return ModCheck(destination, problems, frozenset(rewrites))


def _is_regular_file(path: Path) -> bool:
    try:
        return stat.S_ISREG(path.lstat().st_mode)
    except OSError:
        return False
