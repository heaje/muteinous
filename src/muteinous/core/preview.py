"""Pure, source-bound preview and suggestion coordination.

The consumer must stream inside ``open_audio``'s context and discard anything
produced if the context exits with an error (the provider checks source stability).
The service never writes data.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable, Iterable, Iterator, Mapping
from contextlib import AbstractContextManager, contextmanager
from dataclasses import dataclass
from typing import Protocol

from muteinous.core.audio.pcm import PCMFormat, checked_blocks
from muteinous.core.filtering.audio_edits import (
    AudioPlan,
    AudioPlanStatus,
    plan_audio_edits,
    render_audio_instruction,
)
from muteinous.core.filtering.effective import EffectiveConfiguration
from muteinous.core.filtering.judgment import (
    ClassifiedOccurrence,
    ModelDecision,
    Outcome,
    Unconditional,
    Unresolved,
)
from muteinous.core.filtering.language import (
    CoverageStatus,
    EditGuard,
    LanguageAssessment,
    LanguageVerdict,
    SegmentLanguageOutcome,
    TargetDisposition,
)
from muteinous.core.filtering.matching import (
    Matcher,
    Occurrence,
    native_text_occurrences,
    speech_occurrences,
    speech_text,
)
from muteinous.core.filtering.text_edits import (
    TextEditPlan,
    TextPlanStatus,
    plan_text_edits,
)
from muteinous.core.scan import ScanResult
from muteinous.core.speech.analysis import SpeechAssessment, SpeechAssessmentKind
from muteinous.core.speech.results import SpeechScanResult, current_assessment
from muteinous.models.segment import SegmentKey
from muteinous.models.source import SourceAssetId, SourceFingerprint

DEFAULT_SUGGESTION_LIMIT = 5


class PreviewUnavailableError(ValueError):
    """The requested rendition is not safely available."""


class StalePreviewError(ValueError):
    """The preview no longer describes current source or filtering state."""


@dataclass(frozen=True, slots=True)
class Annotation:
    start: int
    end: int
    entry_id: str
    outcome: Outcome
    language_excluded: bool


@dataclass(frozen=True, slots=True)
class InferredTranscript:
    text: str
    transcript: str
    annotations: tuple[Annotation, ...]


@dataclass(frozen=True, slots=True)
class NativeTextPreview:
    original: str
    proposed: str | None
    plan: TextEditPlan
    annotations: tuple[Annotation, ...]


@dataclass(frozen=True, slots=True)
class LinePreview:
    segment_key: SegmentKey
    coverage: CoverageStatus
    sources: tuple[tuple[SourceAssetId, SourceFingerprint], ...]
    pcm: PCMFormat | None
    audio_settings: str | None
    speech: SpeechAssessment | None
    audio: AudioPlan | None
    transcript: InferredTranscript | None
    text: NativeTextPreview | None

    @property
    def original_audio_available(self) -> bool:
        return self.pcm is not None and bool(self.sources)

    @property
    def censored_audio_available(self) -> bool:
        return (
            self.original_audio_available
            and self.audio is not None
            and self.audio.status is AudioPlanStatus.READY
            and not (self.speech is not None and self.speech.bounded_output)
        )


class OriginalAudio(Protocol):
    """Verified original audio; shared-block output is accepted only on exit."""

    @property
    def info(self) -> PCMFormat: ...

    @property
    def fingerprints(self) -> Mapping[SourceAssetId, SourceFingerprint]: ...

    def blocks(self) -> Iterator[bytes]: ...

    def read_frames(self, start: int, count: int) -> bytes: ...


OpenOriginal = Callable[[SegmentKey], AbstractContextManager[OriginalAudio]]
"""Provider used within a shared block; output is accepted only on block exit."""


@dataclass(frozen=True, slots=True)
class PreviewAudio:
    info: PCMFormat
    blocks: Iterator[bytes]


def _censors(outcome: Outcome) -> bool:
    return isinstance(outcome, Unconditional) or (
        isinstance(outcome, ModelDecision) and outcome.censor
    )


class PreviewService:
    """Build immutable line previews from already supplied scan/filter evidence."""

    def __init__(
        self,
        scan: ScanResult,
        language: LanguageAssessment,
        matcher: Matcher,
        *,
        speech: SpeechScanResult | None = None,
        classified: Iterable[ClassifiedOccurrence] = (),
        source_texts: Mapping[str, str] | None = None,
        markup: Mapping[str, tuple[tuple[int, int], ...]] | None = None,
    ) -> None:
        ids = {segment.id for segment in scan.segments}
        if (
            language.content_id != scan.content_id
            or {item.segment_id for item in language.outcomes} != ids
        ):
            raise ValueError("language assessment does not match scan")
        if speech is not None and (
            speech.content_id != scan.content_id or speech.source_id != scan.source_id
        ):
            raise ValueError("speech result does not match scan")
        self.scan = scan
        self.language = language
        self.matcher = matcher
        self.config: EffectiveConfiguration = matcher.config
        self.speech = speech
        self._outcomes = {item.segment_id: item for item in language.outcomes}
        self._ids = ids
        self._classified: dict[tuple[str, str], list[ClassifiedOccurrence]] = (
            defaultdict(list)
        )
        for item in classified:
            key = item.occurrence.segment_key
            if key.content_id != scan.content_id or key.segment_id not in ids:
                raise ValueError("classified occurrence does not match scan")
            self._classified[(key.segment_id, item.occurrence.modality)].append(item)
        self._source_texts = dict(source_texts or {})
        self._markup = dict(markup or {})
        if set(self._source_texts) - ids or set(self._markup) - ids:
            raise ValueError("text input does not match scan")

    def _items(
        self, sid: str, modality: str, occurrences: tuple[Occurrence, ...]
    ) -> tuple[ClassifiedOccurrence, ...]:
        saved = self._classified.get((sid, modality), ())
        return tuple(
            next(
                (item for item in saved if item.occurrence == occurrence),
                ClassifiedOccurrence(occurrence, Unresolved("not classified"), None),
            )
            for occurrence in occurrences
        )

    def _annotations(
        self,
        items: tuple[ClassifiedOccurrence, ...],
        outcome: SegmentLanguageOutcome,
    ) -> tuple[Annotation, ...]:
        result = []
        for item in items:
            occurrence = item.occurrence
            if occurrence.modality == "text":
                disposition = outcome.classify_text_target(
                    occurrence.match.target_start, occurrence.match.target_end
                )
            elif occurrence.start is None or occurrence.end is None:
                disposition = None
            else:
                disposition = outcome.classify_audio_target(
                    occurrence.start, occurrence.end, EditGuard()
                )
            result.append(
                Annotation(
                    occurrence.match.target_start,
                    occurrence.match.target_end,
                    occurrence.entry_id,
                    item.outcome,
                    disposition is TargetDisposition.LANGUAGE_EXCLUDED
                    or (
                        occurrence.modality == "audio"
                        and disposition is None
                        and outcome.verdict is LanguageVerdict.UNSUPPORTED
                    ),
                )
            )
        return tuple(result)

    def line(self, segment_id: str) -> LinePreview:
        return self._build(segment_id)[0]

    def _build(
        self, segment_id: str
    ) -> tuple[
        LinePreview,
        tuple[ClassifiedOccurrence, ...],
        tuple[ClassifiedOccurrence, ...],
    ]:
        if segment_id not in self._ids:
            raise ValueError("unknown segment id")
        key = SegmentKey(self.scan.content_id, segment_id)
        language = self._outcomes[segment_id]
        dependencies = self.scan.dependencies.get(segment_id, frozenset())
        sources = (
            tuple(
                sorted(
                    ((asset, self.scan.fingerprints[asset]) for asset in dependencies),
                    key=lambda pair: pair[0],
                )
            )
            if all(asset in self.scan.fingerprints for asset in dependencies)
            else ()
        )
        metadata = self.scan.audio.get(segment_id)
        pcm = metadata.pcm if metadata is not None else None
        assessment = (
            current_assessment(self.scan, self.speech, segment_id)
            if self.speech is not None
            else None
        )
        result = (
            self.speech.analyses.get(segment_id)
            if self.speech is not None
            and assessment is not None
            and assessment.kind
            in {
                SpeechAssessmentKind.SPEECH_RECOGNIZED,
                SpeechAssessmentKind.NO_SPEECH_RECOGNIZED,
            }
            and segment_id in self.speech.analyses
            else None
        )
        if result is not None and result.segment_key != key:
            raise ValueError("speech analysis does not match segment")
        audio = transcript = None
        audio_items: tuple[ClassifiedOccurrence, ...] = ()
        if pcm is not None and result is not None:
            occurrences = speech_occurrences(self.matcher, result)
            items = self._items(segment_id, "audio", occurrences)
            audio_items = items
            audio = plan_audio_edits(
                result, items, config=self.config, pcm=pcm, language=language
            )
            transcript = InferredTranscript(
                speech_text(result),
                result.transcript,
                self._annotations(items, language),
            )
        text_preview = None
        text_items: tuple[ClassifiedOccurrence, ...] = ()
        if segment_id in self._source_texts:
            original = self._source_texts[segment_id]
            occurrences = native_text_occurrences(self.matcher, key, original)
            items = self._items(segment_id, "text", occurrences)
            text_items = items
            editable = tuple(
                item
                for item in items
                if not (
                    isinstance(item.outcome, Unresolved)
                    and language.classify_text_target(
                        item.occurrence.match.target_start,
                        item.occurrence.match.target_end,
                    )
                    is TargetDisposition.LANGUAGE_EXCLUDED
                )
            )
            plan = plan_text_edits(
                key,
                original,
                editable,
                language,
                markup=self._markup.get(segment_id, ()),
                enabled=self.config.text_enabled,
                style=self.config.text.style,
            )
            proposed = (
                _apply_text_edits(original, plan)
                if plan.status is TextPlanStatus.COMPLETE
                else None
            )
            text_preview = NativeTextPreview(
                original, proposed, plan, self._annotations(items, language)
            )
        return (
            LinePreview(
                key,
                language.coverage,
                sources,
                pcm,
                self.config.audio_fingerprint
                if self.config.audio_enabled and audio is not None
                else None,
                assessment,
                audio,
                transcript,
                text_preview,
            ),
            audio_items,
            text_items,
        )

    def is_current(self, preview: LinePreview) -> bool:
        return (
            preview.segment_key.content_id == self.scan.content_id
            and preview.segment_key.segment_id in self._ids
            and self.line(preview.segment_key.segment_id) == preview
        )

    @contextmanager
    def open_audio(
        self,
        preview: LinePreview,
        open_original: OpenOriginal,
        *,
        censored: bool = False,
    ) -> Iterator[PreviewAudio]:
        """Yield audio whose shared source block must also exit successfully."""
        if not self.is_current(preview):
            raise StalePreviewError("preview is stale")
        if not preview.original_audio_available or (
            censored and not preview.censored_audio_available
        ):
            raise PreviewUnavailableError("audio rendition is unavailable")
        assert preview.pcm is not None
        with open_original(preview.segment_key) as original:
            if original.info != preview.pcm or any(
                original.fingerprints.get(asset) != fingerprint
                for asset, fingerprint in preview.sources
            ):
                raise StalePreviewError("verified original differs from preview")
            blocks = original.blocks()
            if censored:
                assert (
                    preview.audio is not None and preview.audio.instruction is not None
                )
                instruction = preview.audio.instruction
                yield PreviewAudio(
                    preview.pcm,
                    render_audio_instruction(
                        preview.pcm,
                        blocks,
                        instruction,
                        read_frames=original.read_frames,
                    ),
                )
            else:
                yield PreviewAudio(preview.pcm, checked_blocks(preview.pcm, blocks))

    def suggestions(
        self, limit: int = DEFAULT_SUGGESTION_LIMIT
    ) -> tuple[LinePreview, ...]:
        candidates = []
        for segment in sorted(self.scan.segments, key=lambda item: item.id):
            preview, audio_items, text_items = self._build(segment.id)
            if preview.audio is not None and preview.audio.status in {
                AudioPlanStatus.BLOCKED,
                AudioPlanStatus.RATE_TOO_LOW_FOR_BEEP,
            }:
                continue
            if preview.text is not None and preview.text.plan.status in {
                TextPlanStatus.UNRESOLVED,
                TextPlanStatus.UNMASKABLE,
            }:
                continue
            audio_contributes = preview.censored_audio_available
            text_contributes = (
                preview.text is not None
                and preview.text.plan.status is TextPlanStatus.COMPLETE
                and bool(preview.text.plan.edits)
            )
            if not (audio_contributes or text_contributes):
                continue
            features = {
                ("side", side)
                for side, yes in (
                    ("audio", audio_contributes),
                    ("text", text_contributes),
                )
                if yes
            }
            for side, side_annotations in (
                (
                    "audio",
                    preview.transcript.annotations
                    if audio_contributes and preview.transcript
                    else (),
                ),
                (
                    "text",
                    preview.text.annotations
                    if text_contributes and preview.text
                    else (),
                ),
            ):
                for annotation in side_annotations:
                    if (
                        _censors(annotation.outcome)
                        and not annotation.language_excluded
                    ):
                        features.add(("word", annotation.entry_id))
                        current_items = audio_items if side == "audio" else text_items
                        features.update(
                            ("category", category)
                            for item in current_items
                            if item.occurrence.entry_id == annotation.entry_id
                            and item.occurrence.match.target_start == annotation.start
                            for category in item.occurrence.match.judge_categories
                        )
            display = (
                preview.transcript.text.casefold()
                if audio_contributes and preview.transcript is not None
                else preview.text.original.casefold()
                if preview.text is not None
                else ""
            )
            candidates.append((preview, frozenset(features), display))
        chosen: list[tuple[LinePreview, frozenset[tuple[str, str]], str]] = []
        shown: set[tuple[str, str]] = set()
        while candidates and len(chosen) < limit:
            index = min(
                range(len(candidates)),
                key=lambda i: (
                    -len(candidates[i][1] - shown),
                    candidates[i][2] in {text for _, _, text in chosen},
                    not candidates[i][0].censored_audio_available,
                    candidates[i][0].segment_key.segment_id,
                ),
            )
            candidate = candidates.pop(index)
            chosen.append(candidate)
            shown.update(candidate[1])
        return tuple(item[0] for item in chosen)


def _apply_text_edits(original: str, plan: TextEditPlan) -> str:
    result = original
    for edit in reversed(plan.edits):
        result = result[: edit.start] + edit.replacement + result[edit.end :]
    return result
