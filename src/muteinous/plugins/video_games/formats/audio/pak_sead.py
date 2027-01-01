"""Index and plan SEAD HCA edits stored in Unreal pak entries."""

from __future__ import annotations

import tempfile
from collections.abc import Callable, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, replace
from pathlib import Path, PurePosixPath
from typing import BinaryIO, ContextManager, Iterator, cast

from blake3 import blake3

from muteinous.core.archive_key import ArchiveKey
from muteinous.core.filtering.audio_edits import AudioInstruction
from muteinous.plugins.video_games.formats.audio.embedded import bounded_slice
from muteinous.plugins.video_games.formats.audio.hca import parse_hca_header
from muteinous.plugins.video_games.formats.audio.pak import (
    EMBEDDED_UEXP_PROBE_BYTES,
)
from muteinous.plugins.video_games.formats.audio.pak_copies import (
    PakIndex,
    PakMod,
    PakModFile,
    PakPlan,
    PakSeadPatch,
    PakTarget,
)
from muteinous.plugins.video_games.formats.audio.sead import (
    _is_ys7_sai_table,
    find_embedded_bank,
)
from muteinous.plugins.video_games.formats.audio.sead_copies import (
    SeadIndex,
    index_sead,
)
from muteinous.plugins.video_games.formats.audio.sead_writer import (
    SeadMaterial,
    sead_materials,
)
from muteinous.plugins.video_games.formats.audio.wwise_copies import CopyProblem
from muteinous.plugins.video_games.formats.containers.pak import (
    PakEntry,
    copy_entry,
    read_head,
)
from muteinous.plugins.video_games.formats.errors import (
    KeyRequired,
    MalformedFormat,
    ReadCancelled,
    UnsupportedFormat,
)


@dataclass(frozen=True, slots=True)
class PakSeadBank:
    archive: str
    entry: PakEntry
    offset: int
    materials: tuple[SeadMaterial, ...]
    digests: Mapping[int, bytes]
    headers: Mapping[int, bytes]
    companions: tuple[PakEntry, ...]


@dataclass(frozen=True, slots=True)
class PakSeadIndex:
    banks: tuple[PakSeadBank, ...]
    unchecked: tuple[str, ...]
    loose: SeadIndex


def _check(cancelled: Callable[[], bool] | None) -> None:
    if cancelled is not None and cancelled():
        raise ReadCancelled("Pak SEAD operation cancelled")


def index_pak_sead(
    index: PakIndex,
    files: Sequence[tuple[str, Path]],
    *,
    unreadable: Sequence[str] = (),
    archive_key: ArchiveKey | None = None,
    cancelled: Callable[[], bool] | None = None,
) -> PakSeadIndex:
    loose = index_sead(
        [
            (relative, path)
            for relative, path in files
            if relative not in index.directories
        ],
        unreadable=unreadable,
        cancelled=cancelled,
    )
    unchecked: set[str] = set()
    banks: list[PakSeadBank] = []
    for relative, directory in index.directories.items():
        entries = {entry.path: entry for entry in directory.entries}
        candidates = []
        for entry in directory.entries:
            suffix = Path(entry.path).suffix.casefold()
            if suffix in {".sab", ".mab"}:
                candidates.append(entry)
            elif suffix == ".uexp" and entry.path[:-5] + ".uasset" in entries:
                try:
                    with files_archive(relative, files) as archive:
                        head = read_head(
                            archive,
                            directory,
                            entry,
                            EMBEDDED_UEXP_PROBE_BYTES,
                            archive_key=archive_key,
                            cancelled=cancelled,
                        )
                    if find_embedded_bank(head, entry.size) is not None:
                        candidates.append(entry)
                except OSError, MalformedFormat, UnsupportedFormat, KeyRequired:
                    unchecked.add(relative)
        if any(
            Path(name).suffix.casefold() in {".sab", ".mab", ".uexp"}
            for name, _error in directory.problems
        ):
            unchecked.add(relative)
        if not candidates:
            continue
        try:
            with files_archive(relative, files) as archive:
                for entry in candidates:
                    _check(cancelled)
                    with tempfile.SpooledTemporaryFile(
                        max_size=8 * 1024 * 1024
                    ) as stream:
                        file_stream = cast(BinaryIO, stream)
                        copy_entry(
                            archive,
                            directory,
                            entry,
                            file_stream.write,
                            archive_key=archive_key,
                            cancelled=cancelled,
                        )
                        if Path(entry.path).suffix.casefold() in {".sab", ".mab"}:
                            if _is_ys7_sai_table(file_stream, entry.size):
                                continue
                            offset, size = 0, entry.size
                        else:
                            file_stream.seek(0)
                            head = file_stream.read(EMBEDDED_UEXP_PROBE_BYTES)
                            found = find_embedded_bank(head, entry.size)
                            if found is None:
                                continue
                            offset, size = found
                        materials = sead_materials(
                            bounded_slice(file_stream, offset, size, entry.size),
                            size,
                            cancelled=cancelled,
                        )
                        digests: dict[int, bytes] = {}
                        headers: dict[int, bytes] = {}
                        for material in materials:
                            if (
                                material.codec != 7
                                or material.frame_data_extent is None
                            ):
                                continue
                            frame_offset, frame_size = material.frame_data_extent
                            file_stream.seek(offset + frame_offset)
                            frame = file_stream.read(frame_size)
                            if len(frame) != frame_size:
                                raise MalformedFormat("short pak HCA frame data")
                            digests[material.index] = blake3(frame).digest()
                            if not material.encrypted and material.hca_header_extent:
                                h_offset, h_size = material.hca_header_extent
                                file_stream.seek(offset + h_offset)
                                header = file_stream.read(h_size)
                                if len(header) != h_size:
                                    raise MalformedFormat("short pak HCA header")
                                headers[material.index] = header
                        companions = (
                            (entry,)
                            if Path(entry.path).suffix.casefold() != ".uexp"
                            else tuple(
                                item
                                for item in (
                                    entries[entry.path[:-5] + ".uasset"],
                                    entry,
                                    entries.get(entry.path[:-5] + ".ubulk"),
                                )
                                if item is not None
                            )
                        )
                        banks.append(
                            PakSeadBank(
                                relative,
                                entry,
                                offset,
                                materials,
                                digests,
                                headers,
                                companions,
                            )
                        )
        except OSError, MalformedFormat, UnsupportedFormat, KeyRequired:
            unchecked.add(relative)
    return PakSeadIndex(tuple(banks), tuple(sorted(unchecked)), loose)


def files_archive(
    relative: str, files: Sequence[tuple[str, Path]]
) -> ContextManager[BinaryIO]:
    @contextmanager
    def opened() -> Iterator[BinaryIO]:
        path = next(path for name, path in files if name == relative)
        with path.open("rb") as stream:
            yield stream

    return opened()


def plan_pak_sead(
    index: PakIndex,
    banks: PakSeadIndex,
    targets: Mapping[str, PakTarget],
    paths: Callable[[str], Path],
    *,
    archive_key: ArchiveKey | None = None,
    cancelled: Callable[[], bool] | None = None,
) -> PakPlan:
    if index.unchecked or banks.unchecked or banks.loose.unchecked:
        return PakPlan((), {}, {sid: CopyProblem.UNCHECKED for sid in targets}, {}, {})
    if index.signed:
        return PakPlan((), {}, {sid: CopyProblem.SIGNED for sid in targets}, {}, {})
    problems: dict[str, CopyProblem] = {}
    locations = {
        (bank.archive.casefold(), bank.entry.path): bank for bank in banks.banks
    }
    selected: dict[str, tuple[PakSeadBank, SeadMaterial, bytes, bytes]] = {}
    for sid, target in targets.items():
        _check(cancelled)
        bank = locations.get((target.path.casefold(), target.key))
        if bank is None or not 1 <= target.material <= len(bank.materials):
            problems[sid] = CopyProblem.LAYOUT
            continue
        material = bank.materials[target.material - 1]
        extent = material.frame_data_extent
        header = bank.headers.get(material.index)
        if (
            material.codec != 7
            or material.encrypted
            or extent is None
            or header is None
        ):
            problems[sid] = CopyProblem.LAYOUT
            continue
        try:
            parsed = parse_hca_header(header)
            if (
                parsed.channels != target.pcm.channels
                or parsed.rate != target.pcm.rate
                or parsed.frame_count * 1024 - parsed.delay - parsed.padding
                != target.pcm.frames
                or index.directories[bank.archive].footer.version < 3
            ):
                raise MalformedFormat("target PCM or pak layout differs")
        except MalformedFormat, UnsupportedFormat, OSError:
            problems[sid] = CopyProblem.LAYOUT
            continue
        a, n = extent
        if any(
            other.frame_data_extent is not None
            and other.index != material.index
            and a < other.frame_data_extent[0] + other.frame_data_extent[1]
            and other.frame_data_extent[0] < a + n
            and other.frame_data_extent != extent
            for other in bank.materials
        ):
            problems[sid] = CopyProblem.LAYOUT
            continue
        selected[sid] = bank, material, bank.digests[material.index], header
    groups: dict[tuple[int, bytes], list[str]] = {}
    for sid, (_bank, material, digest, _header) in selected.items():
        assert material.frame_data_extent is not None
        groups.setdefault((material.frame_data_extent[1], digest), []).append(sid)
    mods: dict[str, list[PakModFile]] = {}
    destinations: dict[str, str] = {}
    instructions: dict[str, AudioInstruction] = {}
    virtual_origins: dict[str, str] = {}
    deleted_virtuals = {
        (directory.mount + deleted).casefold()
        for directory in index.directories.values()
        for deleted in directory.deleted
    }

    def entry_digest(archive_name: str, entry: PakEntry) -> bytes:
        digest = blake3()
        with paths(archive_name).open("rb") as stream:
            copy_entry(
                stream,
                index.directories[archive_name],
                entry,
                digest.update,
                archive_key=archive_key,
                cancelled=cancelled,
            )
        return digest.digest()

    for identity, group in groups.items():
        if len({targets[sid].pcm for sid in group}) != 1:
            problems.update((sid, CopyProblem.LAYOUT) for sid in group)
            continue
        locations_group = {
            (
                selected[sid][0].archive.casefold(),
                selected[sid][0].entry.path,
                selected[sid][1].index,
            )
            for sid in group
        }
        other = False
        for bank in banks.banks:
            for material in bank.materials:
                if (
                    material.codec == 7
                    and material.frame_data_extent
                    and bank.digests.get(material.index) == identity[1]
                    and material.frame_data_extent[1] == identity[0]
                    and (bank.archive.casefold(), bank.entry.path, material.index)
                    not in locations_group
                ):
                    other = True
        for relative, materials in banks.loose.materials.items():
            for material in materials:
                if (
                    material.codec == 7
                    and material.frame_data_extent
                    and material.frame_data_extent[1] == identity[0]
                ):
                    with paths(relative).open("rb") as stream:
                        stream.seek(material.frame_data_extent[0])
                        digest = blake3(stream.read(identity[0])).digest()
                    if digest == identity[1]:
                        other = True
        if other:
            problems.update((sid, CopyProblem.OTHER_COPY) for sid in group)
            continue
        instruction = replace(
            targets[group[0]].instruction,
            cuts=tuple(cut for sid in group for cut in targets[sid].instruction.cuts),
        )
        group_companions: list[
            tuple[str, PakSeadBank, PakEntry, SeadMaterial, bytes, bytes]
        ] = []
        for sid in group:
            bank, material, digest, header = selected[sid]
            if any(entry.encrypted for entry in bank.companions):
                problems.update((key, CopyProblem.ENCRYPTED) for key in group)
                group_companions = []
                break
            for companion in bank.companions:
                group_companions.append(
                    (sid, bank, companion, material, digest, header)
                )
        if not group_companions:
            continue

        virtual_entries: dict[str, list[tuple[str, PakEntry]]] = {}
        for _sid, bank, companion, _material, _digest, _header in group_companions:
            archive_name = bank.archive
            virtual = (
                index.directories[archive_name].mount + companion.path
            ).casefold()
            if virtual in deleted_virtuals:
                problems.update((sid, CopyProblem.OTHER_COPY) for sid in group)
                break
            virtual_entries.setdefault(virtual, []).append((archive_name, companion))
        if any(sid in problems for sid in group):
            continue
        try:
            for virtual in virtual_entries:
                candidates = [
                    (archive_name, entry)
                    for archive_name, directory in index.directories.items()
                    for entry in directory.entries
                    if (directory.mount + entry.path).casefold() == virtual
                ]
                if (
                    len(
                        {
                            entry_digest(archive_name, entry)
                            for archive_name, entry in candidates
                        }
                    )
                    > 1
                ):
                    problems.update((sid, CopyProblem.OTHER_COPY) for sid in group)
                    break
        except OSError, MalformedFormat, UnsupportedFormat, KeyRequired:
            problems.update((sid, CopyProblem.UNCHECKED) for sid in group)
            continue
        if any(sid in problems for sid in group):
            continue

        group_files: dict[tuple[str, str], list[PakSeadPatch]] = {}
        group_virtual_origins: dict[str, str] = {}
        for sid, bank, companion, material, digest, header in group_companions:
            archive_name = bank.archive
            virtual = (
                index.directories[archive_name].mount + companion.path
            ).casefold()
            origin_for_virtual = virtual_origins.get(virtual, archive_name)
            group_virtual_origins.setdefault(virtual, origin_for_virtual)
            patches = group_files.setdefault((origin_for_virtual, companion.path), [])
            if companion is bank.entry:
                assert material.frame_data_extent is not None
                offset = bank.offset + material.frame_data_extent[0]
                if offset not in {patch.offset for patch in patches}:
                    patches.append(
                        PakSeadPatch(
                            offset,
                            material.frame_data_extent[1],
                            digest,
                            header,
                            material,
                            targets[sid].pcm,
                            instruction,
                        )
                    )
        origin = group_virtual_origins[
            (
                index.directories[selected[group[0]][0].archive].mount
                + selected[group[0]][0].entry.path
            ).casefold()
        ]
        for (archive, entryname), patches in group_files.items():
            files_for_origin = mods.setdefault(archive, [])
            prior_index = next(
                (
                    number
                    for number, item in enumerate(files_for_origin)
                    if item.name.casefold() == entryname.casefold()
                ),
                None,
            )
            new_file = PakModFile(
                entryname,
                archive,
                None,
                0,
                next(
                    item.size
                    for item in index.directories[archive].entries
                    if item.path == entryname
                ),
                sead=tuple(patches),
            )
            if prior_index is None:
                files_for_origin.append(new_file)
            else:
                previous = files_for_origin[prior_index]
                files_for_origin[prior_index] = replace(
                    previous, sead=previous.sead + new_file.sead
                )
        virtual_origins.update(group_virtual_origins)
        dest = str(
            PurePosixPath(origin).with_name(
                f"{PurePosixPath(origin).stem}_muteinous_999_P.pak"
            )
        )
        for sid in group:
            instructions[sid] = instruction
            destinations[sid] = dest
    result = tuple(
        PakMod(
            origin,
            str(
                PurePosixPath(origin).with_name(
                    f"{PurePosixPath(origin).stem}_muteinous_999_P.pak"
                )
            ),
            index.directories[origin].footer.version,
            index.directories[origin].mount,
            tuple(items),
        )
        for origin, items in mods.items()
    )
    return PakPlan(result, {}, problems, instructions, destinations)


def merge_pak_plans(ogg: PakPlan, sead: PakPlan) -> PakPlan:
    mods: dict[str, PakMod] = {mod.destination: mod for mod in ogg.mods}
    problems = {**ogg.problems, **sead.problems}
    for mod in sead.mods:
        prior = mods.get(mod.destination)
        if prior is None:
            mods[mod.destination] = mod
            continue
        names = {item.name.casefold() for item in prior.files}
        duplicates = names & {item.name.casefold() for item in mod.files}
        affected = [
            sid for sid, dest in sead.destinations.items() if dest == mod.destination
        ]
        if duplicates:
            problems.update((sid, CopyProblem.LAYOUT) for sid in affected)
            continue
        mods[mod.destination] = replace(prior, files=prior.files + mod.files)
    return PakPlan(
        tuple(mods.values()),
        ogg.edits,
        problems,
        {**ogg.instructions, **sead.instructions},
        {**ogg.destinations, **sead.destinations},
    )
