"""Index XACT wave banks and plan censorship across duplicate entries."""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, replace
from pathlib import Path
from typing import BinaryIO, cast

from blake3 import blake3

from muteinous.core.audio.pcm import PCMFormat
from muteinous.core.filtering.audio_edits import AudioInstruction
from muteinous.plugins.video_games.formats.audio.supported import audio_formats
from muteinous.plugins.video_games.formats.audio.wwise_copies import (
    CopyProblem,
    archive_candidate,
)
from muteinous.plugins.video_games.formats.audio.xwb import (
    XWB_FORMAT,
    EntryPatch,
    XWBSound,
)
from muteinous.plugins.video_games.formats.containers.xwb import read_xwb
from muteinous.plugins.video_games.formats.errors import (
    MalformedFormat,
    ReadCancelled,
    UnsupportedFormat,
)

_BLOCK = 64 * 1024


@dataclass(frozen=True, slots=True)
class XwbTarget:
    path: str
    key: str
    pcm: PCMFormat
    instruction: AudioInstruction


@dataclass(frozen=True, slots=True)
class XwbPlan:
    patches: Mapping[str, tuple[EntryPatch, ...]]
    problems: Mapping[str, CopyProblem]
    instructions: Mapping[str, AudioInstruction]


@dataclass(frozen=True, slots=True)
class XwbEntry:
    path: str
    key: str
    offset: int
    length: int
    format: int
    sound: XWBSound | None


@dataclass(frozen=True, slots=True)
class XwbIndex:
    entries: tuple[XwbEntry, ...]
    unchecked: tuple[str, ...]


def _check(cancelled: Callable[[], bool] | None) -> None:
    if cancelled is not None and cancelled():
        raise ReadCancelled("XWB copy operation cancelled")


def _head(stream: BinaryIO, size: int) -> bytes:
    stream.seek(0)
    return stream.read(min(size, 40))


def index_xwb(
    files: Iterable[tuple[str, Path]],
    *,
    unreadable: Iterable[str] = (),
    cancelled: Callable[[], bool] | None = None,
) -> XwbIndex:
    entries: list[XwbEntry] = []
    unchecked = set(unreadable)
    formats = audio_formats()
    for path, source in files:
        _check(cancelled)
        try:
            with source.open("rb") as stream:
                stream.seek(0, 2)
                size = stream.tell()
                if not size:
                    continue
                head = _head(stream, size)
                is_bank = (
                    head.startswith((b"WBND", b"DNBW"))
                    or Path(path).suffix.casefold() == ".xwb"
                )
                if is_bank:
                    try:
                        bank = read_xwb(stream, size, cancelled=cancelled)
                    except MalformedFormat, UnsupportedFormat:
                        unchecked.add(path)
                        continue
                    if len(bank.entries) < bank.entry_count:
                        unchecked.add(path)
                        continue
                    assert XWB_FORMAT.sounds is not None
                    listing = XWB_FORMAT.sounds(stream, size, cancelled=cancelled)
                    sounds = {
                        sound.key: cast(XWBSound, sound) for sound in listing.sounds
                    }
                    bank_entries: list[XwbEntry] = []
                    invalid_extent = False
                    for entry in bank.entries:
                        _check(cancelled)
                        if entry.length == 0:
                            continue
                        if entry.format & 3 in (0, 2) and (
                            entry.length < 0
                            or entry.offset < 0
                            or entry.offset > bank.wave_length
                            or entry.length > bank.wave_length - entry.offset
                            or bank.wave_offset + entry.offset > size
                            or entry.length > size - (bank.wave_offset + entry.offset)
                        ):
                            unchecked.add(path)
                            invalid_extent = True
                            break
                        bank_entries.append(
                            XwbEntry(
                                path,
                                str(entry.index),
                                bank.wave_offset + entry.offset,
                                entry.length,
                                entry.format,
                                sounds.get(str(entry.index)),
                            )
                        )
                    if not invalid_extent:
                        entries.extend(bank_entries)
                    continue
                if archive_candidate(stream, path, size, head, formats):
                    unchecked.add(path)
        except OSError:
            unchecked.add(path)
    return XwbIndex(tuple(entries), tuple(sorted(unchecked)))


def _digest(stream: BinaryIO, offset: int, size: int) -> bytes:
    hasher = blake3()
    position = 0
    while position < size:
        stream.seek(offset + position)
        block = stream.read(min(_BLOCK, size - position))
        if not block:
            raise OSError("short XWB entry read")
        hasher.update(block)
        position += len(block)
    return hasher.digest()


def plan_xwb_copies(
    index: XwbIndex,
    targets: Mapping[str, XwbTarget],
    paths: Callable[[str], Path],
    *,
    cancelled: Callable[[], bool] | None = None,
    digests: dict[tuple[str, int, int], bytes] | None = None,
) -> XwbPlan:
    if index.unchecked:
        return XwbPlan({}, {key: CopyProblem.UNCHECKED for key in targets}, {})
    by_location = {(entry.path, entry.key): entry for entry in index.entries}
    problems: dict[str, CopyProblem] = {}
    target_entries: dict[str, XwbEntry] = {}
    target_shapes: set[tuple[int, int]] = set()
    for target_id, target in targets.items():
        _check(cancelled)
        entry = by_location.get((target.path, target.key))
        if entry is None:
            problems[target_id] = CopyProblem.LAYOUT
            continue
        target_entries[target_id] = entry
        target_shapes.add((entry.format, entry.length))
        if entry.sound is None:
            problems[target_id] = CopyProblem.LAYOUT
            continue
        sound = entry.sound
        if (
            sound.codec not in ("pcm-u8", "pcm-s16le", "ms-adpcm")
            or sound.channels != target.pcm.channels
            or sound.rate != target.pcm.rate
            or (
                sound.codec in ("pcm-u8", "pcm-s16le")
                and sound.block_align
                and target.pcm.frames != entry.length // sound.block_align
            )
        ):
            problems[target_id] = CopyProblem.LAYOUT
            continue

    # Mark every entry in a transitive overlap cluster unless all extents match.
    bad_locations: set[tuple[str, str]] = set()
    by_bank: dict[str, list[XwbEntry]] = {}
    for entry in index.entries:
        if entry.length > 0:
            by_bank.setdefault(entry.path, []).append(entry)
    for bank_entries in by_bank.values():
        _check(cancelled)
        ordered = sorted(
            bank_entries, key=lambda entry: (entry.offset, entry.offset + entry.length)
        )
        cluster: list[XwbEntry] = []
        end = -1
        for entry in ordered:
            _check(cancelled)
            if cluster and entry.offset >= end:
                if (
                    len({(item.offset, item.length, item.format) for item in cluster})
                    > 1
                ):
                    bad_locations.update((item.path, item.key) for item in cluster)
                cluster = []
                end = -1
            cluster.append(entry)
            end = max(end, entry.offset + entry.length)
        if len({(item.offset, item.length, item.format) for item in cluster}) > 1:
            bad_locations.update((item.path, item.key) for item in cluster)
    for target_id, entry in target_entries.items():
        if (entry.path, entry.key) in bad_locations:
            problems[target_id] = CopyProblem.LAYOUT

    digest_cache = digests if digests is not None else {}

    def identity(entry: XwbEntry) -> tuple[int, int, bytes]:
        location = (entry.path, entry.offset, entry.length)
        if location not in digest_cache:
            with paths(entry.path).open("rb") as stream:
                digest_cache[location] = _digest(stream, entry.offset, entry.length)
        return entry.format, entry.length, digest_cache[location]

    targets_by_identity: dict[tuple[int, int, bytes], list[str]] = {}
    for target_id, entry in target_entries.items():
        _check(cancelled)
        targets_by_identity.setdefault(identity(entry), []).append(target_id)
    copies: dict[tuple[int, int, bytes], set[tuple[str, str]]] = {}
    for entry in index.entries:
        _check(cancelled)
        shape = (entry.format, entry.length)
        if shape in target_shapes and entry.length > 0:
            copies.setdefault(identity(entry), set()).add((entry.path, entry.key))

    instructions: dict[str, AudioInstruction] = {}
    patches: dict[str, list[EntryPatch]] = {}
    for ident, group in targets_by_identity.items():
        _check(cancelled)
        if len({targets[target_id].pcm for target_id in group}) > 1:
            problems.update({target_id: CopyProblem.LAYOUT for target_id in group})
            continue
        if any(target_id in problems for target_id in group):
            problem = next(
                problems[target_id] for target_id in group if target_id in problems
            )
            problems.update({target_id: problem for target_id in group})
            continue
        locations = {
            (target_entries[target_id].path, target_entries[target_id].key)
            for target_id in group
        }
        if copies.get(ident, set()) - locations:
            problems.update({target_id: CopyProblem.OTHER_COPY for target_id in group})
            continue
        first = targets[group[0]].instruction
        cuts = tuple(
            sorted(
                (
                    cut
                    for target_id in group
                    for cut in targets[target_id].instruction.cuts
                ),
                key=lambda cut: (cut.start, cut.word_start, cut.word_end, cut.end),
            )
        )
        instruction = replace(first, cuts=cuts)
        extent_targets: dict[tuple[str, int, int], str] = {}
        for target_id in group:
            instructions[target_id] = instruction
            entry = target_entries[target_id]
            extent_targets.setdefault(
                (entry.path, entry.offset, entry.length), target_id
            )
        for (path, offset, size), target_id in extent_targets.items():
            entry = target_entries[target_id]
            assert entry.sound is not None
            patches.setdefault(path, []).append(
                EntryPatch(
                    offset, size, entry.sound, targets[target_id].pcm, instruction
                )
            )
    return XwbPlan(
        {
            path: tuple(sorted(items, key=lambda item: item.offset))
            for path, items in patches.items()
        },
        problems,
        instructions,
    )
