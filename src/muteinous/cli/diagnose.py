"""Run a non-persistent installation scan and speech diagnostic."""

from __future__ import annotations

import argparse
import gc
import getpass
import sys
import tempfile
import time
from collections import Counter
from collections.abc import Sequence
from dataclasses import replace
from pathlib import Path
from typing import TypeAlias

from muteinous.cli.filtering_report import (
    check_preview_folder,
    report_filtering,
    write_previews,
)
from muteinous.core.archive_key import ArchiveKey
from muteinous.core.audio.limits import AudioLimits
from muteinous.core.filtering.effective import resolve
from muteinous.core.filtering.judgment import (
    ClassifiedOccurrence,
    JudgeSegment,
    JudgeSetupBlocker,
    ModelDecision,
    Unconditional,
    Unresolved,
    classify_occurrences,
    speech_segment,
)
from muteinous.core.filtering.language import LanguageAssessment, assess_language
from muteinous.core.filtering.language.isolation import EditGuard
from muteinous.core.filtering.language.outcome import (
    Eligibility,
    SegmentLanguageOutcome,
    TargetDisposition,
)
from muteinous.core.filtering.matching import Matcher, Occurrence, speech_text
from muteinous.core.filtering.word_catalog import load_word_catalog
from muteinous.core.scan import ScanFailureKind, ScanResult
from muteinous.core.speech.results import SpeechScanResult
from muteinous.infrastructure.inference.context_judge import ManagedJudgeProvider
from muteinous.infrastructure.inference.models import ModelStore, ModelStoreError
from muteinous.infrastructure.inference.phi4_mini import (
    phi4_mini_adapter,
)
from muteinous.infrastructure.inference.pipeline import (
    build_speech_pipeline,
    plan_speech_analysis,
)
from muteinous.infrastructure.jobs.queue import JobPlan, JobQueue, JobSnapshot, JobState
from muteinous.infrastructure.persistence.archive_keys import (
    ArchiveKeyError,
    load_archive_key,
    save_archive_key,
)
from muteinous.infrastructure.persistence.censorship_settings import (
    CensorshipSettingsError,
    UserConfiguration,
    load_configuration,
)
from muteinous.infrastructure.persistence.limit_settings import (
    LimitSettingsError,
    load_limits,
)
from muteinous.infrastructure.persistence.performance_settings import (
    PerformanceSettings,
    PerformanceSettingsError,
    load_or_detect,
    resolve_workers,
)
from muteinous.infrastructure.platform.app_root import default_app_root
from muteinous.infrastructure.platform.hardware import detect_hardware
from muteinous.infrastructure.storage._filesystem import StorageError
from muteinous.infrastructure.storage.scan_persistence import ProvisionalNamespace
from muteinous.infrastructure.tools import ToolUnavailable
from muteinous.infrastructure.tools.vgmstream import managed_decoder
from muteinous.infrastructure.tools.vgmstream_store import VgmstreamStore
from muteinous.plugins.video_games.formats.audio.base import AudioFormat
from muteinous.plugins.video_games.formats.audio.supported import audio_formats
from muteinous.plugins.video_games.originals import SourceOriginals
from muteinous.plugins.video_games.scanning.job import (
    SCAN_BACKEND,
    submit_scan,
    validate_scan_plan,
)
from muteinous.plugins.video_games.scanning.speech import (
    SPEECH_BACKEND,
    submit_speech_analysis,
    validate_speech_plan,
)

Settings: TypeAlias = tuple[
    AudioLimits, UserConfiguration, PerformanceSettings, Matcher
]


def _wait(queue: JobQueue, job_id: str) -> JobSnapshot:
    printed_stage: str | None = None
    last_count_report = time.monotonic()
    printed_counts: tuple[object, object] | None = None
    while not queue.drain(0.2):
        snapshot = queue.poll(job_id)
        if snapshot is not None and snapshot.progress.stage:
            stage = snapshot.progress.stage
            if stage != printed_stage:
                print(f"Progress: {stage}", file=sys.stderr)
                printed_stage = stage
            counts = (
                snapshot.progress.stage_count,
                snapshot.progress.overall_count,
            )
            stage_count, overall_count = counts
            now = time.monotonic()
            if (
                counts != printed_counts
                and stage_count is not None
                and overall_count is not None
                and now - last_count_report >= 3
            ):
                print(
                    f"Progress counts: stage={stage_count.completed}; "
                    f"overall={overall_count.completed}/{overall_count.total}",
                    file=sys.stderr,
                )
                printed_counts = counts
                last_count_report = now
    snapshot = queue.snapshot(job_id)
    if snapshot.progress.stage and snapshot.progress.stage != printed_stage:
        print(f"Progress: {snapshot.progress.stage}", file=sys.stderr)
    return snapshot


def _settings(root: Path) -> Settings | None:
    rejected: list[str] = []
    limits = configuration = performance = matcher = None
    try:
        limits = load_limits(root)
    except (LimitSettingsError, OSError, StorageError) as error:
        rejected.append(f"{root / 'limit-settings.json'}: {error}")
    try:
        configuration = load_configuration(root)
        catalog = load_word_catalog()
        matcher = Matcher(
            catalog, resolve(catalog.as_catalog(), configuration.global_settings)
        )
    except (CensorshipSettingsError, ValueError, OSError, StorageError) as error:
        rejected.append(f"{root / 'censorship-settings.json'}: {error}")
    try:
        performance = load_or_detect(root)
    except (PerformanceSettingsError, OSError, StorageError) as error:
        rejected.append(f"{root / 'performance-settings.json'}: {error}")
    if rejected:
        for reason in rejected:
            print(f"Refused settings file {reason}")
        return None
    assert limits is not None and configuration is not None
    assert performance is not None and matcher is not None
    return limits, configuration, performance, matcher


def _eligible_occurrences(
    segment: JudgeSegment, language_outcome: SegmentLanguageOutcome
) -> tuple[tuple[Occurrence, ...], set[Occurrence]]:
    eligible: list[Occurrence] = []
    excluded: set[Occurrence] = set()
    for occurrence in segment.occurrences:
        if language_outcome.audio == Eligibility.SKIPPED or (
            occurrence.start is not None
            and occurrence.end is not None
            and language_outcome.classify_audio_target(
                occurrence.start, occurrence.end, EditGuard()
            )
            == TargetDisposition.LANGUAGE_EXCLUDED
        ):
            excluded.add(occurrence)
        else:
            eligible.append(occurrence)
    return tuple(eligible), excluded


def _format_answer(outcome: Unconditional | ModelDecision | Unresolved) -> str:
    if isinstance(outcome, Unconditional):
        return "censor without the judge"
    if isinstance(outcome, Unresolved):
        return f"unresolved: {outcome.detail}"
    answer = "censor" if outcome.censor else "keep"
    flag = ", low confidence" if outcome.low_confidence else ""
    return f"{answer}, confidence {outcome.confidence:.3f}{flag}"


def _print_assessment(
    scan: ScanResult,
    speech: SpeechScanResult,
    matcher: Matcher,
    provider: ManagedJudgeProvider | None,
    language: LanguageAssessment,
) -> tuple[bool, Counter[str], tuple[ClassifiedOccurrence, ...] | None]:
    for segment_id, assessment in speech.assessments.items():
        if assessment.kind.value in {"failed", "stale-source"}:
            print(f"Assessment failure {segment_id}: {assessment.detail}")
    print(
        "Only English filtering is supported; unknown-language sounds were attempted with unverified coverage."
    )
    total = 0
    counts: Counter[str] = Counter()
    usable = provider is not None
    progress_printed = False
    classified_items: list[ClassifiedOccurrence] = []
    for scan_segment in scan.segments:
        analysis = speech.analyses.get(scan_segment.id)
        if analysis is None:
            continue
        language_outcome = language.outcome(scan_segment.id)
        verdict = language_outcome.verdict.value
        text = speech_text(analysis)
        segment = speech_segment(matcher, analysis)
        eligible, excluded = _eligible_occurrences(segment, language_outcome)
        outcomes = {}
        if usable and provider is not None:
            if not progress_printed and any(
                occurrence.match.contextual for occurrence in eligible
            ):
                print("Progress: judging matched words", file=sys.stderr)
                progress_printed = True
            try:
                result = classify_occurrences(
                    provider, [replace(segment, occurrences=eligible)]
                )
            except JudgeSetupBlocker as error:
                print(f"Context judge unavailable ({error.reason.value}): {error}")
                usable = False
            else:
                classified_items.extend(result.occurrences)
                outcomes = {
                    item.occurrence: item.outcome for item in result.occurrences
                }
        for occurrence in segment.occurrences:
            match = occurrence.match
            timing = (
                "no word timing"
                if occurrence.start is None
                else f"{occurrence.start:g}-{occurrence.end:g}s"
            )
            words = text[match.target_start : match.target_end]
            categories = ", ".join(match.judge_categories) or "none"
            outcome = outcomes.get(occurrence)
            if usable and occurrence in excluded:
                decision = "not judged (excluded by language)"
                counts["excluded by language"] += 1
            elif usable and isinstance(outcome, ModelDecision):
                decision = _format_answer(outcome)
                if outcome.low_confidence:
                    counts["low confidence"] += 1
                counts["censor" if outcome.censor else "keep"] += 1
            elif usable and isinstance(outcome, Unconditional):
                decision = _format_answer(outcome)
                counts["censored without the judge"] += 1
            elif usable and isinstance(outcome, Unresolved):
                decision = _format_answer(outcome)
                counts["unresolved"] += 1
            else:
                decision = (
                    "needs context decision"
                    if match.contextual
                    else "no context decision needed"
                )
            print(
                f"Match {scan_segment.id} {timing}: {occurrence.entry_id}; {words!r}; {categories}; {decision}; language={verdict}"
            )
            total += 1
    print(f"Total word matches: {total}")
    print("Only speech is matched; no native text reader exists.")
    return usable, counts, tuple(classified_items) if usable else None


def _run_jobs(
    folder: Path,
    app_root: Path,
    models_root: Path,
    tools_root: Path,
    limits: AudioLimits,
    performance: PerformanceSettings,
    archive_key: ArchiveKey | None,
) -> tuple[ScanResult, SpeechScanResult | None, int, tuple[AudioFormat, ...]] | int:
    decoder_store = VgmstreamStore(tools_root)
    try:
        decoder_store.resolve()
    except ToolUnavailable as error:
        print(f"Sounds needing the decoder will be reported as failures: {error}")
    formats = audio_formats(managed_decoder(decoder_store.resolve), limits, archive_key)

    def check_original(_provider: str, _source_id: str, root: Path) -> str | None:
        return None if root.is_dir() else "Chosen folder is unavailable"

    def validate(plan: JobPlan) -> str | None:
        if plan.backend == SCAN_BACKEND:
            return validate_scan_plan(plan, check_original)
        if plan.backend == SPEECH_BACKEND:
            return validate_speech_plan(plan, check_original, lambda _plan: None)
        return "Unsupported diagnostic job"

    queue = JobQueue(validate)
    try:
        namespace = ProvisionalNamespace("video-games", "diagnostic")

        def run_scan(selected_formats: tuple[AudioFormat, ...]) -> JobSnapshot:
            return _wait(
                queue,
                submit_scan(
                    queue,
                    namespace=namespace,
                    root=folder,
                    check_original=check_original,
                    formats=selected_formats,
                ),
            )

        scan_snapshot = run_scan(formats)
        if scan_snapshot.state is not JobState.COMPLETED or not isinstance(
            scan_snapshot.result, ScanResult
        ):
            print(
                f"Scan did not complete: {scan_snapshot.state.value}: {scan_snapshot.detail}"
            )
            return 1
        scan = scan_snapshot.result
        key_failures = [
            (asset, failure)
            for asset, failure in (
                *scan.failures.items(),
                *scan.enumeration_failures.items(),
            )
            if failure.kind
            in {ScanFailureKind.KEY_REQUIRED, ScanFailureKind.KEY_INCORRECT}
        ]
        if key_failures:
            if not sys.stdin.isatty():
                print(
                    "An archive key is needed; run diagnose interactively to provide one."
                )
            else:
                from muteinous.plugins.video_games.formats.audio.pak import (
                    check_pak_key,
                )

                for _attempt in range(3):
                    try:
                        entered = getpass.getpass("Archive key (Enter to skip): ")
                    except EOFError, KeyboardInterrupt:
                        entered = ""
                    if not entered:
                        break
                    try:
                        candidate = ArchiveKey.parse(entered)
                    except ValueError:
                        print("That entry is not a valid archive key.")
                        continue
                    verified = False
                    archive_paths = dict.fromkeys(
                        str(asset).split("::", 1)[0] for asset, _failure in key_failures
                    )
                    for archive_path in archive_paths:
                        archive = folder / archive_path
                        try:
                            size = archive.stat().st_size
                            with archive.open("rb") as stream:
                                if check_pak_key(stream, size, candidate, formats):
                                    verified = True
                                    break
                        except OSError, ValueError:
                            continue
                    if not verified:
                        print(
                            "This key decrypted none of the archives; encryption may be unsupported or unverifiable."
                        )
                        continue
                    try:
                        save_archive_key(app_root, folder, candidate)
                    except ArchiveKeyError, OSError:
                        print("The verified archive key could not be saved.")
                    formats = audio_formats(
                        managed_decoder(decoder_store.resolve), limits, candidate
                    )
                    scan_snapshot = run_scan(formats)
                    if scan_snapshot.state is not JobState.COMPLETED or not isinstance(
                        scan_snapshot.result, ScanResult
                    ):
                        print(
                            f"Scan did not complete: {scan_snapshot.state.value}: {scan_snapshot.detail}"
                        )
                        return 1
                    scan = scan_snapshot.result
                    break
        print(f"Sounds: {len(scan.segments)}; complete: {scan.complete}")
        for asset, failure in scan.failures.items():
            print(f"Asset failure {asset}: {failure.kind.value}: {failure.detail}")
        for enumeration_asset, failure in scan.enumeration_failures.items():
            print(
                f"Enumeration failure {enumeration_asset}: {failure.kind.value}: {failure.detail}"
            )
        for asset, reason in scan.skipped.items():
            print(f"Skipped (not a failure) {asset}: {reason}")
        for segment in scan.segments:
            if segment.id in scan.resource_names:
                print(f"Sound {segment.id}: name={scan.resource_names[segment.id]}")
        code = 0
        speech: SpeechScanResult | None = None
        if not scan.segments:
            print("No sounds found; speech analysis skipped.")
        else:
            try:
                model_store = ModelStore(models_root)
                plan = plan_speech_analysis(model_store)
            except (ModelStoreError, OSError, StorageError) as error:
                print(f"speech analysis not run: {error}")
                code = 1
            else:
                hardware = detect_hardware()
                workers = resolve_workers(
                    performance, len(scan.segments), hardware.logical_cpu_count
                )
                for note in workers.notes:
                    print(f"Worker note: {note}")
                try:
                    job_id = submit_speech_analysis(
                        queue,
                        namespace=namespace,
                        scan=scan,
                        root=folder,
                        check_original=check_original,
                        plan=plan,
                        performance=performance,
                        limits=limits,
                        formats=formats,
                        logical_cpu_count=hardware.logical_cpu_count,
                        pipeline_factory=lambda pinned: build_speech_pipeline(
                            pinned,
                            model_store,
                            threads=pinned.threads or workers.threads_per_worker,
                        ),
                    )
                    result = _wait(queue, job_id)
                    if result.state is not JobState.COMPLETED or not isinstance(
                        result.result, SpeechScanResult
                    ):
                        print(f"Speech job {result.state.value}: {result.detail}")
                        code = 1
                    else:
                        speech = result.result
                except (ModelStoreError, OSError, StorageError, ValueError) as error:
                    print(f"speech analysis not run: {error}")
                    code = 1
        return scan, speech, code, formats
    finally:
        queue.close()


def main(argv: Sequence[str] | None = None) -> int:
    """Run diagnostics and return the documented command exit status."""
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="backslashreplace")
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    parser.add_argument("--app-root", type=Path)
    parser.add_argument("--models-root", type=Path)
    parser.add_argument("--tools-root", type=Path)
    parser.add_argument(
        "--previews",
        type=Path,
        metavar="DIR",
        help="write previews only to DIR; they contain original game audio",
    )
    args = parser.parse_args(argv)
    folder = args.folder.expanduser().resolve()
    if not folder.is_dir():
        print(f"Not an existing directory: {folder}")
        return 2
    destination = args.previews.expanduser() if args.previews is not None else None
    if destination is not None:
        message = check_preview_folder(destination, folder)
        if message is not None:
            print(message)
            return 2
    app_root = (args.app_root or default_app_root()).expanduser().resolve()
    models_root = (args.models_root or app_root).expanduser().resolve()
    tools_root = (args.tools_root or app_root).expanduser().resolve()
    if any(
        root == folder or folder in root.parents for root in (app_root, models_root)
    ):
        print("Refusing settings/model root inside the chosen folder.")
        return 2
    settings = _settings(app_root)
    if settings is None:
        return 2
    limits, configuration, performance, matcher = settings
    try:
        archive_key = load_archive_key(app_root, folder)
    except ArchiveKeyError, OSError:
        print(f"Refused settings file {app_root / 'archive-keys.json'}")
        return 2
    global_settings = configuration.global_settings
    print(f"App root: {app_root}")
    print(
        f"Censorship: preset={global_settings.preset_id}; regions={', '.join(sorted(global_settings.regions))}; audio={global_settings.audio_enabled}; text={global_settings.text_enabled}; custom entries={len(global_settings.custom_entries)}"
    )
    print(
        f"Performance: recommended workers={performance.recommended.workers}, threads={performance.recommended.threads_per_worker}; overrides workers={performance.worker_override}, threads={performance.threads_override}"
    )
    if performance.recommended.reason:
        print(f"Performance recommendation: {performance.recommended.reason}")
    print(f"Clip limit: {limits.max_speech_clip_seconds}")
    if configuration.content:
        print(
            "Per-content censorship settings cannot apply because this run has no durable content identity."
        )

    try:
        job_result = _run_jobs(
            folder, app_root, models_root, tools_root, limits, performance, archive_key
        )
        if isinstance(job_result, int):
            return job_result
        scan, speech, code, formats = job_result
        gc.collect()
        language = assess_language(scan)
        judge_available = True
        try:
            provider = ManagedJudgeProvider(
                ModelStore(models_root), phi4_mini_adapter()
            )
            provider.require_judge()
            identity = provider.identity
            print(
                f"Context judge: {identity.model_id}; revision={identity.model_revision}; "
                f"prompt={identity.prompt_id} {identity.prompt_version}; "
                f"low-confidence limit={identity.low_confidence_below:.2f}"
            )
        except (JudgeSetupBlocker, ModelStoreError, OSError, StorageError) as error:
            judge_available = False
            if isinstance(error, JudgeSetupBlocker):
                print(f"Context judge unavailable ({error.reason.value}): {error}")
            else:
                print(f"Context judge unavailable (store error): {error}")
        counts: Counter[str] = Counter()
        classified: tuple[ClassifiedOccurrence, ...] | None = None
        if speech is not None:
            judge_available, counts, classified = _print_assessment(
                scan, speech, matcher, provider if judge_available else None, language
            )
        elif scan.segments:
            print("No words were judged because speech analysis did not run.")
        if speech is not None and judge_available:
            print(
                "Judge summary: "
                f"censor={counts['censor']}; keep={counts['keep']}; "
                f"low confidence={counts['low confidence']}; "
                f"censored without the judge={counts['censored without the judge']}; "
                f"unresolved={counts['unresolved']}; "
                f"excluded by language={counts['excluded by language']}"
            )
        if not global_settings.audio_enabled:
            print(
                "Audio censorship is disabled; matches and judge answers are still shown and would lead to no audio edits."
            )
        service = report_filtering(
            scan,
            language=language,
            matcher=matcher,
            speech=speech,
            classified=classified,
            excluded_by_language=counts["excluded by language"],
        )
        if destination is not None:
            if service is None:
                if not scan.segments:
                    print("No previews were written because no sounds were found.")
                else:
                    print(
                        "No previews were written because edits are planned only when speech analysis ran and the context judge answered."
                    )
            else:
                with tempfile.TemporaryDirectory(
                    prefix="muteinous-preview-"
                ) as scratch:
                    if not write_previews(
                        service,
                        SourceOriginals(scan, folder, formats, Path(scratch)).open,
                        destination,
                    ):
                        code = 1
        if judge_available:
            print(
                "Filtering was not completed: nothing in the game is changed; no results or overrides are saved; plans and coverage describe this run only."
            )
        else:
            print(
                "Filtering was not completed: the context judge is not available and filtering requires it (D176). The scan, speech and word-match results above are not affected."
            )
            code = 1
        return code
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    sys.exit(main())
