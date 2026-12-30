"""Diagnostic presentation of shared filtering plans and safe audio previews."""

from __future__ import annotations

import os
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from muteinous.core.audio.wav import WaveStorage
from muteinous.core.filtering.audio_edits import AudioPlanStatus
from muteinous.core.filtering.coverage import filtering_coverage
from muteinous.core.filtering.judgment import ClassifiedOccurrence
from muteinous.core.filtering.language import LanguageAssessment
from muteinous.core.filtering.matching import Matcher
from muteinous.core.preview import (
    DEFAULT_SUGGESTION_LIMIT,
    OpenOriginal,
    PreviewService,
)
from muteinous.core.scan import ScanResult
from muteinous.core.speech.analysis import SpeechAssessmentKind
from muteinous.core.speech.results import SpeechScanResult


def check_preview_folder(destination: Path, scanned_folder: Path) -> str | None:
    """Refuse preview output paths that could write into scanned source."""
    target = destination.resolve()
    source = scanned_folder.resolve()
    try:
        target.relative_to(source)
        return "Preview destination must be outside the scanned folder"
    except ValueError:
        pass
    if source.exists():
        for parent in (target, *target.parents):
            if not parent.exists():
                continue
            try:
                if os.path.samefile(parent, source):
                    return "Preview destination must be outside the scanned folder"
            except OSError:
                continue
    if target.exists() and not target.is_dir():
        return "Preview destination exists and is not a directory"
    return None


def report_filtering(
    scan: ScanResult,
    *,
    language: LanguageAssessment,
    matcher: Matcher,
    speech: SpeechScanResult | None,
    classified: tuple[ClassifiedOccurrence, ...] | None,
    excluded_by_language: int,
    model_classified: tuple[ClassifiedOccurrence, ...] | None = None,
) -> PreviewService | None:
    """Print grounded edit plans and separate coverage dimensions."""
    service = (
        PreviewService(scan, language, matcher, speech=speech, classified=classified)
        if speech is not None and classified is not None
        else None
    )
    if service is not None:
        for segment in sorted(scan.segments, key=lambda item: item.id):
            line = service.line(segment.id)
            if (
                line.audio is None
                or line.transcript is None
                or not line.transcript.annotations
            ):
                continue
            plan = line.audio
            print(f"Audio plan {segment.id}: {plan.status.value}")
            if plan.status is AudioPlanStatus.READY and plan.instruction is not None:
                print(
                    "  cuts: "
                    + ", ".join(
                        f"{cut.start:.3f}-{cut.end:.3f}s"
                        for cut in plan.instruction.cuts
                    )
                )
                if not line.censored_audio_available:
                    print("  cannot be previewed censored")
            elif plan.status is AudioPlanStatus.BLOCKED:
                for target in plan.blocked:
                    print(f"  {target.occurrence.entry_id} ({target.reason.value})")
    coverage = filtering_coverage(
        scan,
        config=matcher.config,
        language=language,
        speech=speech,
        model=model_classified if model_classified is not None else classified,
        effective=classified,
        audio_plans=(
            (
                line.audio
                for segment in scan.segments
                if (line := service.line(segment.id)).audio is not None
                and line.speech is not None
            )
            if service is not None
            else ()
        ),
    )
    inspection = coverage.inspection
    print(
        "Filtering coverage (counts only; not a claim that profanity was found or removed):"
    )
    print(
        f"Inspection: sounds inspected {inspection.inspected_segments}; "
        f"failed assets {_enum_counts(inspection.failures)}; "
        f"enumeration failures {_enum_counts(inspection.enumeration_failures)}; "
        f"skipped {inspection.skipped}"
    )
    if coverage.speech is None:
        print("Speech coverage: not run")
    else:
        speech_cov = coverage.speech
        print(
            f"Speech coverage (of {len(scan.audio)} sounds with decoded audio): assessments "
            + ", ".join(f"{k.value} {v}" for k, v in speech_cov.assessments.items())
            + f"; not assessed {speech_cov.not_assessed}; language unverified {speech_cov.language_unverified}; bounded output {speech_cov.bounded_output}"
        )
    print(
        f"Language coverage (of {coverage.language.total} sounds): "
        + ", ".join(f"{k.value} {v}" for k, v in coverage.language.counts.items())
    )
    if coverage.classification is None:
        print("Classification: not run")
    else:
        c = coverage.classification.audio
        current_speech = (
            sum(
                assessment.kind
                in {
                    SpeechAssessmentKind.SPEECH_RECOGNIZED,
                    SpeechAssessmentKind.NO_SPEECH_RECOGNIZED,
                }
                for assessment in speech.assessments.values()
            )
            if speech is not None
            else 0
        )
        print(
            f"Classification: current speech analysis {current_speech} of {len(scan.audio)} sounds; "
            f"matched {c.matched} words; censored without judge {c.unconditional} words; "
            f"judged {c.decided} words; low confidence {c.low_confidence} words; "
            f"unresolved {c.unresolved} words; excluded by language before judging "
            f"{excluded_by_language} words"
        )
    print("Text classification: not searched (no native text reader)")
    edits = coverage.required_edits.audio
    print(
        f"Audio edits (of {len(scan.audio)} sounds with decoded audio): "
        + ", ".join(f"{k.value} {v}" for k, v in edits.plans.items())
        + f"; not planned {edits.not_planned}; blocked words by reason {_enum_counts(edits.blocked_targets)}"
    )
    print("Text edits: unknown (no native text reader)")
    user = coverage.user_exclusion
    print(
        f"User choices: audio filtering {'on' if user.audio_enabled else 'off'}; text filtering {'on' if user.text_enabled else 'off'}; words kept by user choice audio {user.audio_kept}, text {user.text_kept}"
    )
    return service


def _enum_counts(values: Mapping[Any, int]) -> str:
    return ", ".join(f"{key.value} {count}" for key, count in values.items())


def write_previews(
    service: PreviewService, open_original: OpenOriginal, destination: Path
) -> bool:
    """Write verified WAVE previews; each original/censored pair is all-or-nothing."""
    suggestions = [
        line
        for line in service.suggestions()
        if line.original_audio_available and line.censored_audio_available
    ]
    selected_ids = {line.segment_key.segment_id for line in suggestions}
    incomplete = [
        service.line(segment.id)
        for segment in sorted(service.scan.segments, key=lambda item: item.id)
        if segment.id not in selected_ids
        and (line := service.line(segment.id)).audio is not None
        and line.original_audio_available
        and not line.censored_audio_available
        and line.audio.status not in {AudioPlanStatus.NO_EDIT, AudioPlanStatus.DISABLED}
    ][:DEFAULT_SUGGESTION_LIMIT]
    items = [(line, True) for line in suggestions] + [
        (line, False) for line in incomplete
    ]
    if not items:
        if not service.config.audio_enabled:
            print(
                "Audio filtering is off; no audio previews qualify and no files were created."
            )
        else:
            print("No audio previews qualify; no files were created.")
        return True
    try:
        destination.mkdir(parents=True, exist_ok=True)
    except OSError as error:
        print(f"Could not create preview folder {destination}: {error}")
        return False
    storage = WaveStorage()
    success = True
    records: list[str] = []
    number = 1
    for line, censored in items:
        while (destination / f"preview-{number:02d}-original.wav").exists() or (
            destination / f"preview-{number:02d}-censored.wav"
        ).exists():
            number += 1
        original_name = f"preview-{number:02d}-original.wav"
        censored_name = f"preview-{number:02d}-censored.wav"
        paths = [destination / original_name]
        if censored:
            paths.append(destination / censored_name)
        written: list[Path] = []
        try:
            for index, path in enumerate(paths):
                with service.open_audio(
                    line, open_original, censored=bool(index)
                ) as audio:
                    storage.write(path, audio.info, audio.blocks)
                    written.append(path)
        except (OSError, ValueError, RuntimeError) as error:
            success = False
            for path in written:
                path.unlink(missing_ok=True)
            print(f"Could not write preview for {line.segment_key.segment_id}: {error}")
        else:
            names = original_name + (
                f", {censored_name}"
                if censored
                else " (original only: censored audio unavailable)"
            )
            records.append(f"{line.segment_key.segment_id}: {names}")
            number += 1
    print(f"Preview folder: {destination}")
    for record in records:
        print(record)
    if records:
        print("These files contain original game audio and must not be published.")
    return success
