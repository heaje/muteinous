"""Coordinator helpers for loose SEAD bank preparation."""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from muteinous.core.filtering.audio_edits import AudioInstruction
from muteinous.infrastructure.installation.originals import OriginalView
from muteinous.models.source import SourceAssetId, SourceFingerprint
from muteinous.plugins.video_games.formats.audio.sead_copies import (
    SeadTarget,
    index_sead,
    plan_sead_copies,
)
from muteinous.plugins.video_games.formats.audio.sead_writer import (
    SeadPatch,
    write_censored_sead,
)
from muteinous.plugins.video_games.formats.audio.wwise_copies import CopyProblem
from muteinous.plugins.video_games.formats.errors import ReadCancelled
from muteinous.workflow.prepare_wwise import installation_files

if TYPE_CHECKING:
    from muteinous.workflow.service import Review


@dataclass(frozen=True, slots=True)
class SeadCheck:
    problems: Mapping[str, CopyProblem]
    patches: Mapping[str, tuple[SeadPatch, ...]]
    instructions: Mapping[str, AudioInstruction]
    sizes: Mapping[str, int]
    unchecked: tuple[str, ...]
    patch_bytes: Mapping[str, int]


def sead_parts(sid: str, native_encoding: str) -> tuple[str, int] | None:
    if not sid.startswith("sead:") or not native_encoding.startswith("sead-"):
        return None
    path, sep, key = sid[5:].partition("::")
    if not path or not sep or not key.startswith("0/") or "::" in key:
        return None
    try:
        material = int(key[2:])
    except ValueError:
        return None
    return (path, material) if material > 0 else None


def target_map(review: Review, segment_ids: Iterable[str]) -> dict[str, SeadTarget]:
    targets = {}
    for sid in segment_ids:
        metadata = review.scan.audio[sid]
        parts = sead_parts(sid, metadata.native_encoding)
        audio = review.preview.line(sid).audio if review.preview is not None else None
        if parts is not None and audio is not None and audio.instruction is not None:
            targets[sid] = SeadTarget(
                parts[0], parts[1], metadata.pcm, audio.instruction
            )
    return targets


def sead_checker(
    game: Path, app_root: Path, cancelled: Callable[[], bool] | None = None
) -> Callable[[Mapping[str, SeadTarget]], SeadCheck]:
    view: OriginalView | None = None
    index = None
    sizes: dict[str, int] = {}
    digests: dict[tuple[str, int, int], bytes] = {}

    def check(targets: Mapping[str, SeadTarget]) -> SeadCheck:
        nonlocal view, index
        if index is None:
            view = OriginalView(game, app_root)
            files, unreadable = installation_files(game, view)
            index = index_sead(files, unreadable=unreadable, cancelled=cancelled)
            sizes.update((relative, path.stat().st_size) for relative, path in files)
        assert view is not None
        plan = plan_sead_copies(
            index,
            targets,
            lambda rel: view.path(Path(rel)),
            cancelled=cancelled,
            digests=digests,
        )
        patch_bytes = {}
        for relative, patches in plan.patches.items():
            extents = {
                index.materials[relative][patch.index - 1].frame_data_extent
                for patch in patches
            }
            patch_bytes[relative] = sum(
                amount
                for extent in extents
                if extent is not None
                for _offset, amount in (extent,)
            )
        return SeadCheck(
            plan.problems,
            plan.patches,
            plan.instructions,
            dict(sizes),
            index.unchecked,
            patch_bytes,
        )

    return check


class SeadWriteError(Exception):
    def __init__(self, relative: str, error: BaseException) -> None:
        self.relative = relative
        self.error = error
        super().__init__(str(error))


def write_sead_files(
    review: Review,
    check: SeadCheck,
    view: OriginalView,
    payload: Path,
    cancelled: Callable[[], bool],
) -> tuple[tuple[str, Path, SourceFingerprint, SourceFingerprint], ...]:
    results = []
    for number, relative in enumerate(sorted(check.patches)):
        staged = payload / f"sead-{number:06d}.bank"
        try:
            original = review.scan.fingerprints[SourceAssetId(relative)]
            staged_fp = write_censored_sead(
                view.path(Path(relative)),
                staged,
                check.patches[relative],
                fingerprint=original,
                cancelled=cancelled,
            )
        except ReadCancelled:
            raise
        except Exception as error:
            raise SeadWriteError(relative, error) from error
        results.append((relative, staged, original, staged_fp))
    return tuple(results)
