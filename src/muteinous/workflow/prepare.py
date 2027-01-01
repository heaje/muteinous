"""Pure preparation-scope classification for workflow reviews."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from enum import StrEnum
from pathlib import Path
from typing import TYPE_CHECKING
from uuid import uuid4

from muteinous.core.archive_key import ArchiveKey
from muteinous.core.audio.pcm import PCMFormat, span_frames
from muteinous.core.filtering.audio_edits import AudioPlanStatus, BlockReason
from muteinous.core.filtering.language import CoverageStatus, LanguageVerdict
from muteinous.core.filtering.policy import segments_without_complete_assessment
from muteinous.core.filtering.reevaluation import EditBasis, StaleReason
from muteinous.core.filtering.settings import AudioStyle
from muteinous.infrastructure.installation.errors import InstallationError
from muteinous.infrastructure.installation.originals import (
    OriginalUnavailable,
    OriginalView,
)
from muteinous.infrastructure.installation.plan import (
    AddFile,
    InstallPlan,
    ReplaceFile,
    validate_plan,
)
from muteinous.infrastructure.installation.scope import InstallScope
from muteinous.infrastructure.sources.fingerprints import (
    UnstableSourceError,
    fingerprint_file,
)
from muteinous.infrastructure.sources.validity import StaleSourceEvidenceError
from muteinous.infrastructure.storage._filesystem import InsufficientSpace, StorageError
from muteinous.infrastructure.storage.space import (
    SpaceRequirement,
    preflight,
    translate_write_error,
)
from muteinous.infrastructure.storage.staging import Staging, StagingArea
from muteinous.models.source import SourceAssetId, SourceFingerprint
from muteinous.plugins.video_games.formats.audio.adpcm_wav_writer import (
    write_censored_adpcm_wav,
)
from muteinous.plugins.video_games.formats.audio.mp3_writer import write_censored_mp3
from muteinous.plugins.video_games.formats.audio.ogg_opus_writer import (
    write_censored_opus,
)
from muteinous.plugins.video_games.formats.audio.ogg_vorbis_writer import (
    write_censored_vorbis,
)
from muteinous.plugins.video_games.formats.audio.pak_copies import PakTarget
from muteinous.plugins.video_games.formats.audio.sead_copies import SeadTarget
from muteinous.plugins.video_games.formats.audio.supported import READER_REVISION
from muteinous.plugins.video_games.formats.audio.upk_copies import UpkTarget
from muteinous.plugins.video_games.formats.audio.wav_writer import write_censored_wav
from muteinous.plugins.video_games.formats.audio.wwise_copies import (
    CopyProblem,
    CopyTarget,
)
from muteinous.plugins.video_games.formats.audio.xwb_copies import XwbTarget
from muteinous.plugins.video_games.formats.containers.p3a_rewriter import (
    rewrite_p3a,
)
from muteinous.plugins.video_games.formats.containers.vpk_writer import (
    VPKLayout,
    target_volume,
)
from muteinous.plugins.video_games.formats.containers.vpk_writer import (
    extract_entry as extract_vpk_entry,
)
from muteinous.plugins.video_games.formats.containers.vpk_writer import (
    read_layout as read_vpk_layout,
)
from muteinous.plugins.video_games.formats.containers.zip_writer import (
    ZipLayout,
    extract_entry,
    read_layout,
    write_zip,
)
from muteinous.plugins.video_games.formats.errors import (
    MalformedFormat,
    ReadCancelled,
    UnsupportedFormat,
)
from muteinous.plugins.video_games.p3a_mods import ModCheck, ModProblem
from muteinous.plugins.video_games.vpk_mods import VPKProblem, VPKRoute
from muteinous.workflow.prepare_p3a import P3ASources, build_mod, p3a_parts
from muteinous.workflow.prepare_pak import (
    PakCheck,
    PakWriteError,
    pak_parts,
    write_pak_files,
)
from muteinous.workflow.prepare_pak import target_map as pak_target_map
from muteinous.workflow.prepare_sead import (
    SeadCheck,
    SeadWriteError,
    sead_parts,
    write_sead_files,
)
from muteinous.workflow.prepare_sead import target_map as sead_target_map
from muteinous.workflow.prepare_upk import (
    UpkCheck,
    UpkWriteError,
    upk_parts,
    write_upk_files,
)
from muteinous.workflow.prepare_upk import target_map as upk_target_map
from muteinous.workflow.prepare_vpk import (
    rewrite_vpk,
    volume_relative,
    vpk_parts,
)
from muteinous.workflow.prepare_wwise import (
    WwiseCheck,
    WwiseWriteError,
    write_wwise_files,
    wwise_parts,
)
from muteinous.workflow.prepare_wwise import target_map as wwise_target_map
from muteinous.workflow.prepare_xwb import (
    XwbCheck,
    XwbWriteError,
    write_xwb_files,
    xwb_parts,
)
from muteinous.workflow.prepare_xwb import target_map as xwb_target_map
from muteinous.workflow.prepare_zip import zip_parts

_WRITER_ERRORS = (
    UnsupportedFormat,
    StaleSourceEvidenceError,
    UnstableSourceError,
    OriginalUnavailable,
    FileNotFoundError,
    InsufficientSpace,
    OSError,
    MalformedFormat,
    StorageError,
)

if TYPE_CHECKING:
    from contextlib import AbstractContextManager

    from muteinous.workflow.service import Review


class LineBlock(StrEnum):
    UNALIGNED = "unaligned"
    UNDECIDED = "undecided"
    NOT_ANALYZED = "not-analyzed"
    UNSUPPORTED_FORMAT = "unsupported-format"
    ARCHIVE_UNUSABLE = "unusable-archive"
    MOD_CONFLICT = "mod-conflict"
    LOAD_ORDER_UNCLEAR = "load-order-unclear"
    SIGNED = "signed-archive"
    OTHER_COPY = "other-copy"
    UNCHECKED_COPIES = "unchecked-copies"
    COMPRESSED_PACKAGE = "compressed-package"
    ENCRYPTED_PAK = "encrypted-pak"
    WWISE_VORBIS_OFF = "wwise-vorbis-off"
    SIGNED_PAK = "signed-pak"


_VPK_BLOCKS = {
    VPKProblem.LOAD_ORDER_UNCLEAR: LineBlock.LOAD_ORDER_UNCLEAR,
    VPKProblem.CONFLICT: LineBlock.MOD_CONFLICT,
    VPKProblem.SIGNED: LineBlock.SIGNED,
}


def vpk_problem_block(problem: VPKProblem) -> LineBlock:
    """Map one VPK route refusal to the coordinator's line-block reason."""
    return _VPK_BLOCKS[problem]


def _wwise_problem_block(problem: CopyProblem) -> LineBlock:
    return {
        CopyProblem.UNCHECKED: LineBlock.UNCHECKED_COPIES,
        CopyProblem.OTHER_COPY: LineBlock.OTHER_COPY,
        CopyProblem.LAYOUT: LineBlock.UNSUPPORTED_FORMAT,
        CopyProblem.COMPRESSED: LineBlock.COMPRESSED_PACKAGE,
        CopyProblem.SIGNED: LineBlock.SIGNED_PAK,
        CopyProblem.ENCRYPTED: LineBlock.ENCRYPTED_PAK,
        CopyProblem.NOT_ENABLED: LineBlock.WWISE_VORBIS_OFF,
    }[problem]


@dataclass(frozen=True, slots=True)
class BlockedLine:
    segment_id: str
    reasons: tuple[LineBlock, ...]


class WarningKind(StrEnum):
    LANGUAGE_UNVERIFIED = "language-unverified"
    LEFT_BY_LANGUAGE = "left-by-language"
    UNREADABLE_FILES = "unreadable-files"
    UNCHECKED_FOR_COPIES = "unchecked-for-copies"


@dataclass(frozen=True, slots=True)
class PrepareWarning:
    kind: WarningKind
    ids: tuple[str, ...]


class LineFailure(StrEnum):
    UNSUPPORTED_LAYOUT = "unsupported-layout"
    SOURCE_CHANGED = "source-changed"
    UNREADABLE = "unreadable"


class RefusalKind(StrEnum):
    NEEDS_RESCAN = "needs-rescan"
    GAME_CHANGED = "game-changed"
    RESTORE_FIRST = "restore-first"
    NO_SPEECH_RESULTS = "no-speech-results"
    NOT_JUDGED = "not-judged"
    CHOICES_UNREADABLE = "choices-unreadable"
    AUDIO_DISABLED = "audio-disabled"
    STYLE_UNAVAILABLE = "style-unavailable"
    UNKNOWN_LINE = "unknown-line"
    LINES_BLOCKED = "lines-blocked"
    STALE = "stale"
    NOTHING_TO_CHANGE = "nothing-to-change"
    NOT_ENOUGH_SPACE = "not-enough-space"
    LINE_FAILED = "line-failed"
    STORAGE_UNAVAILABLE = "storage-unavailable"
    FOLDER_UNREADABLE = "folder-unreadable"


@dataclass(frozen=True, slots=True)
class PrepareRefusal:
    kind: RefusalKind
    lines: tuple[BlockedLine, ...] = ()
    stale: tuple[StaleReason, ...] = ()
    line: str | None = None
    cause: LineFailure | None = None
    detail: str = ""
    paths: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class PrepareScope:
    changing: tuple[str, ...]
    blocked: tuple[BlockedLine, ...]
    excluded: frozenset[str]
    warnings: tuple[PrepareWarning, ...]


@dataclass(frozen=True, slots=True)
class PreparedLine:
    segment_id: str
    destination: str
    source: SourceFingerprint
    staged: SourceFingerprint
    pcm: PCMFormat
    ranges: tuple[tuple[int, int], ...]


class PreparedInstall:
    """A prepared replacement and added-file plan whose staging lives until closed."""

    def __init__(
        self,
        plan: InstallPlan,
        lines: tuple[PreparedLine, ...],
        excluded: frozenset[str],
        warnings: tuple[PrepareWarning, ...],
        review: Review,
        staging: Staging,
        context: AbstractContextManager[StagingArea],
    ) -> None:
        self.plan = plan
        self.lines = lines
        self.excluded = excluded
        self.warnings = warnings
        self.review = review
        self._staging = staging
        self._context = context
        self._closed = False

    def close(self) -> None:
        """Remove staged payloads and release the staging lease once."""
        if self._closed:
            return
        self._closed = True
        try:
            self._context.__exit__(None, None, None)
        finally:
            self._staging.cleanup_abandoned()

    def __enter__(self) -> PreparedInstall:
        return self

    def __exit__(self, *_args: object) -> None:
        self.close()


def review_basis(
    review: Review, excluded: frozenset[str] = frozenset()
) -> EditBasis | PrepareRefusal:
    """Return the edit basis represented by this review, without side effects."""
    if review.speech is None:
        return PrepareRefusal(RefusalKind.NO_SPEECH_RESULTS)
    if review.preview is None:
        return PrepareRefusal(RefusalKind.NOT_JUDGED)
    from muteinous.workflow.persistence import compute_edit_basis

    return compute_edit_basis(
        config=review.matcher.config,
        language=review.language,
        scan=review.scan,
        speech=review.speech,
        preview=review.preview,
        excluded=excluded,
    )


def scope_of(
    review: Review,
    exclude: frozenset[str] = frozenset(),
    *,
    mod_check: Callable[[Mapping[str, tuple[str, str]]], ModCheck] | None = None,
    vpk_check: Callable[[Mapping[str, tuple[str, str]]], Mapping[str, VPKRoute]]
    | None = None,
    wwise_check: Callable[[Mapping[str, CopyTarget]], WwiseCheck] | None = None,
    xwb_check: Callable[[Mapping[str, XwbTarget]], XwbCheck] | None = None,
    sead_check: Callable[[Mapping[str, SeadTarget]], SeadCheck] | None = None,
    upk_check: Callable[[Mapping[str, UpkTarget]], UpkCheck] | None = None,
    pak_check: Callable[[Mapping[str, PakTarget]], PakCheck] | None = None,
) -> PrepareScope | PrepareRefusal:
    """List changed, blocked, excluded, and language-limited scan lines."""
    scan = review.scan
    if review.stamp is None or scan.reader_revision != READER_REVISION:
        return PrepareRefusal(RefusalKind.NEEDS_RESCAN)
    if review.speech is None:
        return PrepareRefusal(RefusalKind.NO_SPEECH_RESULTS)
    if not review.choices_readable:
        return PrepareRefusal(RefusalKind.CHOICES_UNREADABLE)
    if review.preview is None:
        return PrepareRefusal(RefusalKind.NOT_JUDGED)
    config = review.matcher.config
    if not config.audio_enabled:
        return PrepareRefusal(RefusalKind.AUDIO_DISABLED)
    if config.audio.style is not AudioStyle.SILENCE:
        return PrepareRefusal(RefusalKind.STYLE_UNAVAILABLE)
    known = {segment.id for segment in scan.segments}
    unknown = tuple(sorted(exclude - known))
    if unknown:
        return PrepareRefusal(RefusalKind.UNKNOWN_LINE, detail=", ".join(unknown))

    incomplete = set(segments_without_complete_assessment(scan, review.speech))
    p3a_candidates: dict[str, tuple[str, str]] = {}
    zip_candidates: set[str] = set()
    vpk_candidates: dict[str, tuple[str, str]] = {}
    wwise_candidate_ids: set[str] = set()
    xwb_candidate_ids: set[str] = set()
    sead_candidate_ids: set[str] = set()
    upk_candidate_ids: set[str] = set()
    pak_candidate_ids: set[str] = set()
    for segment in scan.segments:
        sid = segment.id
        if sid in exclude or sid in incomplete:
            continue
        line = review.preview.line(sid)
        if line.audio is None or line.audio.status is not AudioPlanStatus.READY:
            continue
        metadata = scan.audio.get(sid)
        parts = p3a_parts(sid, metadata.native_encoding if metadata else "")
        if parts is not None:
            p3a_candidates[sid] = parts
        if zip_parts(sid, metadata.native_encoding if metadata else "") is not None:
            zip_candidates.add(sid)
        vpk = vpk_parts(sid, metadata.native_encoding if metadata else "")
        if vpk is not None:
            vpk_candidates[sid] = vpk
        wwise = wwise_parts(sid, metadata.native_encoding if metadata else "")
        line = review.preview.line(sid)
        if wwise is not None and metadata is not None and line.audio is not None:
            wwise_candidate_ids.add(sid)
        if xwb_parts(sid, metadata.native_encoding if metadata else "") is not None:
            xwb_candidate_ids.add(sid)
        if sead_parts(sid, metadata.native_encoding if metadata else "") is not None:
            sead_candidate_ids.add(sid)
        if upk_parts(sid, metadata.native_encoding if metadata else "") is not None:
            upk_candidate_ids.add(sid)
        if pak_parts(sid, metadata.native_encoding if metadata else "") is not None:
            pak_candidate_ids.add(sid)
    wwise_candidates = wwise_target_map(review, wwise_candidate_ids)
    try:
        checked_wwise = (
            wwise_check(wwise_candidates)
            if wwise_candidates and wwise_check is not None
            else None
        )
    except OriginalUnavailable as error:
        return PrepareRefusal(RefusalKind.RESTORE_FIRST, detail=str(error))
    except (InstallationError, OSError) as error:
        return PrepareRefusal(RefusalKind.STORAGE_UNAVAILABLE, detail=str(error))
    pak_candidates = pak_target_map(review, pak_candidate_ids)
    try:
        checked_pak = (
            pak_check(pak_candidates) if pak_candidates and pak_check else None
        )
    except OriginalUnavailable as error:
        return PrepareRefusal(RefusalKind.RESTORE_FIRST, detail=str(error))
    except (InstallationError, OSError) as error:
        return PrepareRefusal(RefusalKind.STORAGE_UNAVAILABLE, detail=str(error))
    upk_candidates = upk_target_map(review, upk_candidate_ids)
    try:
        checked_upk = (
            upk_check(upk_candidates) if upk_candidates and upk_check else None
        )
    except OriginalUnavailable as error:
        return PrepareRefusal(RefusalKind.RESTORE_FIRST, detail=str(error))
    except (InstallationError, OSError) as error:
        return PrepareRefusal(RefusalKind.STORAGE_UNAVAILABLE, detail=str(error))
    xwb_candidates = xwb_target_map(review, xwb_candidate_ids)
    try:
        checked_xwb = (
            xwb_check(xwb_candidates) if xwb_candidates and xwb_check else None
        )
    except OriginalUnavailable as error:
        return PrepareRefusal(RefusalKind.RESTORE_FIRST, detail=str(error))
    except (InstallationError, OSError) as error:
        return PrepareRefusal(RefusalKind.STORAGE_UNAVAILABLE, detail=str(error))
    sead_candidates = sead_target_map(review, sead_candidate_ids)
    try:
        checked_sead = (
            sead_check(sead_candidates)
            if sead_candidates and sead_check is not None
            else None
        )
    except OriginalUnavailable as error:
        return PrepareRefusal(RefusalKind.RESTORE_FIRST, detail=str(error))
    except (InstallationError, OSError) as error:
        return PrepareRefusal(RefusalKind.STORAGE_UNAVAILABLE, detail=str(error))
    if p3a_candidates:
        checked = mod_check(p3a_candidates) if mod_check is not None else None
        p3a_problems = (
            checked.problems
            if checked is not None
            else {sid: ModProblem.UNUSABLE for sid in p3a_candidates}
        )
    else:
        p3a_problems = {}
    vpk_routes = (
        vpk_check(vpk_candidates)
        if vpk_candidates and vpk_check is not None
        else {
            sid: VPKRoute(problem=VPKProblem.LOAD_ORDER_UNCLEAR)
            for sid in vpk_candidates
        }
    )
    changing: list[str] = []
    blocked: list[BlockedLine] = []
    unverified: list[str] = []
    left_by_language: list[str] = []

    for segment in scan.segments:
        sid = segment.id
        if sid in exclude:
            continue
        if sid in incomplete:
            blocked.append(BlockedLine(sid, (LineBlock.NOT_ANALYZED,)))
            continue
        line = review.preview.line(sid)
        plan = line.audio
        if plan is not None and plan.status is AudioPlanStatus.BLOCKED:
            reasons = {
                {
                    BlockReason.UNALIGNED: LineBlock.UNALIGNED,
                    BlockReason.JUDGMENT_UNRESOLVED: LineBlock.UNDECIDED,
                }[item.reason]
                for item in plan.blocked
            }
            blocked.append(
                BlockedLine(
                    sid, tuple(reason for reason in LineBlock if reason in reasons)
                )
            )
            continue
        if plan is not None and plan.status is AudioPlanStatus.READY:
            metadata = scan.audio.get(sid)
            encoding = metadata.native_encoding if metadata is not None else ""
            zipped = sid in zip_candidates
            vpk_line = sid in vpk_candidates
            wwise_line = sid in wwise_candidates
            xwb_line = sid in xwb_candidates
            sead_line = sid in sead_candidates
            upk_line = sid in upk_candidates
            pak_line = sid in pak_candidates
            stored = zipped or vpk_line
            is_wav = (sid.startswith("wav:") or stored) and (
                encoding.startswith("wav-pcm-")
                or encoding.startswith("wav-extensible-pcm-")
            )
            is_opus = sid.startswith("ogg:") and encoding == "opus"
            is_vorbis = (sid.startswith("ogg:") or stored) and encoding == "vorbis"
            is_adpcm = sid.startswith("wav:") and encoding in (
                "wav-ms-adpcm",
                "wav-ima-adpcm",
            )
            is_mp3 = sid.startswith("mp3:") and encoding == "mp3"
            p3a = sid in p3a_candidates
            is_opus = is_opus or (stored and encoding == "opus")
            is_adpcm = is_adpcm or (
                stored and encoding in ("wav-ms-adpcm", "wav-ima-adpcm")
            )
            is_mp3 = is_mp3 or (stored and encoding == "mp3")
            if p3a and sid in p3a_problems:
                reason = (
                    LineBlock.ARCHIVE_UNUSABLE
                    if p3a_problems[sid] is ModProblem.UNUSABLE
                    else LineBlock.MOD_CONFLICT
                )
                blocked.append(BlockedLine(sid, (reason,)))
                continue
            if vpk_line:
                problem = vpk_routes[sid].problem
                if problem is not None:
                    reason = vpk_problem_block(problem)
                    blocked.append(BlockedLine(sid, (reason,)))
                    continue
            wwise_problem = (
                checked_wwise.problems.get(sid)
                if checked_wwise is not None
                else CopyProblem.UNCHECKED
                if wwise_line
                else None
            )
            if wwise_line and wwise_problem is not None:
                blocked.append(
                    BlockedLine(
                        sid,
                        (_wwise_problem_block(wwise_problem),),
                    )
                )
                continue
            xwb_problem = (
                checked_xwb.problems.get(sid)
                if checked_xwb is not None
                else CopyProblem.UNCHECKED
                if xwb_line
                else None
            )
            if xwb_line and xwb_problem is not None:
                blocked.append(BlockedLine(sid, (_wwise_problem_block(xwb_problem),)))
                continue
            sead_problem = (
                checked_sead.problems.get(sid)
                if checked_sead is not None
                else CopyProblem.UNCHECKED
                if sead_line
                else None
            )
            if sead_line and sead_problem is not None:
                blocked.append(BlockedLine(sid, (_wwise_problem_block(sead_problem),)))
                continue
            upk_problem = (
                checked_upk.problems.get(sid)
                if checked_upk is not None
                else CopyProblem.UNCHECKED
                if upk_line
                else None
            )
            if upk_line and upk_problem is not None:
                blocked.append(BlockedLine(sid, (_wwise_problem_block(upk_problem),)))
                continue
            pak_problem = (
                checked_pak.problems.get(sid)
                if checked_pak is not None
                else CopyProblem.UNCHECKED
                if pak_line
                else None
            )
            if pak_line and pak_problem is not None:
                blocked.append(BlockedLine(sid, (_wwise_problem_block(pak_problem),)))
                continue
            if not (
                is_wav
                or is_opus
                or is_vorbis
                or is_adpcm
                or is_mp3
                or p3a
                or vpk_line
                or wwise_line
                or xwb_line
                or sead_line
                or upk_line
                or pak_line
            ) or (
                "::" in sid
                and not (
                    p3a
                    or zipped
                    or vpk_line
                    or wwise_line
                    or xwb_line
                    or sead_line
                    or upk_line
                    or pak_line
                )
            ):
                blocked.append(BlockedLine(sid, (LineBlock.UNSUPPORTED_FORMAT,)))
                continue
            changing.append(sid)
            if (
                review.language.outcome(sid).coverage
                is not CoverageStatus.VERIFIED_ENGLISH
            ):
                unverified.append(sid)
        if (
            (
                plan is not None
                and plan.status is AudioPlanStatus.SKIPPED_INCOMPLETE_ISOLATION
            )
            or review.language.outcome(sid).verdict is LanguageVerdict.UNSUPPORTED
            or (
                line.transcript is not None
                and any(
                    annotation.language_excluded
                    for annotation in line.transcript.annotations
                )
            )
        ):
            left_by_language.append(sid)

    warnings: list[PrepareWarning] = []
    if unverified:
        warnings.append(
            PrepareWarning(WarningKind.LANGUAGE_UNVERIFIED, tuple(unverified))
        )
    if left_by_language:
        warnings.append(
            PrepareWarning(WarningKind.LEFT_BY_LANGUAGE, tuple(left_by_language))
        )
    unreadable = tuple(
        sorted((*scan.failures.keys(), *scan.enumeration_failures.keys()))
    )
    if unreadable:
        warnings.append(PrepareWarning(WarningKind.UNREADABLE_FILES, unreadable))
    unchecked = sorted(
        set(
            (checked_wwise.unchecked if checked_wwise is not None else ())
            + (checked_xwb.unchecked if checked_xwb is not None else ())
            + (checked_sead.unchecked if checked_sead is not None else ())
            + (checked_upk.unchecked if checked_upk is not None else ())
            + (checked_pak.unchecked if checked_pak is not None else ())
        )
    )
    if unchecked:
        warnings.append(
            PrepareWarning(WarningKind.UNCHECKED_FOR_COPIES, tuple(unchecked[:10]))
        )
    return PrepareScope(tuple(changing), tuple(blocked), exclude, tuple(warnings))


def install_scope_of(
    review: Review, chosen: PrepareScope, complete: PrepareScope
) -> InstallScope:
    """Summarize chosen and left-out review lines without retaining their words."""
    chosen_warnings = {warning.kind: len(warning.ids) for warning in chosen.warnings}
    blocked: dict[str, int] = {}
    for line in complete.blocked:
        if line.segment_id in chosen.excluded:
            for reason in line.reasons:
                blocked[reason.value] = blocked.get(reason.value, 0) + 1
    return InstallScope(
        tuple(sorted(chosen.excluded)),
        len(review.scan.segments),
        len(chosen.changing),
        len(set(complete.changing) & set(chosen.excluded)),
        tuple(sorted(blocked.items())),
        chosen_warnings.get(WarningKind.LANGUAGE_UNVERIFIED, 0),
        chosen_warnings.get(WarningKind.LEFT_BY_LANGUAGE, 0),
        chosen_warnings.get(WarningKind.UNREADABLE_FILES, 0),
    )


def _line_failed(sid: str, cause: LineFailure, error: BaseException) -> PrepareRefusal:
    return PrepareRefusal(
        RefusalKind.LINE_FAILED, line=sid, cause=cause, detail=str(error)
    )


def _out_of_space(error: OSError) -> bool:
    try:
        translate_write_error(error)
    except InsufficientSpace:
        return True
    except OSError:
        return False
    return False


def _writer_refusal(sid: str, error: BaseException) -> PrepareRefusal:
    if isinstance(error, UnsupportedFormat):
        return _line_failed(sid, LineFailure.UNSUPPORTED_LAYOUT, error)
    if isinstance(
        error,
        (
            StaleSourceEvidenceError,
            UnstableSourceError,
            OriginalUnavailable,
            FileNotFoundError,
        ),
    ):
        return _line_failed(sid, LineFailure.SOURCE_CHANGED, error)
    if isinstance(error, InsufficientSpace):
        return PrepareRefusal(RefusalKind.NOT_ENOUGH_SPACE, detail=str(error))
    if isinstance(error, OSError):
        if _out_of_space(error):
            return PrepareRefusal(RefusalKind.NOT_ENOUGH_SPACE, detail=str(error))
        return _line_failed(sid, LineFailure.UNREADABLE, error)
    assert isinstance(error, (MalformedFormat, StorageError))
    return _line_failed(sid, LineFailure.UNREADABLE, error)


def write_prepared(
    review: Review,
    scope: PrepareScope,
    basis: EditBasis,
    *,
    game: Path,
    app_root: Path,
    cancelled: Callable[[], bool],
    game_refusal: Callable[[], PrepareRefusal | None],
    mod_check: Callable[[Mapping[str, tuple[str, str]]], ModCheck],
    vpk_check: Callable[[Mapping[str, tuple[str, str]]], Mapping[str, VPKRoute]],
    wwise_check: Callable[[Mapping[str, CopyTarget]], WwiseCheck] | None = None,
    xwb_check: Callable[[Mapping[str, XwbTarget]], XwbCheck] | None = None,
    sead_check: Callable[[Mapping[str, SeadTarget]], SeadCheck] | None = None,
    upk_check: Callable[[Mapping[str, UpkTarget]], UpkCheck] | None = None,
    pak_check: Callable[[Mapping[str, PakTarget]], PakCheck] | None = None,
    pak_archive_key: ArchiveKey | None = None,
) -> PreparedInstall | PrepareRefusal:
    """Write verified censored replacements into private staging, or refuse.

    Every return path other than a successful PreparedInstall releases the
    staging lease and removes the abandoned payload before returning.
    """
    if review.stamp is None:
        return PrepareRefusal(RefusalKind.NEEDS_RESCAN)
    preview = review.preview
    if preview is None:
        return PrepareRefusal(RefusalKind.NOT_JUDGED)

    app = app_root.resolve()
    root = app / "prepared"
    sizes = {source.path: source.size for source in review.stamp.sources}
    needed = 0
    p3a_lines = {
        sid: parts
        for sid in scope.changing
        if (parts := p3a_parts(sid, review.scan.audio[sid].native_encoding)) is not None
    }
    checked_mod = mod_check(p3a_lines) if p3a_lines else ModCheck(None, {})
    p3a_blocked = tuple(
        BlockedLine(
            sid,
            (
                LineBlock.ARCHIVE_UNUSABLE
                if checked_mod.problems.get(sid) is ModProblem.UNUSABLE
                else LineBlock.MOD_CONFLICT,
            ),
        )
        for sid in p3a_lines
        if sid in checked_mod.problems
        or (sid not in checked_mod.rewrites and checked_mod.destination is None)
    )
    if p3a_blocked:
        return PrepareRefusal(RefusalKind.LINES_BLOCKED, lines=p3a_blocked)
    p3a_rewrite_archives = {
        p3a_lines[sid][0] for sid in checked_mod.rewrites if sid in p3a_lines
    }
    needed += sum(2 * sizes[archive] for archive in p3a_rewrite_archives)
    zip_archives: set[str] = set()
    wwise_sids = {
        sid
        for sid in scope.changing
        if wwise_parts(sid, review.scan.audio[sid].native_encoding) is not None
    }
    wwise_targets = wwise_target_map(review, wwise_sids)
    xwb_sids = {
        sid
        for sid in scope.changing
        if xwb_parts(sid, review.scan.audio[sid].native_encoding) is not None
    }
    xwb_targets = xwb_target_map(review, xwb_sids)
    try:
        checked_wwise = (
            wwise_check(wwise_targets) if wwise_targets and wwise_check else None
        )
    except OriginalUnavailable as error:
        return PrepareRefusal(RefusalKind.RESTORE_FIRST, detail=str(error))
    except (InstallationError, OSError) as error:
        return PrepareRefusal(RefusalKind.STORAGE_UNAVAILABLE, detail=str(error))
    wwise_blocked: Mapping[str, CopyProblem] = (
        {sid: CopyProblem.UNCHECKED for sid in wwise_targets}
        if checked_wwise is None and wwise_targets
        else checked_wwise.problems
        if checked_wwise is not None
        else {}
    )
    if wwise_blocked:
        return PrepareRefusal(
            RefusalKind.LINES_BLOCKED,
            lines=tuple(
                BlockedLine(
                    sid,
                    (_wwise_problem_block(problem),),
                )
                for sid, problem in wwise_blocked.items()
            ),
            paths=checked_wwise.unchecked if checked_wwise is not None else (),
        )
    if checked_wwise is not None:
        needed += sum(
            checked_wwise.sizes.get(path, 0) for path in checked_wwise.patches
        )
    try:
        checked_xwb = xwb_check(xwb_targets) if xwb_targets and xwb_check else None
    except OriginalUnavailable as error:
        return PrepareRefusal(RefusalKind.RESTORE_FIRST, detail=str(error))
    except (InstallationError, OSError) as error:
        return PrepareRefusal(RefusalKind.STORAGE_UNAVAILABLE, detail=str(error))
    xwb_blocked = (
        {sid: CopyProblem.UNCHECKED for sid in xwb_targets}
        if checked_xwb is None and xwb_targets
        else checked_xwb.problems
        if checked_xwb is not None
        else {}
    )
    if xwb_blocked:
        return PrepareRefusal(
            RefusalKind.LINES_BLOCKED,
            lines=tuple(
                BlockedLine(sid, (_wwise_problem_block(problem),))
                for sid, problem in xwb_blocked.items()
            ),
            paths=checked_xwb.unchecked if checked_xwb is not None else (),
        )
    if checked_xwb is not None:
        needed += sum(
            checked_xwb.sizes.get(path, 0) + 2 * sum(patch.size for patch in patches)
            for path, patches in checked_xwb.patches.items()
        )
    sead_sids = {
        sid
        for sid in scope.changing
        if sead_parts(sid, review.scan.audio[sid].native_encoding) is not None
    }
    sead_targets = sead_target_map(review, sead_sids)
    try:
        checked_sead = sead_check(sead_targets) if sead_targets and sead_check else None
    except OriginalUnavailable as error:
        return PrepareRefusal(RefusalKind.RESTORE_FIRST, detail=str(error))
    except (InstallationError, OSError) as error:
        return PrepareRefusal(RefusalKind.STORAGE_UNAVAILABLE, detail=str(error))
    sead_blocked = (
        {sid: CopyProblem.UNCHECKED for sid in sead_targets}
        if checked_sead is None and sead_targets
        else checked_sead.problems
        if checked_sead is not None
        else {}
    )
    if sead_blocked:
        return PrepareRefusal(
            RefusalKind.LINES_BLOCKED,
            lines=tuple(
                BlockedLine(sid, (_wwise_problem_block(problem),))
                for sid, problem in sead_blocked.items()
            ),
            paths=checked_sead.unchecked if checked_sead is not None else (),
        )
    if checked_sead is not None:
        needed += sum(
            checked_sead.sizes.get(path, 0) + checked_sead.patch_bytes.get(path, 0)
            for path, patches in checked_sead.patches.items()
        )
    upk_sids = {
        sid
        for sid in scope.changing
        if upk_parts(sid, review.scan.audio[sid].native_encoding) is not None
    }
    upk_targets = upk_target_map(review, upk_sids)
    try:
        checked_upk = upk_check(upk_targets) if upk_targets and upk_check else None
    except OriginalUnavailable as error:
        return PrepareRefusal(RefusalKind.RESTORE_FIRST, detail=str(error))
    except (InstallationError, OSError) as error:
        return PrepareRefusal(RefusalKind.STORAGE_UNAVAILABLE, detail=str(error))
    upk_blocked = (
        {sid: CopyProblem.UNCHECKED for sid in upk_targets}
        if checked_upk is None and upk_targets
        else checked_upk.problems
        if checked_upk is not None
        else {}
    )
    if upk_blocked:
        return PrepareRefusal(
            RefusalKind.LINES_BLOCKED,
            lines=tuple(
                BlockedLine(sid, (_wwise_problem_block(problem),))
                for sid, problem in upk_blocked.items()
            ),
            paths=checked_upk.unchecked if checked_upk is not None else (),
        )
    if checked_upk is not None:
        needed += sum(
            2 * checked_upk.sizes.get(path, 0) + sum(patch.size for patch in patches)
            for path, patches in checked_upk.patches.items()
        )
    pak_sids = {
        sid
        for sid in scope.changing
        if pak_parts(sid, review.scan.audio[sid].native_encoding) is not None
    }
    pak_targets = pak_target_map(review, pak_sids)
    try:
        checked_pak = pak_check(pak_targets) if pak_targets and pak_check else None
    except OriginalUnavailable as error:
        return PrepareRefusal(RefusalKind.RESTORE_FIRST, detail=str(error))
    except (InstallationError, OSError) as error:
        return PrepareRefusal(RefusalKind.STORAGE_UNAVAILABLE, detail=str(error))
    pak_blocked = (
        {sid: CopyProblem.UNCHECKED for sid in pak_targets}
        if checked_pak is None and pak_targets
        else checked_pak.problems
        if checked_pak is not None
        else {}
    )
    if pak_blocked:
        return PrepareRefusal(
            RefusalKind.LINES_BLOCKED,
            lines=tuple(
                BlockedLine(sid, (_wwise_problem_block(problem),))
                for sid, problem in pak_blocked.items()
            ),
            paths=checked_pak.unchecked if checked_pak is not None else (),
        )
    if checked_pak is not None:
        needed += sum(
            2 * sum(item.size for item in mod.files)
            + sum(item.size for item in mod.files if item.sound is not None)
            + sum(patch.size for item in mod.files for patch in item.sead)
            for mod in checked_pak.mods
        )
    vpk_archives: set[str] = set()
    vpk_chunks: dict[str, set[int]] = {}
    vpk_targets: dict[str, set[str]] = {}
    for sid in scope.changing:
        if (
            sid in wwise_sids
            or sid in xwb_sids
            or sid in sead_sids
            or sid in upk_sids
            or sid in pak_sids
        ):
            continue
        item = vpk_parts(sid, review.scan.audio[sid].native_encoding)
        if item is not None:
            archive, entry = item
            vpk_targets.setdefault(archive, set()).add(entry)
    for sid in scope.changing:
        if (
            sid in wwise_sids
            or sid in xwb_sids
            or sid in sead_sids
            or sid in upk_sids
            or sid in pak_sids
        ):
            continue
        zip_entry = zip_parts(sid, review.scan.audio[sid].native_encoding)
        if zip_entry is not None:
            archive, _entry = zip_entry
            metadata = review.scan.audio[sid]
            needed += 3 * (metadata.pcm.frames * metadata.pcm.frame_bytes + 65536)
            if archive not in zip_archives:
                needed += 2 * sizes[archive]
                zip_archives.add(archive)
            continue
        vpk_entry = vpk_parts(sid, review.scan.audio[sid].native_encoding)
        if vpk_entry is not None:
            archive, entry = vpk_entry
            metadata = review.scan.audio[sid]
            needed += 3 * (metadata.pcm.frames * metadata.pcm.frame_bytes + 65536)
            if archive not in vpk_archives:
                needed += 2 * sizes[archive]
                try:
                    layout = read_vpk_layout(game / archive)
                    vpk_chunks[archive] = {
                        chunk
                        for target in vpk_targets[archive]
                        if (chunk := target_volume(layout, target)) is not None
                    }
                except OSError, MalformedFormat, UnsupportedFormat, KeyError:
                    vpk_chunks[archive] = set()
                for chunk in vpk_chunks[archive]:
                    needed += 2 * sizes[volume_relative(archive, chunk)]
                vpk_archives.add(archive)
            continue
        if p3a_parts(sid, review.scan.audio[sid].native_encoding) is not None:
            metadata = review.scan.audio[sid]
            needed += 3 * (
                32000 * metadata.pcm.channels * metadata.pcm.frames // metadata.pcm.rate
                + 65536
            )
            continue
        relative = sid.partition(":")[2]
        source_size = sizes[relative]
        if sid.startswith("ogg:") and review.scan.audio[sid].native_encoding == "opus":
            metadata = review.scan.audio[sid]
            estimated_encoded_bytes = (
                8000 * metadata.pcm.channels * metadata.pcm.frames // metadata.pcm.rate
            )
            needed += 3 * source_size + estimated_encoded_bytes
        else:
            needed += source_size
    try:
        (root / "staging").mkdir(parents=True, exist_ok=True)
        (root / "leases").mkdir(parents=True, exist_ok=True)
        staging = Staging(root / "staging", root / "leases", controlled_root=app)
        staging.cleanup_abandoned()
        assessments = preflight((SpaceRequirement(root / "staging", needed),), root=app)
    except InsufficientSpace as error:
        return PrepareRefusal(RefusalKind.NOT_ENOUGH_SPACE, detail=str(error))
    except (StorageError, OSError) as error:
        return PrepareRefusal(RefusalKind.STORAGE_UNAVAILABLE, detail=str(error))

    context = staging.create(uuid4().hex, assessments)
    try:
        area = context.__enter__()
    except InsufficientSpace as error:
        return PrepareRefusal(RefusalKind.NOT_ENOUGH_SPACE, detail=str(error))
    except (StorageError, OSError) as error:
        return PrepareRefusal(RefusalKind.STORAGE_UNAVAILABLE, detail=str(error))

    payload = area.path
    done = False
    try:
        vpk_lines = {
            sid: parts
            for sid in scope.changing
            if (parts := vpk_parts(sid, review.scan.audio[sid].native_encoding))
            is not None
        }
        checked_vpk = vpk_check(vpk_lines) if vpk_lines else {}
        if vpk_lines and any(checked_vpk[sid].problem is not None for sid in vpk_lines):
            vpk_blocked: list[BlockedLine] = []
            for sid in vpk_lines:
                problem = checked_vpk[sid].problem
                if problem is None:
                    continue
                reason = {
                    VPKProblem.LOAD_ORDER_UNCLEAR: LineBlock.LOAD_ORDER_UNCLEAR,
                    VPKProblem.CONFLICT: LineBlock.MOD_CONFLICT,
                    VPKProblem.SIGNED: LineBlock.SIGNED,
                }[problem]
                vpk_blocked.append(BlockedLine(sid, (reason,)))
            return PrepareRefusal(
                RefusalKind.LINES_BLOCKED,
                lines=tuple(vpk_blocked),
            )
        try:
            view = OriginalView(game, app_root)
        except OriginalUnavailable as error:
            return PrepareRefusal(RefusalKind.RESTORE_FIRST, detail=str(error))
        except (InstallationError, OSError) as error:
            return PrepareRefusal(RefusalKind.STORAGE_UNAVAILABLE, detail=str(error))

        operations: list[ReplaceFile | AddFile] = []
        lines: list[PreparedLine] = []
        sources = P3ASources()
        p3a_staged: list[tuple[str, Path, SourceFingerprint]] = []
        p3a_lines_prepared: list[PreparedLine] = []
        p3a_replacements: dict[str, dict[str, Path]] = {}
        p3a_rewrite_lines: dict[str, list[PreparedLine]] = {}
        zip_layouts: dict[str, ZipLayout] = {}
        zip_staged: dict[str, dict[str, Path]] = {}
        zip_prepared: dict[str, list[PreparedLine]] = {}
        vpk_layouts: dict[str, VPKLayout] = {}
        vpk_replacements: dict[str, dict[str, Path]] = {}
        vpk_prepared: dict[str, list[PreparedLine]] = {}
        vpk_volumes: dict[str, dict[int, Path]] = {}
        vpk_fingerprints: dict[str, dict[int | None, SourceFingerprint]] = {}
        vpk_source_fingerprints: dict[str, SourceFingerprint] = {}

        def vpk_source_matches(relative: str) -> bool:
            if relative not in vpk_source_fingerprints:
                vpk_source_fingerprints[relative] = fingerprint_file(
                    view.path(Path(relative))
                )
            return (
                vpk_source_fingerprints[relative]
                == review.scan.fingerprints[SourceAssetId(relative)]
            )

        for index, sid in enumerate(scope.changing):
            if (
                sid in wwise_sids
                or sid in xwb_sids
                or sid in sead_sids
                or sid in upk_sids
                or sid in pak_sids
            ):
                continue
            if cancelled():
                raise ReadCancelled("Preparation cancelled")
            p3a = sid in p3a_lines
            zipped = zip_parts(sid, review.scan.audio[sid].native_encoding)
            vpk = vpk_lines.get(sid)
            encoding = review.scan.audio[sid].native_encoding
            is_opus = (
                (sid.startswith("ogg:") and encoding == "opus")
                or p3a
                or (zipped is not None and encoding == "opus")
                or (vpk is not None and encoding == "opus")
            )
            is_vorbis = encoding == "vorbis" and (
                sid.startswith("ogg:") or zipped is not None or vpk is not None
            )
            is_adpcm = encoding in ("wav-ms-adpcm", "wav-ima-adpcm") and (
                sid.startswith("wav:") or zipped is not None or vpk is not None
            )
            is_mp3 = encoding == "mp3" and (
                sid.startswith("mp3:") or zipped is not None or vpk is not None
            )
            parts = p3a_lines.get(sid)
            if zipped is not None:
                relative = zipped[0]
            elif vpk is not None:
                relative = vpk[0]
            elif parts is not None:
                relative = parts[0]
            else:
                relative = sid.partition(":")[2]
            asset = SourceAssetId(relative)
            line_audio = preview.line(sid).audio
            assert line_audio is not None and line_audio.instruction is not None
            instruction = line_audio.instruction
            pcm = review.scan.audio[sid].pcm
            fingerprint = review.scan.fingerprints[asset]
            suffix = (
                ".ogg"
                if is_vorbis
                else ".opus"
                if is_opus
                else ".mp3"
                if is_mp3
                else ".wav"
            )
            staged = payload / f"{index:06d}{suffix}"
            try:
                if zipped is not None:
                    archive, entry = zipped
                    archive_path = view.path(Path(archive))
                    zip_layout = zip_layouts.get(archive)
                    if zip_layout is None:
                        zip_layout = read_layout(archive_path, cancelled=cancelled)
                        zip_layouts[archive] = zip_layout
                    extracted = payload / f"{index:06d}.source{suffix}"
                    fingerprint = extract_entry(
                        archive_path, zip_layout, entry, extracted, cancelled=cancelled
                    )
                    source = extracted
                elif vpk is not None:
                    archive, entry = vpk
                    archive_path = view.path(Path(archive))
                    vpk_layout = vpk_layouts.get(archive)
                    if vpk_layout is None:
                        vpk_layout = read_vpk_layout(archive_path, cancelled=cancelled)
                        vpk_layouts[archive] = vpk_layout
                    chunk = target_volume(vpk_layout, entry)
                    volume_path = None
                    if chunk is not None:
                        volume_rel = volume_relative(archive, chunk)
                        volume_path = view.path(Path(volume_rel))
                        vpk_volumes.setdefault(archive, {})[chunk] = volume_path
                        vpk_fingerprints.setdefault(archive, {})[chunk] = (
                            review.scan.fingerprints[SourceAssetId(volume_rel)]
                        )
                    vpk_fingerprints.setdefault(archive, {})[None] = (
                        review.scan.fingerprints[asset]
                    )
                    extracted = payload / f"{index:06d}.source{suffix}"
                    fingerprint = extract_vpk_entry(
                        archive_path,
                        vpk_layout,
                        entry,
                        extracted,
                        volume=volume_path,
                        cancelled=cancelled,
                    )
                    source = extracted
                elif p3a:
                    assert parts is not None
                    source = view.path(Path(relative))
                    extracted = payload / f"{index:06d}.source.opus"
                    fingerprint = sources.extract(
                        source, fingerprint, parts[1], extracted, cancelled
                    )
                    source = extracted
                else:
                    source = view.path(Path(relative))
                if is_opus and (zipped is not None or vpk is not None):
                    with source.open("rb") as stream:
                        if stream.read(4) != b"OggS":
                            raise UnsupportedFormat(
                                "only Ogg Opus entries can be written"
                            )
                if is_opus:
                    write_result = write_censored_opus(
                        source,
                        staged,
                        instruction,
                        fingerprint=fingerprint,
                        pcm=pcm,
                        cancelled=cancelled,
                    )
                    result = write_result.staged
                    ranges = write_result.ranges
                elif is_vorbis:
                    result = write_censored_vorbis(
                        source,
                        staged,
                        instruction,
                        fingerprint=fingerprint,
                        pcm=pcm,
                        cancelled=cancelled,
                    )
                    ranges = span_frames(pcm, instruction.cuts)
                elif is_adpcm:
                    result = write_censored_adpcm_wav(
                        source,
                        staged,
                        instruction,
                        fingerprint=fingerprint,
                        pcm=pcm,
                        cancelled=cancelled,
                    )
                    ranges = span_frames(pcm, instruction.cuts)
                elif is_mp3:
                    result = write_censored_mp3(
                        source,
                        staged,
                        instruction,
                        fingerprint=fingerprint,
                        pcm=pcm,
                        cancelled=cancelled,
                    )
                    ranges = span_frames(pcm, instruction.cuts)
                else:
                    result = write_censored_wav(
                        source,
                        staged,
                        instruction,
                        fingerprint=fingerprint,
                        pcm=pcm,
                        cancelled=cancelled,
                    )
                    ranges = span_frames(pcm, instruction.cuts)
            except ReadCancelled:
                raise
            except _WRITER_ERRORS as error:
                return _writer_refusal(sid, error)
            if zipped is not None:
                extracted.unlink(missing_ok=True)
                if result == fingerprint:
                    staged.unlink()
                    continue
                zip_staged.setdefault(zipped[0], {})[zipped[1]] = staged
                zip_prepared.setdefault(zipped[0], []).append(
                    PreparedLine(
                        sid,
                        zipped[0],
                        review.scan.fingerprints[asset],
                        result,
                        pcm,
                        ranges,
                    )
                )
                continue
            if vpk is not None:
                extracted.unlink(missing_ok=True)
                if result == fingerprint:
                    staged.unlink()
                    continue
                archive, entry = vpk
                route = checked_vpk[sid]
                if route.destination is not None:
                    try:
                        if not vpk_source_matches(archive):
                            return _line_failed(
                                sid,
                                LineFailure.SOURCE_CHANGED,
                                StaleSourceEvidenceError("VPK directory changed"),
                            )
                        chunk = target_volume(vpk_layouts[archive], entry)
                        if chunk is not None:
                            volume_rel = volume_relative(archive, chunk)
                            if not vpk_source_matches(volume_rel):
                                return _line_failed(
                                    sid,
                                    LineFailure.SOURCE_CHANGED,
                                    StaleSourceEvidenceError("VPK volume changed"),
                                )
                    except _WRITER_ERRORS as error:
                        return _writer_refusal(sid, error)
                    operations.append(AddFile(route.destination, staged, result))
                    lines.append(
                        PreparedLine(
                            sid,
                            route.destination,
                            review.scan.fingerprints[asset],
                            result,
                            pcm,
                            ranges,
                        )
                    )
                else:
                    vpk_replacements.setdefault(archive, {})[entry] = staged
                    vpk_prepared.setdefault(archive, []).append(
                        PreparedLine(
                            sid,
                            archive,
                            review.scan.fingerprints[asset],
                            result,
                            pcm,
                            ranges,
                        )
                    )
                continue
            if p3a:
                extracted.unlink(missing_ok=True)
                if result == fingerprint:
                    staged.unlink()
                    continue
                assert parts is not None
                if sid in checked_mod.rewrites:
                    p3a_replacements.setdefault(parts[0], {})[parts[1]] = staged
                    p3a_rewrite_lines.setdefault(parts[0], []).append(
                        PreparedLine(
                            sid,
                            parts[0],
                            review.scan.fingerprints[asset],
                            result,
                            pcm,
                            ranges,
                        )
                    )
                else:
                    p3a_staged.append((parts[1], staged, result))
                    p3a_lines_prepared.append(
                        PreparedLine(
                            sid,
                            checked_mod.destination or "",
                            review.scan.fingerprints[asset],
                            result,
                            pcm,
                            ranges,
                        )
                    )
                continue
            if result == fingerprint:
                staged.unlink()
                continue
            operations.append(ReplaceFile(relative, staged, result, fingerprint))
            lines.append(
                PreparedLine(
                    sid,
                    relative,
                    fingerprint,
                    result,
                    pcm,
                    ranges,
                )
            )

        if p3a_staged:
            try:
                sources.require_unchanged()
            except (StaleSourceEvidenceError, UnstableSourceError, OSError) as error:
                return PrepareRefusal(RefusalKind.GAME_CHANGED, detail=str(error))
            mod_path = payload / "mod.p3a"
            try:
                mod_fingerprint = build_mod(mod_path, p3a_staged, cancelled)
            except ReadCancelled:
                raise
            except InsufficientSpace as error:
                return PrepareRefusal(RefusalKind.NOT_ENOUGH_SPACE, detail=str(error))
            except OSError as error:
                if _out_of_space(error):
                    return PrepareRefusal(
                        RefusalKind.NOT_ENOUGH_SPACE, detail=str(error)
                    )
                return PrepareRefusal(
                    RefusalKind.STORAGE_UNAVAILABLE, detail=str(error)
                )
            except (MalformedFormat, UnsupportedFormat, StorageError) as error:
                return PrepareRefusal(
                    RefusalKind.STORAGE_UNAVAILABLE, detail=str(error)
                )
            for _name, staged_path, _fingerprint in p3a_staged:
                staged_path.unlink(missing_ok=True)
            operations.append(
                AddFile(checked_mod.destination or "", mod_path, mod_fingerprint)
            )
            lines.extend(
                replace(line, staged=mod_fingerprint) for line in p3a_lines_prepared
            )

        for archive_index, (archive, replacements) in enumerate(
            p3a_replacements.items()
        ):
            first_sid = p3a_rewrite_lines[archive][0].segment_id
            staged_archive = payload / f"p3a-{archive_index:06d}.p3a"
            original_fingerprint = review.scan.fingerprints[SourceAssetId(archive)]
            try:
                result = rewrite_p3a(
                    view.path(Path(archive)),
                    staged_archive,
                    replacements,
                    fingerprint=original_fingerprint,
                    cancelled=cancelled,
                )
            except ReadCancelled:
                raise
            except _WRITER_ERRORS as error:
                return _writer_refusal(first_sid, error)
            operations.append(
                ReplaceFile(archive, staged_archive, result, original_fingerprint)
            )
            lines.extend(
                replace(line, staged=result) for line in p3a_rewrite_lines[archive]
            )
            for staged_sound in replacements.values():
                staged_sound.unlink(missing_ok=True)

        for archive_index, (archive, replacements) in enumerate(zip_staged.items()):
            first_sid = zip_prepared[archive][0].segment_id
            staged_zip = payload / f"archive-{archive_index:06d}.zip"
            original_fingerprint = review.scan.fingerprints[SourceAssetId(archive)]
            try:
                source = view.path(Path(archive))
                result = write_zip(
                    source,
                    staged_zip,
                    replacements,
                    fingerprint=original_fingerprint,
                    cancelled=cancelled,
                )
            except ReadCancelled:
                raise
            except _WRITER_ERRORS as error:
                return _writer_refusal(first_sid, error)
            operations.append(
                ReplaceFile(archive, staged_zip, result, original_fingerprint)
            )
            lines.extend(replace(line, staged=result) for line in zip_prepared[archive])
            for staged_entry in replacements.values():
                staged_entry.unlink(missing_ok=True)

        for archive_index, (archive, replacements) in enumerate(
            vpk_replacements.items()
        ):
            first_sid = vpk_prepared[archive][0].segment_id
            staged_dir = payload / f"vpk-{archive_index:06d}"
            staged_dir.mkdir()
            try:
                archive_operations = rewrite_vpk(
                    archive,
                    view.path(Path(archive)),
                    vpk_volumes.get(archive, {}),
                    replacements,
                    staged_dir,
                    vpk_fingerprints[archive],
                    cancelled,
                )
            except ReadCancelled:
                raise
            except _WRITER_ERRORS as error:
                return _writer_refusal(first_sid, error)
            operations.extend(archive_operations)
            directory_fingerprint = next(
                item.staged_fingerprint
                for item in archive_operations
                if item.destination == archive
            )
            lines.extend(
                replace(line, staged=directory_fingerprint)
                for line in vpk_prepared[archive]
            )
            for staged_entry in replacements.values():
                staged_entry.unlink(missing_ok=True)

        if checked_wwise is not None and checked_wwise.patches:
            try:
                written = write_wwise_files(
                    review, checked_wwise, view, payload, cancelled
                )
            except ReadCancelled:
                raise
            except WwiseWriteError as failure:
                source_paths = {
                    patch.source for patch in checked_wwise.patches[failure.relative]
                }
                failed_sid = next(
                    sid
                    for sid, target in wwise_targets.items()
                    if target.path == failure.relative or target.path in source_paths
                )
                if not isinstance(failure.error, _WRITER_ERRORS):
                    raise failure.error
                return _writer_refusal(failed_sid, failure.error)
            for relative, staged_path, original_fp, staged_fp in written:
                if original_fp == staged_fp:
                    continue
                operations.append(
                    ReplaceFile(
                        relative,
                        staged_path,
                        staged_fp,
                        original_fp,
                    )
                )
                for sid, target in wwise_targets.items():
                    if target.path != relative:
                        continue
                    pcm = review.scan.audio[sid].pcm
                    instruction = checked_wwise.instructions[sid]
                    asset = SourceAssetId(target.path)
                    lines.append(
                        PreparedLine(
                            sid,
                            relative,
                            review.scan.fingerprints[asset],
                            staged_fp,
                            pcm,
                            span_frames(pcm, instruction.cuts),
                        )
                    )
        if checked_xwb is not None and checked_xwb.patches:
            try:
                written = write_xwb_files(review, checked_xwb, view, payload, cancelled)
            except ReadCancelled:
                raise
            except XwbWriteError as failure:
                failed_sid = next(
                    sid
                    for sid, target in xwb_targets.items()
                    if target.path == failure.relative
                )
                if not isinstance(failure.error, _WRITER_ERRORS):
                    raise failure.error
                return _writer_refusal(failed_sid, failure.error)
            for relative, staged_path, original_fp, staged_fp in written:
                if original_fp == staged_fp:
                    continue
                operations.append(
                    ReplaceFile(relative, staged_path, staged_fp, original_fp)
                )
                for sid, xwb_target in xwb_targets.items():
                    if xwb_target.path != relative:
                        continue
                    pcm = review.scan.audio[sid].pcm
                    instruction = checked_xwb.instructions[sid]
                    lines.append(
                        PreparedLine(
                            sid,
                            relative,
                            review.scan.fingerprints[SourceAssetId(relative)],
                            staged_fp,
                            pcm,
                            span_frames(pcm, instruction.cuts),
                        )
                    )
        if checked_sead is not None and checked_sead.patches:
            try:
                written = write_sead_files(
                    review, checked_sead, view, payload, cancelled
                )
            except ReadCancelled:
                raise
            except SeadWriteError as failure:
                failed_sid = next(
                    sid
                    for sid, target in sead_targets.items()
                    if target.path == failure.relative
                )
                if not isinstance(failure.error, _WRITER_ERRORS):
                    raise failure.error
                return _writer_refusal(failed_sid, failure.error)
            for relative, staged_path, original_fp, staged_fp in written:
                if original_fp == staged_fp:
                    continue
                operations.append(
                    ReplaceFile(relative, staged_path, staged_fp, original_fp)
                )
                for sid, sead_target in sead_targets.items():
                    if sead_target.path != relative:
                        continue
                    pcm = review.scan.audio[sid].pcm
                    instruction = checked_sead.instructions[sid]
                    lines.append(
                        PreparedLine(
                            sid,
                            relative,
                            review.scan.fingerprints[SourceAssetId(relative)],
                            staged_fp,
                            pcm,
                            span_frames(pcm, instruction.cuts),
                        )
                    )
        if checked_upk is not None and checked_upk.patches:
            try:
                written = write_upk_files(review, checked_upk, view, payload, cancelled)
            except ReadCancelled:
                raise
            except UpkWriteError as failure:
                failed_sid = next(
                    sid
                    for sid, target in upk_targets.items()
                    if target.path == failure.relative
                )
                if not isinstance(failure.error, _WRITER_ERRORS):
                    raise failure.error
                return _writer_refusal(failed_sid, failure.error)
            for relative, staged_path, original_fp, staged_fp in written:
                if original_fp == staged_fp:
                    continue
                operations.append(
                    ReplaceFile(relative, staged_path, staged_fp, original_fp)
                )
                for sid, upk_target in upk_targets.items():
                    if upk_target.path != relative:
                        continue
                    pcm = review.scan.audio[sid].pcm
                    instruction = checked_upk.instructions[sid]
                    lines.append(
                        PreparedLine(
                            sid,
                            relative,
                            review.scan.fingerprints[SourceAssetId(relative)],
                            staged_fp,
                            pcm,
                            span_frames(pcm, instruction.cuts),
                        )
                    )
        if checked_pak is not None and checked_pak.mods:
            try:
                written_paks = write_pak_files(
                    review,
                    checked_pak,
                    view,
                    payload,
                    work=payload / "pak-work",
                    archive_key=pak_archive_key,
                    cancelled=cancelled,
                )
            except ReadCancelled:
                raise
            except PakWriteError as failure:
                failed_sid = next(
                    (
                        sid
                        for sid, target in pak_targets.items()
                        if target.path == failure.relative
                    ),
                    next(iter(pak_targets)),
                )
                if not isinstance(failure.error, _WRITER_ERRORS):
                    raise failure.error
                return _writer_refusal(failed_sid, failure.error)
            for destination, staged_path, staged_fp in written_paks:
                operations.append(AddFile(destination, staged_path, staged_fp))
                for sid, pak_target in pak_targets.items():
                    if checked_pak.destinations.get(sid) != destination:
                        continue
                    pcm = review.scan.audio[sid].pcm
                    instruction = checked_pak.instructions[sid]
                    lines.append(
                        PreparedLine(
                            sid,
                            destination,
                            review.scan.fingerprints[SourceAssetId(pak_target.path)],
                            staged_fp,
                            pcm,
                            span_frames(pcm, instruction.cuts),
                        )
                    )
        if not operations:
            return PrepareRefusal(RefusalKind.NOTHING_TO_CHANGE)
        refusal = game_refusal()
        if refusal is not None:
            return refusal
        complete_scope = scope_of(
            review,
            mod_check=mod_check,
            vpk_check=vpk_check,
            wwise_check=wwise_check,
            xwb_check=xwb_check,
            sead_check=sead_check,
            upk_check=upk_check,
            pak_check=pak_check,
        )
        assert not isinstance(complete_scope, PrepareRefusal)
        plan = InstallPlan(
            basis,
            review.matcher.config.audio,
            tuple(operations),
            True,  # Acceptance is unverified, so replacing game files stays experimental.
            review.stamp,
            install_scope_of(review, scope, complete_scope),
        )
        validate_plan(plan)
        done = True
        return PreparedInstall(
            plan,
            tuple(lines),
            scope.excluded,
            scope.warnings,
            review,
            staging,
            context,
        )
    finally:
        if not done:
            context.__exit__(None, None, None)
            staging.cleanup_abandoned()
