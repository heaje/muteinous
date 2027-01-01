"""Build verified, bounded-memory Unreal pak mod archives."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from pathlib import Path

from blake3 import blake3

from muteinous.core.archive_key import ArchiveKey
from muteinous.models.source import SourceFingerprint
from muteinous.plugins.video_games.formats.audio.pak_copies import PakMod
from muteinous.plugins.video_games.formats.audio.sead_writer import (
    SeadPatch,
    censor_sead_material,
)
from muteinous.plugins.video_games.formats.containers.pak import (
    copy_entry,
    read_directory,
)
from muteinous.plugins.video_games.formats.containers.pak_writer import write_mod_pak
from muteinous.plugins.video_games.formats.errors import MalformedFormat, ReadCancelled

_BLOCK = 64 * 1024


def _check(cancelled: Callable[[], bool] | None) -> None:
    if cancelled is not None and cancelled():
        raise ReadCancelled("Pak mod staging cancelled")


def _range_digest(path: Path, offset: int, size: int) -> bytes:
    digest = blake3()
    with path.open("rb") as stream:
        stream.seek(offset)
        remaining = size
        while remaining:
            block = stream.read(min(_BLOCK, remaining))
            if not block:
                raise MalformedFormat("truncated staged Ogg range")
            digest.update(block)
            remaining -= len(block)
    return digest.digest()


def write_pak_mod(
    mod: PakMod,
    paths: Callable[[str], Path],
    sounds: Mapping[bytes, Path],
    staged: Path,
    *,
    work: Path,
    archive_key: ArchiveKey | None = None,
    cancelled: Callable[[], bool] | None = None,
) -> SourceFingerprint:
    """Extract, patch and package one mod without retaining Ogg data in memory."""
    source = paths(mod.source)
    work.mkdir(parents=True, exist_ok=True)
    extracted: list[tuple[str, Path]] = []
    created: list[Path] = []
    try:
        with source.open("rb") as archive:
            archive.seek(0, 2)
            directory = read_directory(
                archive, archive.tell(), archive_key=archive_key, cancelled=cancelled
            )
            entries = {entry.path: entry for entry in directory.entries}
            for number, item in enumerate(mod.files):
                _check(cancelled)
                entry = entries.get(item.name)
                if entry is None:
                    raise MalformedFormat("pak mod source entry disappeared")
                target = work / f"pak-entry-{number:06d}.bin"
                with target.open("xb") as output:
                    created.append(target)
                    copy_entry(
                        archive,
                        directory,
                        entry,
                        output.write,
                        archive_key=archive_key,
                        cancelled=cancelled,
                    )
                if item.sound is not None:
                    replacement = sounds[item.sound]
                    if replacement.stat().st_size != item.size:
                        raise MalformedFormat("censored Ogg length changed")
                    if (
                        item.offset < 0
                        or item.size < 4
                        or item.offset > target.stat().st_size - item.size
                    ):
                        raise MalformedFormat("invalid Ogg patch range")
                    if _range_digest(target, item.offset, item.size) != item.sound:
                        raise MalformedFormat("pak Ogg patch range identity mismatch")
                    with (
                        target.open("r+b") as output,
                        replacement.open("rb") as source_ogg,
                    ):
                        output.seek(item.offset)
                        if output.read(4) != b"OggS":
                            raise MalformedFormat("pak patch range is not Ogg")
                        output.seek(item.offset)
                        remaining = item.size
                        while remaining:
                            _check(cancelled)
                            block = source_ogg.read(min(_BLOCK, remaining))
                            if not block:
                                raise MalformedFormat("short censored Ogg")
                            output.write(block)
                            remaining -= len(block)
                        if source_ogg.read(1):
                            raise MalformedFormat("censored Ogg exceeds patch range")
                for patch in item.sead:
                    _check(cancelled)
                    if (
                        patch.offset < 0
                        or patch.size < 0
                        or patch.offset > target.stat().st_size - patch.size
                    ):
                        raise MalformedFormat("invalid SEAD patch range")
                    if _range_digest(target, patch.offset, patch.size) != patch.digest:
                        raise MalformedFormat("pak SEAD patch range identity mismatch")
                    with target.open("r+b") as output:
                        output.seek(patch.offset)
                        frames = output.read(patch.size)
                        replacement_frames = censor_sead_material(
                            patch.header,
                            frames,
                            patch.material,
                            SeadPatch(
                                patch.material.index, patch.pcm, patch.instruction
                            ),
                            cancelled=cancelled,
                        )
                        if len(replacement_frames) != patch.size:
                            raise MalformedFormat("censored HCA length changed")
                        output.seek(patch.offset)
                        output.write(replacement_frames)
                extracted.append((item.name, target))
        return write_mod_pak(
            staged,
            source_version=mod.version,
            mount=mod.mount,
            files=extracted,
            cancelled=cancelled,
        )
    finally:
        for path in created:
            path.unlink(missing_ok=True)
