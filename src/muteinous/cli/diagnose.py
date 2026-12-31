"""Run an installation review and print its diagnostic report."""

from __future__ import annotations

import argparse
import getpass
import sys
import tempfile
import time
from collections import Counter
from collections.abc import Callable, Sequence
from pathlib import Path

from muteinous.cli.choices import add_choice_arguments, choice_request
from muteinous.cli.filtering_report import (
    check_preview_folder,
    report_filtering,
    write_previews,
)
from muteinous.core.archive_key import ArchiveKey
from muteinous.core.filtering.judgment import (
    ClassifiedOccurrence,
    ModelDecision,
    Unconditional,
    Unresolved,
    speech_segment,
)
from muteinous.core.filtering.language import LanguageAssessment
from muteinous.core.filtering.matching import Matcher, speech_text
from muteinous.core.filtering.overrides import OverrideApplication
from muteinous.core.filtering.policy import eligible_occurrences
from muteinous.core.scan import ScanResult
from muteinous.core.speech.results import SpeechScanResult
from muteinous.infrastructure.platform.app_root import default_app_root
from muteinous.workflow.events import (
    ChoicesApplied,
    FilteringFinished,
    JobProgress,
    JudgeReady,
    JudgeUnavailable,
    Problem,
    ProblemKind,
    ScanFinished,
    SpeechFinished,
    WorkerNote,
)
from muteinous.workflow.service import (
    ScanFailed,
    SettingsRefused,
    WorkflowService,
    roots_are_safe,
)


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
        _eligible, excluded = eligible_occurrences(segment, language_outcome)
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


def _problem(problem: Problem) -> None:
    detail = problem.detail
    messages = {
        ProblemKind.DECODER_UNAVAILABLE: (
            f"Sounds needing the decoder will be reported as failures: {detail}"
        ),
        ProblemKind.RESULTS_UNAVAILABLE: (
            f"Saved results unavailable; running without saved results: {detail}"
        ),
        ProblemKind.KEY_NOT_SAVED: "The verified archive key could not be saved.",
        ProblemKind.SCAN_RESULTS_UNREADABLE: (
            f"Saved scan results unreadable; rescanning: {detail}"
        ),
        ProblemKind.SCAN_NOT_SAVED: f"Could not save scan results: {detail}",
        ProblemKind.SPEECH_NOT_RUN: f"speech analysis not run: {detail}",
        ProblemKind.SPEECH_JOB_FAILED: f"Speech job {detail}",
        ProblemKind.SPEECH_RESULTS_UNREADABLE: (
            f"Saved speech results unreadable; recomputing: {detail}"
        ),
        ProblemKind.SAVED_RESULTS_OUTDATED: (
            f"Saved results are out of date; scan again: {detail}"
        ),
        ProblemKind.SPEECH_NOT_SAVED: f"Could not save speech results: {detail}",
        ProblemKind.CHOICE_STORE_UNAVAILABLE: (
            "Saved-results store unavailable; no contextual choice was changed."
        ),
        ProblemKind.CHOICES_UNREADABLE: (
            f"Contextual choices unreadable; no choice was changed: {detail}"
        ),
        ProblemKind.RESET_ID_MISSING: (
            f"No contextual choice found for reset ID {detail}."
        ),
        ProblemKind.RESET_FAILED: f"No reset was made: {detail}",
        ProblemKind.FILTERING_UNREADABLE: (
            f"Saved filtering results unreadable; recomputing: {detail}"
        ),
        ProblemKind.FILTERING_NOT_SAVED: (
            f"Could not save filtering results: {detail}"
        ),
        ProblemKind.FILTERING_JOB_FAILED: (
            f"Filtering job failed or was cancelled: {detail}"
        ),
        ProblemKind.CHOICE_ID_MISSING: (
            f"No current model decision found for choice ID {detail}."
        ),
        ProblemKind.CHOICE_NOT_SAVED: (f"No censor/keep choice was saved: {detail}"),
        ProblemKind.CHOICE_NOT_EVALUATED: (
            f"Choice ID {detail} was not changed: speech or judge unavailable."
        ),
        ProblemKind.REVIEW_OUTDATED: (
            f"This review is out of date; review the results again: {detail}"
        ),
        ProblemKind.EDIT_BASIS_UNREADABLE: (
            f"Saved edit basis unreadable; replacing it: {detail}"
        ),
        ProblemKind.EDIT_BASIS_NOT_SAVED: f"Could not save edit basis: {detail}",
        ProblemKind.GAME_STAMP_UNAVAILABLE: (
            f"Game stamp unavailable; preparation will need a new scan: {detail}"
        ),
    }
    print(messages[problem.kind])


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
    if not roots_are_safe(folder, app_root, models_root):
        print("Refusing settings/model root inside the chosen folder.")
        return 2

    with WorkflowService(app_root, models_root, tools_root) as service:
        if choices.changes and not service.durable:
            print(
                "Contextual choices require saved-results support on this system. "
                + (service.saved_results_problem or "")
            )
            return 2
        if service.durable:
            print(f"Saved results: {app_root / 'results'}")
        else:
            print(
                "Results are not saved on this system. "
                + (service.saved_results_problem or "")
            )

        try:
            session = service.open(folder)
            global_settings = session.configuration.global_settings
            print(f"App root: {app_root}")
            print(
                f"Censorship: preset={global_settings.preset_id}; regions={', '.join(sorted(global_settings.regions))}; audio={global_settings.audio_enabled}; text={global_settings.text_enabled}; custom entries={len(global_settings.custom_entries)}"
            )
            performance = session.performance
            print(
                f"Performance: recommended workers={performance.recommended.workers}, threads={performance.recommended.threads_per_worker}; overrides workers={performance.worker_override}, threads={performance.threads_override}"
            )
            if performance.recommended.reason:
                print(f"Performance recommendation: {performance.recommended.reason}")
            print(f"Clip limit: {session.limits.max_speech_clip_seconds}")
            if session.content_id in session.configuration.content:
                config = session.matcher.config
                print(
                    f"Per-game settings: preset={config.preset_id}; regions={', '.join(sorted(config.region_ids))}; audio={config.audio_enabled}; text={config.text_enabled}"
                )

            printed: dict[
                str, tuple[str | None, float, tuple[object, object] | None]
            ] = {}

            def observer(event: object) -> None:
                if isinstance(event, Problem):
                    _problem(event)
                elif isinstance(event, JobProgress):
                    snapshot = event.snapshot
                    previous_stage, last_time, previous_counts = printed.get(
                        snapshot.job_id, (None, time.monotonic(), None)
                    )
                    stage = snapshot.progress.stage
                    if stage and stage != previous_stage:
                        print(f"Progress: {stage}", file=sys.stderr)
                        previous_stage = stage
                    counts = (
                        snapshot.progress.stage_count,
                        snapshot.progress.overall_count,
                    )
                    stage_count, overall_count = counts
                    now = time.monotonic()
                    if (
                        counts != previous_counts
                        and stage_count is not None
                        and overall_count is not None
                        and now - last_time >= 3
                    ):
                        print(
                            f"Progress counts: stage={stage_count.completed}; "
                            f"overall={overall_count.completed}/{overall_count.total}",
                            file=sys.stderr,
                        )
                        previous_counts = counts
                        last_time = now
                    printed[snapshot.job_id] = (
                        previous_stage,
                        last_time,
                        previous_counts,
                    )
                elif isinstance(event, ScanFinished):
                    scan = event.scan
                    print(
                        f"Sounds: {len(scan.segments)}; source read again; complete: {scan.complete}"
                    )
                    for asset, failure in scan.failures.items():
                        print(
                            f"Asset failure {asset}: {failure.kind.value}: {failure.detail}"
                        )
                    for asset_id, failure in scan.enumeration_failures.items():
                        print(
                            f"Enumeration failure {asset_id}: {failure.kind.value}: {failure.detail}"
                        )
                    for asset, reason in scan.skipped.items():
                        print(f"Skipped (not a failure) {asset}: {reason}")
                    for segment in scan.segments:
                        if segment.id in scan.resource_names:
                            print(
                                f"Sound {segment.id}: name={scan.resource_names[segment.id]}"
                            )
                    if not scan.segments:
                        print("No sounds found; speech analysis skipped.")
                elif isinstance(event, WorkerNote):
                    print(f"Worker note: {event.note}")
                elif isinstance(event, SpeechFinished):
                    print(
                        "Speech results: "
                        f"reused transcripts {event.reused}; newly recognized {event.recognized}; "
                        f"assessed without transcript {event.without_transcript}"
                    )
                elif isinstance(event, JudgeReady):
                    identity = event.identity
                    print(
                        f"Context judge: {identity.model_id}; revision={identity.model_revision}; "
                        f"prompt={identity.prompt_id} {identity.prompt_version}; "
                        f"low-confidence limit={identity.low_confidence_below:.2f}"
                    )
                elif isinstance(event, JudgeUnavailable):
                    if event.blocker is not None:
                        print(
                            f"Context judge unavailable ({event.blocker.reason.value}): {event.blocker}"
                        )
                    else:
                        print(
                            f"Context judge unavailable (store error): {event.detail}"
                        )
                elif isinstance(event, ChoicesApplied):
                    for inactive in event.application.inactive:
                        identifier = inactive.binding.input_sha256[:12]
                        print(
                            f"Choice {identifier} segment={inactive.binding.segment_id} "
                            f"entry={inactive.entry_id} {'censor' if inactive.censor else 'keep'} not applied; "
                            f"sound, transcript, or word settings differ; use --reset {identifier}."
                        )
                    for applied in event.application.occurrences:
                        if (
                            applied.override is not None
                            and applied.saved.input_sha256 is not None
                        ):
                            print(
                                f"Choice {applied.saved.input_sha256[:12]} "
                                f"{'censor' if applied.override.censor else 'keep'} applied."
                            )
                elif isinstance(event, FilteringFinished):
                    print(
                        "Filtering results: "
                        f"reused decisions {event.reused}; "
                        f"judged now {event.judged}; "
                        f"choices applied={event.applied}; not applied={event.not_applied}"
                    )

            def request_key(
                verify: Callable[[ArchiveKey], bool],
            ) -> ArchiveKey | None:
                if not sys.stdin.isatty():
                    print(
                        "An archive key is needed; run diagnose interactively to provide one."
                    )
                    return None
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
                    if not verify(candidate):
                        print(
                            "This key decrypted none of the archives; encryption may be unsupported or unverifiable."
                        )
                        continue
                    return candidate
                return None

            review = session.scan(
                observer=observer,
                request_key=request_key,
                choices=choices,
            )
        except ScanFailed as error:
            print(f"Scan did not complete: {error.state}: {error.detail}")
            return 1
        except SettingsRefused as error:
            for reason in error.reasons:
                print(f"Refused settings file {reason}")
            return 2
        except KeyboardInterrupt:
            return 130

        try:
            counts: Counter[str] = Counter()
            if review.speech is not None:
                counts = _print_assessment(
                    review.scan,
                    review.speech,
                    review.matcher,
                    review.language,
                    review.classified,
                    review.application,
                )
            elif review.scan.segments:
                print("No words were judged because speech analysis did not run.")
            if review.speech is not None and review.judge_available:
                print(
                    "Judge summary: "
                    f"censor={counts['censor']}; keep={counts['keep']}; "
                    f"low confidence={counts['low confidence']}; "
                    f"censored without the judge={counts['censored without the judge']}; "
                    f"unresolved={counts['unresolved']}; "
                    f"excluded by language={counts['excluded by language']}"
                )
            if not review.matcher.config.audio_enabled:
                print(
                    "Audio censorship is disabled; matches and judge answers are still shown and would lead to no audio edits."
                )
            report_filtering(review)
            if not review.choices_readable:
                print(
                    "Required edits: not compared because contextual choices were unavailable."
                )
            elif review.edit_report is not None:
                print(f"Required edits: {review.edit_report.message}")
                if review.edit_report.error is not None:
                    print(f"Could not save edit basis: {review.edit_report.error}")
            preview_failed = False
            if destination is not None:
                if review.preview is None:
                    if not review.scan.segments:
                        print("No previews were written because no sounds were found.")
                    else:
                        print(
                            "No previews were written because edits are planned only when speech analysis ran and the context judge answered."
                        )
                else:
                    with tempfile.TemporaryDirectory(
                        prefix="muteinous-preview-"
                    ) as scratch:
                        preview_failed = not write_previews(
                            review.preview,
                            session.originals(review, Path(scratch)),
                            destination,
                        )
            ordered_labels = (
                "scan results",
                "speech results",
                "judge decisions",
                "required-edit record",
                "contextual choices",
            )
            saved_items = [label for label in ordered_labels if label in review.saved]
            saved_message = (
                "Saved this run: " + ", ".join(saved_items) + "."
                if saved_items
                else "Nothing was saved this run."
            )
            if not review.judge_available:
                print(
                    "Filtering was not completed: the context judge is not available and filtering requires it (D176). "
                    f"{saved_message} The scan and speech output above are not affected."
                )
            elif review.filtering_failure is not None:
                print(
                    "Filtering was not completed because the filtering job failed; "
                    f"{saved_message}"
                )
            else:
                print(
                    "Filtering was not completed: game files are unchanged; "
                    f"{saved_message}"
                )
            return int(
                any(problem.failed for problem in review.problems)
                or not review.judge_available
                or preview_failed
            )
        except KeyboardInterrupt:
            return 130


if __name__ == "__main__":
    sys.exit(main())
