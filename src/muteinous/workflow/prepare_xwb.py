"""Coordinator helpers for preserving and censoring loose XACT wave banks."""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from muteinous.core.filtering.audio_edits import AudioInstruction
from muteinous.infrastructure.installation.originals import OriginalView
from muteinous.models.source import SourceAssetId, SourceFingerprint
from muteinous.plugins.video_games.formats.audio.wwise_copies import CopyProblem
from muteinous.plugins.video_games.formats.audio.xwb import EntryPatch
from muteinous.plugins.video_games.formats.audio.xwb_copies import (
    XwbPlan,
    XwbTarget,
    index_xwb,
    plan_xwb_copies,
)
from muteinous.plugins.video_games.formats.audio.xwb_writer import write_patched_bank
from muteinous.plugins.video_games.formats.errors import ReadCancelled
from muteinous.workflow.prepare_wwise import installation_files

if TYPE_CHECKING:
    from muteinous.workflow.service import Review


@dataclass(frozen=True, slots=True)
class XwbCheck:
    problems: Mapping[str, CopyProblem]
    patches: Mapping[str, tuple[EntryPatch, ...]]
    instructions: Mapping[str, AudioInstruction]
    sizes: Mapping[str, int]
    unchecked: tuple[str, ...]


def xwb_parts(sid: str, native_encoding: str) -> tuple[str, str] | None:
    if not (
        native_encoding.startswith("xwb-pcm-") or native_encoding == "xwb-ms-adpcm"
    ):
        return None
    if not sid.startswith("xwb:"):
        return None
    path, separator, index = sid[4:].partition("::")
    if not path or "::" in path or not separator or not index or "::" in index:
        return None
    return path, index


def target_map(review: Review, segment_ids: Iterable[str]) -> dict[str, XwbTarget]:
    targets = {}
    for sid in segment_ids:
        metadata = review.scan.audio[sid]
        parts = xwb_parts(sid, metadata.native_encoding)
        audio = review.preview.line(sid).audio if review.preview is not None else None
        if parts is not None and audio is not None and audio.instruction is not None:
            targets[sid] = XwbTarget(
                parts[0], parts[1], metadata.pcm, audio.instruction
            )
    return targets


def xwb_checker(
    game: Path, app_root: Path, cancelled: Callable[[], bool] | None = None
) -> Callable[[Mapping[str, XwbTarget]], XwbCheck]:
    view: OriginalView | None = None
    indexed = False
    cached_index = None
    digests: dict[tuple[str, int, int], bytes] = {}
    sizes: dict[str, int] = {}

    def check(targets: Mapping[str, XwbTarget]) -> XwbCheck:
        nonlocal view, indexed, cached_index
        if not indexed:
            view = OriginalView(game, app_root)
            files, unreadable = installation_files(game, view)
            cached_index = index_xwb(files, unreadable=unreadable, cancelled=cancelled)
            sizes.update((relative, path.stat().st_size) for relative, path in files)
            indexed = True
        assert view is not None and cached_index is not None
        plan: XwbPlan = plan_xwb_copies(
            cached_index,
            targets,
            lambda relative: view.path(Path(relative)),
            cancelled=cancelled,
            digests=digests,
        )
        return XwbCheck(
            plan.problems,
            plan.patches,
            plan.instructions,
            dict(sizes),
            cached_index.unchecked,
        )

    return check


class XwbWriteError(Exception):
    def __init__(self, relative: str, error: BaseException) -> None:
        self.relative = relative
        self.error = error
        super().__init__(str(error))


def write_xwb_files(
    review: Review,
    check: XwbCheck,
    view: OriginalView,
    payload: Path,
    cancelled: Callable[[], bool],
) -> tuple[tuple[str, Path, SourceFingerprint, SourceFingerprint], ...]:
    results = []
    for number, relative in enumerate(sorted(check.patches)):
        staged = payload / f"xwb-{number:06d}.xwb"
        try:
            source = view.path(Path(relative))
            staged_fp = write_patched_bank(
                source,
                staged,
                check.patches[relative],
                work=payload,
                fingerprint=review.scan.fingerprints[SourceAssetId(relative)],
                cancelled=cancelled,
            )
            original_fp = review.scan.fingerprints[SourceAssetId(relative)]
        except ReadCancelled:
            raise
        except Exception as error:
            raise XwbWriteError(relative, error) from error
        results.append((relative, staged, original_fp, staged_fp))
    return tuple(results)
