"""Index Unreal pak Ogg streams and plan copy-safe mod files."""

from __future__ import annotations

import hashlib
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, replace
from pathlib import Path
from typing import BinaryIO

from blake3 import blake3

from muteinous.core.archive_key import ArchiveKey
from muteinous.core.audio.pcm import PCMFormat
from muteinous.core.filtering.audio_edits import AudioInstruction
from muteinous.plugins.video_games.formats.audio.base import Sound
from muteinous.plugins.video_games.formats.audio.ogg import OGG_FORMAT
from muteinous.plugins.video_games.formats.audio.pak import (
    CookedPakSound,
    PakSound,
    pak_format,
)
from muteinous.plugins.video_games.formats.audio.wwise_copies import CopyProblem
from muteinous.plugins.video_games.formats.containers.pak import (
    PakDirectory,
    PakEntry,
    copy_entry,
    read_directory,
    read_footer,
)
from muteinous.plugins.video_games.formats.errors import (
    KeyRequired,
    MalformedFormat,
    ReadCancelled,
    SkippedContent,
    UnsupportedFormat,
)

_BLOCK = 64 * 1024


@dataclass(frozen=True, slots=True)
class PakTarget:
    path: str
    key: str
    pcm: PCMFormat
    instruction: AudioInstruction


@dataclass(frozen=True, slots=True)
class PakEdit:
    pcm: PCMFormat
    instruction: AudioInstruction


@dataclass(frozen=True, slots=True)
class PakModFile:
    name: str
    origin: str
    sound: bytes | None
    offset: int
    size: int


@dataclass(frozen=True, slots=True)
class PakMod:
    source: str
    destination: str
    version: int
    mount: str
    files: tuple[PakModFile, ...]


@dataclass(frozen=True, slots=True)
class PakPlan:
    mods: tuple[PakMod, ...]
    edits: Mapping[bytes, PakEdit]
    problems: Mapping[str, CopyProblem]
    instructions: Mapping[str, AudioInstruction]


@dataclass(frozen=True, slots=True)
class _Sound:
    archive: str
    entry: PakEntry
    key_entry: PakEntry
    offset: int
    size: int
    cooked: tuple[PakEntry, PakEntry, PakEntry | None] | None = None


@dataclass(frozen=True, slots=True)
class PakIndex:
    sounds: tuple[_Sound, ...]
    directories: Mapping[str, PakDirectory]
    unchecked: tuple[str, ...]
    signed: bool = False


def _check(cancelled: Callable[[], bool] | None) -> None:
    if cancelled is not None and cancelled():
        raise ReadCancelled("Pak copy operation cancelled")


def _digest(stream: BinaryIO, offset: int, size: int) -> bytes:
    digest = blake3()
    stream.seek(offset)
    remaining = size
    while remaining:
        block = stream.read(min(_BLOCK, remaining))
        if not block:
            raise OSError("short pak Ogg read")
        digest.update(block)
        remaining -= len(block)
    return digest.digest()


def _archive(path: Path) -> bool:
    try:
        with path.open("rb") as stream:
            stream.seek(0, 2)
            return read_footer(stream, stream.tell()) is not None
    except (OSError, MalformedFormat, UnsupportedFormat, KeyRequired, SkippedContent):
        return False


def index_pak(
    files: Iterable[tuple[str, Path]],
    *,
    unreadable: Iterable[str] = (),
    archive_key: ArchiveKey | None = None,
    cancelled: Callable[[], bool] | None = None,
) -> PakIndex:
    sounds: list[_Sound] = []
    directories: dict[str, PakDirectory] = {}
    unchecked = set(unreadable)
    rows = tuple(files)
    signed_stems = {
        Path(path).with_suffix("").as_posix().casefold()
        for path, _source in rows
        if Path(path).suffix.casefold() == ".sig"
    }
    signed = any(
        Path(path).with_suffix("").as_posix().casefold() in signed_stems
        for path, source in rows
        if Path(path).suffix.casefold() != ".sig" and _archive(source)
    )
    if any(Path(path).suffix.casefold() in {".utoc", ".ucas"} for path, _ in rows):
        unchecked.add("<iostore>")
    fmt = pak_format((OGG_FORMAT,), archive_key=archive_key)
    assert fmt.sounds is not None
    for path, source in rows:
        _check(cancelled)
        try:
            with source.open("rb") as stream:
                stream.seek(0, 2)
                size = stream.tell()
                directory = read_directory(
                    stream, size, archive_key=archive_key, cancelled=cancelled
                )
                directories[path] = directory
                if directory.footer.encrypted_index and archive_key is None:
                    unchecked.add(path)
                    continue
                listing = fmt.sounds(stream, size, cancelled=cancelled)
                audio_errors = {
                    item.key for item in listing.problems
                    if item.key and Path(item.key).suffix.casefold() in {".ogg", ".uasset", ".umap"}
                }
                if audio_errors:
                    unchecked.add(path)
                entries = {entry.path: entry for entry in directory.entries}
                for item in listing.sounds:
                    _check(cancelled)
                    if isinstance(item, PakSound):
                        sounds.append(_Sound(path, item.entry, item.entry, 0, item.entry.size))
                    elif isinstance(item, CookedPakSound):
                        # Only the inline Ogg record is a censorable copy.
                        from muteinous.plugins.video_games.formats.containers.legacy_package import (
                            parse_package,
                            validate_audio_records,
                        )

                        package_data = bytearray()
                        copy_entry(stream, directory, item.package, package_data.extend,
                                   archive_key=archive_key, cancelled=cancelled)
                        package = parse_package(bytes(package_data), cancelled=cancelled)
                        if package is None:
                            unchecked.add(path)
                            continue
                        export_data = bytearray()
                        copy_entry(stream, directory, item.export, export_data.extend,
                                   archive_key=archive_key, cancelled=cancelled)
                        start, length = item.serial_range
                        rel = start - package.header_size
                        record = validate_audio_records(
                            bytes(export_data[rel:rel + length]), package.names,
                            package.header_size, rel, len(export_data),
                            item.bulk.size if item.bulk else 0, cancelled=cancelled,
                        )
                        if record.codec == "OGG":
                            _source, offset, amount = record.chunks[0]
                            sounds.append(_Sound(
                                path, item.export, item.package, offset, amount,
                                (item.package, item.export, item.bulk),
                            ))
                for name, error in directory.problems:
                    if Path(name).suffix.casefold() in {".ogg", ".uasset", ".umap"}:
                        unchecked.add(path)
                if any(entry.encrypted for entry in directory.entries):
                    # Marking encryption is target-specific in the planner.
                    pass
        except (OSError, MalformedFormat, UnsupportedFormat, KeyRequired):
            unchecked.add(path)
    return PakIndex(tuple(sounds), directories, tuple(sorted(unchecked)), signed)


def plan_pak_copies(
    index: PakIndex,
    targets: Mapping[str, PakTarget],
    paths: Callable[[str], Path],
    *,
    archive_key: ArchiveKey | None = None,
    cancelled: Callable[[], bool] | None = None,
    digests: dict[tuple[str, str, int, int], bytes] | None = None,
) -> PakPlan:
    problems: dict[str, CopyProblem] = {}
    if index.unchecked:
        return PakPlan((), {}, {key: CopyProblem.UNCHECKED for key in targets}, {})
    by_loc: dict[tuple[str, str], list[_Sound]] = {}
    for sound in index.sounds:
        by_loc.setdefault((sound.archive.casefold(), sound.key_entry.path), []).append(sound)
    target_sounds: dict[str, _Sound] = {}
    for key, target in targets.items():
        matches = by_loc.get((target.path.casefold(), target.key), ())
        if len(matches) != 1:
            problems[key] = CopyProblem.LAYOUT
        else:
            target_sounds[key] = matches[0]
    cache = digests if digests is not None else {}

    def identity(sound: _Sound) -> bytes:
        loc = (sound.archive, sound.entry.path, sound.offset, sound.size)
        if loc not in cache:
            with paths(sound.archive).open("rb") as stream:
                directory = index.directories[sound.archive]
                if sound.cooked:
                    temp = __import__("tempfile").TemporaryFile()
                    copy_entry(stream, directory, sound.entry, temp.write, archive_key=archive_key, cancelled=cancelled)
                    cache[loc] = _digest(temp, sound.offset, sound.size)
                    temp.close()
                else:
                    temp = __import__("tempfile").TemporaryFile()
                    copy_entry(stream, directory, sound.entry, temp.write, archive_key=archive_key, cancelled=cancelled)
                    cache[loc] = _digest(temp, sound.offset, sound.size)
                    temp.close()
        return bytes(cache[loc])

    grouped: dict[bytes, list[str]] = {}
    for key, sound in target_sounds.items():
        _check(cancelled)
        grouped.setdefault(identity(sound), []).append(key)
    all_ids = {sound: identity(sound) for sound in index.sounds}
    edits: dict[bytes, PakEdit] = {}
    instructions: dict[str, AudioInstruction] = {}
    mods: dict[str, list[PakModFile]] = {}
    for ident, group in grouped.items():
        if index.signed:
            issue = CopyProblem.SIGNED
        elif len({targets[key].pcm for key in group}) > 1:
            issue = CopyProblem.LAYOUT
        elif any(value == ident and sound not in target_sounds.values()
                 for sound, value in all_ids.items()):
            issue = CopyProblem.OTHER_COPY
        else:
            issue = None
        if any(
            index.directories[target_sounds[key].archive].footer.encrypted_index
            or any(
                entry.encrypted
                for entry in (
                    item
                    for item in (
                        target_sounds[key].cooked
                        or (target_sounds[key].entry,)
                    )
                    if item is not None
                )
            )
            for key in group
        ):
            issue = CopyProblem.ENCRYPTED
        if issue:
            problems.update((key, issue) for key in group)
            continue
        instruction = replace(targets[group[0]].instruction, cuts=tuple(
            cut for key in group for cut in targets[key].instruction.cuts
        ))
        edits[ident] = PakEdit(targets[group[0]].pcm, instruction)
        for key in group:
            instructions[key] = instruction
            sound = target_sounds[key]
            directory = index.directories[sound.archive]
            selected = tuple(
                item
                for item in (sound.cooked or (sound.entry,))
                if item is not None
            )
            for entry in selected:
                mods.setdefault(sound.archive, []).append(PakModFile(
                    entry.path, sound.archive,
                    ident if entry is sound.entry else None,
                    sound.offset if entry is sound.entry else 0,
                    sound.size if entry is sound.entry else entry.size,
                ))
    result = []
    for origin, files in mods.items():
        directory = index.directories[origin]
        unique = {item.name: item for item in files}
        dest = str(Path(origin).with_name(f"{Path(origin).stem}_muteinous_999_P.pak"))
        result.append(PakMod(origin, dest, directory.footer.version, directory.mount,
                             tuple(unique.values())))
    return PakPlan(tuple(result), edits, problems, instructions)
