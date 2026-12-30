"""Run a non-persistent installation scan and speech diagnostic."""

from __future__ import annotations

import argparse
import gc
import getpass
import os
import sys
import tempfile
import time
from collections import Counter
from collections.abc import Sequence
from pathlib import Path
from typing import TypeAlias

from muteinous.cli.choices import (
    add_choice_arguments,
    apply_and_report,
    choice_request,
    load_and_reset,
    save_requested,
)
from muteinous.cli.filtering_job import (
    eligible_occurrences,
    reused_decision_count,
    run_filtering_job,
)
from muteinous.cli.filtering_report import (
    check_preview_folder,
    report_filtering,
    write_previews,
)
from muteinous.cli.saved_results import (
    SavedResults,
    record_edit_basis,
    supports_saved_results,
)
from muteinous.core.archive_key import ArchiveKey
from muteinous.core.audio.limits import AudioLimits
from muteinous.core.filtering.effective import resolve
from muteinous.core.filtering.judgment import (
    ClassifiedOccurrence,
    JudgeSetupBlocker,
    ModelDecision,
    Unconditional,
    Unresolved,
    speech_segment,
)
from muteinous.core.filtering.language import LanguageAssessment, assess_language
from muteinous.core.filtering.matching import Matcher, speech_text
from muteinous.core.filtering.overrides import (
    ContextualOverride,
    OverrideApplication,
)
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
from muteinous.infrastructure.persistence.contextual_overrides import (
    ContextualOverrideError,
    load_overrides,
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
from muteinous.infrastructure.storage.scan_persistence import (
    ProvisionalNamespace,
    ScanPersistence,
)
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
    language: LanguageAssessment,
    classified: tuple[ClassifiedOccurrence, ...] | None,
    application: OverrideApplication | None = None,
) -> Counter[str]:
    for segment_id, assessment in speech.assessments.items():
        if assessment.kind.value in {"failed", "stale-source"}:
            print(f"Assessment failure {segment_id}: {assessment.detail}")
    print(
        "Only English filtering is supported; unknown-language sounds were attempted with unverified coverage."
    )
    total = 0
    counts: Counter[str] = Counter()
    outcomes = {item.occurrence: item.outcome for item in (classified or ())}
    applications = {
        item.effective.occurrence: item
        for item in (application.occurrences if application else ())
    }
    for scan_segment in scan.segments:
        analysis = speech.analyses.get(scan_segment.id)
        if analysis is None:
            continue
        language_outcome = language.outcome(scan_segment.id)
        verdict = language_outcome.verdict.value
        text = speech_text(analysis)
        segment = speech_segment(matcher, analysis)
        eligible, excluded = eligible_occurrences(segment, language_outcome)
        for occurrence in segment.occurrences:
            match = occurrence.match
            timing = (
                "no word timing"
                if occurrence.start is None
                else f"{occurrence.start:g}-{occurrence.end:g}s"
            )
            words = text[match.target_start : match.target_end]
            categories = ", ".join(match.judge_categories) or "none"
            applied = applications.get(occurrence)
            outcome = (
                applied.effective.outcome
                if applied is not None
                else outcomes.get(occurrence)
            )
            choice_id = (
                applied.saved.input_sha256[:12]
                if applied is not None and applied.saved.input_sha256 is not None
                else None
            )
            judge_outcome = applied.original.outcome if applied is not None else outcome
            if occurrence in excluded:
                decision = "not judged (excluded by language)"
                counts["excluded by language"] += 1
            elif classified is not None and isinstance(outcome, ModelDecision):
                if not isinstance(judge_outcome, ModelDecision):
                    judge_outcome = outcome
                decision = _format_answer(judge_outcome)
                if applied is not None and applied.override is not None:
                    decision += (
                        f"; user choice={'censor' if outcome.censor else 'keep'}"
                    )
                    if (
                        applied.provenance is not None
                        and applied.provenance.value != "current"
                    ):
                        decision += (
                            "; judge answer from an earlier/unrecorded model or prompt"
                        )
                if outcome.low_confidence:
                    counts["low confidence"] += 1
                counts["censor" if judge_outcome.censor else "keep"] += 1
            elif classified is not None and isinstance(outcome, Unconditional):
                decision = _format_answer(outcome)
                counts["censored without the judge"] += 1
            elif classified is not None and isinstance(outcome, Unresolved):
                decision = _format_answer(outcome)
                counts["unresolved"] += 1
            else:
                decision = (
                    "needs context decision"
                    if match.contextual
                    else "no context decision needed"
                )
            print(
                f"Match {scan_segment.id} {timing}: {occurrence.entry_id}; {words!r}; {categories}; "
                f"{decision}{f'; choice={choice_id}' if choice_id is not None and (isinstance(judge_outcome, ModelDecision) or (applied is not None and applied.override is not None)) else ''}; language={verdict}"
            )
            total += 1
    print(f"Total word matches: {total}")
    print("Only speech is matched; no native text reader exists.")
    return counts


def _run_jobs(
    folder: Path,
    app_root: Path,
    models_root: Path,
    tools_root: Path,
    limits: AudioLimits,
    performance: PerformanceSettings,
    archive_key: ArchiveKey | None,
) -> (
    tuple[
        ScanResult,
        SpeechScanResult | None,
        int,
        tuple[AudioFormat, ...],
        bool,
        ScanPersistence | None,
        str | None,
    ]
    | int
):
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
        saved: SavedResults | None = None
        persistence: ScanPersistence | None = None
        saved_configuration: str | None = None
        durable = supports_saved_results(app_root)
        storage_failed = False
        if durable:
            try:
                saved = SavedResults(
                    app_root,
                    queue,
                    source_id=os.path.normcase(str(folder)),
                    root=folder,
                    check_original=check_original,
                    formats=formats,
                )
                persistence = saved.persistence
                saved_configuration = saved.configuration
            except (StorageError, OSError) as error:
                storage_failed = True
                print(
                    f"Saved results unavailable; running without saved results: {error}"
                )
        namespace = (
            saved.namespace
            if saved is not None
            else ProvisionalNamespace("video-games", "diagnostic")
        )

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
        print(
            f"Sounds: {len(scan.segments)}; source read again; complete: {scan.complete}"
        )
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
        code = int(storage_failed)
        speech: SpeechScanResult | None = None
        old_speech: SpeechScanResult | None = None
        speech_saved = False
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
                    expected_speech = (
                        persistence.speech_selection()
                        if persistence is not None
                        else None
                    )
                    previous_speech = None
                    if persistence is not None:
                        assert saved_configuration is not None
                        try:
                            previous_speech = persistence.load_speech(
                                plan.signature, saved_configuration
                            )
                        except (StorageError, OSError) as error:
                            print(
                                f"Saved speech results unreadable; recomputing: {error}"
                            )
                    old_speech = (
                        previous_speech[1] if previous_speech is not None else None
                    )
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
                        previous=previous_speech,
                    )
                    result = _wait(queue, job_id)
                    if result.state is not JobState.COMPLETED or not isinstance(
                        result.result, SpeechScanResult
                    ):
                        print(f"Speech job {result.state.value}: {result.detail}")
                        code = 1
                    else:
                        speech = result.result
                        reused = (
                            sum(
                                speech.analyses.get(segment_id)
                                is old_speech.analyses.get(segment_id)
                                for segment_id in speech.analyses
                            )
                            if old_speech is not None
                            else 0
                        )
                        recognized = len(speech.analyses) - reused
                        assessed_without_transcript = sum(
                            segment_id not in speech.analyses
                            for segment_id in speech.assessments
                        )
                        print(
                            "Speech results: "
                            f"reused transcripts {reused}; newly recognized {recognized}; "
                            f"assessed without transcript {assessed_without_transcript}"
                        )
                        if persistence is not None:
                            assert saved_configuration is not None
                            try:
                                persistence.publish_speech(
                                    result,
                                    scan,
                                    plan.signature,
                                    saved_configuration,
                                    expected=expected_speech,
                                    is_current=lambda: folder.is_dir(),
                                )
                                speech_saved = True
                            except (StorageError, OSError) as error:
                                print(f"Could not save speech results: {error}")
                                code = 1
                except (ModelStoreError, OSError, StorageError, ValueError) as error:
                    print(f"speech analysis not run: {error}")
                    code = 1
        return (
            scan,
            speech,
            code,
            formats,
            speech_saved,
            persistence,
            saved_configuration,
        )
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
    add_choice_arguments(parser)
    parser.add_argument(
        "--previews",
        type=Path,
        metavar="DIR",
        help="write previews only to DIR; they contain original game audio",
    )
    args = parser.parse_args(argv)
    choices = choice_request(args, parser)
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
    durable_supported = supports_saved_results(app_root)
    if choices.changes and not durable_supported:
        print("Contextual choices require saved-results support on this system.")
        return 2
    if durable_supported:
        print(f"Saved results: {app_root / 'results'}")
    else:
        print("Results are not saved on this system.")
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
        print("This command does not apply per-content censorship settings.")

    try:
        job_result = _run_jobs(
            folder, app_root, models_root, tools_root, limits, performance, archive_key
        )
        if isinstance(job_result, int):
            return job_result
        (
            scan,
            speech,
            code,
            formats,
            speech_saved,
            persistence,
            saved_configuration,
        ) = job_result
        gc.collect()
        language = assess_language(scan)
        choices_saved = False
        overrides: tuple[ContextualOverride, ...] = ()
        application: OverrideApplication | None = None
        choice_error = False
        choice_store_unavailable = (
            choices.changes and durable_supported and persistence is None
        )
        if choice_store_unavailable:
            print("Saved-results store unavailable; no contextual choice was changed.")
            code = 1
        elif durable_supported and persistence is not None:
            try:
                overrides = load_overrides(app_root)
            except ContextualOverrideError as error:
                print(f"Contextual choices unreadable; no choice was changed: {error}")
                code = 1
                choice_error = True
        if not choice_error and not choice_store_unavailable and choices.reset:
            if scan.content_id is None:
                print("No content ID is available; reset choices were not changed.")
                code = 1
            else:
                try:
                    overrides, reset_saved, reset_missing = load_and_reset(
                        app_root, scan.content_id, choices
                    )
                    choices_saved |= reset_saved
                    if reset_missing:
                        code = 1
                except ContextualOverrideError as error:
                    print(f"No reset was made: {error}")
                    code = 1
        judge_available = True
        provider: ManagedJudgeProvider | None = None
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
        model_classified: tuple[ClassifiedOccurrence, ...] | None = None
        filtering_saved = False
        edit_basis_saved = False
        filtering_failure: str | None = None
        if speech is not None and judge_available and provider is not None:
            filtering = run_filtering_job(
                provider=provider,
                scan=scan,
                speech=speech,
                matcher=matcher,
                language=language,
                persistence=persistence,
                configuration=saved_configuration,
                is_current=folder.is_dir,
            )
            if filtering.blocker is not None:
                blocker = filtering.blocker
                print(f"Context judge unavailable ({blocker.reason.value}): {blocker}")
                judge_available = False
                code = 1
            elif filtering.evaluation is not None:
                evaluation = filtering.evaluation
                model_classified = evaluation.classification.occurrences
                if choices.censor or choices.keep:
                    if choice_error:
                        pass
                    elif choice_store_unavailable:
                        pass
                    elif persistence is None:
                        print(
                            "Saved-results store unavailable; no contextual choice was changed."
                        )
                        code = 1
                    else:
                        try:
                            overrides, choice_saved, choice_missing = save_requested(
                                app_root, evaluation, choices, overrides
                            )
                            choices_saved |= choice_saved
                            if choice_missing:
                                code = 1
                        except ContextualOverrideError as error:
                            print(f"No censor/keep choice was saved: {error}")
                            code = 1
                classified = model_classified
                if not choice_error:
                    application = apply_and_report(evaluation, overrides)
                    classified = application.classified
                print(
                    "Filtering results: "
                    f"reused decisions {reused_decision_count(evaluation, filtering.judge_calls)}; "
                    f"judged now {filtering.judge_calls}; "
                    f"choices applied={sum(item.override is not None for item in application.occurrences) if application else 0}; "
                    f"not applied={len(application.inactive) if application else 0}"
                )
                if filtering.publication_error is not None:
                    print(
                        f"Could not save filtering results: {filtering.publication_error}"
                    )
                    code = 1
                elif persistence is not None:
                    filtering_saved = True
            else:
                filtering_failure = filtering.failure or "no job result was returned"
                print(f"Filtering job failed or was cancelled: {filtering_failure}")
                code = 1
        elif choices.needs_evaluation:
            for identifier in (*choices.censor, *choices.keep):
                print(
                    f"Choice ID {identifier} was not changed: speech or judge unavailable."
                )
            code = 1
        if speech is not None:
            counts = _print_assessment(
                scan, speech, matcher, language, classified, application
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
            model_classified=model_classified,
            excluded_by_language=counts["excluded by language"],
        )
        if choice_error:
            print(
                "Required edits: not compared because contextual choices were unavailable."
            )
        elif speech is not None and classified is not None and service is not None:
            edit_report = record_edit_basis(
                config=matcher.config,
                language=language,
                scan=scan,
                speech=speech,
                preview=service,
                persistence=persistence,
                is_current=folder.is_dir,
            )
            print(f"Required edits: {edit_report.message}")
            edit_basis_saved = edit_report.saved
            if edit_report.error is not None:
                print(f"Could not save edit basis: {edit_report.error}")
                code = 1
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
        saved_items = [
            label
            for label, is_saved in (
                ("speech results", speech_saved),
                ("judge decisions", filtering_saved),
                ("required-edit record", edit_basis_saved),
                ("contextual choices", choices_saved),
            )
            if is_saved
        ]
        saved_message = (
            "Saved this run: " + ", ".join(saved_items) + "."
            if saved_items
            else "Nothing was saved this run."
        )
        if not judge_available:
            print(
                "Filtering was not completed: the context judge is not available and filtering requires it (D176). "
                f"{saved_message} The scan and speech output above are not affected."
            )
            code = 1
        elif filtering_failure is not None:
            print(
                "Filtering was not completed because the filtering job failed; "
                f"{saved_message}"
            )
        else:
            print(
                "Filtering was not completed: game files are unchanged; "
                f"{saved_message}"
            )
        return code
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    sys.exit(main())
