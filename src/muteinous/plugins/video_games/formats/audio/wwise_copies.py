"""Index Wwise media and plan censorship across duplicate and prefetch copies."""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, replace
from enum import StrEnum
from pathlib import Path
from typing import BinaryIO

from blake3 import blake3

from muteinous.core.audio.pcm import PCMFormat
from muteinous.core.filtering.audio_edits import AudioInstruction
from muteinous.plugins.video_games.formats.audio.base import AudioFormat
from muteinous.plugins.video_games.formats.audio.containers import (
    list_bank,
    list_package,
)
from muteinous.plugins.video_games.formats.audio.supported import audio_formats
from muteinous.plugins.video_games.formats.audio.wem import _matches_wem
from muteinous.plugins.video_games.formats.audio.wwise_chain import (
    _matches_chain,
    list_wwise_chain,
)
from muteinous.plugins.video_games.formats.audio.wwise_vorbis import read_vorbis_layout
from muteinous.plugins.video_games.formats.audio.wwise_writer import (
    MediaPatch,
    WwiseMedia,
    censored_blocks,
    parse_media,
)
from muteinous.plugins.video_games.formats.errors import (
    MalformedFormat,
    ReadCancelled,
    UnsupportedFormat,
)

_BLOCK = 64 * 1024
_ARCHIVE_IDS = {
    "zip",
    "vpk",
    "bif",
    "p3a",
    "fbq",
    "pak",
    "iostore",
    "upk",
    "unity",
    "craf",
}


@dataclass(frozen=True, slots=True)
class MediaRef:
    path: str
    key: str | None
    offset: int
    size: int
    media_id: int | None
    media: WwiseMedia


@dataclass(frozen=True, slots=True)
class WwiseIndex:
    media: tuple[MediaRef, ...]
    unchecked: tuple[str, ...]
    archives: tuple[str, ...] = ()


def _check(cancelled: Callable[[], bool] | None) -> None:
    if cancelled is not None and cancelled():
        raise ReadCancelled("Wwise copy indexing cancelled")


def _head(stream: BinaryIO, size: int, amount: int = 40) -> bytes:
    stream.seek(0)
    return stream.read(min(size, amount))


def archive_candidate(
    stream: BinaryIO,
    path: str,
    size: int,
    head: bytes,
    formats: tuple[AudioFormat, ...],
) -> bool:
    suffix = Path(path).suffix.casefold()
    for fmt in formats:
        if fmt.id not in _ARCHIVE_IDS:
            continue
        if suffix in fmt.suffixes:
            return True
        sample = head[: fmt.head_size]
        if fmt.matches_head(sample):
            if fmt.confirms_head is None or fmt.confirms_head(stream, lambda: False):
                return True
        if fmt.matches_stream is not None and fmt.matches_stream(stream, head):
            return True
        if fmt.matches_tail is not None and fmt.tail_size:
            stream.seek(max(0, size - fmt.tail_size))
            if fmt.matches_tail(stream.read(fmt.tail_size)):
                return True
    return False


def index_wwise(
    files: Iterable[tuple[str, Path]],
    *,
    unreadable: Iterable[str] = (),
    cancelled: Callable[[], bool] | None = None,
) -> WwiseIndex:
    refs: list[MediaRef] = []
    unchecked = set(unreadable)
    archives: set[str] = set()
    formats = audio_formats()
    for path, source in files:
        _check(cancelled)
        try:
            with source.open("rb") as stream:
                stream.seek(0, 2)
                size = stream.tell()
                head = _head(stream, size)
                suffix = Path(path).suffix.casefold()
                if not size:
                    continue
                if head.startswith((b"BKHD", b"AKPK")):
                    try:
                        listing = (
                            list_bank(stream, 0, size)
                            if head.startswith(b"BKHD")
                            else list_package(stream, size)
                        )
                        if listing.problems:
                            unchecked.add(path)
                            continue
                        for sound in listing.sounds:
                            _check(cancelled)
                            amount = max(0, min(sound.size, size - sound.offset))
                            media = parse_media(stream, sound.offset, amount)
                            if media is not None:
                                refs.append(
                                    MediaRef(
                                        path,
                                        sound.key,
                                        sound.offset,
                                        amount,
                                        int(sound.key.rsplit(":", 1)[-1])
                                        if sound.key.rsplit(":", 1)[-1].isascii()
                                        and sound.key.rsplit(":", 1)[-1].isdigit()
                                        else None,
                                        media,
                                    )
                                )
                    except MalformedFormat, UnsupportedFormat:
                        unchecked.add(path)
                    continue
                is_riff = (
                    len(head) >= 12
                    and head[:4] in (b"RIFF", b"RIFX")
                    and head[8:12] in (b"WAVE", b"XWMA")
                    and (_matches_wem(head) or suffix == ".wem")
                )
                if is_riff:
                    if _matches_chain(stream, head):
                        try:
                            listing = list_wwise_chain(
                                stream, size, cancelled=cancelled
                            )
                            for sound in listing.sounds:
                                media = parse_media(stream, sound.offset, sound.size)
                                if media is not None:
                                    refs.append(
                                        MediaRef(
                                            path,
                                            sound.key,
                                            sound.offset,
                                            sound.size,
                                            None,
                                            media,
                                        )
                                    )
                        except MalformedFormat, UnsupportedFormat:
                            unchecked.add(path)
                    else:
                        media = parse_media(stream, 0, size)
                        if media is not None:
                            stem = Path(path).stem
                            media_id = (
                                int(stem) if stem.isascii() and stem.isdigit() else None
                            )
                            refs.append(MediaRef(path, None, 0, size, media_id, media))
                    continue
                if suffix in {".wem", ".bnk", ".pck"}:
                    unchecked.add(path)
                elif archive_candidate(stream, path, size, head, formats):
                    archives.add(path)
        except OSError:
            unchecked.add(path)
    return WwiseIndex(tuple(refs), tuple(sorted(unchecked)), tuple(sorted(archives)))


class CopyProblem(StrEnum):
    NOT_ENABLED = "not-enabled"
    UNCHECKED = "unchecked"
    OTHER_COPY = "other-copy"
    LAYOUT = "layout"
    COMPRESSED = "compressed"
    SIGNED = "signed"
    ENCRYPTED = "encrypted"


@dataclass(frozen=True, slots=True)
class CopyTarget:
    path: str
    key: str | None
    pcm: PCMFormat
    instruction: AudioInstruction
    vorbis: bool = False


@dataclass(frozen=True, slots=True)
class CopyPlan:
    patches: Mapping[str, tuple[MediaPatch, ...]]
    problems: Mapping[str, CopyProblem]


def _digest(stream: BinaryIO, offset: int, amount: int) -> bytes:
    hasher = blake3()
    position = 0
    while position < amount:
        stream.seek(offset + position)
        block = stream.read(min(_BLOCK, amount - position))
        if not block:
            raise OSError("short Wwise sample read")
        hasher.update(block)
        position += len(block)
    return hasher.digest()


def _render_digest(
    stream: BinaryIO, ref: MediaRef, instruction: AudioInstruction, amount: int
) -> bytes:
    hasher = blake3()
    remaining = amount
    for block in censored_blocks(stream, ref.offset, ref.size, ref.media, instruction):
        if not remaining:
            break
        piece = block[:remaining]
        hasher.update(piece)
        remaining -= len(piece)
    if remaining:
        raise OSError("short censored Wwise media")
    return hasher.digest()


def plan_copies(
    index: WwiseIndex,
    targets: Mapping[str, CopyTarget],
    paths: Callable[[str], Path],
    *,
    ignore_archives: bool = False,
    cancelled: Callable[[], bool] | None = None,
) -> CopyPlan:
    if index.unchecked or (index.archives and not ignore_archives):
        return CopyPlan({}, {key: CopyProblem.UNCHECKED for key in targets})
    problems: dict[str, CopyProblem] = {}
    refs_by_location = {(ref.path, ref.key): ref for ref in index.media}
    target_refs: dict[str, MediaRef] = {}
    target_kinds: dict[str, str] = {}
    for target_id, target in targets.items():
        _check(cancelled)
        ref = refs_by_location.get((target.path, target.key))
        valid = False
        if ref is not None and ref.media.complete:
            if target.vorbis and ref.media.format_tag == 0xFFFF:
                try:
                    with paths(ref.path).open("rb") as stream:
                        layout = read_vorbis_layout(stream, ref.offset, ref.size)
                    valid = (layout.channels, layout.rate, layout.frames) == (
                        target.pcm.channels,
                        target.pcm.rate,
                        target.pcm.frames,
                    )
                except MalformedFormat, UnsupportedFormat, OSError:
                    valid = False
            elif not target.vorbis and ref.media.pcm16:
                valid = (
                    ref.media.channels == target.pcm.channels
                    and ref.media.rate == target.pcm.rate
                    and ref.media.data_size is not None
                    and ref.media.data_size // (2 * target.pcm.channels)
                    == target.pcm.frames
                )
        if not valid or ref is None:
            problems[target_id] = CopyProblem.LAYOUT
        else:
            target_refs[target_id] = ref
            target_kinds[target_id] = "vorbis" if target.vorbis else "pcm"

    digest_cache: dict[tuple[str, int], bytes] = {}

    def sample_digest(ref: MediaRef) -> bytes:
        location = (ref.path, ref.offset)
        if location not in digest_cache:
            assert ref.media.data_offset is not None and ref.media.data_size is not None
            with paths(ref.path).open("rb") as stream:
                digest_cache[location] = _digest(
                    stream, ref.offset + ref.media.data_offset, ref.media.data_size
                )
        return digest_cache[location]

    complete_by_shape: dict[tuple[str, int, int, int], list[MediaRef]] = {}
    for ref in index.media:
        if (
            ref.media.complete
            and (ref.media.pcm16 or ref.media.format_tag == 0xFFFF)
            and ref.media.channels is not None
            and ref.media.rate is not None
            and ref.media.data_size is not None
        ):
            complete_by_shape.setdefault(
                (
                    "vorbis" if ref.media.format_tag == 0xFFFF else "pcm",
                    ref.media.channels,
                    ref.media.rate,
                    ref.media.data_size,
                ),
                [],
            ).append(ref)

    identity: dict[str, tuple[str, int, int, int, bytes]] = {}
    groups: dict[tuple[str, int, int, int, bytes], list[str]] = {}
    for target_id, ref in target_refs.items():
        _check(cancelled)
        assert ref.media.channels is not None and ref.media.rate is not None
        assert ref.media.data_size is not None and ref.media.data_offset is not None
        ident = (
            target_kinds[target_id],
            ref.media.channels,
            ref.media.rate,
            ref.media.data_size,
            sample_digest(ref),
        )
        identity[target_id] = ident
        groups.setdefault(ident, []).append(target_id)
    instructions: dict[str, AudioInstruction] = {}
    recordings: dict[tuple[str, int, int, int, bytes], list[MediaRef]] = {}
    target_shapes = {(ident[0], ident[1], ident[2], ident[3]) for ident in groups}
    for shape in target_shapes:
        for ref in complete_by_shape.get(shape, ()):
            _check(cancelled)
            assert ref.media.channels is not None
            assert ref.media.rate is not None and ref.media.data_size is not None
            recording = (*shape, sample_digest(ref))
            recordings.setdefault(recording, []).append(ref)
    for ident, group in groups.items():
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
        for target_id in group:
            instructions[target_id] = instruction
        locations = {(target_refs[key].path, target_refs[key].key) for key in group}
        if any(
            (ref.path, ref.key) not in locations for ref in recordings.get(ident, ())
        ):
            for target_id in group:
                problems[target_id] = CopyProblem.OTHER_COPY
    return _evaluate_prefetch(
        index, targets, target_refs, identity, instructions, problems, paths, cancelled
    )


def _evaluate_prefetch(
    index: WwiseIndex,
    targets: Mapping[str, CopyTarget],
    target_refs: Mapping[str, MediaRef],
    identity: Mapping[str, tuple[str, int, int, int, bytes]],
    instructions: Mapping[str, AudioInstruction],
    problems: dict[str, CopyProblem],
    paths: Callable[[str], Path],
    cancelled: Callable[[], bool] | None,
) -> CopyPlan:
    prefetch_patches: dict[str, list[MediaPatch]] = {}
    targets_by_format: dict[tuple[int | None, int | None, int | None], list[str]] = {}
    targets_by_media_id: dict[int, list[str]] = {}
    active_by_format: dict[tuple[int | None, int | None, int | None], set[str]] = {}
    active_by_media_id: dict[int, set[str]] = {}
    target_ids_by_ref: dict[tuple[str, str | None], list[str]] = {}
    target_groups = _target_groups(target_refs, identity)
    for key, ref in target_refs.items():
        fmt = (ref.media.format_tag, ref.media.channels, ref.media.rate)
        targets_by_format.setdefault(fmt, []).append(key)
        if key not in problems:
            active_by_format.setdefault(fmt, set()).add(key)
        if ref.media_id is not None:
            targets_by_media_id.setdefault(ref.media_id, []).append(key)
            if key not in problems:
                active_by_media_id.setdefault(ref.media_id, set()).add(key)
        target_ids_by_ref.setdefault((ref.path, ref.key), []).append(key)

    def mark(key: str, problem: CopyProblem = CopyProblem.OTHER_COPY) -> None:
        if key in problems:
            return
        problems[key] = problem
        ref = target_refs[key]
        active_by_format[
            (ref.media.format_tag, ref.media.channels, ref.media.rate)
        ].discard(key)
        if ref.media_id is not None:
            active_by_media_id[ref.media_id].discard(key)

    pending_prefetches: list[tuple[MediaRef, bytes, bytes]] = []
    sizes_by_bucket: dict[bytes, set[int]] = {}
    for pref in index.media:
        _check(cancelled)
        media = pref.media
        if (
            media.complete
            or media.data_offset is None
            or pref.size <= media.data_offset
        ):
            continue
        fmt = (media.format_tag, media.channels, media.rate)
        if not (
            active_by_format.get(fmt)
            or (pref.media_id is not None and active_by_media_id.get(pref.media_id))
        ):
            continue
        with paths(pref.path).open("rb") as stream:
            stream.seek(pref.offset)
            prefix = stream.read(16)
            own_digest = _digest(stream, pref.offset, pref.size)
        pending_prefetches.append((pref, prefix, own_digest))
        sizes_by_bucket.setdefault(prefix, set()).add(pref.size)

    digest_index: dict[tuple[bytes, int, bytes], list[MediaRef]] = {}
    wanted = {
        (bucket, pref.size, own_digest)
        for pref, bucket, own_digest in pending_prefetches
    }
    if sizes_by_bucket:
        for full in index.media:
            _check(cancelled)
            if not full.media.complete:
                continue
            with paths(full.path).open("rb") as stream:
                stream.seek(full.offset)
                bucket = stream.read(16)
                lengths = tuple(
                    size
                    for size in sorted(sizes_by_bucket.get(bucket, ()))
                    if size <= full.size
                )
                if not lengths:
                    continue
                stream.seek(full.offset)
                hasher = blake3()
                position = 0
                for amount in lengths:
                    while position < amount:
                        _check(cancelled)
                        block = stream.read(min(_BLOCK, amount - position))
                        if not block:
                            raise OSError("short Wwise sample read")
                        hasher.update(block)
                        position += len(block)
                    digest_key = (bucket, amount, hasher.digest())
                    if digest_key in wanted:
                        digest_index.setdefault(digest_key, []).append(full)

    explanations_by_key: dict[tuple[bytes, int, bytes], tuple[MediaRef, ...]] = {}
    explanations_by_prefetch: list[tuple[MediaRef, tuple[MediaRef, ...]]] = []
    for pref, bucket, own_digest in pending_prefetches:
        digest_key = (bucket, pref.size, own_digest)
        if digest_key not in explanations_by_key:
            explanations_by_key[digest_key] = tuple(digest_index.get(digest_key, ()))
        explanations_by_prefetch.append((pref, explanations_by_key[digest_key]))

    render_digests: dict[tuple[str, str | None, int, int, int], bytes] = {}
    own_digests = {
        (pref.path, pref.offset, pref.size): digest
        for pref, _, digest in pending_prefetches
    }

    while True:
        changed = False
        prefetch_patches = {}
        for pref, matched_refs in explanations_by_prefetch:
            _check(cancelled)
            if not matched_refs:
                fmt = (pref.media.format_tag, pref.media.channels, pref.media.rate)
                if active_by_format.get(fmt):
                    for key in targets_by_format.get(fmt, ()):
                        mark(key)
                        changed = True
                if pref.media_id is not None and active_by_media_id.get(pref.media_id):
                    for key in targets_by_media_id.get(pref.media_id, ()):
                        mark(key)
                        changed = True
                continue
            active: list[tuple[MediaRef, str]] = []
            rendered: set[bytes] = set()
            render_failed = False
            for ref in matched_refs:
                ids = target_ids_by_ref.get((ref.path, ref.key), ())
                target_id = next((item for item in ids if item not in problems), None)
                if target_id is None:
                    own_key = (pref.path, pref.offset, pref.size)
                    if own_key not in own_digests:
                        with paths(pref.path).open("rb") as stream:
                            own_digests[own_key] = _digest(
                                stream, pref.offset, pref.size
                            )
                    rendered.add(own_digests[own_key])
                    continue
                active.append((ref, target_id))
                instruction = instructions[target_id]
                render_key = (
                    ref.path,
                    ref.key,
                    ref.offset,
                    id(instruction),
                    pref.size,
                )
                if render_key not in render_digests:
                    with paths(ref.path).open("rb") as stream:
                        try:
                            render_digests[render_key] = _render_digest(
                                stream, ref, instruction, pref.size
                            )
                        except ValueError:
                            mark(target_id, CopyProblem.LAYOUT)
                            changed = True
                            render_failed = True
                            break
                rendered.add(render_digests[render_key])
            if render_failed:
                continue
            if not active:
                continue
            own_key = (pref.path, pref.offset, pref.size)
            if own_key not in own_digests:
                with paths(pref.path).open("rb") as stream:
                    own_digests[own_key] = _digest(stream, pref.offset, pref.size)
            own = own_digests[own_key]
            if len(rendered) != 1:
                for _, key in active:
                    if key not in problems:
                        mark(key)
                        changed = True
            else:
                if next(iter(rendered)) != own:
                    ref, key = active[0]
                    prefetch_patches.setdefault(pref.path, []).append(
                        MediaPatch(
                            pref.offset,
                            pref.size,
                            ref.path,
                            ref.offset,
                            ref.size,
                            instructions[key],
                        )
                    )
        for group in target_groups:
            if any(key in problems for key in group):
                for key in group:
                    if key not in problems:
                        mark(key)
                        changed = True
        if not changed:
            break
    result: dict[str, list[MediaPatch]] = {}
    for key, ref in target_refs.items():
        if key not in problems:
            result.setdefault(ref.path, []).append(
                MediaPatch(
                    ref.offset,
                    ref.size,
                    ref.path,
                    ref.offset,
                    ref.size,
                    instructions[key],
                )
            )
    for path, items in prefetch_patches.items():
        result.setdefault(path, []).extend(items)
    normalized: dict[str, tuple[MediaPatch, ...]] = {}
    for path, items in result.items():
        unique = {
            (
                p.offset,
                p.length,
                p.source,
                p.source_offset,
                p.source_size,
                p.instruction,
            ): p
            for p in items
        }
        normalized[path] = tuple(sorted(unique.values(), key=lambda p: p.offset))
    return CopyPlan(normalized, problems)


def _target_groups(
    target_refs: Mapping[str, MediaRef],
    identity: Mapping[str, tuple[str, int, int, int, bytes]],
) -> tuple[tuple[str, ...], ...]:
    groups: dict[tuple[str, int, int, int, bytes], list[str]] = {}
    for key in target_refs:
        groups.setdefault(identity[key], []).append(key)
    return tuple(tuple(group) for group in groups.values())
