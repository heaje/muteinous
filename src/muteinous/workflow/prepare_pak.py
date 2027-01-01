"""Coordinator helpers for writing Unreal 4 pak mods."""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING

from muteinous.core.archive_key import ArchiveKey
from muteinous.core.filtering.audio_edits import AudioInstruction
from muteinous.infrastructure.installation.originals import OriginalView
from muteinous.infrastructure.sources.fingerprints import fingerprint_file
from muteinous.models.source import SourceFingerprint
from muteinous.plugins.video_games.formats.audio.ogg_vorbis_writer import (
    write_censored_vorbis,
)
from muteinous.plugins.video_games.formats.audio.pak_copies import (
    PakEdit,
    PakIndex,
    PakMod,
    PakTarget,
    index_pak,
    plan_pak_copies,
)
from muteinous.plugins.video_games.formats.audio.pak_mod import write_pak_mod
from muteinous.plugins.video_games.formats.audio.pak_sead import (
    index_pak_sead,
    merge_pak_plans,
    plan_pak_sead,
)
from muteinous.plugins.video_games.formats.audio.wwise_copies import CopyProblem
from muteinous.plugins.video_games.formats.containers.pak import (
    PakDirectory,
    PakEntry,
    copy_entry,
    read_directory,
)
from muteinous.plugins.video_games.formats.errors import ReadCancelled
from muteinous.workflow.prepare_wwise import installation_files

if TYPE_CHECKING:
    from muteinous.workflow.service import Review


@dataclass(frozen=True, slots=True)
class PakCheck:
    problems: Mapping[str, CopyProblem]
    mods: tuple[PakMod, ...]
    edits: Mapping[bytes, PakEdit]
    instructions: Mapping[str, AudioInstruction]
    sizes: Mapping[str, int]
    unchecked: tuple[str, ...]
    destinations: Mapping[str, str] = field(default_factory=dict)


def pak_parts(sid: str, native_encoding: str) -> tuple[str, str] | None:
    if not sid.startswith("pak:"):
        return None
    path, separator, key = sid[4:].partition("::")
    if not path or not separator or not key:
        return None
    if native_encoding == "vorbis":
        return None if "::" in key else (path, key)
    if native_encoding.startswith("sead-"):
        entry, material_separator, material = key.rpartition("::")
        if (
            material_separator
            and entry
            and "::" not in entry
            and material.startswith("0/")
            and material[2:].isdigit()
            and int(material[2:]) > 0
        ):
            return path, key
    return None


def target_map(review: Review, segment_ids: Iterable[str]) -> dict[str, PakTarget]:
    targets: dict[str, PakTarget] = {}
    for sid in segment_ids:
        metadata = review.scan.audio[sid]
        parts = pak_parts(sid, metadata.native_encoding)
        preview = review.preview.line(sid) if review.preview is not None else None
        audio = preview.audio if preview is not None else None
        if parts is not None and audio is not None and audio.instruction is not None:
            targets[sid] = PakTarget(
                parts[0],
                parts[1].rpartition("::")[0]
                if metadata.native_encoding.startswith("sead-")
                else parts[1],
                metadata.pcm,
                audio.instruction,
                int(parts[1].rpartition("::")[2][2:])
                if metadata.native_encoding.startswith("sead-")
                else 0,
            )
    return targets


def pak_checker(
    game: Path,
    app_root: Path,
    archive_key: ArchiveKey | None,
    cancelled: Callable[[], bool] | None = None,
) -> Callable[[Mapping[str, PakTarget]], PakCheck]:
    view: OriginalView | None = None
    cached_index: PakIndex | None = None
    cached_sead = None
    files: tuple[tuple[str, Path], ...] = ()
    unreadable: tuple[str, ...] = ()
    sizes: dict[str, int] = {}
    digests: dict[tuple[str, str, int, int], bytes] = {}

    def check(targets: Mapping[str, PakTarget]) -> PakCheck:
        nonlocal view, cached_index, cached_sead, files, unreadable
        if cached_index is None:
            view = OriginalView(game, app_root)
            files, unreadable = installation_files(game, view)
            cached_index = index_pak(
                files,
                unreadable=unreadable,
                archive_key=archive_key,
                cancelled=cancelled,
            )
            sizes.update((relative, path.stat().st_size) for relative, path in files)
        assert view is not None and cached_index is not None
        ogg_targets = {
            sid: target for sid, target in targets.items() if target.material == 0
        }
        sead_targets = {
            sid: target for sid, target in targets.items() if target.material > 0
        }
        plan = plan_pak_copies(
            cached_index,
            ogg_targets,
            lambda relative: view.path(Path(relative)),
            archive_key=archive_key,
            cancelled=cancelled,
            digests=digests,
        )
        unchecked = cached_index.unchecked
        if sead_targets:
            if cached_sead is None:
                assert view is not None
                cached_sead = index_pak_sead(
                    cached_index,
                    files,
                    unreadable=unreadable,
                    archive_key=archive_key,
                    cancelled=cancelled,
                )
            sead_plan = plan_pak_sead(
                cached_index,
                cached_sead,
                sead_targets,
                lambda relative: view.path(Path(relative)),
                archive_key=archive_key,
                cancelled=cancelled,
            )
            plan = merge_pak_plans(plan, sead_plan)
            unchecked = tuple(
                sorted(
                    set(unchecked)
                    | set(cached_sead.unchecked)
                    | set(cached_sead.loose.unchecked)
                )
            )
        return PakCheck(
            plan.problems,
            plan.mods,
            plan.edits,
            plan.instructions,
            dict(sizes),
            unchecked,
            plan.destinations,
        )

    return check


class PakWriteError(Exception):
    def __init__(self, relative: str, error: BaseException) -> None:
        self.relative = relative
        self.error = error
        super().__init__(str(error))


def write_pak_files(
    review: Review,
    check: PakCheck,
    view: OriginalView,
    payload: Path,
    *,
    work: Path,
    archive_key: ArchiveKey | None,
    cancelled: Callable[[], bool],
) -> tuple[tuple[str, Path, SourceFingerprint], ...]:
    sounds: dict[bytes, Path] = {}
    temporary: list[Path] = []
    directories_by_origin: dict[str, tuple[PakDirectory, Mapping[str, PakEntry]]] = {}
    try:
        for number, (digest, edit) in enumerate(check.edits.items()):
            if cancelled():
                raise ReadCancelled("Preparation cancelled")
            origin, entry = next(
                (file.origin, file)
                for mod in check.mods
                for file in mod.files
                if file.sound == digest
            )
            try:
                source = view.path(Path(origin))
                cached = directories_by_origin.get(origin)
                entries: Mapping[str, PakEntry]
                if cached is None:
                    with source.open("rb") as stream:
                        stream.seek(0, 2)
                        directory = read_directory(
                            stream,
                            stream.tell(),
                            archive_key=archive_key,
                            cancelled=cancelled,
                        )
                    entries = {item.path: item for item in directory.entries}
                    cached = (directory, entries)
                    directories_by_origin[origin] = cached
                directory, entries = cached
                archive_entry = entries[entry.name]
                entry_path = payload / f"pak-entry-{number:06d}.bin"
                extracted = payload / f"pak-source-{number:06d}.ogg"
                censored = payload / f"pak-sound-{number:06d}.ogg"
                temporary.extend((entry_path, extracted, censored))
                with source.open("rb") as stream:
                    with entry_path.open("wb") as output:
                        copy_entry(
                            stream,
                            directory,
                            archive_entry,
                            output.write,
                            archive_key=archive_key,
                            cancelled=cancelled,
                        )
                with entry_path.open("rb") as stream, extracted.open("wb") as output:
                    stream.seek(entry.offset)
                    remaining = entry.size
                    while remaining:
                        if cancelled():
                            raise ReadCancelled("Preparation cancelled")
                        block = stream.read(min(64 * 1024, remaining))
                        if not block:
                            raise OSError("short Unreal pak sound read")
                        output.write(block)
                        remaining -= len(block)
                write_censored_vorbis(
                    extracted,
                    censored,
                    edit.instruction,
                    fingerprint=fingerprint_file(extracted),
                    pcm=edit.pcm,
                    cancelled=cancelled,
                )
            except ReadCancelled:
                raise
            except Exception as error:
                raise PakWriteError(origin, error) from error
            sounds[digest] = censored

        results = []
        for number, mod in enumerate(check.mods):
            if cancelled():
                raise ReadCancelled("Preparation cancelled")
            staged = payload / f"pak-mod-{number:06d}.pak"
            try:
                fingerprint = write_pak_mod(
                    mod,
                    lambda relative: view.path(Path(relative)),
                    sounds,
                    staged,
                    work=work,
                    archive_key=archive_key,
                    cancelled=cancelled,
                )
            except ReadCancelled:
                raise
            except Exception as error:
                raise PakWriteError(mod.source, error) from error
            results.append((mod.destination, staged, fingerprint))
        return tuple(results)
    finally:
        for path in temporary:
            path.unlink(missing_ok=True)
