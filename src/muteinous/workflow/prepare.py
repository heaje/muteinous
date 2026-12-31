"""Pure preparation-scope classification for workflow reviews."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import TYPE_CHECKING

from muteinous.core.filtering.audio_edits import AudioPlanStatus, BlockReason
from muteinous.core.filtering.language import CoverageStatus, LanguageVerdict
from muteinous.core.filtering.policy import segments_without_complete_assessment
from muteinous.core.filtering.reevaluation import StaleReason
from muteinous.core.filtering.settings import AudioStyle
from muteinous.plugins.video_games.formats.audio.supported import READER_REVISION

if TYPE_CHECKING:
    from muteinous.workflow.service import Review


class LineBlock(StrEnum):
    UNALIGNED = "unaligned"
    UNDECIDED = "undecided"
    NOT_ANALYZED = "not-analyzed"
    UNSUPPORTED_FORMAT = "unsupported-format"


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


@dataclass(frozen=True, slots=True)
class PrepareRefusal:
    kind: RefusalKind
    lines: tuple[BlockedLine, ...] = ()
    stale: tuple[StaleReason, ...] = ()
    line: str | None = None
    cause: LineFailure | None = None
    detail: str = ""


@dataclass(frozen=True, slots=True)
class PrepareScope:
    changing: tuple[str, ...]
    blocked: tuple[BlockedLine, ...]
    excluded: frozenset[str]
    warnings: tuple[PrepareWarning, ...]


def scope_of(
    review: Review, exclude: frozenset[str] = frozenset()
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
        if plan is None:
            continue
        if plan.status is AudioPlanStatus.BLOCKED:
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
        if plan.status is AudioPlanStatus.READY:
            metadata = scan.audio.get(sid)
            encoding = metadata.native_encoding if metadata is not None else ""
            if not (
                sid.startswith("wav:")
                and "::" not in sid
                and (
                    encoding.startswith("wav-pcm-")
                    or encoding.startswith("wav-extensible-pcm-")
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
            plan.status is AudioPlanStatus.SKIPPED_INCOMPLETE_ISOLATION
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
