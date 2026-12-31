"""Coordinator helpers for preserving and censoring Wwise PCM media."""

from __future__ import annotations

import os
import stat
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from muteinous.core.filtering.audio_edits import AudioInstruction
from muteinous.infrastructure.installation.originals import OriginalView
from muteinous.infrastructure.tools.vgmstream import VgmstreamDecoder
from muteinous.models.source import SourceAssetId, SourceFingerprint
from muteinous.plugins.video_games.formats.audio.wwise_copies import (
    CopyProblem,
    CopyTarget,
    WwiseIndex,
    index_wwise,
    plan_copies,
)
from muteinous.plugins.video_games.formats.audio.wwise_writer import (
    MediaPatch,
    write_patched_file,
)
from muteinous.plugins.video_games.formats.errors import ReadCancelled

if TYPE_CHECKING:
    from muteinous.workflow.service import Review


@dataclass(frozen=True, slots=True)
class WwiseOptions:
    vorbis: bool = False
    ignore_archives: bool = False


@dataclass(frozen=True, slots=True)
class WwiseCheck:
    problems: Mapping[str, CopyProblem]
    patches: Mapping[str, tuple[MediaPatch, ...]]
    instructions: Mapping[str, AudioInstruction]
    sizes: Mapping[str, int]
    unchecked: tuple[str, ...]
    decoder: Callable[[], VgmstreamDecoder] | None = None


def target_map(review: Review, segment_ids: Iterable[str]) -> dict[str, CopyTarget]:
    """Build targets for reviewed lines with writable Wwise identities."""
    targets: dict[str, CopyTarget] = {}
    for sid in segment_ids:
        metadata = review.scan.audio[sid]
        parts = wwise_parts(sid, metadata.native_encoding)
        audio = review.preview.line(sid).audio if review.preview is not None else None
        if parts is None or audio is None or audio.instruction is None:
            continue
        targets[sid] = CopyTarget(
            parts[0],
            parts[1],
            metadata.pcm,
            audio.instruction,
            metadata.native_encoding == "wwise-vorbis",
        )
    return targets


def wwise_parts(sid: str, native_encoding: str) -> tuple[str, str | None] | None:
    """Return a loose WEM or Wwise container location for supported media."""
    if native_encoding not in {"wwise-pcm", "wwise-vorbis"}:
        return None
    if sid.startswith("wem:"):
        path = sid[4:]
        return (path, None) if path and "::" not in path else None
    for prefix in ("bnk:", "pck:", "wwise-chain:"):
        if sid.startswith(prefix):
            path, separator, key = sid[len(prefix) :].partition("::")
            return (path, key) if path and separator and key else None
    return None


def installation_files(
    game: Path, view: OriginalView
) -> tuple[tuple[tuple[str, Path], ...], tuple[str, ...]]:
    files: list[tuple[str, Path]] = []
    unreadable: set[str] = set()
    stack = [game]
    while stack:
        folder = stack.pop()
        try:
            with os.scandir(folder) as scan:
                entries = sorted(scan, key=lambda entry: entry.name.casefold())
        except OSError:
            unreadable.add(folder.relative_to(game).as_posix() or ".")
            continue
        for entry in entries:
            relative = Path(entry.path).relative_to(game).as_posix()
            try:
                info = entry.stat(follow_symlinks=False)
                if stat.S_ISLNK(info.st_mode) or (
                    getattr(info, "st_file_attributes", 0)
                    & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)
                ):
                    unreadable.add(relative)
                elif stat.S_ISDIR(info.st_mode):
                    stack.append(Path(entry.path))
                elif stat.S_ISREG(info.st_mode):
                    relpath = Path(relative)
                    if not view.is_added(relpath):
                        files.append((relative, view.path(relpath)))
            except OSError:
                unreadable.add(relative)
    return tuple(sorted(files)), tuple(sorted(unreadable))


def wwise_checker(
    game: Path,
    app_root: Path,
    cancelled: Callable[[], bool] | None = None,
    *,
    options: WwiseOptions = WwiseOptions(),
    decoder: Callable[[], VgmstreamDecoder] | None = None,
) -> Callable[[Mapping[str, CopyTarget]], WwiseCheck]:
    """Build a reusable lazy index and assess requested Wwise targets."""
    view: OriginalView | None = None
    indexed = False
    cached_index: WwiseIndex | None = None
    indexed_files: tuple[tuple[str, Path], ...] = ()
    sizes: dict[str, int] = {}

    def check(targets: Mapping[str, CopyTarget]) -> WwiseCheck:
        nonlocal view, indexed, indexed_files, cached_index
        disabled = {
            key: CopyProblem.NOT_ENABLED
            for key, target in targets.items()
            if target.vorbis and not options.vorbis
        }
        targets = {
            key: target for key, target in targets.items() if key not in disabled
        }
        if not targets:
            return WwiseCheck(disabled, {}, {}, {}, (), decoder)
        if not indexed:
            view = OriginalView(game, app_root)
            indexed_files, unreadable = installation_files(game, view)
            index = index_wwise(
                indexed_files, unreadable=unreadable, cancelled=cancelled
            )
            sizes.update(
                (relative, path.stat().st_size) for relative, path in indexed_files
            )
            cached_index = index
            indexed = True
        assert view is not None
        assert cached_index is not None
        index = cached_index
        plan = plan_copies(
            index,
            targets,
            lambda relative: view.path(Path(relative)),
            ignore_archives=options.ignore_archives,
            cancelled=cancelled,
        )
        target_offsets = {(ref.path, ref.key): ref.offset for ref in index.media}
        patch_instructions = {
            (path, patch.offset): patch.instruction
            for path, patches in plan.patches.items()
            for patch in patches
        }
        instructions = {}
        for sid, target in targets.items():
            offset = target_offsets.get((target.path, target.key))
            if offset is None:
                continue
            instruction = patch_instructions.get((target.path, offset))
            if instruction is not None:
                instructions[sid] = instruction
        return WwiseCheck(
            {**disabled, **plan.problems},
            plan.patches,
            instructions,
            dict(sizes),
            tuple(sorted(set(index.unchecked) | set(index.archives))),
            decoder,
        )

    return check


class WwiseWriteError(Exception):
    """A writer failure annotated with its game-relative destination."""

    def __init__(self, relative: str, error: BaseException) -> None:
        self.relative = relative
        self.error = error
        super().__init__(str(error))


def write_wwise_files(
    review: Review,
    check: WwiseCheck,
    view: OriginalView,
    payload: Path,
    cancelled: Callable[[], bool],
) -> tuple[tuple[str, Path, SourceFingerprint, SourceFingerprint], ...]:
    """Write planned Wwise files and return relative paths and evidence."""
    results = []
    for number, relative in enumerate(sorted(check.patches)):
        staged_path = payload / f"wwise-{number:06d}.bin"
        try:
            original, staged = write_patched_file(
                view.path(Path(relative)),
                staged_path,
                check.patches[relative],
                lambda source: view.path(Path(source)),
                expected=review.scan.fingerprints.get(SourceAssetId(relative)),
                cancelled=cancelled,
                decoder=check.decoder,
            )
        except ReadCancelled:
            raise
        except Exception as error:
            raise WwiseWriteError(relative, error) from error
        results.append((relative, staged_path, original, staged))
    return tuple(results)
