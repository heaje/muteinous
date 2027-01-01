"""Index loose SEAD banks and identify copies of HCA frame data."""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, replace
from pathlib import Path
from typing import BinaryIO

from blake3 import blake3

from muteinous.core.audio.pcm import PCMFormat
from muteinous.core.filtering.audio_edits import AudioInstruction
from muteinous.plugins.video_games.formats.audio.hca import parse_hca_header
from muteinous.plugins.video_games.formats.audio.sead import _is_ys7_sai_table
from muteinous.plugins.video_games.formats.audio.sead_writer import (
    SeadMaterial,
    SeadPatch,
    sead_materials,
)
from muteinous.plugins.video_games.formats.audio.supported import audio_formats
from muteinous.plugins.video_games.formats.audio.wwise_copies import (
    CopyProblem,
    archive_candidate,
)
from muteinous.plugins.video_games.formats.errors import (
    MalformedFormat,
    ReadCancelled,
    UnsupportedFormat,
)


@dataclass(frozen=True, slots=True)
class SeadTarget:
    path: str
    index: int
    pcm: PCMFormat
    instruction: AudioInstruction


@dataclass(frozen=True, slots=True)
class SeadIndex:
    materials: Mapping[str, tuple[SeadMaterial, ...]]
    unchecked: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class SeadPlan:
    patches: Mapping[str, tuple[SeadPatch, ...]]
    problems: Mapping[str, CopyProblem]
    instructions: Mapping[str, AudioInstruction]


def _check(cancelled: Callable[[], bool] | None) -> None:
    if cancelled is not None and cancelled():
        raise ReadCancelled("SEAD copy operation cancelled")


def index_sead(
    files: Iterable[tuple[str, Path]],
    *,
    unreadable: Iterable[str] = (),
    cancelled: Callable[[], bool] | None = None,
) -> SeadIndex:
    result: dict[str, tuple[SeadMaterial, ...]] = {}
    unchecked = set(unreadable)
    formats = audio_formats()
    for relative, path in files:
        _check(cancelled)
        try:
            with path.open("rb") as stream:
                stream.seek(0, 2)
                size = stream.tell()
                stream.seek(0)
                head = stream.read(4)
                candidate = head in (b"sabf", b"mabf") or Path(
                    relative
                ).suffix.casefold() in (".sab", ".mab")
                if candidate:
                    if _is_ys7_sai_table(stream, size):
                        continue
                    try:
                        result[relative] = sead_materials(
                            stream, size, cancelled=cancelled
                        )
                    except MalformedFormat, UnsupportedFormat:
                        unchecked.add(relative)
                elif archive_candidate(stream, relative, size, head, formats):
                    unchecked.add(relative)
        except OSError:
            unchecked.add(relative)
    return SeadIndex(result, tuple(sorted(unchecked)))


def _digest(stream: BinaryIO, extent: tuple[int, int]) -> bytes:
    offset, size = extent
    digest = blake3()
    stream.seek(offset)
    remaining = size
    while remaining:
        block = stream.read(min(64 * 1024, remaining))
        if not block:
            raise OSError("short SEAD frame-data read")
        digest.update(block)
        remaining -= len(block)
    return digest.digest()


def plan_sead_copies(
    index: SeadIndex,
    targets: Mapping[str, SeadTarget],
    paths: Callable[[str], Path],
    *,
    cancelled: Callable[[], bool] | None = None,
    digests: dict[tuple[str, int, int], bytes] | None = None,
) -> SeadPlan:
    if index.unchecked:
        return SeadPlan({}, {sid: CopyProblem.UNCHECKED for sid in targets}, {})
    problems: dict[str, CopyProblem] = {}
    selected: dict[str, SeadMaterial] = {}
    cache = digests if digests is not None else {}

    def identity(path: str, material: SeadMaterial) -> tuple[int, int, int, bytes]:
        assert material.frame_data_extent is not None
        offset, size = material.frame_data_extent
        key = (path, offset, size)
        if key not in cache:
            with paths(path).open("rb") as stream:
                cache[key] = _digest(stream, (offset, size))
        return material.channels, material.rate, size, cache[key]

    for sid, target in targets.items():
        _check(cancelled)
        items = index.materials.get(target.path)
        if items is None or not 1 <= target.index <= len(items):
            problems[sid] = CopyProblem.LAYOUT
            continue
        item = items[target.index - 1]
        selected[sid] = item
        if (
            item.codec != 7
            or item.encrypted
            or item.hca_header_extent is None
            or item.frame_data_extent is None
        ):
            problems[sid] = CopyProblem.LAYOUT
            continue
        try:
            with paths(target.path).open("rb") as stream:
                ho, hs = item.hca_header_extent
                stream.seek(ho)
                parsed = parse_hca_header(stream.read(hs))
            if (
                parsed.channels != target.pcm.channels
                or parsed.rate != target.pcm.rate
                or parsed.frame_count * 1024 - parsed.delay - parsed.padding
                != target.pcm.frames
            ):
                problems[sid] = CopyProblem.LAYOUT
        except MalformedFormat, UnsupportedFormat, OSError:
            problems[sid] = CopyProblem.LAYOUT

    targets_by_identity: dict[tuple[int, int, int, bytes], list[str]] = {}
    for sid, material in selected.items():
        if material.codec == 7 and material.frame_data_extent is not None:
            targets_by_identity.setdefault(
                identity(targets[sid].path, material), []
            ).append(sid)
    all_by_identity: dict[tuple[int, int, int, bytes], set[tuple[str, int]]] = {}
    for path, items in index.materials.items():
        for material in items:
            _check(cancelled)
            if material.codec == 7 and material.frame_data_extent is not None:
                all_by_identity.setdefault(identity(path, material), set()).add(
                    (path, material.index)
                )
    patches: dict[str, list[SeadPatch]] = {}
    instructions: dict[str, AudioInstruction] = {}
    for ident, group in targets_by_identity.items():
        if any(sid in problems for sid in group):
            continue
        locations = {(targets[sid].path, selected[sid].index) for sid in group}
        if all_by_identity[ident] - locations:
            problems.update((sid, CopyProblem.OTHER_COPY) for sid in group)
            continue
        if len({targets[sid].pcm for sid in group}) != 1:
            problems.update((sid, CopyProblem.LAYOUT) for sid in group)
            continue
        instruction = replace(
            targets[group[0]].instruction,
            cuts=tuple(cut for sid in group for cut in targets[sid].instruction.cuts),
        )
        for sid in group:
            material = selected[sid]
            patches.setdefault(targets[sid].path, []).append(
                SeadPatch(material.index, targets[sid].pcm, instruction)
            )
            instructions[sid] = instruction
    return SeadPlan(
        {path: tuple(items) for path, items in patches.items()}, problems, instructions
    )
