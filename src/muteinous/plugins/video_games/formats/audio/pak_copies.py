"""Index Unreal pak Ogg streams and plan copy-safe mod files."""

from __future__ import annotations

import tempfile
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, replace
from pathlib import Path, PurePosixPath
from typing import BinaryIO, cast

from blake3 import blake3

from muteinous.core.archive_key import ArchiveKey
from muteinous.core.audio.pcm import PCMFormat
from muteinous.core.filtering.audio_edits import AudioInstruction
from muteinous.plugins.video_games.formats.audio.ogg import OGG_FORMAT
from muteinous.plugins.video_games.formats.audio.pak import (
    CookedPakSound,
    PakSound,
    pak_format,
)
from muteinous.plugins.video_games.formats.audio.wwise_copies import CopyProblem
from muteinous.plugins.video_games.formats.containers.legacy_package import (
    parse_package as parse_legacy_package,
)
from muteinous.plugins.video_games.formats.containers.legacy_package import (
    validate_audio_records,
)
from muteinous.plugins.video_games.formats.containers.pak import (
    PakDirectory,
    PakEntry,
    copy_entry,
    matches_tail,
    read_directory,
)
from muteinous.plugins.video_games.formats.errors import (
    KeyRequired,
    MalformedFormat,
    ReadCancelled,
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
        PurePosixPath(path).with_suffix("").name.casefold()
        for path, _source in rows
        if Path(path).suffix.casefold() == ".sig"
    }
    signed = False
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
                stream.seek(max(0, size - 205))
                if not matches_tail(stream.read(min(205, size))):
                    continue
                if PurePosixPath(path).with_suffix("").name.casefold() in signed_stems:
                    signed = True
                directory = read_directory(
                    stream, size, archive_key=archive_key, cancelled=cancelled
                )
                directories[path] = directory
                if directory.footer.encrypted_index and archive_key is None:
                    unchecked.add(path)
                    continue
                listing = fmt.sounds(stream, size, cancelled=cancelled)
                audio_errors = {
                    item.key
                    for item in listing.problems
                    if item.key
                    and (
                        Path(item.key).suffix.casefold() in {".ogg", ".uasset", ".umap"}
                        or (
                            Path(item.key).suffix.casefold() == ".uexp"
                            and item.key[:-5] + ".uasset"
                            in {entry.path for entry in directory.entries}
                        )
                    )
                }
                if audio_errors:
                    unchecked.add(path)
                entries = {entry.path: entry for entry in directory.entries}
                if any(item.key == "" for item in listing.problems):
                    possible = {
                        name
                        for name in entries
                        if Path(name).suffix.casefold() in {".ogg", ".uasset", ".umap"}
                        or (
                            Path(name).suffix.casefold() == ".uexp"
                            and (name[:-5] + ".uasset") in entries
                        )
                    }
                    for name in possible:
                        entry = entries[name]
                        try:
                            copy_entry(
                                stream,
                                directory,
                                entry,
                                lambda _chunk: None,
                                archive_key=archive_key,
                                cancelled=cancelled,
                            )
                        except OSError, MalformedFormat, UnsupportedFormat, KeyRequired:
                            unchecked.add(path)
                            break
                for problem in listing.problems:
                    if problem.key and Path(problem.key).suffix.casefold() == ".uexp":
                        if problem.key[:-5] + ".uasset" in entries:
                            unchecked.add(path)
                for item in listing.sounds:
                    _check(cancelled)
                    if isinstance(item, PakSound):
                        sounds.append(
                            _Sound(path, item.entry, item.entry, 0, item.entry.size)
                        )
                    elif isinstance(item, CookedPakSound):
                        package_data = bytearray()
                        copy_entry(
                            stream,
                            directory,
                            item.package,
                            package_data.extend,
                            archive_key=archive_key,
                            cancelled=cancelled,
                        )
                        package = parse_legacy_package(
                            bytes(package_data), cancelled=cancelled
                        )
                        if package is None:
                            unchecked.add(path)
                            continue
                        with tempfile.TemporaryDirectory() as work:
                            export_path = Path(work) / "export.uexp"
                            with export_path.open("xb") as output:
                                copy_entry(
                                    stream,
                                    directory,
                                    item.export,
                                    output.write,
                                    archive_key=archive_key,
                                    cancelled=cancelled,
                                )
                            start, length = item.serial_range
                            rel = start - package.header_size
                            with export_path.open("rb") as export:
                                export.seek(rel)
                                body = export.read(length)
                            record = validate_audio_records(
                                body,
                                package.names,
                                package.header_size,
                                rel,
                                item.export.size,
                                item.bulk.size if item.bulk else 0,
                                cancelled=cancelled,
                            )
                        if record.codec == "OGG":
                            _source, offset, amount = record.chunks[0]
                            sounds.append(
                                _Sound(
                                    path,
                                    item.export,
                                    item.package,
                                    offset,
                                    amount,
                                    (item.package, item.export, item.bulk),
                                )
                            )
                for name, _error in directory.problems:
                    suffix = Path(name).suffix.casefold()
                    if suffix in {".ogg", ".uasset", ".umap"} or (
                        suffix == ".uexp" and name[:-5] + ".uasset" in entries
                    ):
                        unchecked.add(path)
        except OSError, MalformedFormat, UnsupportedFormat, KeyRequired:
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
    if index.signed:
        return PakPlan((), {}, {key: CopyProblem.SIGNED for key in targets}, {})
    by_loc: dict[tuple[str, str], list[_Sound]] = {}
    for sound in index.sounds:
        by_loc.setdefault((sound.archive.casefold(), sound.key_entry.path), []).append(
            sound
        )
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
                with tempfile.TemporaryFile() as temp:
                    copy_entry(
                        stream,
                        directory,
                        sound.entry,
                        temp.write,
                        archive_key=archive_key,
                        cancelled=cancelled,
                    )
                    cache[loc] = _digest(cast(BinaryIO, temp), sound.offset, sound.size)
        return bytes(cache[loc])

    grouped: dict[bytes, list[str]] = {}
    for key, sound in target_sounds.items():
        _check(cancelled)
        grouped.setdefault(identity(sound), []).append(key)
    all_ids = {sound: identity(sound) for sound in index.sounds}

    def content_digest(archive_name: str, entry: PakEntry) -> bytes:
        directory = index.directories[archive_name]
        with (
            paths(archive_name).open("rb") as archive,
            tempfile.TemporaryFile() as content,
        ):
            copy_entry(
                archive,
                directory,
                entry,
                content.write,
                archive_key=archive_key,
                cancelled=cancelled,
            )
            content.seek(0)
            digest = blake3()
            while True:
                _check(cancelled)
                block = content.read(_BLOCK)
                if not block:
                    return digest.digest()
                digest.update(block)

    virtual_entries: dict[str, list[tuple[str, PakEntry]]] = {}
    for archive_name, directory in index.directories.items():
        for entry in directory.entries:
            virtual = (directory.mount + entry.path).casefold()
            virtual_entries.setdefault(virtual, []).append((archive_name, entry))

    edits: dict[bytes, PakEdit] = {}
    instructions: dict[str, AudioInstruction] = {}
    mods: dict[str, list[PakModFile]] = {}
    emitted_virtuals: set[str] = set()
    for ident, group in grouped.items():
        if index.signed:
            issue = CopyProblem.SIGNED
        elif len({targets[key].pcm for key in group}) > 1:
            issue = CopyProblem.LAYOUT
        elif any(
            value == ident and sound not in target_sounds.values()
            for sound, value in all_ids.items()
        ):
            issue = CopyProblem.OTHER_COPY
        else:
            issue = None
        if any(
            index.directories[target_sounds[key].archive].footer.version < 3
            for key in group
        ):
            issue = CopyProblem.LAYOUT
        if any(
            index.directories[target_sounds[key].archive].footer.encrypted_index
            or any(
                entry.encrypted
                for entry in (
                    item
                    for item in (
                        target_sounds[key].cooked or (target_sounds[key].entry,)
                    )
                    if item is not None
                )
            )
            for key in group
        ):
            issue = CopyProblem.ENCRYPTED
        if issue is None:
            desired = {
                (index.directories[entry_archive].mount + entry.path).casefold()
                for key in group
                for entry_archive, entry in (
                    (target_sounds[key].archive, item)
                    for item in (
                        target_sounds[key].cooked or (target_sounds[key].entry,)
                    )
                    if item is not None
                )
            }
            for virtual in desired:
                candidates = virtual_entries.get(virtual, ())
                digests_at_path = {
                    content_digest(archive_name, entry)
                    for archive_name, entry in candidates
                }
                if len(digests_at_path) > 1:
                    issue = CopyProblem.OTHER_COPY
                    break
        if issue:
            problems.update((key, issue) for key in group)
            continue
        instruction = replace(
            targets[group[0]].instruction,
            cuts=tuple(cut for key in group for cut in targets[key].instruction.cuts),
        )
        edits[ident] = PakEdit(targets[group[0]].pcm, instruction)
        for key in group:
            instructions[key] = instruction
            sound = target_sounds[key]
            directory = index.directories[sound.archive]
            selected = tuple(
                item for item in (sound.cooked or (sound.entry,)) if item is not None
            )
            for entry in selected:
                virtual = (directory.mount + entry.path).casefold()
                if virtual in emitted_virtuals:
                    continue
                emitted_virtuals.add(virtual)
                mods.setdefault(sound.archive, []).append(
                    PakModFile(
                        entry.path,
                        sound.archive,
                        ident if entry is sound.entry else None,
                        sound.offset if entry is sound.entry else 0,
                        sound.size if entry is sound.entry else entry.size,
                    )
                )
    result = []
    for origin, files in mods.items():
        directory = index.directories[origin]
        unique = {item.name: item for item in files}
        source_path = PurePosixPath(origin)
        dest = str(source_path.with_name(f"{source_path.stem}_muteinous_999_P.pak"))
        result.append(
            PakMod(
                origin,
                dest,
                directory.footer.version,
                directory.mount,
                tuple(unique.values()),
            )
        )
    return PakPlan(tuple(result), edits, problems, instructions)
