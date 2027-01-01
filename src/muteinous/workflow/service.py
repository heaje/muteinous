"""Application workflow ownership for installation reviews."""

from __future__ import annotations

import gc
import os
import threading
from collections.abc import Callable
from contextlib import AbstractContextManager
from dataclasses import dataclass, replace
from enum import StrEnum
from pathlib import Path
from typing import cast

from muteinous.core.archive_key import ArchiveKey
from muteinous.core.audio.limits import AudioLimits
from muteinous.core.filtering.coverage import FilteringCoverage, filtering_coverage
from muteinous.core.filtering.effective import resolve
from muteinous.core.filtering.judgment import (
    ClassifiedOccurrence,
    JudgeSetupBlocker,
    Unresolved,
    speech_segment,
)
from muteinous.core.filtering.language import (
    LanguageAssessment,
    assess_language,
)
from muteinous.core.filtering.matching import Matcher, Occurrence
from muteinous.core.filtering.overrides import (
    ContextualOverride,
    OverrideApplication,
    apply_overrides,
)
from muteinous.core.filtering.policy import eligible_occurrences, judge_inputs
from muteinous.core.filtering.reevaluation import (
    EditBasis,
    Recalculation,
    StaleReason,
    recalculate_filtering,
    stale_reasons,
)
from muteinous.core.filtering.results import (
    FilteringEvaluation,
    FilteringResult,
    filtering_signature,
)
from muteinous.core.filtering.settings import ConfigurationError
from muteinous.core.filtering.word_catalog import load_word_catalog
from muteinous.core.preview import OpenOriginal, PreviewService
from muteinous.core.scan import ScanResult
from muteinous.core.speech.results import SpeechScanResult, current_results
from muteinous.infrastructure.inference.context_judge import ManagedJudgeProvider
from muteinous.infrastructure.inference.models import ModelStore, ModelStoreError
from muteinous.infrastructure.inference.phi4_mini import phi4_mini_adapter
from muteinous.infrastructure.inference.pipeline import (
    build_speech_pipeline,
    plan_speech_analysis,
    speech_analysis_signature,
)
from muteinous.infrastructure.installation.errors import (
    InstallationError,
)
from muteinous.infrastructure.installation.installer import (
    FileState,
    InstallationStatus,
)
from muteinous.infrastructure.installation.originals import (
    OriginalUnavailable,
    OriginalView,
)
from muteinous.infrastructure.installation.plan import AddFile
from muteinous.infrastructure.installation.survey import (
    GameStamp,
    GameSurvey,
    deserialize_game_stamp,
    serialize_game_stamp,
    stamp_survey,
    survey_game,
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
from muteinous.infrastructure.platform.hardware import detect_hardware
from muteinous.infrastructure.storage._filesystem import StorageError
from muteinous.infrastructure.storage.scan_persistence import ProvisionalNamespace
from muteinous.infrastructure.tools import ToolUnavailable
from muteinous.infrastructure.tools.vgmstream import managed_decoder
from muteinous.infrastructure.tools.vgmstream_store import VgmstreamStore
from muteinous.models.source import AssetFingerprints, SourceAssetId
from muteinous.plugins.video_games.formats.audio.base import AudioFormat
from muteinous.plugins.video_games.formats.audio.iostore import check_iostore_key
from muteinous.plugins.video_games.formats.audio.pak import check_pak_key
from muteinous.plugins.video_games.formats.audio.supported import (
    READER_REVISION,
    audio_formats,
)
from muteinous.plugins.video_games.formats.containers.iostore import (
    MAGIC as IOSTORE_MAGIC,
)
from muteinous.plugins.video_games.formats.errors import ReadCancelled
from muteinous.plugins.video_games.originals import SourceOriginals
from muteinous.plugins.video_games.p3a_mods import ModProblem
from muteinous.plugins.video_games.scanning.changes import could_hold_speech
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
from muteinous.plugins.video_games.scanning.volumes import volume_provider
from muteinous.workflow.choices import (
    ChoiceRequest,
    load_and_reset,
    save_requested,
)
from muteinous.workflow.events import (
    ChoicesApplied,
    FilteringFinished,
    JobProgress,
    JudgeReady,
    JudgeUnavailable,
    Observer,
    Problem,
    ProblemKind,
    ScanFinished,
    SpeechFinished,
    WorkerNote,
)
from muteinous.workflow.filtering import reused_decision_count, run_filtering_job
from muteinous.workflow.persistence import (
    EditBasisReport,
    SavedResults,
    compute_edit_basis,
    record_edit_basis,
    saved_results_problem,
)
from muteinous.workflow.prepare import (
    BlockedLine,
    LineBlock,
    PreparedInstall,
    PrepareRefusal,
    PrepareScope,
    RefusalKind,
    review_basis,
    scope_of,
    vpk_problem_block,
    write_prepared,
)
from muteinous.workflow.prepare_p3a import mod_checker, p3a_parts
from muteinous.workflow.prepare_pak import pak_checker
from muteinous.workflow.prepare_sead import sead_checker
from muteinous.workflow.prepare_upk import upk_checker
from muteinous.workflow.prepare_vpk import (
    prepared_vpk_routes,
    vpk_checker,
)
from muteinous.workflow.prepare_wwise import WwiseOptions, wwise_checker
from muteinous.workflow.prepare_xwb import xwb_checker


def check_original(_provider: str, _source_id: str, root: Path) -> str | None:
    """Validate the selected original root for queued work."""
    return None if root.is_dir() else "Chosen folder is unavailable"


class WorkflowCancelled(Exception):
    """Raised after a requested cooperative cancellation has drained."""


class UnsafeRoot(Exception):
    """A settings or model root overlaps the scanned installation."""


class SettingsRefused(Exception):
    def __init__(self, reasons: tuple[str, ...]) -> None:
        self.reasons = reasons
        super().__init__("; ".join(reasons))


class ScanFailed(Exception):
    def __init__(self, state: object, detail: str) -> None:
        self.state = state
        self.detail = detail
        super().__init__(f"{state}: {detail}")


def roots_are_safe(folder: Path, app_root: Path, models_root: Path) -> bool:
    """Return whether settings and models are outside the selected folder."""
    return not any(
        root == folder or folder in root.parents for root in (app_root, models_root)
    )


def _wait(
    queue: JobQueue,
    job_id: str,
    observer: Observer,
    cancelled: Callable[[], bool],
) -> JobSnapshot:
    try:
        while not queue.drain(0.2):
            snapshot = queue.poll(job_id)
            if snapshot is not None:
                observer(JobProgress(snapshot, final=False))
            if cancelled():
                queue.cancel(job_id)
                queue.drain()
                raise WorkflowCancelled()
        if cancelled():
            raise WorkflowCancelled()
        snapshot = queue.snapshot(job_id)
        observer(JobProgress(snapshot, final=True))
        return snapshot
    except BaseException:
        if queue.snapshot(job_id).state in {JobState.QUEUED, JobState.RUNNING}:
            queue.cancel(job_id)
        queue.drain()
        raise


@dataclass(frozen=True, slots=True)
class _ScanAndSpeech:
    scan: ScanResult
    speech: SpeechScanResult | None
    formats: tuple[AudioFormat, ...]
    saved: tuple[str, ...]
    stamp: GameStamp | None


@dataclass(frozen=True, slots=True)
class Review:
    content_id: str
    scan: ScanResult
    speech: SpeechScanResult | None
    language: LanguageAssessment
    matcher: Matcher
    evaluation: FilteringEvaluation | None
    application: OverrideApplication | None
    classified: tuple[ClassifiedOccurrence, ...] | None
    model_classified: tuple[ClassifiedOccurrence, ...] | None
    excluded_by_language: int
    preview: PreviewService | None
    coverage: FilteringCoverage
    edit_report: EditBasisReport | None
    choices_readable: bool
    judge_available: bool | None
    filtering_failure: str | None
    saved: tuple[str, ...]
    problems: tuple[Problem, ...]
    from_saved: bool = False
    pending: tuple[Occurrence, ...] = ()
    stale: tuple[StaleReason, ...] | None = None
    stamp: GameStamp | None = None


class InstalledUnknown(StrEnum):
    RESULTS = "results"
    FILE_RECORD = "file_record"
    FOLDER_UNREADABLE = "folder_unreadable"
    SCAN_UNREADABLE = "scan_unreadable"
    MANAGED_FILES = "managed_files"


@dataclass(frozen=True)
class InstalledCheck:
    stale: tuple[StaleReason, ...] = ()
    changed: tuple[str, ...] = ()
    unknown: tuple[InstalledUnknown, ...] = ()

    @property
    def current(self) -> bool:
        return not (self.stale or self.changed or self.unknown)


class WorkflowService:
    """Own settings, persistence namespace and the queue for a workflow lifetime."""

    def __init__(
        self,
        app_root: Path,
        models_root: Path,
        tools_root: Path,
        *,
        wwise_options: WwiseOptions = WwiseOptions(),
    ) -> None:
        self.app_root = app_root
        self.models_root = models_root
        self.tools_root = tools_root
        self.wwise_options = wwise_options
        self.saved_results_problem = saved_results_problem(app_root)
        self.durable = self.saved_results_problem is None

        def validate(plan: JobPlan) -> str | None:
            from muteinous.workflow.filtering import FILTERING_BACKEND

            if plan.backend == SCAN_BACKEND:
                return validate_scan_plan(plan, check_original)
            if plan.backend == SPEECH_BACKEND:
                return validate_speech_plan(plan, check_original, lambda _plan: None)
            return (
                None
                if plan.backend == FILTERING_BACKEND
                else "Unsupported workflow job"
            )

        self.queue = JobQueue(validate)
        self._scan_lock = threading.Lock()
        self._latest_source_fingerprints: dict[str, AssetFingerprints] = {}
        self._closed = False

    def open(self, folder: Path) -> GameSession:
        folder = folder.expanduser().resolve()
        if not roots_are_safe(folder, self.app_root, self.models_root):
            raise UnsafeRoot()
        reasons: list[str] = []
        limits = configuration = performance = None
        try:
            limits = load_limits(self.app_root)
        except (LimitSettingsError, OSError, StorageError) as error:
            reasons.append(f"{self.app_root / 'limit-settings.json'}: {error}")
        try:
            configuration = load_configuration(self.app_root)
        except (CensorshipSettingsError, ValueError, OSError, StorageError) as error:
            reasons.append(f"{self.app_root / 'censorship-settings.json'}: {error}")
        try:
            performance = load_or_detect(self.app_root)
        except (PerformanceSettingsError, OSError, StorageError) as error:
            reasons.append(f"{self.app_root / 'performance-settings.json'}: {error}")
        try:
            archive_key = load_archive_key(self.app_root, folder)
        except ArchiveKeyError, OSError:
            reasons.append(str(self.app_root / "archive-keys.json"))
            archive_key = None
        if reasons:
            raise SettingsRefused(tuple(reasons))
        assert (
            limits is not None and configuration is not None and performance is not None
        )
        decoder_store = VgmstreamStore(self.tools_root)
        session_problems: list[Problem] = []
        try:
            decoder_store.resolve()
        except ToolUnavailable as error:
            session_problems.append(
                Problem(ProblemKind.DECODER_UNAVAILABLE, str(error))
            )
        formats = audio_formats(
            managed_decoder(decoder_store.resolve), limits, archive_key
        )
        saved: SavedResults | None = None
        if self.durable:
            try:
                saved = SavedResults(
                    self.app_root,
                    self.queue,
                    source_id=os.path.normcase(str(folder)),
                    root=folder,
                    check_original=check_original,
                    formats=formats,
                )
            except (StorageError, OSError) as error:
                session_problems.append(
                    Problem(ProblemKind.RESULTS_UNAVAILABLE, str(error))
                )
        namespace = (
            saved.namespace
            if saved is not None
            else ProvisionalNamespace("video-games", "diagnostic")
        )
        try:
            catalog = load_word_catalog()
        except (OSError, ValueError) as error:
            raise SettingsRefused(
                (f"{self.app_root / 'censorship-settings.json'}: {error}",)
            ) from error
        content_id = namespace.content_id
        try:
            effective = resolve(
                catalog.as_catalog(),
                configuration.global_settings,
                configuration.content.get(content_id),
            )
        except (ConfigurationError, ValueError) as error:
            raise SettingsRefused(
                (f"{self.app_root / 'censorship-settings.json'}: {error}",)
            ) from error
        return GameSession(
            self,
            folder,
            content_id,
            limits,
            configuration,
            performance,
            Matcher(catalog, effective),
            archive_key,
            formats,
            namespace,
            saved,
            tuple(session_problems),
        )

    def close(self) -> None:
        if not self._closed:
            self._closed = True
            self.queue.close()

    def __enter__(self) -> WorkflowService:
        return self

    def __exit__(self, *_args: object) -> None:
        self.close()


class GameSession:
    def __init__(
        self,
        service: WorkflowService,
        folder: Path,
        content_id: str,
        limits: AudioLimits,
        configuration: UserConfiguration,
        performance: PerformanceSettings,
        matcher: Matcher,
        archive_key: ArchiveKey | None,
        formats: tuple[AudioFormat, ...],
        namespace: ProvisionalNamespace,
        saved: SavedResults | None,
        problems: tuple[Problem, ...],
    ) -> None:
        self.service = service
        self.folder = folder
        self.content_id = content_id
        self.limits = limits
        self.configuration = configuration
        self.performance = performance
        self.matcher = matcher
        self.archive_key = archive_key
        self.formats = formats
        self.namespace = namespace
        self.saved = saved
        self.persistence = saved.persistence if saved is not None else None
        self.saved_configuration = saved.configuration if saved is not None else None
        self.problems = problems

    def _reload_settings(self) -> None:
        try:
            configuration = load_configuration(self.service.app_root)
        except (CensorshipSettingsError, ValueError, OSError, StorageError) as error:
            raise SettingsRefused(
                (f"{self.service.app_root / 'censorship-settings.json'}: {error}",)
            ) from error
        try:
            catalog = load_word_catalog()
        except (OSError, ValueError) as error:
            raise SettingsRefused(
                (f"{self.service.app_root / 'censorship-settings.json'}: {error}",)
            ) from error
        try:
            effective = resolve(
                catalog.as_catalog(),
                configuration.global_settings,
                configuration.content.get(self.content_id),
            )
        except (ConfigurationError, ValueError) as error:
            raise SettingsRefused(
                (f"{self.service.app_root / 'censorship-settings.json'}: {error}",)
            ) from error
        self.configuration = configuration
        self.matcher = Matcher(catalog, effective)

    def _load_saved(
        self, report: Callable[[Problem], None]
    ) -> tuple[ScanResult, SpeechScanResult | None, GameStamp | None] | None:
        persistence = self.persistence
        if persistence is None:
            return None
        try:
            loaded = persistence.load_stamped_scan(self.saved_configuration or "")
        except (StorageError, OSError) as error:
            report(Problem(ProblemKind.SCAN_RESULTS_UNREADABLE, str(error)))
            return None
        else:
            if loaded is None:
                return None
            scan, raw_stamp = loaded
            try:
                stamp = (
                    deserialize_game_stamp(raw_stamp) if raw_stamp is not None else None
                )
            except InstallationError as error:
                stamp = None
                report(Problem(ProblemKind.GAME_STAMP_UNAVAILABLE, str(error)))
        if scan.reader_revision != READER_REVISION:
            report(
                Problem(
                    ProblemKind.SAVED_RESULTS_OUTDATED,
                    f"scan reader revision {scan.reader_revision!r} differs from "
                    f"current {READER_REVISION!r}",
                )
            )
            return None
        try:
            stored = persistence.load_speech(
                speech_analysis_signature(), self.saved_configuration or ""
            )
        except (StorageError, OSError) as error:
            report(Problem(ProblemKind.SPEECH_RESULTS_UNREADABLE, str(error)))
            stored = None
        speech: SpeechScanResult | None = None
        if stored is not None:
            speech_scan, stored_speech = stored
            if speech_scan.reader_revision != READER_REVISION:
                report(
                    Problem(
                        ProblemKind.SAVED_RESULTS_OUTDATED,
                        f"speech scan reader revision {speech_scan.reader_revision!r} "
                        f"differs from current {READER_REVISION!r}",
                    )
                )
            else:
                speech = current_results(scan, stored_speech)
        return scan, speech, stamp

    def _build_review(
        self,
        scan: ScanResult,
        speech: SpeechScanResult | None,
        *,
        matcher: Matcher,
        evaluation: FilteringEvaluation | None,
        application: OverrideApplication | None,
        model_classified: tuple[ClassifiedOccurrence, ...] | None,
        choices_readable: bool,
        judge_available: bool | None,
        filtering_failure: str | None,
        saved: tuple[str, ...],
        problems: tuple[Problem, ...],
        from_saved: bool,
        edit_report: EditBasisReport | None,
        report: Callable[[Problem], None],
        compute_stale: bool = True,
        stamp: GameStamp | None = None,
    ) -> Review:
        language = assess_language(scan)
        classified = (
            application.classified if application is not None else model_classified
        )
        excluded_by_language = 0
        if speech is not None:
            for scanned in scan.segments:
                analysis = speech.analyses.get(scanned.id)
                if analysis is None:
                    continue
                segment = speech_segment(matcher, analysis)
                _eligible, excluded = eligible_occurrences(
                    segment, language.outcome(scanned.id)
                )
                excluded_by_language += len(excluded)
        preview = (
            PreviewService(
                scan, language, matcher, speech=speech, classified=classified
            )
            if speech is not None and classified is not None
            else None
        )
        coverage = filtering_coverage(
            scan,
            config=matcher.config,
            language=language,
            speech=speech,
            model=(model_classified if model_classified is not None else classified),
            effective=classified,
            audio_plans=(
                (
                    line.audio
                    for segment in scan.segments
                    if (line := preview.line(segment.id)).audio is not None
                    and line.speech is not None
                )
                if preview is not None
                else ()
            ),
        )
        stale: tuple[StaleReason, ...] | None = None
        if (
            compute_stale
            and choices_readable
            and preview is not None
            and speech is not None
            and self.persistence is not None
        ):
            try:
                recorded = self.persistence.load_edit_basis()
            except (StorageError, OSError) as error:
                report(Problem(ProblemKind.EDIT_BASIS_UNREADABLE, str(error)))
            else:
                if recorded is not None:
                    current = compute_edit_basis(
                        config=matcher.config,
                        language=language,
                        scan=scan,
                        speech=speech,
                        preview=preview,
                    )
                    stale = stale_reasons(recorded, current)
        pending = tuple(
            item.occurrence
            for item in (classified or ())
            if isinstance(item.outcome, Unresolved) and item.occurrence.match.contextual
        )
        return Review(
            scan.content_id or self.content_id,
            scan,
            speech,
            language,
            matcher,
            evaluation,
            application,
            classified,
            model_classified,
            excluded_by_language,
            preview,
            coverage,
            edit_report,
            choices_readable,
            judge_available,
            filtering_failure,
            saved,
            problems,
            from_saved,
            pending,
            stale,
            stamp,
        )

    def _scan_and_recognize(
        self,
        observer: Observer,
        cancelled: Callable[[], bool],
        request_key: Callable[[Callable[[ArchiveKey], bool]], ArchiveKey | None] | None,
        report: Callable[[Problem], None],
    ) -> _ScanAndSpeech:
        queue = self.service.queue
        saved_labels: list[str] = []
        formats = self.formats
        persistence = self.persistence
        expected_scan = None
        previous_scan = None
        scan_selection_available = persistence is not None
        try:
            before_survey = survey_game(self.folder)
        except OSError as error:
            before_survey = None
            report(Problem(ProblemKind.GAME_STAMP_UNAVAILABLE, str(error)))
        if persistence is not None:
            try:
                expected_scan = persistence.scan_selection()
            except (StorageError, OSError) as error:
                scan_selection_available = False
                report(Problem(ProblemKind.SCAN_NOT_SAVED, str(error)))
            try:
                previous_scan = persistence.load_scan(self.saved_configuration or "")
            except (StorageError, OSError) as error:
                report(Problem(ProblemKind.SCAN_RESULTS_UNREADABLE, str(error)))

        def submit_scan_job(
            selected_formats: tuple[AudioFormat, ...],
            previous: ScanResult | None,
        ) -> JobSnapshot:
            if cancelled():
                raise WorkflowCancelled()
            job_id = submit_scan(
                queue,
                namespace=self.namespace,
                root=self.folder,
                app_root=self.service.app_root,
                check_original=check_original,
                formats=selected_formats,
                previous=previous,
            )
            try:
                snapshot = _wait(queue, job_id, observer, cancelled)
            finally:
                snapshot = queue.snapshot(job_id)
                if snapshot.state not in {JobState.QUEUED, JobState.RUNNING}:
                    queue.discard(job_id)
            if snapshot.state is not JobState.COMPLETED or not isinstance(
                snapshot.result, ScanResult
            ):
                raise ScanFailed(snapshot.state.value, snapshot.detail or "")
            return snapshot

        scan_snapshot = submit_scan_job(formats, previous_scan)
        scan = cast(ScanResult, scan_snapshot.result)

        key_failures = [
            (asset, failure)
            for asset, failure in (
                *scan.failures.items(),
                *scan.enumeration_failures.items(),
            )
            if failure.kind.value in {"key_required", "key_incorrect"}
        ]
        if key_failures and request_key is not None:
            archive_paths = tuple(
                dict.fromkeys(str(asset).split("::", 1)[0] for asset, _ in key_failures)
            )
            original_view = OriginalView(self.folder, self.service.app_root)

            def verify(candidate: ArchiveKey) -> bool:
                for archive_path in archive_paths:
                    try:
                        archive = original_view.path(Path(archive_path))
                        with archive.open("rb") as stream:
                            size = archive.stat().st_size
                            magic = stream.read(16)
                            stream.seek(0)
                            if magic == IOSTORE_MAGIC:
                                fmt = next(
                                    (item for item in formats if item.id == "iostore"),
                                    None,
                                )
                                if fmt is not None and check_iostore_key(
                                    stream,
                                    size,
                                    candidate,
                                    volume_provider(
                                        self.folder,
                                        Path(archive_path),
                                        fmt,
                                        original_view,
                                    ),
                                ):
                                    return True
                            elif check_pak_key(stream, size, candidate, formats):
                                return True
                    except OSError, ValueError, OriginalUnavailable:
                        continue
                return False

            key = request_key(verify)
            if key is not None:
                try:
                    save_archive_key(self.service.app_root, self.folder, key)
                except (ArchiveKeyError, OSError) as error:
                    report(Problem(ProblemKind.KEY_NOT_SAVED, str(error)))
                self.archive_key = key
                formats = audio_formats(
                    managed_decoder(VgmstreamStore(self.service.tools_root).resolve),
                    self.limits,
                    key,
                )
                self.formats = formats
                scan_snapshot = submit_scan_job(formats, previous_scan)
                scan = cast(ScanResult, scan_snapshot.result)
        stamp: GameStamp | None = None
        try:
            after_survey = survey_game(self.folder)
            if before_survey is None:
                raise OSError("Could not take the pre-scan game survey")
            if before_survey.programs != after_survey.programs:
                raise OSError("Program files changed during the scan")
            sources = sorted(
                {str(asset).split("::", 1)[0] for asset in scan.fingerprints}
            )
            stamp = stamp_survey(self.folder, sources, after_survey)
            stamp = replace(
                stamp,
                files=(before_survey.files if not before_survey.unreadable else None),
            )
        except (InstallationError, OSError) as error:
            report(Problem(ProblemKind.GAME_STAMP_UNAVAILABLE, str(error)))
        if persistence is not None and scan_selection_available:
            try:
                persistence.publish_scan(
                    scan_snapshot,
                    self.saved_configuration or "",
                    expected=expected_scan,
                    is_current=self.folder.is_dir,
                    stamp=serialize_game_stamp(stamp) if stamp is not None else None,
                )
                saved_labels.append("scan results")
            except (StorageError, OSError) as error:
                report(Problem(ProblemKind.SCAN_NOT_SAVED, str(error)))
        observer(ScanFinished(scan))

        speech: SpeechScanResult | None = None
        if scan.segments:
            try:
                model_store = ModelStore(self.service.models_root)
                plan = plan_speech_analysis(model_store)
            except (ModelStoreError, OSError, StorageError) as error:
                report(Problem(ProblemKind.SPEECH_NOT_RUN, str(error)))
            else:
                hardware = detect_hardware()
                workers = resolve_workers(
                    self.performance, len(scan.segments), hardware.logical_cpu_count
                )
                for note in workers.notes:
                    observer(WorkerNote(note))
                expected_speech = None
                previous_speech = None
                selection_available = True
                try:
                    if persistence is not None:
                        expected_speech = persistence.speech_selection()
                except (StorageError, OSError) as error:
                    selection_available = False
                    report(Problem(ProblemKind.SPEECH_NOT_SAVED, str(error)))
                try:
                    if persistence is not None:
                        previous_speech = persistence.load_speech(
                            plan.signature, self.saved_configuration or ""
                        )
                except (StorageError, OSError) as error:
                    report(Problem(ProblemKind.SPEECH_RESULTS_UNREADABLE, str(error)))
                old_speech = previous_speech[1] if previous_speech is not None else None
                try:
                    if cancelled():
                        raise WorkflowCancelled()
                    job_id = submit_speech_analysis(
                        queue,
                        namespace=self.namespace,
                        scan=scan,
                        root=self.folder,
                        app_root=self.service.app_root,
                        check_original=check_original,
                        plan=plan,
                        performance=self.performance,
                        limits=self.limits,
                        formats=formats,
                        logical_cpu_count=hardware.logical_cpu_count,
                        pipeline_factory=lambda pinned: build_speech_pipeline(
                            pinned,
                            model_store,
                            threads=pinned.threads or workers.threads_per_worker,
                        ),
                        previous=previous_speech,
                    )
                    try:
                        result = _wait(queue, job_id, observer, cancelled)
                    finally:
                        snapshot = queue.snapshot(job_id)
                        if snapshot.state not in {JobState.QUEUED, JobState.RUNNING}:
                            queue.discard(job_id)
                except WorkflowCancelled:
                    raise
                except (ModelStoreError, OSError, StorageError, ValueError) as error:
                    report(Problem(ProblemKind.SPEECH_NOT_RUN, str(error)))
                else:
                    if result.state is not JobState.COMPLETED or not isinstance(
                        result.result, SpeechScanResult
                    ):
                        report(
                            Problem(
                                ProblemKind.SPEECH_JOB_FAILED,
                                f"{result.state.value}: {result.detail or ''}",
                            )
                        )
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
                        without_transcript = sum(
                            segment_id not in speech.analyses
                            for segment_id in speech.assessments
                        )
                        observer(
                            SpeechFinished(
                                reused,
                                len(speech.analyses) - reused,
                                without_transcript,
                            )
                        )
                        if persistence is not None and selection_available:
                            try:
                                persistence.publish_speech(
                                    result,
                                    scan,
                                    plan.signature,
                                    self.saved_configuration or "",
                                    expected=expected_speech,
                                    is_current=self.folder.is_dir,
                                )
                                saved_labels.append("speech results")
                            except (StorageError, OSError) as error:
                                report(
                                    Problem(ProblemKind.SPEECH_NOT_SAVED, str(error))
                                )
        return _ScanAndSpeech(scan, speech, formats, tuple(saved_labels), stamp)

    def scan(
        self,
        *,
        observer: Observer = lambda _e: None,
        cancelled: Callable[[], bool] = lambda: False,
        request_key: Callable[[Callable[[ArchiveKey], bool]], ArchiveKey | None]
        | None = None,
        choices: ChoiceRequest = ChoiceRequest((), (), ()),
    ) -> Review:
        with self.service._scan_lock:
            return self._scan_locked(
                observer=observer,
                cancelled=cancelled,
                request_key=request_key,
                choices=choices,
            )

    def _scan_locked(
        self,
        *,
        observer: Observer = lambda _e: None,
        cancelled: Callable[[], bool] = lambda: False,
        request_key: Callable[[Callable[[ArchiveKey], bool]], ArchiveKey | None]
        | None = None,
        choices: ChoiceRequest = ChoiceRequest((), (), ()),
    ) -> Review:
        problems: list[Problem] = []

        def report(problem: Problem) -> None:
            problems.append(problem)
            observer(problem)

        for problem in self.problems:
            report(problem)
        self._reload_settings()
        result = self._scan_and_recognize(observer, cancelled, request_key, report)
        scan = result.scan
        self.service._latest_source_fingerprints[scan.content_id or self.content_id] = (
            scan.fingerprints
        )
        speech = result.speech
        saved = list(result.saved)
        gc.collect()
        language = assess_language(scan)
        overrides: tuple[ContextualOverride, ...] = ()
        application: OverrideApplication | None = None
        choice_error = False
        choice_store_unavailable = (
            choices.changes and self.service.durable and self.persistence is None
        )
        choices_readable = True
        choices_saved = False
        if choice_store_unavailable:
            report(Problem(ProblemKind.CHOICE_STORE_UNAVAILABLE))
        elif self.service.durable and self.persistence is not None:
            try:
                overrides = load_overrides(self.service.app_root)
            except ContextualOverrideError as error:
                report(Problem(ProblemKind.CHOICES_UNREADABLE, str(error)))
                choice_error = True
                choices_readable = False
        if (
            not choice_error
            and not choice_store_unavailable
            and choices.reset
            and self.persistence is not None
        ):
            try:
                overrides, reset_saved = load_and_reset(
                    self.service.app_root,
                    scan.content_id or self.content_id,
                    choices,
                    report=report,
                )
                choices_saved |= reset_saved
            except ContextualOverrideError as error:
                report(Problem(ProblemKind.RESET_FAILED, str(error)))

        judge_available = True
        provider: ManagedJudgeProvider | None = None
        if cancelled():
            raise WorkflowCancelled()
        try:
            provider = ManagedJudgeProvider(
                ModelStore(self.service.models_root), phi4_mini_adapter()
            )
            provider.require_judge()
            observer(JudgeReady(provider.identity))
        except (JudgeSetupBlocker, ModelStoreError, OSError, StorageError) as error:
            judge_available = False
            blocker = error if isinstance(error, JudgeSetupBlocker) else None
            observer(JudgeUnavailable(blocker, str(error)))

        evaluation: FilteringEvaluation | None = None
        model_classified: tuple[ClassifiedOccurrence, ...] | None = None
        classified: tuple[ClassifiedOccurrence, ...] | None = None
        filtering_failure: str | None = None
        if speech is not None and judge_available and provider is not None:
            filtering = run_filtering_job(
                provider=provider,
                scan=scan,
                speech=speech,
                matcher=self.matcher,
                language=language,
                persistence=self.persistence,
                configuration=self.saved_configuration,
                is_current=self.folder.is_dir,
                queue=self.service.queue,
                wait=lambda job_id: _wait(
                    self.service.queue, job_id, observer, cancelled
                ),
                report=report,
            )
            if filtering.blocker is not None:
                judge_available = False
                observer(JudgeUnavailable(filtering.blocker, str(filtering.blocker)))
            elif filtering.evaluation is not None:
                evaluation = filtering.evaluation
                model_classified = evaluation.classification.occurrences
                if choices.censor or choices.keep:
                    if not choice_error and not choice_store_unavailable:
                        if self.persistence is None:
                            report(Problem(ProblemKind.CHOICE_STORE_UNAVAILABLE))
                        else:
                            try:
                                overrides, choice_saved = save_requested(
                                    self.service.app_root,
                                    evaluation,
                                    choices,
                                    overrides,
                                    report=report,
                                )
                                choices_saved |= choice_saved
                            except ContextualOverrideError as error:
                                report(
                                    Problem(ProblemKind.CHOICE_NOT_SAVED, str(error))
                                )
                classified = model_classified
                if not choice_error:
                    application = apply_overrides(evaluation, overrides)
                    classified = application.classified
                    observer(ChoicesApplied(application))
                observer(
                    FilteringFinished(
                        reused_decision_count(evaluation, filtering.judge_calls),
                        filtering.judge_calls,
                        sum(
                            item.override is not None
                            for item in application.occurrences
                        )
                        if application is not None
                        else 0,
                        len(application.inactive) if application is not None else 0,
                    )
                )
                for problem in filtering.problems:
                    if problem.kind is not ProblemKind.FILTERING_UNREADABLE:
                        report(problem)
                if self.persistence is not None and filtering.publication_error is None:
                    saved.append("judge decisions")
            else:
                filtering_failure = filtering.failure or "no job result was returned"
                for problem in filtering.problems:
                    if problem.kind is not ProblemKind.FILTERING_UNREADABLE:
                        report(problem)
                report(Problem(ProblemKind.FILTERING_JOB_FAILED, filtering_failure))
        elif choices.needs_evaluation:
            for problem in (
                Problem(ProblemKind.CHOICE_NOT_EVALUATED, identifier)
                for identifier in (*choices.censor, *choices.keep)
            ):
                report(problem)

        provisional = self._build_review(
            scan,
            speech,
            matcher=self.matcher,
            evaluation=evaluation,
            application=application,
            model_classified=model_classified,
            choices_readable=choices_readable,
            judge_available=judge_available,
            filtering_failure=filtering_failure,
            saved=(),
            problems=(),
            from_saved=False,
            edit_report=None,
            report=report,
            compute_stale=False,
            stamp=result.stamp,
        )
        edit_report: EditBasisReport | None = None
        if choice_error:
            pass
        elif (
            speech is not None
            and classified is not None
            and provisional.preview is not None
        ):
            if cancelled():
                raise WorkflowCancelled()
            edit_report = record_edit_basis(
                config=self.matcher.config,
                language=provisional.language,
                scan=scan,
                speech=speech,
                preview=provisional.preview,
                persistence=self.persistence,
                is_current=self.folder.is_dir,
            )
            if edit_report.warning is not None:
                report(Problem(ProblemKind.EDIT_BASIS_UNREADABLE, edit_report.warning))
            if edit_report.saved:
                saved.append("required-edit record")
            elif edit_report.error is not None:
                report(Problem(ProblemKind.EDIT_BASIS_NOT_SAVED, edit_report.error))
        if choices_saved:
            saved.append("contextual choices")
        return replace(
            provisional,
            edit_report=edit_report,
            saved=tuple(dict.fromkeys(saved)),
            problems=tuple(problems),
        )

    @staticmethod
    def _recalculate_review(
        scan: ScanResult,
        speech: SpeechScanResult | None,
        matcher: Matcher,
        overrides: tuple[ContextualOverride, ...],
        previous: FilteringResult | None,
    ) -> tuple[LanguageAssessment, Recalculation | None]:
        """Rebuild filtering from evidence, without judge inference or models."""
        language = assess_language(scan)
        if speech is None:
            return language, None
        segments, sources = judge_inputs(scan, speech, matcher, language)
        adapter = phi4_mini_adapter()
        recalculation = recalculate_filtering(
            adapter.identity,
            matcher.config,
            scan.content_id,
            segments,
            sources,
            previous=previous,
            overrides=overrides,
        )
        return language, recalculation

    def _review_locked(self, observer: Observer) -> Review | None:
        problems: list[Problem] = []

        def report(problem: Problem) -> None:
            problems.append(problem)
            observer(problem)

        for problem in self.problems:
            report(problem)
        saved = self._load_saved(report)
        if saved is None:
            return None
        scan, speech, stamp = saved
        self._reload_settings()
        choices_readable = True
        overrides: tuple[ContextualOverride, ...] = ()
        if self.service.durable:
            try:
                overrides = load_overrides(self.service.app_root)
            except ContextualOverrideError as error:
                report(Problem(ProblemKind.CHOICES_UNREADABLE, str(error)))
                choices_readable = False
        previous = None
        if self.persistence is not None:
            try:
                previous = self.persistence.load_filtering(
                    filtering_signature(
                        phi4_mini_adapter().identity, self.matcher.config
                    )
                )
            except (StorageError, OSError) as error:
                report(Problem(ProblemKind.FILTERING_UNREADABLE, str(error)))
        language, recalculation = self._recalculate_review(
            scan, speech, self.matcher, overrides, previous
        )
        evaluation = recalculation.evaluation if recalculation is not None else None
        application = (
            recalculation.applied
            if recalculation is not None and choices_readable
            else None
        )
        model_classified = (
            evaluation.classification.occurrences if evaluation is not None else None
        )
        return self._build_review(
            scan,
            speech,
            matcher=self.matcher,
            evaluation=evaluation,
            application=application,
            model_classified=model_classified,
            choices_readable=choices_readable,
            judge_available=None,
            filtering_failure=None,
            saved=(),
            problems=tuple(problems),
            from_saved=True,
            edit_report=None,
            report=report,
            stamp=stamp,
        )

    def review(self, *, observer: Observer = lambda _e: None) -> Review | None:
        """Recalculate a read-only view from saved evidence without inference."""
        with self.service._scan_lock:
            return self._review_locked(observer)

    def scope(
        self, review: Review, exclude: frozenset[str] = frozenset()
    ) -> PrepareScope | PrepareRefusal:
        """Return the reviewed preparation scope, including unreadable-folder cause."""
        with self.service._scan_lock:
            return self._scope_locked(review, exclude)

    def _scope_locked(
        self, review: Review, exclude: frozenset[str]
    ) -> PrepareScope | PrepareRefusal:
        survey = survey_game(self.folder)
        refusal = self._changes_refusal(review, survey)
        if refusal is not None:
            return refusal
        return scope_of(
            review,
            exclude,
            mod_check=mod_checker(self.folder, self.service.app_root),
            vpk_check=vpk_checker(self.folder, self.service.app_root),
            wwise_check=wwise_checker(
                self.folder,
                self.service.app_root,
                options=self.service.wwise_options,
                decoder=managed_decoder(
                    VgmstreamStore(self.service.tools_root).resolve
                ),
            ),
            xwb_check=xwb_checker(self.folder, self.service.app_root),
            sead_check=sead_checker(self.folder, self.service.app_root),
            upk_check=upk_checker(self.folder, self.service.app_root),
            pak_check=pak_checker(self.folder, self.service.app_root, self.archive_key),
        )

    def _changed_speech_files(
        self,
        scan: ScanResult,
        stamp: GameStamp | None,
        survey: GameSurvey,
        managed: set[str],
    ) -> set[str]:
        """Return changed speech-capable files shared by verify, plan and apply."""
        current_files = {item.path.casefold(): item for item in survey.files}
        has_file_record = stamp is not None and stamp.files is not None
        recorded_files = (
            {item.path.casefold(): item for item in stamp.files}
            if has_file_record and stamp is not None and stamp.files is not None
            else {}
        )
        stamped_sources = (
            {item.path.casefold(): item for item in stamp.sources}
            if stamp is not None
            else {}
        )
        source_paths = {
            item.path.casefold()
            for item in (stamp.sources if stamp is not None else ())
        }
        if scan.unused_chunks is not None:
            for values in scan.unused_chunks.values():
                source_paths.update(str(path).casefold() for path in values)
        unreadable = tuple(path.casefold() for path in survey.unreadable)

        def under_unreadable(path: str) -> bool:
            return any(
                parent == "."
                or path == parent
                or path.startswith(parent.rstrip("/") + "/")
                for parent in unreadable
            )

        changed: set[str] = set()
        for source in source_paths:
            if source in managed:
                continue
            old = recorded_files.get(source) or stamped_sources.get(source)
            now = current_files.get(source)
            if now is None:
                if not under_unreadable(source) and (
                    old is not None or not has_file_record
                ):
                    changed.add(old.path if old is not None else source)
            elif (old is None and has_file_record) or (
                old is not None
                and (old.size, old.modified_ns) != (now.size, now.modified_ns)
            ):
                changed.add(now.path)

        changed_non_source = (
            [
                now
                for key, now in current_files.items()
                if key not in source_paths
                and key not in managed
                and (
                    (old := recorded_files.get(key)) is None
                    or (old.size, old.modified_ns) != (now.size, now.modified_ns)
                )
            ]
            if has_file_record
            else []
        )
        if changed_non_source:
            siblings_by_folder: dict[str, set[str]] = {}
            for item in survey.files:
                parent = str(Path(item.path).parent).replace("\\", "/").casefold()
                if parent == ".":
                    parent = ""
                siblings_by_folder.setdefault(parent, set()).add(
                    Path(item.path).name.casefold()
                )
            for now in changed_non_source:
                relative = Path(now.path)
                parent = str(relative.parent).replace("\\", "/").casefold()
                if parent == ".":
                    parent = ""
                if could_hold_speech(
                    self.folder,
                    relative,
                    self.formats,
                    siblings_by_folder.get(parent, set()),
                ):
                    changed.add(now.path)
        return changed

    def _changes_refusal(
        self, review: Review, survey: GameSurvey
    ) -> PrepareRefusal | None:
        if survey.unreadable:
            return PrepareRefusal(
                RefusalKind.FOLDER_UNREADABLE, paths=survey.unreadable
            )
        if review.stamp is None or review.stamp.files is None:
            return PrepareRefusal(RefusalKind.NEEDS_RESCAN)
        try:
            managed = {
                path.casefold()
                for path in OriginalView(
                    self.folder, self.service.app_root
                ).managed_destinations
            }
        except OriginalUnavailable as error:
            return PrepareRefusal(RefusalKind.RESTORE_FIRST, detail=str(error))
        except (InstallationError, OSError) as error:
            return PrepareRefusal(RefusalKind.STORAGE_UNAVAILABLE, detail=str(error))
        changed = self._changed_speech_files(review.scan, review.stamp, survey, managed)
        if changed:
            return PrepareRefusal(
                RefusalKind.GAME_CHANGED,
                paths=tuple(sorted(changed, key=str.casefold)),
            )
        return None

    def installed_outdated(
        self, status: InstallationStatus, *, observer: Observer = lambda _e: None
    ) -> InstalledCheck:
        """Compare installed evidence and speech-relevant game files, without inference."""
        manifest = status.manifest
        if manifest is None:
            return InstalledCheck(unknown=(InstalledUnknown.RESULTS,))
        with self.service._scan_lock:
            review = self._review_locked(observer)
            stale: tuple[StaleReason, ...] = ()
            unknown: set[InstalledUnknown] = set()
            if review is None:
                unknown.add(InstalledUnknown.RESULTS)
                return InstalledCheck(unknown=tuple(sorted(unknown, key=str)))
            if review.stamp is None or review.stamp.files is None:
                unknown.add(InstalledUnknown.FILE_RECORD)
            if (
                review.speech is None
                or not review.choices_readable
                or review.preview is None
                or review.content_id != manifest.content_id
            ):
                unknown.add(InstalledUnknown.RESULTS)
            else:
                recorded = EditBasis(
                    manifest.content_id,
                    manifest.audio_settings,
                    manifest.language_rules,
                    manifest.language_outcome,
                    manifest.edit_outcome,
                    {
                        SourceAssetId(key): value
                        for key, value in manifest.sources.items()
                    },
                )
                current = review_basis(review, frozenset(manifest.scope.excluded))
                if isinstance(current, PrepareRefusal):
                    unknown.add(InstalledUnknown.RESULTS)
                else:
                    stale = stale_reasons(recorded, current)

            survey = survey_game(self.folder)
            if survey.unreadable:
                unknown.add(InstalledUnknown.FOLDER_UNREADABLE)
            if (
                len(review.scan.failures) + len(review.scan.enumeration_failures)
                > manifest.scope.unreadable_files
            ):
                unknown.add(InstalledUnknown.SCAN_UNREADABLE)
            if any(item.state is not FileState.INSTALLED for item in status.files):
                unknown.add(InstalledUnknown.MANAGED_FILES)

            changed = self._changed_speech_files(
                review.scan,
                review.stamp,
                survey,
                {item.destination.casefold() for item in manifest.files},
            )
            return InstalledCheck(
                stale,
                tuple(sorted(changed, key=str.casefold)),
                tuple(sorted(unknown, key=str)),
            )

    def compare_current(
        self,
        review: Review,
        excluded: frozenset[str],
        recorded: EditBasis,
    ) -> tuple[StaleReason, ...] | PrepareRefusal:
        """Compare a recorded scope basis with current settings and game evidence."""
        with self.service._scan_lock:
            return self._compare_current_locked(review, excluded, recorded)

    def _stamp_refusal(self, review: Review) -> PrepareRefusal | None:
        """Refuse unless the game still matches the review's scan-time stamp."""
        if review.stamp is None:
            return PrepareRefusal(RefusalKind.NEEDS_RESCAN)
        try:
            survey = survey_game(self.folder)
            refusal = self._changes_refusal(review, survey)
            if refusal is not None:
                return refusal
            current_stamp = stamp_survey(
                self.folder, [source.path for source in review.stamp.sources], survey
            )
        except (InstallationError, OSError) as error:
            return PrepareRefusal(RefusalKind.GAME_CHANGED, detail=str(error))
        if current_stamp != review.stamp:
            return PrepareRefusal(RefusalKind.GAME_CHANGED)
        return None

    def _compare_current_locked(
        self,
        review: Review,
        excluded: frozenset[str],
        recorded: EditBasis,
    ) -> tuple[StaleReason, ...] | PrepareRefusal:
        self._reload_settings()
        try:
            originals = OriginalView(self.folder, self.service.app_root)
            if originals.has_unrestored_installation:
                return PrepareRefusal(RefusalKind.RESTORE_FIRST)
        except OriginalUnavailable as error:
            return PrepareRefusal(RefusalKind.RESTORE_FIRST, detail=str(error))
        except (InstallationError, OSError) as error:
            return PrepareRefusal(RefusalKind.STORAGE_UNAVAILABLE, detail=str(error))

        stamp_refusal = self._stamp_refusal(review)
        if stamp_refusal is not None:
            return stamp_refusal

        source_id = review.scan.content_id or self.content_id
        if self.persistence is not None:
            try:
                newer = self.persistence.load_scan(self.saved_configuration or "")
            except (StorageError, OSError) as error:
                return PrepareRefusal(
                    RefusalKind.STORAGE_UNAVAILABLE, detail=str(error)
                )
            if newer is not None and newer.fingerprints != review.scan.fingerprints:
                return (StaleReason.SOURCE,)
        latest = self.service._latest_source_fingerprints.get(source_id)
        if latest is not None and latest != review.scan.fingerprints:
            return (StaleReason.SOURCE,)

        overrides: tuple[ContextualOverride, ...] = ()
        if self.service.durable:
            try:
                overrides = load_overrides(self.service.app_root)
            except ContextualOverrideError as error:
                return PrepareRefusal(RefusalKind.CHOICES_UNREADABLE, detail=str(error))
        if review.speech is None:
            return PrepareRefusal(RefusalKind.NO_SPEECH_RESULTS)

        previous: FilteringResult | None = None
        if self.persistence is not None:
            try:
                previous = self.persistence.load_filtering(
                    filtering_signature(
                        phi4_mini_adapter().identity, self.matcher.config
                    )
                )
            except (StorageError, OSError) as error:
                return PrepareRefusal(
                    RefusalKind.STORAGE_UNAVAILABLE, detail=str(error)
                )
        if previous is None and review.evaluation is not None:
            previous = review.evaluation.result

        language, recalculation = self._recalculate_review(
            review.scan, review.speech, self.matcher, overrides, previous
        )
        assert recalculation is not None
        preview = PreviewService(
            review.scan,
            language,
            self.matcher,
            speech=review.speech,
            classified=recalculation.applied.classified,
        )
        current = compute_edit_basis(
            config=self.matcher.config,
            language=language,
            scan=review.scan,
            speech=review.speech,
            preview=preview,
            excluded=excluded,
        )
        return stale_reasons(recorded, current)

    def prepare(
        self,
        review: Review,
        *,
        exclude: frozenset[str] = frozenset(),
        cancelled: Callable[[], bool] = lambda: False,
    ) -> PreparedInstall | PrepareRefusal:
        """Stage censored replacements for a reviewed scope, or refuse with a reason.

        Nothing is written until the scope, edit basis, audio settings, saved
        evidence and game stamp have all passed their checks. The returned
        PreparedInstall owns the staged files until it is closed.
        """
        with self.service._scan_lock:
            scope = self._scope_locked(review, exclude)
            if isinstance(scope, PrepareRefusal):
                return scope
            if scope.blocked:
                return PrepareRefusal(RefusalKind.LINES_BLOCKED, lines=scope.blocked)
            basis = review_basis(review, exclude)
            if isinstance(basis, PrepareRefusal):
                return basis
            compared = self._compare_current_locked(review, exclude, basis)
            if isinstance(compared, PrepareRefusal):
                return compared
            if compared:
                return PrepareRefusal(RefusalKind.STALE, stale=compared)
            if not scope.changing:
                return PrepareRefusal(RefusalKind.NOTHING_TO_CHANGE)
            try:
                return write_prepared(
                    review,
                    scope,
                    basis,
                    game=self.folder,
                    app_root=self.service.app_root,
                    cancelled=cancelled,
                    game_refusal=lambda: self._stamp_refusal(review),
                    mod_check=mod_checker(self.folder, self.service.app_root),
                    vpk_check=vpk_checker(self.folder, self.service.app_root),
                    wwise_check=wwise_checker(
                        self.folder,
                        self.service.app_root,
                        cancelled,
                        options=self.service.wwise_options,
                        decoder=managed_decoder(
                            VgmstreamStore(self.service.tools_root).resolve
                        ),
                    ),
                    xwb_check=xwb_checker(
                        self.folder, self.service.app_root, cancelled
                    ),
                    sead_check=sead_checker(
                        self.folder, self.service.app_root, cancelled
                    ),
                    upk_check=upk_checker(
                        self.folder, self.service.app_root, cancelled
                    ),
                    pak_check=pak_checker(
                        self.folder, self.service.app_root, self.archive_key, cancelled
                    ),
                    pak_archive_key=self.archive_key,
                )
            except ReadCancelled as error:
                raise WorkflowCancelled() from error

    def check_prepared(
        self, prepared: PreparedInstall
    ) -> tuple[StaleReason, ...] | PrepareRefusal:
        """Recheck a prepared install's evidence under the scan lock.

        Call this immediately before Installer.apply. An empty tuple means the
        prepared plan is still current.
        """
        with self.service._scan_lock:
            compared = self._compare_current_locked(
                prepared.review, prepared.excluded, prepared.plan.basis
            )
            if compared == ():
                p3a_lines: dict[str, tuple[str, str]] = {}
                p3a_destinations: dict[str, str] = {}
                for line in prepared.lines:
                    parts = p3a_parts(
                        line.segment_id,
                        prepared.review.scan.audio[line.segment_id].native_encoding,
                    )
                    if parts is not None:
                        p3a_lines[line.segment_id] = parts
                        p3a_destinations[line.segment_id] = line.destination
                if p3a_lines:
                    checked = mod_checker(self.folder, self.service.app_root)(p3a_lines)
                    for sid, parts in p3a_lines.items():
                        problem = checked.problems.get(sid)
                        if problem is not None:
                            reason = (
                                LineBlock.ARCHIVE_UNUSABLE
                                if problem is ModProblem.UNUSABLE
                                else LineBlock.MOD_CONFLICT
                            )
                            return PrepareRefusal(
                                RefusalKind.LINES_BLOCKED,
                                lines=(BlockedLine(sid, (reason,)),),
                            )
                        expected_destination = (
                            parts[0] if sid in checked.rewrites else checked.destination
                        )
                        if expected_destination is None or (
                            expected_destination != p3a_destinations[sid]
                        ):
                            return PrepareRefusal(RefusalKind.GAME_CHANGED)
                routes = prepared_vpk_routes(
                    [
                        (
                            line.segment_id,
                            prepared.review.scan.audio[line.segment_id].native_encoding,
                            line.destination,
                        )
                        for line in prepared.lines
                    ],
                    vpk_checker(self.folder, self.service.app_root),
                )
                for sid, (parts, route) in routes.items():
                    if route.problem is not None:
                        reason = vpk_problem_block(route.problem)
                        return PrepareRefusal(
                            RefusalKind.LINES_BLOCKED,
                            lines=(BlockedLine(sid, (reason,)),),
                        )
                    destination = route.destination or parts[0]
                    prepared_destination = next(
                        line.destination
                        for line in prepared.lines
                        if line.segment_id == sid
                    )
                    if destination != prepared_destination:
                        return PrepareRefusal(RefusalKind.GAME_CHANGED)
            if compared == () and any(
                isinstance(operation, AddFile) for operation in prepared.plan.operations
            ):
                scope = scope_of(
                    prepared.review,
                    prepared.excluded,
                    mod_check=mod_checker(self.folder, self.service.app_root),
                    vpk_check=vpk_checker(self.folder, self.service.app_root),
                    wwise_check=wwise_checker(
                        self.folder,
                        self.service.app_root,
                        options=self.service.wwise_options,
                        decoder=managed_decoder(
                            VgmstreamStore(self.service.tools_root).resolve
                        ),
                    ),
                    xwb_check=xwb_checker(self.folder, self.service.app_root),
                    sead_check=sead_checker(self.folder, self.service.app_root),
                    upk_check=upk_checker(self.folder, self.service.app_root),
                    pak_check=pak_checker(
                        self.folder, self.service.app_root, self.archive_key
                    ),
                )
                if isinstance(scope, PrepareRefusal):
                    return scope
                if scope.blocked:
                    return PrepareRefusal(
                        RefusalKind.LINES_BLOCKED, lines=scope.blocked
                    )
            return compared

    def judge(
        self,
        *,
        observer: Observer = lambda _e: None,
        cancelled: Callable[[], bool] = lambda: False,
    ) -> Review | None:
        """Run the context judge over previously saved scan and speech evidence."""
        with self.service._scan_lock:
            view = self._review_locked(observer)
            if view is None or view.speech is None:
                return view
            problems: list[Problem] = []

            def report(problem: Problem) -> None:
                problems.append(problem)
                observer(problem)

            if cancelled():
                raise WorkflowCancelled()
            adapter = phi4_mini_adapter()
            provider = ManagedJudgeProvider(
                ModelStore(self.service.models_root), adapter
            )
            try:
                provider.require_judge()
            except (JudgeSetupBlocker, ModelStoreError, OSError, StorageError) as error:
                blocker = error if isinstance(error, JudgeSetupBlocker) else None
                observer(JudgeUnavailable(blocker, str(error)))
                return replace(
                    view,
                    judge_available=False,
                    problems=tuple((*view.problems, *problems)),
                )
            observer(JudgeReady(provider.identity))
            filtering = run_filtering_job(
                provider=provider,
                scan=view.scan,
                speech=view.speech,
                matcher=view.matcher,
                language=view.language,
                persistence=self.persistence,
                configuration=self.saved_configuration,
                is_current=self.folder.is_dir,
                queue=self.service.queue,
                wait=lambda job_id: _wait(
                    self.service.queue, job_id, observer, cancelled
                ),
                report=report,
            )
            for problem in filtering.problems:
                if problem.kind is not ProblemKind.FILTERING_UNREADABLE:
                    report(problem)
            if filtering.blocker is not None or filtering.evaluation is None:
                if filtering.blocker is not None:
                    observer(
                        JudgeUnavailable(filtering.blocker, str(filtering.blocker))
                    )
                failure = (
                    filtering.failure or str(filtering.blocker)
                    if filtering.blocker is not None
                    else filtering.failure or "no job result was returned"
                )
                if filtering.blocker is None:
                    report(Problem(ProblemKind.FILTERING_JOB_FAILED, failure))
                return replace(
                    view,
                    judge_available=False if filtering.blocker is not None else True,
                    filtering_failure=failure,
                    problems=tuple((*view.problems, *problems)),
                )
            evaluation = filtering.evaluation
            application = None
            choices_readable = view.choices_readable
            if choices_readable:
                try:
                    overrides = load_overrides(self.service.app_root)
                except ContextualOverrideError as error:
                    report(Problem(ProblemKind.CHOICES_UNREADABLE, str(error)))
                    choices_readable = False
                else:
                    application = apply_overrides(evaluation, overrides)
                    observer(ChoicesApplied(application))
                    observer(
                        FilteringFinished(
                            reused_decision_count(evaluation, filtering.judge_calls),
                            filtering.judge_calls,
                            sum(
                                item.override is not None
                                for item in application.occurrences
                            ),
                            len(application.inactive),
                        )
                    )
            else:
                observer(
                    FilteringFinished(
                        reused_decision_count(evaluation, filtering.judge_calls),
                        filtering.judge_calls,
                        0,
                        0,
                    )
                )
            published = (
                self.persistence is not None and filtering.publication_error is None
            )
            return self._build_review(
                view.scan,
                view.speech,
                matcher=view.matcher,
                evaluation=evaluation,
                application=application,
                model_classified=evaluation.classification.occurrences,
                choices_readable=choices_readable,
                judge_available=True,
                filtering_failure=None,
                saved=("judge decisions",) if published else (),
                problems=tuple((*view.problems, *problems)),
                from_saved=True,
                edit_report=None,
                report=report,
                stamp=view.stamp,
            )

    def set_choices(
        self,
        review: Review,
        choices: ChoiceRequest,
        *,
        observer: Observer = lambda _e: None,
    ) -> Review:
        """Apply contextual choices to saved evaluations without inference."""
        with self.service._scan_lock:
            self._reload_settings()
            if self.matcher.config.fingerprint != review.matcher.config.fingerprint:
                problem = Problem(ProblemKind.REVIEW_OUTDATED, "settings changed")
                observer(problem)
                return replace(review, saved=(), problems=(problem,))
            latest_fingerprints = self.service._latest_source_fingerprints.get(
                review.scan.content_id or self.content_id
            )
            if (
                latest_fingerprints is not None
                and latest_fingerprints != review.scan.fingerprints
            ):
                problem = Problem(ProblemKind.REVIEW_OUTDATED, "game files changed")
                observer(problem)
                return replace(review, saved=(), problems=(problem,))
            if not self.service.durable or self.persistence is None:
                problem = Problem(ProblemKind.CHOICE_STORE_UNAVAILABLE)
                observer(problem)
                return replace(review, saved=(), problems=(problem,))
            problems: list[Problem] = []

            def report(problem: Problem) -> None:
                problems.append(problem)
                observer(problem)

            try:
                overrides = load_overrides(self.service.app_root)
            except ContextualOverrideError as error:
                problem = Problem(ProblemKind.CHOICES_UNREADABLE, str(error))
                observer(problem)
                return replace(
                    review,
                    choices_readable=False,
                    saved=(),
                    problems=(problem,),
                )
            changed = False
            try:
                if choices.reset:
                    overrides, reset_changed = load_and_reset(
                        self.service.app_root,
                        review.scan.content_id or self.content_id,
                        choices,
                        report=report,
                    )
                    changed |= reset_changed
                if choices.censor or choices.keep:
                    if review.evaluation is None:
                        for identifier in (*choices.censor, *choices.keep):
                            report(
                                Problem(ProblemKind.CHOICE_NOT_EVALUATED, identifier)
                            )
                    else:
                        overrides, choices_changed = save_requested(
                            self.service.app_root,
                            review.evaluation,
                            choices,
                            overrides,
                            report=report,
                        )
                        changed |= choices_changed
            except ContextualOverrideError as error:
                report(Problem(ProblemKind.CHOICE_NOT_SAVED, str(error)))
            application = (
                apply_overrides(review.evaluation, overrides)
                if review.evaluation is not None
                else None
            )
            rebuilt = self._build_review(
                review.scan,
                review.speech,
                matcher=review.matcher,
                evaluation=review.evaluation,
                application=application,
                model_classified=review.model_classified,
                choices_readable=review.choices_readable,
                judge_available=review.judge_available,
                filtering_failure=review.filtering_failure,
                saved=("contextual choices",) if changed else (),
                problems=tuple(problems),
                from_saved=review.from_saved,
                edit_report=None,
                report=report,
                stamp=review.stamp,
            )
            return rebuilt

    def originals(
        self, review: Review, scratch_root: Path
    ) -> AbstractContextManager[OpenOriginal]:
        return SourceOriginals(
            review.scan,
            self.folder,
            self.formats,
            scratch_root,
            self.service.app_root,
        ).shared()
