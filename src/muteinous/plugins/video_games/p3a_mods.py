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
    NO_ROUTE = "no-mod-route"
    CONFLICT = "mod-conflict"


@dataclass(frozen=True, slots=True)
class ModCheck:
    destination: str | None
    problems: Mapping[str, ModProblem]


def check_mod_route(
    game: Path,
    lines: Mapping[str, tuple[str, str]],
    *,
    managed: Callable[[str], bool] = lambda _relative: False,
) -> ModCheck:
    if not lines:
        return ModCheck(None, {})

    def no_route() -> ModCheck:
        return ModCheck(None, {line_id: ModProblem.NO_ROUTE for line_id in lines})

    try:
        game_items = list(game.iterdir())
    except OSError:
        return no_route()

    tool_found = False
    for item in game_items:
        if item.name.casefold() != ARCHIVE_TOOL.casefold():
            continue
        try:
            item_stat = item.lstat()
        except OSError:
            continue
        if stat.S_ISREG(item_stat.st_mode):
            tool_found = True
            break
    if not tool_found:
        return no_route()

    folders = [
        item for item in game_items if item.name.casefold() == MOD_FOLDER.casefold()
    ]
    if not folders:
        folder_name = MOD_FOLDER
        folder_path = game / folder_name
        mod_items: list[Path] = []
    elif len(folders) == 1:
        folder_path = folders[0]
        try:
            folder_stat = folder_path.lstat()
            if not stat.S_ISDIR(folder_stat.st_mode) or getattr(
                folder_stat, "st_file_attributes", 0
            ) & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400):
                return no_route()
            mod_items = list(folder_path.iterdir())
        except OSError:
            return no_route()
        folder_name = folder_path.name
    else:
        return no_route()

    destination = f"{folder_name}/{MOD_FILE}"

    def archive_files(items: list[Path]) -> list[tuple[str, Path]]:
        found: list[tuple[str, Path]] = []
        for item in items:
            try:
                if (
                    not stat.S_ISREG(item.lstat().st_mode)
                    or item.suffix.casefold() != ".p3a"
                ):
                    continue
            except OSError:
                continue
            relative = item.relative_to(game).as_posix()
            if not managed(relative):
                found.append((relative, item))
        return found

    base_archives = archive_files(game_items)
    mod_archives = archive_files(mod_items)

    if any(
        Path(relative).name.casefold() == MOD_FILE.casefold()
        for relative, _ in mod_archives
    ):
        return ModCheck(
            destination, {line_id: ModProblem.CONFLICT for line_id in lines}
        )

    directories: dict[str, P3ADirectory] = {}
    name_counts: dict[str, Counter[str]] = {}
    unreadable: set[str] = set()
    all_archives = base_archives + mod_archives
    for relative, path in all_archives:
        try:
            with path.open("rb") as stream:
                directory = read_p3a(stream, os.fstat(stream.fileno()).st_size)
        except OSError, MalformedFormat, UnsupportedFormat:
            unreadable.add(relative.casefold())
        else:
            directories[relative.casefold()] = directory
            name_counts[relative.casefold()] = Counter(
                name.casefold()
                for name in (
                    [entry.name for entry in directory.entries]
                    + [problem_name for problem_name, _ in directory.problems]
                )
            )

    problems: dict[str, ModProblem] = {}
    for line_id, (archive, entry_name) in lines.items():
        if "/" in archive or "\\" in archive:
            problems[line_id] = ModProblem.NO_ROUTE
            continue
        source_matches = [
            relative
            for relative, _ in base_archives
            if Path(relative).name.casefold() == archive.casefold()
        ]
        if not source_matches:
            problems[line_id] = ModProblem.NO_ROUTE
            continue
        source = source_matches[0].casefold()
        if source in unreadable:
            problems[line_id] = ModProblem.NO_ROUTE
            continue
        own_directory = directories.get(source)
        if own_directory is None or own_directory.version != 1200:
            problems[line_id] = ModProblem.NO_ROUTE
            continue
        name = entry_name.casefold()
        if name_counts[source][name] > 1:
            problems[line_id] = ModProblem.CONFLICT
            continue
        if any(
            relative.casefold() in unreadable
            for relative, _ in all_archives
            if relative.casefold() != source
        ):
            problems[line_id] = ModProblem.CONFLICT
            continue
        conflict = False
        for relative, _ in all_archives:
            key = relative.casefold()
            if key == source or key in unreadable:
                continue
            if name_counts[key][name]:
                conflict = True
                break
        if conflict:
            problems[line_id] = ModProblem.CONFLICT

    return ModCheck(destination, problems)
