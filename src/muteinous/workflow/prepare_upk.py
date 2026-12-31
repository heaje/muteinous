"""Coordinator helpers for censoring Vorbis sounds in Unreal packages."""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from muteinous.core.filtering.audio_edits import AudioInstruction
from muteinous.infrastructure.installation.originals import OriginalView
from muteinous.infrastructure.sources.fingerprints import fingerprint_file
from muteinous.models.source import SourceAssetId, SourceFingerprint
from muteinous.plugins.video_games.formats.audio.ogg_vorbis_writer import (
    write_censored_vorbis,
)
from muteinous.plugins.video_games.formats.audio.upk_copies import (
    UpkEdit,
    UpkIndex,
    UpkPatch,
    UpkTarget,
    index_upk,
    plan_upk_copies,
)
from muteinous.plugins.video_games.formats.audio.upk_writer import (
    write_patched_package,
)
from muteinous.plugins.video_games.formats.audio.wwise_copies import CopyProblem
from muteinous.plugins.video_games.formats.errors import ReadCancelled
from muteinous.workflow.prepare_wwise import installation_files

if TYPE_CHECKING:
    from muteinous.workflow.service import Review


@dataclass(frozen=True, slots=True)
class UpkCheck:
    problems: Mapping[str, CopyProblem]
    patches: Mapping[str, tuple[UpkPatch, ...]]
    edits: Mapping[bytes, UpkEdit]
    instructions: Mapping[str, AudioInstruction]
    sizes: Mapping[str, int]
    unchecked: tuple[str, ...]


def upk_parts(sid: str, native_encoding: str) -> tuple[str, str] | None:
    if not sid.startswith("upk:") or native_encoding != "vorbis":
        return None
    path, separator, key = sid[4:].partition("::")
    if not path or not separator or not key or "::" in key:
        return None
    return path, key


def target_map(review: Review, segment_ids: Iterable[str]) -> dict[str, UpkTarget]:
    targets: dict[str, UpkTarget] = {}
    for sid in segment_ids:
        metadata = review.scan.audio[sid]
        parts = upk_parts(sid, metadata.native_encoding)
        audio = review.preview.line(sid).audio if review.preview is not None else None
        if parts is not None and audio is not None and audio.instruction is not None:
            targets[sid] = UpkTarget(
                parts[0], parts[1], metadata.pcm, audio.instruction
            )
    return targets


def upk_checker(
    game: Path, app_root: Path, cancelled: Callable[[], bool] | None = None
) -> Callable[[Mapping[str, UpkTarget]], UpkCheck]:
    view: OriginalView | None = None
    indexed = False
    cached_index: UpkIndex | None = None
    sizes: dict[str, int] = {}
    digests: dict[tuple[str, int, int], bytes] = {}

    def check(targets: Mapping[str, UpkTarget]) -> UpkCheck:
        nonlocal view, indexed, cached_index
        if not indexed:
            view = OriginalView(game, app_root)
            files, unreadable = installation_files(game, view)
            cached_index = index_upk(files, unreadable=unreadable, cancelled=cancelled)
            sizes.update((relative, path.stat().st_size) for relative, path in files)
            indexed = True
        assert view is not None and cached_index is not None
        plan = plan_upk_copies(
            cached_index,
            targets,
            lambda relative: view.path(Path(relative)),
            cancelled=cancelled,
            digests=digests,
        )
        return UpkCheck(
            plan.problems,
            plan.patches,
            plan.edits,
            plan.instructions,
            dict(sizes),
            cached_index.unchecked,
        )

    return check


class UpkWriteError(Exception):
    def __init__(self, relative: str, error: BaseException) -> None:
        self.relative = relative
        self.error = error
        super().__init__(str(error))


def write_upk_files(
    review: Review,
    check: UpkCheck,
    view: OriginalView,
    payload: Path,
    cancelled: Callable[[], bool],
) -> tuple[tuple[str, Path, SourceFingerprint, SourceFingerprint], ...]:
    censored: dict[bytes, Path] = {}
    temporary: list[Path] = []
    try:
        for index, (digest, edit) in enumerate(check.edits.items()):
            if cancelled():
                raise ReadCancelled("Preparation cancelled")
            relative, patch = next(
                (relative, patch)
                for relative, patches in check.patches.items()
                for patch in patches
                if patch.sound == digest
            )
            try:
                extracted = payload / f"upk-source-{index:06d}.ogg"
                staged_sound = payload / f"upk-sound-{index:06d}.ogg"
                temporary.extend((extracted, staged_sound))
                source = view.path(Path(relative))
                with source.open("rb") as stream, extracted.open("wb") as output:
                    stream.seek(patch.offset)
                    remaining = patch.size
                    while remaining:
                        if cancelled():
                            raise ReadCancelled("Preparation cancelled")
                        block = stream.read(min(64 * 1024, remaining))
                        if not block:
                            raise OSError("short Unreal sound read")
                        output.write(block)
                        remaining -= len(block)
                write_censored_vorbis(
                    extracted,
                    staged_sound,
                    edit.instruction,
                    fingerprint=fingerprint_file(extracted),
                    pcm=edit.pcm,
                    cancelled=cancelled,
                )
            except ReadCancelled:
                raise
            except Exception as error:
                raise UpkWriteError(relative, error) from error
            censored[digest] = staged_sound

        results = []
        for number, relative in enumerate(sorted(check.patches)):
            staged = payload / f"upk-{number:06d}.upk"
            original = review.scan.fingerprints[SourceAssetId(relative)]
            try:
                patches = tuple(
                    (patch.offset, censored[patch.sound])
                    for patch in check.patches[relative]
                )
                result = write_patched_package(
                    view.path(Path(relative)),
                    staged,
                    patches,
                    fingerprint=original,
                    cancelled=cancelled,
                )
            except ReadCancelled:
                raise
            except Exception as error:
                raise UpkWriteError(relative, error) from error
            results.append((relative, staged, original, result))
    finally:
        for path in temporary:
            path.unlink(missing_ok=True)
    return tuple(results)
