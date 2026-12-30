from __future__ import annotations

import shutil
from pathlib import Path

from muteinous.core.filtering.reevaluation import EditBasis
from muteinous.core.filtering.settings import AudioSettings
from muteinous.infrastructure.installation.plan import (
    AddFile,
    InstallPlan,
    ReplaceFile,
)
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
    return InstallPlan(basis, AudioSettings(), tuple(operations), experimental)


def copy_game(source: Path, destination: Path) -> None:
    shutil.copytree(source, destination)
