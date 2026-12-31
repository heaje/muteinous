"""Pure preparation-scope classification for workflow reviews."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from enum import StrEnum
from pathlib import Path
from typing import TYPE_CHECKING
from uuid import uuid4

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
from muteinous.infrastructure.sources.fingerprints import UnstableSourceError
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
from muteinous.plugins.video_games.formats.audio.supported import READER_REVISION
from muteinous.plugins.video_games.formats.audio.wav_writer import write_censored_wav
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
from muteinous.workflow.prepare_p3a import P3ASources, build_mod, p3a_parts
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
    NO_MOD_ROUTE = "no-mod-route"
    MOD_CONFLICT = "mod-conflict"


@dataclass(frozen=True, slots=True)
class BlockedLine:
    segment_id: str
    reasons: tuple[LineBlock, ...]


class WarningKind(StrEnum):
    LANGUAGE_UNVERIFIED = "language-unverified"
    LEFT_BY_LANGUAGE = "left-by-language"
    UNREADABLE_FILES = "unreadable-files"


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
    if p3a_candidates:
        checked = mod_check(p3a_candidates) if mod_check is not None else None
        p3a_problems = (
            checked.problems
            if checked is not None
            else {sid: ModProblem.NO_ROUTE for sid in p3a_candidates}
        )
    else:
        p3a_problems = {}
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
            is_wav = (sid.startswith("wav:") or zipped) and (
                encoding.startswith("wav-pcm-")
                or encoding.startswith("wav-extensible-pcm-")
            )
            is_opus = sid.startswith("ogg:") and encoding == "opus"
            is_adpcm = sid.startswith("wav:") and encoding in (
                "wav-ms-adpcm",
                "wav-ima-adpcm",
            )
            is_mp3 = sid.startswith("mp3:") and encoding == "mp3"
            p3a = sid in p3a_candidates
            is_opus = is_opus or (zipped and encoding == "opus")
            is_adpcm = is_adpcm or (
                zipped and encoding in ("wav-ms-adpcm", "wav-ima-adpcm")
            )
            is_mp3 = is_mp3 or (zipped and encoding == "mp3")
            if p3a and sid in p3a_problems:
                reason = (
                    LineBlock.NO_MOD_ROUTE
                    if p3a_problems[sid] is ModProblem.NO_ROUTE
                    else LineBlock.MOD_CONFLICT
                )
                blocked.append(BlockedLine(sid, (reason,)))
                continue
            if not (is_wav or is_opus or is_adpcm or is_mp3 or p3a) or (
                "::" in sid and not (p3a or zipped)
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
    zip_archives: set[str] = set()
    for sid in scope.changing:
        zip_entry = zip_parts(sid, review.scan.audio[sid].native_encoding)
        if zip_entry is not None:
            archive, _entry = zip_entry
            metadata = review.scan.audio[sid]
            needed += 3 * (metadata.pcm.frames * metadata.pcm.frame_bytes + 65536)
            if archive not in zip_archives:
                needed += 2 * sizes[archive]
                zip_archives.add(archive)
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
        if sid.startswith("ogg:"):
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
        p3a_lines = {
            sid: parts
            for sid in scope.changing
            if (parts := p3a_parts(sid, review.scan.audio[sid].native_encoding))
            is not None
        }
        checked_mod = mod_check(p3a_lines) if p3a_lines else ModCheck(None, {})
        if p3a_lines and (checked_mod.destination is None or checked_mod.problems):
            return PrepareRefusal(
                RefusalKind.LINES_BLOCKED,
                lines=tuple(
                    BlockedLine(
                        sid,
                        (
                            LineBlock.NO_MOD_ROUTE
                            if checked_mod.destination is None
                            or checked_mod.problems.get(sid) is ModProblem.NO_ROUTE
                            else LineBlock.MOD_CONFLICT,
                        ),
                    )
                    for sid in p3a_lines
                    if checked_mod.destination is None
                    or checked_mod.problems.get(sid) is not None
                ),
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
        zip_layouts: dict[str, ZipLayout] = {}
        zip_staged: dict[str, dict[str, Path]] = {}
        zip_prepared: dict[str, list[PreparedLine]] = {}
        for index, sid in enumerate(scope.changing):
            if cancelled():
                raise ReadCancelled("Preparation cancelled")
            p3a = sid in p3a_lines
            zipped = zip_parts(sid, review.scan.audio[sid].native_encoding)
            encoding = review.scan.audio[sid].native_encoding
            is_opus = (
                sid.startswith("ogg:")
                or p3a
                or (zipped is not None and encoding == "opus")
            )
            is_adpcm = encoding in ("wav-ms-adpcm", "wav-ima-adpcm") and (
                sid.startswith("wav:") or zipped is not None
            )
            is_mp3 = encoding == "mp3" and (
                sid.startswith("mp3:") or zipped is not None
            )
            parts = p3a_lines.get(sid)
            relative = (
                zipped[0]
                if zipped is not None
                else sid.partition(":")[2]
                if parts is None
                else parts[0]
            )
            asset = SourceAssetId(relative)
            line_audio = preview.line(sid).audio
            assert line_audio is not None and line_audio.instruction is not None
            instruction = line_audio.instruction
            pcm = review.scan.audio[sid].pcm
            fingerprint = review.scan.fingerprints[asset]
            suffix = ".opus" if is_opus else ".mp3" if is_mp3 else ".wav"
            staged = payload / f"{index:06d}{suffix}"
            try:
                if zipped is not None:
                    archive, entry = zipped
                    archive_path = view.path(Path(archive))
                    layout = zip_layouts.get(archive)
                    if layout is None:
                        layout = read_layout(archive_path, cancelled=cancelled)
                        zip_layouts[archive] = layout
                    extracted = payload / f"{index:06d}.source{suffix}"
                    fingerprint = extract_entry(
                        archive_path, layout, entry, extracted, cancelled=cancelled
                    )
                    source = extracted
                    if is_opus:
                        with source.open("rb") as stream:
                            if stream.read(4) != b"OggS":
                                raise UnsupportedFormat(
                                    "only Ogg Opus entries can be written"
                                )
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
            if p3a:
                extracted.unlink(missing_ok=True)
                if result == fingerprint:
                    staged.unlink()
                    continue
                assert parts is not None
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

        if not operations:
            return PrepareRefusal(RefusalKind.NOTHING_TO_CHANGE)
        refusal = game_refusal()
        if refusal is not None:
            return refusal
        complete_scope = scope_of(review, mod_check=mod_check)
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
