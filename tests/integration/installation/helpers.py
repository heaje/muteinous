from __future__ import annotations

import shutil
from pathlib import Path
from typing import TYPE_CHECKING

from muteinous.core.filtering.reevaluation import EditBasis
from muteinous.core.filtering.settings import AudioSettings
from muteinous.infrastructure.installation.plan import (
    AddFile,
    InstallPlan,
    ReplaceFile,
)
from muteinous.infrastructure.installation.scope import InstallScope
from muteinous.infrastructure.installation.survey import stamp_game
from muteinous.infrastructure.platform.windows_access import Access
from muteinous.infrastructure.platform.windows_processes import RunningProcess

if TYPE_CHECKING:
    from muteinous.infrastructure.installation.installer import Installer
from muteinous.infrastructure.sources.fingerprints import fingerprint_file
from muteinous.models.source import SourceAssetId, SourceFingerprint

SHA = "b" * 64


def snapshot(root: Path) -> tuple[tuple[str, bool, bytes | None], ...]:
    result: list[tuple[str, bool, bytes | None]] = []
    for path in sorted(root.rglob("*")):
        relative = path.relative_to(root).as_posix()
        if path.is_dir():
            result.append((relative, True, None))
        elif path.is_file():
            result.append((relative, False, path.read_bytes()))
    return tuple(result)


def make_plan(
    game: Path,
    staging: Path,
    *,
    replace: bool = True,
    add: bool = True,
    experimental: bool = False,
) -> InstallPlan:
    staging.mkdir(parents=True, exist_ok=True)
    program = game / "game.exe"
    program.parent.mkdir(parents=True, exist_ok=True)
    program.touch(exist_ok=True)
    operations: list[ReplaceFile | AddFile] = []
    if replace:
        original = game / "audio" / "original.bin"
        original.parent.mkdir(parents=True, exist_ok=True)
        if not original.exists():
            original.write_bytes(b"verified original bytes")
        staged = staging / "replacement.bin"
        staged.write_bytes(b"replacement bytes")
        operations.append(
            ReplaceFile(
                "audio/original.bin",
                staged,
                fingerprint_file(staged),
                fingerprint_file(original),
            )
        )
    if add:
        staged = staging / "new-mod.bin"
        staged.write_bytes(b"standalone mod bytes")
        operations.append(
            AddFile("mods/new/new-mod.bin", staged, fingerprint_file(staged))
        )
    basis = EditBasis(
        "content-id",
        SHA,
        SHA,
        SHA,
        SHA,
        {SourceAssetId("asset"): SourceFingerprint("blake3:" + "d" * 64)},
    )
    sources = tuple("audio/original.bin" for _ in (0,) if replace)
    return InstallPlan(
        basis,
        AudioSettings(),
        tuple(operations),
        experimental,
        stamp_game(game, sources),
        InstallScope((), 0, 0, 0, (), 0, 0, 0),
    )


class FakeSystem:
    def __init__(
        self,
        processes: tuple[RunningProcess, ...] | OSError = (),
        *,
        supported: bool = True,
        access: Access = Access.ALLOWED,
    ) -> None:
        self.process_list = processes
        self.is_supported = supported
        self.access = access

    def supported(self) -> bool:
        return self.is_supported

    def processes(self) -> tuple[RunningProcess, ...]:
        if isinstance(self.process_list, OSError):
            raise self.process_list
        return self.process_list

    def file_access(self, path: Path) -> Access:
        return self.access

    def directory_access(self, path: Path) -> Access:
        return self.access


def make_installer(app: Path, system: FakeSystem | None = None) -> Installer:
    from muteinous.infrastructure.installation.installer import Installer

    return Installer(app, system=system or FakeSystem(), recheck_seconds=0)


def copy_game(source: Path, destination: Path) -> None:
    shutil.copytree(source, destination)
