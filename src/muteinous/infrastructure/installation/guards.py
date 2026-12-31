"""Generic process, freshness, anti-cheat and access gates."""

from __future__ import annotations

import os
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from muteinous.infrastructure.installation.errors import InstallBlocked
from muteinous.infrastructure.installation.manifest import Manifest
from muteinous.infrastructure.installation.plan import InstallPlan, ReplaceFile
from muteinous.infrastructure.installation.results import (
    Block,
    BlockKind,
    Confirmation,
    ConfirmationKind,
    GuardReport,
    GuardWarning,
    WarningKind,
)
from muteinous.infrastructure.installation.survey import (
    GameSurvey,
    StampedFile,
    survey_game,
)
from muteinous.infrastructure.platform.windows_access import (
    Access,
    directory_access,
    file_access,
)
from muteinous.infrastructure.platform.windows_processes import (
    RunningProcess,
    running_processes,
)
from muteinous.infrastructure.sources.fingerprints import fingerprint_file

_UNSUPPORTED_SYSTEM_BLOCK = Block(
    BlockKind.UNSUPPORTED_SYSTEM,
    "Installing and restoring censoring are supported on Windows only.",
)


class GameSystem(Protocol):
    def supported(self) -> bool: ...
    def processes(self) -> tuple[RunningProcess, ...]: ...
    def file_access(self, path: Path) -> Access: ...
    def directory_access(self, path: Path) -> Access: ...


class WindowsGameSystem:
    def supported(self) -> bool:
        return sys.platform == "win32"

    def processes(self) -> tuple[RunningProcess, ...]:
        return running_processes()

    def file_access(self, path: Path) -> Access:
        return file_access(path)

    def directory_access(self, path: Path) -> Access:
        return directory_access(path)


def running_block(
    root: Path,
    system: GameSystem,
    program_files: tuple[StampedFile, ...],
    realpath_cache: dict[str, str],
) -> Block | None:
    names = {
        item.path.rsplit("/", 1)[-1].casefold()
        for item in program_files
        if item.path.casefold().endswith(".exe")
    }
    try:
        processes = system.processes()
    except OSError:
        return Block(
            BlockKind.RUNNING_UNKNOWN,
            "The game's running state could not be established.",
        )
    root_norm = os.path.normcase(os.path.realpath(root))
    prefix = root_norm.rstrip(os.sep) + os.sep
    running: set[str] = set()
    uncertain = False
    for process in processes:
        if process.path is None:
            if process.name.casefold() in names:
                uncertain = True
            continue
        path = os.path.normcase(os.path.abspath(process.path))
        if process.path not in realpath_cache:
            realpath_cache[process.path] = os.path.normcase(
                os.path.realpath(process.path)
            )
        if path.startswith(prefix) or realpath_cache[process.path].startswith(prefix):
            running.add(process.name)
    if running:
        return Block(
            BlockKind.GAME_RUNNING,
            "Close the running game before installing or restoring; Muteinous will not stop it.",
            tuple(sorted(running, key=str.casefold)),
        )
    if uncertain:
        return Block(
            BlockKind.RUNNING_UNKNOWN,
            "A process may be the game, but its location could not be established.",
        )
    if not names:
        return Block(
            BlockKind.RUNNING_UNKNOWN,
            "No program was found in the game folder; choose the game's main folder.",
        )
    return None


class RunningGuard:
    def __init__(
        self,
        root: Path,
        system: GameSystem,
        programs: tuple[StampedFile, ...],
        recheck_seconds: float,
        realpath_cache: dict[str, str] | None = None,
    ) -> None:
        self.root = root
        self.system = system
        self.programs = programs
        self.recheck_seconds = recheck_seconds
        self.last = float("-inf")
        self.realpath_cache = realpath_cache if realpath_cache is not None else {}

    def now(self) -> None:
        self.last = time.monotonic()
        block = running_block(
            self.root, self.system, self.programs, self.realpath_cache
        )
        if block:
            raise InstallBlocked(GuardReport(blocks=(block,)))

    def __call__(self) -> None:
        if time.monotonic() - self.last >= self.recheck_seconds:
            self.now()


@dataclass(frozen=True)
class Assessment:
    report: GuardReport
    programs: tuple[StampedFile, ...]


def _stamp_map(items: tuple[StampedFile, ...]) -> dict[str, StampedFile]:
    return {item.path.casefold(): item for item in items}


def _same_stamp(left: StampedFile | None, right: StampedFile | None) -> bool:
    if left is None or right is None:
        return left is right
    return (
        left.path.casefold() == right.path.casefold()
        and left.size == right.size
        and left.modified_ns == right.modified_ns
    )


def _changed_since_scan(
    root: Path,
    plan: InstallPlan,
    survey: GameSurvey,
    previous: Manifest | None,
) -> tuple[str, ...]:
    replaced = {
        operation.destination.casefold(): operation
        for operation in plan.operations
        if isinstance(operation, ReplaceFile)
    }
    scanned_programs = _stamp_map(plan.scanned.programs)
    current_programs = _stamp_map(survey.programs)
    for key in replaced:
        scanned_programs.pop(key, None)
        current_programs.pop(key, None)
    changes: set[str] = set()
    for key in scanned_programs.keys() | current_programs.keys():
        old = scanned_programs.get(key)
        new = current_programs.get(key)
        if not _same_stamp(old, new):
            changed = new if new is not None else old
            if changed is not None:
                changes.add(changed.path)
    for old in plan.scanned.sources:
        if old.path.casefold() in replaced:
            continue
        path = root.joinpath(*old.path.split("/"))
        try:
            info = path.lstat()
            current = StampedFile(old.path, info.st_size, info.st_mtime_ns)
        except OSError:
            current = None
        if current != old:
            changes.add(old.path)
    for destination, operation in replaced.items():
        path = root.joinpath(*destination.split("/"))
        try:
            actual = fingerprint_file(path)
        except OSError:
            actual = None
        if actual != operation.original_fingerprint:
            changes.add(operation.destination)
        else:
            changes.discard(operation.destination)
    if previous is not None and previous.state == "restored":
        previous_replaced = {
            item.destination.casefold(): item
            for item in previous.files
            if item.operation == "replace"
        }
        for changed_path in tuple(changes):
            record = previous_replaced.get(changed_path.casefold())
            if record is not None:
                path = root.joinpath(*record.destination.split("/"))
                try:
                    if fingerprint_file(path) == record.original:
                        changes.discard(changed_path)
                except OSError:
                    pass
    return tuple(sorted(changes, key=str.casefold))


def access_blocks(
    root: Path,
    system: GameSystem,
    destinations: tuple[str, ...],
) -> tuple[Block, ...]:
    grouped: dict[BlockKind, set[str]] = {}
    parents: dict[Path, set[str]] = {}
    for relative in destinations:
        target = root.joinpath(*relative.split("/"))
        if target.is_file():
            try:
                mode = target.lstat().st_mode
            except OSError:
                mode = 0
            if mode and not mode & 0o222:
                grouped.setdefault(BlockKind.FILE_READ_ONLY, set()).add(relative)
            else:
                access = system.file_access(target)
                kind = {
                    Access.DENIED: BlockKind.ADMINISTRATOR_RIGHTS,
                    Access.IN_USE: BlockKind.FILE_IN_USE,
                    Access.UNKNOWN: BlockKind.ACCESS_UNKNOWN,
                }.get(access)
                if kind:
                    grouped.setdefault(kind, set()).add(relative)
        parent = target.parent
        while parent != root and not parent.exists():
            parent = parent.parent
        parents.setdefault(parent, set()).add(relative)
    for parent, relatives in parents.items():
        access = system.directory_access(parent)
        kind = {
            Access.DENIED: BlockKind.ADMINISTRATOR_RIGHTS,
            Access.IN_USE: BlockKind.FILE_IN_USE,
            Access.UNKNOWN: BlockKind.ACCESS_UNKNOWN,
        }.get(access)
        if kind:
            grouped.setdefault(kind, set()).update(relatives)
    messages = {
        BlockKind.ADMINISTRATOR_RIGHTS: "The game folder needs administrator rights; Muteinous does not raise its own rights.",
        BlockKind.FILE_READ_ONLY: "A destination file is read-only.",
        BlockKind.FILE_IN_USE: "A destination file or folder is in use.",
        BlockKind.ACCESS_UNKNOWN: "Access to a destination file or folder could not be established.",
    }
    return tuple(
        Block(kind, messages[kind], tuple(sorted(items, key=str.casefold)))
        for kind, items in grouped.items()
    )


def assess_apply(
    root: Path,
    system: GameSystem,
    plan: InstallPlan,
    previous: Manifest | None = None,
) -> Assessment:
    if not system.supported():
        return Assessment(
            GuardReport(blocks=(_UNSUPPORTED_SYSTEM_BLOCK,)),
            (),
        )
    survey = survey_game(root)
    programs = survey.programs
    run = running_block(root, system, programs, {})
    blocks: list[Block] = [run] if run else []
    if survey.unreadable:
        blocks.append(
            Block(
                BlockKind.FOLDER_UNREADABLE,
                "Some game files or folders could not be read.",
                survey.unreadable,
            )
        )
    confirmations: list[Confirmation] = []
    changed = _changed_since_scan(root, plan, survey, previous)
    if changed:
        blocks.append(
            Block(
                BlockKind.GAME_UPDATED,
                "The game's files changed since scan, probably because of a game update. Scan the game again.",
                changed,
            )
        )
    destinations = tuple(operation.destination for operation in plan.operations)
    blocks.extend(access_blocks(root, system, destinations))
    if survey.anti_cheat:
        confirmations.append(
            Confirmation(
                ConfirmationKind.ANTI_CHEAT,
                "This game appears to use anti-cheat; changed files may stop it starting or result in an online account ban.",
                survey.anti_cheat,
            )
        )
    if plan.experimental:
        confirmations.append(
            Confirmation(
                ConfirmationKind.UNPROVEN_LOADING,
                "It is not proven that this game loads changed or added files; it may have no effect or the game may refuse it. Restore puts saved originals back and removes added files.",
                destinations,
            )
        )
    return Assessment(GuardReport(tuple(blocks), tuple(confirmations)), programs)


def assess_restore(root: Path, system: GameSystem, manifest: Manifest) -> Assessment:
    if not system.supported():
        return Assessment(
            GuardReport(blocks=(_UNSUPPORTED_SYSTEM_BLOCK,)),
            manifest.program_files,
        )
    survey = survey_game(root)
    programs = {item.path.casefold(): item for item in survey.programs}
    programs.update(_stamp_map(manifest.program_files))
    blocks: list[Block] = []
    running = running_block(root, system, tuple(programs.values()), {})
    if running:
        blocks.append(running)
    relevant: set[str] = {"."}
    for relative in (
        *(record.destination for record in manifest.files),
        *manifest.created_directories,
    ):
        parts = relative.split("/")
        relevant.update(
            "/".join(parts[:length]).casefold() for length in range(1, len(parts) + 1)
        )
    unreadable = tuple(
        path for path in survey.unreadable if path.casefold() in relevant
    )
    if unreadable:
        blocks.append(
            Block(
                BlockKind.FOLDER_UNREADABLE,
                "A game folder or file that restore needs could not be read.",
                tuple(sorted(unreadable, key=str.casefold)),
            )
        )
    return Assessment(GuardReport(tuple(blocks)), tuple(programs.values()))


def installation_warning(
    root: Path,
    manifest: Manifest,
    changed_managed: tuple[str, ...],
) -> GuardWarning | None:
    changed = set(changed_managed)
    if manifest.state == "restored":
        return None
    survey = survey_game(root)
    unreadable = tuple(path.casefold().rstrip("/") for path in survey.unreadable)
    managed = {item.destination.casefold() for item in manifest.files}
    stamped = _stamp_map(manifest.program_files)
    current = {
        item.path.casefold(): item
        for item in survey.programs
        if item.path.casefold() not in managed
        and not any(
            path == "."
            or item.path.casefold() == path
            or item.path.casefold().startswith(f"{path}/")
            for path in unreadable
        )
    }
    comparable = {
        key: item
        for key, item in stamped.items()
        if not any(
            path == "."
            or item.path.casefold() == path
            or item.path.casefold().startswith(f"{path}/")
            for path in unreadable
        )
    }
    for key in comparable.keys() | current.keys():
        if not _same_stamp(comparable.get(key), current.get(key)):
            item = current.get(key) or comparable.get(key)
            if item is not None:
                changed.add(item.path)
    if not changed:
        return None
    return GuardWarning(
        WarningKind.GAME_UPDATED_SINCE_INSTALL,
        "The game's files changed since censorship was applied, probably an update or repair; only files that still hold Muteinous's changes are restored.",
        tuple(sorted(changed, key=str.casefold)),
    )
