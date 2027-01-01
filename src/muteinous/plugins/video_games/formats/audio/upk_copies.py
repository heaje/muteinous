"""Index Unreal package sounds and plan censorship across copies."""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, replace
from pathlib import Path
from typing import BinaryIO

from blake3 import blake3

from muteinous.core.audio.pcm import PCMFormat
from muteinous.core.filtering.audio_edits import AudioInstruction
from muteinous.plugins.video_games.formats.audio.upk import (
    MAX_SOUND_EXPORTS,
    export_audio_layout,
    export_key,
    export_reference_name,
    matches_upk_head,
)
from muteinous.plugins.video_games.formats.audio.wwise_copies import CopyProblem
from muteinous.plugins.video_games.formats.containers.upk import Package, read_package
from muteinous.plugins.video_games.formats.errors import (
    MalformedFormat,
    ReadCancelled,
    UnsupportedFormat,
)

_BLOCK = 64 * 1024


@dataclass(frozen=True, slots=True)
class UpkTarget:
    path: str
    key: str
    pcm: PCMFormat
    instruction: AudioInstruction


@dataclass(frozen=True, slots=True)
class UpkPatch:
    offset: int
    size: int
    sound: bytes


@dataclass(frozen=True, slots=True)
class UpkEdit:
    pcm: PCMFormat
    instruction: AudioInstruction


@dataclass(frozen=True, slots=True)
class UpkPlan:
    patches: Mapping[str, tuple[UpkPatch, ...]]
    edits: Mapping[bytes, UpkEdit]
    problems: Mapping[str, CopyProblem]
    instructions: Mapping[str, AudioInstruction]


@dataclass(frozen=True, slots=True)
class UpkSound:
    path: str
    key: str
    offset: int
    size: int
    compressed: bool


@dataclass(frozen=True, slots=True)
class UpkIndex:
    sounds: tuple[UpkSound, ...]
    unchecked: tuple[str, ...]


def _check(cancelled: Callable[[], bool] | None) -> None:
    if cancelled is not None and cancelled():
        raise ReadCancelled("Unreal copy operation cancelled")


def index_upk(
    files: Iterable[tuple[str, Path]],
    *,
    unreadable: Iterable[str] = (),
    cancelled: Callable[[], bool] | None = None,
) -> UpkIndex:
    sounds: list[UpkSound] = []
    unchecked = set(unreadable)
    for path, source in files:
        _check(cancelled)
        try:
            with source.open("rb") as stream:
                stream.seek(0, 2)
                size = stream.tell()
                stream.seek(0)
                head = stream.read(8)
                if not matches_upk_head(head):
                    continue
                try:
                    package = read_package(stream, size, cancelled=cancelled)
                    if package.modified:
                        unchecked.add(path)
                        continue
                    if "SoundNodeWave" not in package.names:
                        continue
                    if len(package.exports) > MAX_SOUND_EXPORTS:
                        raise UnsupportedFormat("Unreal package has too many exports")
                    for index, export in enumerate(package.exports):
                        _check(cancelled)
                        try:
                            class_name = export_reference_name(
                                package, export.class_index
                            )
                        except MalformedFormat, UnsupportedFormat:
                            unchecked.add(path)
                            continue
                        if class_name != "SoundNodeWave":
                            continue
                        try:
                            key = export_key(package, index)
                            if key.rsplit(".", 1)[-1].startswith("Default__"):
                                continue
                            flags, amount, offset = export_audio_layout(
                                package, stream, export
                            )
                            if flags & 0x01 or flags & 0x20 or amount <= 0:
                                continue
                            if flags & (0x02 | 0x10 | 0x80):
                                unchecked.add(path)
                                continue
                            if package.read(stream, offset, 4) != b"OggS":
                                unchecked.add(path)
                                continue
                            sounds.append(
                                UpkSound(
                                    path, key, offset, amount, bool(package.chunks)
                                )
                            )
                        except MalformedFormat, UnsupportedFormat:
                            unchecked.add(path)
                except MalformedFormat, UnsupportedFormat:
                    unchecked.add(path)
        except OSError:
            unchecked.add(path)
    return UpkIndex(tuple(sounds), tuple(sorted(unchecked)))


def _digest(stream: BinaryIO, package: Package, offset: int, size: int) -> bytes:
    hasher = blake3()
    position = 0
    while position < size:
        amount = min(_BLOCK, size - position)
        block = package.read(stream, offset + position, amount)
        if len(block) != amount:
            raise OSError("short Unreal sound read")
        hasher.update(block)
        position += amount
    return hasher.digest()


def _digest_file_range(stream: BinaryIO, offset: int, size: int) -> bytes:
    hasher = blake3()
    position = 0
    while position < size:
        amount = min(_BLOCK, size - position)
        stream.seek(offset + position)
        block = stream.read(amount)
        if len(block) != amount:
            raise OSError("short Unreal sound read")
        hasher.update(block)
        position += amount
    return hasher.digest()


def plan_upk_copies(
    index: UpkIndex,
    targets: Mapping[str, UpkTarget],
    paths: Callable[[str], Path],
    *,
    cancelled: Callable[[], bool] | None = None,
    digests: dict[tuple[str, int, int], bytes] | None = None,
) -> UpkPlan:
    if index.unchecked:
        return UpkPlan({}, {}, {key: CopyProblem.UNCHECKED for key in targets}, {})
    by_location: dict[tuple[str, str], list[UpkSound]] = {}
    for sound in index.sounds:
        by_location.setdefault((sound.path, sound.key), []).append(sound)
    target_sounds: dict[str, UpkSound] = {}
    problems: dict[str, CopyProblem] = {}
    target_sizes = set()
    for target_id, target in targets.items():
        _check(cancelled)
        found = by_location.get((target.path, target.key), [])
        if len(found) != 1:
            problems[target_id] = CopyProblem.LAYOUT
            continue
        sound = found[0]
        target_sounds[target_id] = sound
        target_sizes.add(sound.size)
        if sound.compressed:
            problems[target_id] = CopyProblem.COMPRESSED
    digest_cache = digests if digests is not None else {}
    packages: dict[str, Package] = {}

    def ident(sound: UpkSound) -> tuple[int, bytes]:
        location = (sound.path, sound.offset, sound.size)
        if location not in digest_cache:
            _check(cancelled)
            with paths(sound.path).open("rb") as stream:
                if sound.compressed:
                    package = packages.get(sound.path)
                    if package is None:
                        stream.seek(0, 2)
                        package = read_package(
                            stream, stream.tell(), cancelled=cancelled
                        )
                        packages[sound.path] = package
                    digest_cache[location] = _digest(
                        stream, package, sound.offset, sound.size
                    )
                else:
                    digest_cache[location] = _digest_file_range(
                        stream, sound.offset, sound.size
                    )
        return sound.size, digest_cache[location]

    target_groups: dict[tuple[int, bytes], list[str]] = {}
    for target_id, sound in target_sounds.items():
        _check(cancelled)
        target_groups.setdefault(ident(sound), []).append(target_id)
    copies: dict[tuple[int, bytes], list[UpkSound]] = {}
    for sound in index.sounds:
        _check(cancelled)
        if sound.size in target_sizes:
            copies.setdefault(ident(sound), []).append(sound)
    edits: dict[bytes, UpkEdit] = {}
    instructions: dict[str, AudioInstruction] = {}
    patches: dict[str, list[UpkPatch]] = {}
    for identity, group in target_groups.items():
        _check(cancelled)
        group_problem = next((problems[key] for key in group if key in problems), None)
        if len({targets[key].pcm for key in group}) > 1:
            group_problem = CopyProblem.LAYOUT
        target_locations = {
            (target_sounds[key].path, target_sounds[key].key) for key in group
        }
        outsider = next(
            (
                sound
                for sound in copies.get(identity, ())
                if (sound.path, sound.key) not in target_locations
            ),
            None,
        )
        if outsider is not None and group_problem is None:
            group_problem = (
                CopyProblem.COMPRESSED
                if outsider.compressed
                else CopyProblem.OTHER_COPY
            )
        if group_problem is not None:
            problems.update((key, group_problem) for key in group)
            continue
        first = targets[group[0]]
        cuts = tuple(
            sorted(
                (cut for key in group for cut in targets[key].instruction.cuts),
                key=lambda cut: (cut.start, cut.word_start, cut.word_end, cut.end),
            )
        )
        instruction = replace(first.instruction, cuts=cuts)
        edits[identity[1]] = UpkEdit(first.pcm, instruction)
        locations: set[tuple[str, int, int]] = set()
        for key in group:
            instructions[key] = instruction
            sound = target_sounds[key]
            location = (sound.path, sound.offset, sound.size)
            if location not in locations:
                locations.add(location)
                patches.setdefault(sound.path, []).append(
                    UpkPatch(sound.offset, sound.size, identity[1])
                )
    return UpkPlan(
        {
            path: tuple(sorted(items, key=lambda patch: patch.offset))
            for path, items in patches.items()
        },
        edits,
        problems,
        instructions,
    )
