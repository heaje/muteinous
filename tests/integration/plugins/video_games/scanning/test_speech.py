from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path
from threading import Barrier, Event, Lock

import pytest

from muteinous.core.audio.pcm import PCMFormat
from muteinous.core.scan import ScanResult
from muteinous.core.speech.analysis import (
    SpeechAssessment,
    SpeechAssessmentKind,
    SpeechPipeline,
)
from muteinous.core.speech.results import SpeechScanResult, speech_coverage
from muteinous.core.speech.stages import (
    AnalysisCancelled,
    Cancelled,
    ClipAnalysisError,
    Identity,
    Recognition,
    Samples,
)
from muteinous.infrastructure.inference.pipeline import SpeechPlan
from muteinous.infrastructure.inference.wav2vec2 import PlacementError
from muteinous.infrastructure.jobs.queue import JobQueue, JobState
from muteinous.infrastructure.persistence.performance_settings import (
    PerformanceSettings,
    RecommendedSettings,
)
from muteinous.infrastructure.storage.scan_persistence import ProvisionalNamespace
from muteinous.models.segment import SegmentKey
from muteinous.models.source import SourceAssetId
from muteinous.models.speech import SpeechAnalysisResult, WordTiming
from muteinous.plugins.video_games.formats.audio.ast import AST_FORMAT
from muteinous.plugins.video_games.formats.audio.base import AudioFormat
from muteinous.plugins.video_games.formats.audio.wav import WAV_FORMAT
from muteinous.plugins.video_games.scanning.job import submit_scan
from muteinous.plugins.video_games.scanning.speech import (
    SPEECH_BACKEND,
    submit_speech_analysis,
    validate_speech_plan,
)
from tests.integration.plugins.video_games.scanning.test_scan import (
    FAKE_FORMAT,
    make_queue,
    originals,
    write_ast,
    write_wav,
)
from tests.integration.plugins.video_games.scanning.test_scan import (
    result as scan_result,
)

pytestmark = pytest.mark.portable
PERFORMANCE = PerformanceSettings(RecommendedSettings(1, 2, 1))


class FakeRecognizer:
    identity: Identity = {"recognizer": "fake"}
    max_clip_seconds = 1.0

    def __init__(
        self,
        mode: str = "recognize",
        entered: Event | None = None,
        release: Event | None = None,
    ):
        self.mode, self.entered, self.release = mode, entered, release
        self.calls = 0

    def recognize(self, samples: Samples, cancelled: Cancelled) -> Recognition:
        self.calls += 1
        if self.mode == "blocked":
            assert self.entered is not None and self.release is not None
            self.entered.set()
            assert self.release.wait(5)
            raise AnalysisCancelled("cancelled")
        if self.mode == "placement":
            raise PlacementError("provider placement failure")
        if self.mode == "clip" or (self.mode == "clip-once" and self.calls == 1):
            raise ClipAnalysisError("clip tool failure")
        return Recognition("hello", ("hello",))


class FakeAligner:
    identity: Identity = {"aligner": "fake"}
    max_clip_seconds = 1.0

    def __init__(self, fail_first: bool = False):
        self.fail_first = fail_first
        self.calls = 0

    def align(
        self, samples: Samples, words: tuple[str, ...], cancelled: Cancelled
    ) -> tuple[WordTiming, ...]:
        self.calls += 1
        if self.fail_first and self.calls == 1:
            raise ClipAnalysisError("clip alignment failure")
        duration = len(samples) / 16000
        return tuple(WordTiming(word, 0.0, duration) for word in words)


class Gate:
    identity: Identity = {"gate": "none"}

    def has_speech(self, samples: Samples) -> bool:
        return True


def _pipeline(
    recognizer: FakeRecognizer | None = None, aligner: FakeAligner | None = None
) -> SpeechPipeline:
    return SpeechPipeline.create(
        recognizer or FakeRecognizer(), aligner or FakeAligner(), Gate()
    )


@contextmanager
def _queue(
    models_available: Callable[[SpeechPlan], str | None] = lambda _plan: None,
) -> Iterator[JobQueue]:
    queue = JobQueue(
        lambda plan: (
            validate_speech_plan(plan, originals, models_available)
            if plan.backend == SPEECH_BACKEND
            else None
        ),
    )
    try:
        yield queue
    finally:
        queue.close()


@contextmanager
def _setup(
    root: Path,
    *,
    recognizer: FakeRecognizer | None = None,
    aligner: FakeAligner | None = None,
    models_available: Callable[[SpeechPlan], str | None] = lambda _plan: None,
    after_scan: Callable[[ScanResult], None] | None = None,
    formats: tuple[AudioFormat, ...] = (AST_FORMAT, FAKE_FORMAT),
    performance: PerformanceSettings = PERFORMANCE,
    on_factory: Callable[[SpeechPlan], None] | None = None,
) -> Iterator[
    tuple[JobQueue, ScanResult, str, SpeechPipeline, ProvisionalNamespace, SpeechPlan]
]:
    namespace = ProvisionalNamespace("video-games", "known-originals")
    with _queue(models_available) as queue:
        scan_job = submit_scan(
            queue,
            namespace=namespace,
            root=root,
            check_original=originals,
            formats=formats,
        )
        assert queue.drain(5)
        scan = queue.snapshot(scan_job).result
        assert isinstance(scan, ScanResult)
        if after_scan is not None:
            after_scan(scan)
        pipe = _pipeline(recognizer, aligner)
        plan = SpeechPlan("parakeet", None, (), None, pipe.signature)

        def factory(pinned: SpeechPlan) -> SpeechPipeline:
            if on_factory is not None:
                on_factory(pinned)
            return pipe

        speech_job = submit_speech_analysis(
            queue,
            namespace=namespace,
            scan=scan,
            root=root,
            check_original=originals,
            plan=plan,
            performance=performance,
            logical_cpu_count=8,
            pipeline_factory=factory,
            formats=formats,
            models_available=models_available,
        )
        yield queue, scan, speech_job, pipe, namespace, plan


def test_speech_success_and_stale_occurrence(tmp_path: Path) -> None:
    write_ast(tmp_path / "first.ast")
    write_ast(tmp_path / "second.ast", left=52)
    with _setup(tmp_path) as (queue, scan, job, _pipe, _namespace, _plan):
        assert queue.drain(5)
        snapshot = queue.snapshot(job)
        assert snapshot.state == JobState.COMPLETED
        result = snapshot.result
        assert isinstance(result, SpeechScanResult)
        assert set(result.assessments) == {segment.id for segment in scan.segments}
        assert set(result.source_fingerprints) == set(scan.fingerprints)
        for segment in scan.segments:
            analysis = result.analyses[segment.id]
            assert analysis.segment_key == SegmentKey(scan.content_id, segment.id)
            assert analysis.words[0].end == scan.audio[segment.id].duration

    stale_id: list[str] = []

    def update_after_scan(scan: ScanResult) -> None:
        target = next(
            segment for segment in scan.segments if segment.id.endswith("first.ast")
        )
        stale_id.append(target.id)
        write_ast(tmp_path / "first.ast", left=44)

    with _setup(tmp_path, after_scan=update_after_scan) as (
        queue,
        scan,
        job,
        _pipe,
        _namespace,
        _plan,
    ):
        assert queue.drain(5)
        result = queue.snapshot(job).result
        assert isinstance(result, SpeechScanResult)
        assert result.assessments[stale_id[0]].kind == SpeechAssessmentKind.STALE_SOURCE
        assert all(
            assessment.kind == SpeechAssessmentKind.SPEECH_RECOGNIZED
            for segment_id, assessment in result.assessments.items()
            if segment_id != stale_id[0]
        )


def test_wav_occurrence_flows_through_speech_job(tmp_path: Path) -> None:
    write_wav(tmp_path / "voice.wav", data=b"\x80\x81")
    with _setup(tmp_path, formats=(AST_FORMAT, FAKE_FORMAT, WAV_FORMAT)) as (
        queue,
        scan,
        job,
        _pipe,
        _namespace,
        _plan,
    ):
        assert queue.drain(5)
        result = queue.snapshot(job).result
        assert isinstance(result, SpeechScanResult)
        assert "wav:voice.wav" in result.assessments
        assert (
            result.assessments["wav:voice.wav"].kind
            == SpeechAssessmentKind.SPEECH_RECOGNIZED
        )
        assert (
            result.source_fingerprints[SourceAssetId("voice.wav")]
            == scan.fingerprints[SourceAssetId("voice.wav")]
        )


@pytest.mark.parametrize(
    ("mode", "state", "assessment"),
    [
        ("placement", JobState.FAILED, None),
        ("clip-once", JobState.COMPLETED, SpeechAssessmentKind.FAILED),
    ],
)
def test_provider_failures_are_clip_or_job_scoped(
    tmp_path: Path, mode: str, state: JobState, assessment: SpeechAssessmentKind | None
) -> None:
    write_ast(tmp_path / "first.ast")
    write_ast(tmp_path / "second.ast", left=52)
    recognizer = FakeRecognizer(mode)
    with _setup(tmp_path, recognizer=recognizer) as (queue, _scan, job, *_):
        assert queue.drain(5)
        snapshot = queue.snapshot(job)
        assert snapshot.state == state
        if assessment is not None:
            assert isinstance(snapshot.result, SpeechScanResult)
            assert list(snapshot.result.assessments.values())[0].kind == assessment
            assert (
                list(snapshot.result.assessments.values())[1].kind
                == SpeechAssessmentKind.SPEECH_RECOGNIZED
            )


def test_aligner_clip_failure_does_not_fail_speech_job(tmp_path: Path) -> None:
    write_ast(tmp_path / "first.ast")
    write_ast(tmp_path / "second.ast", left=52)
    with _setup(tmp_path, aligner=FakeAligner(fail_first=True)) as (
        queue,
        _scan,
        job,
        *_,
    ):
        assert queue.drain(5)
        snapshot = queue.snapshot(job)
        assert snapshot.state == JobState.COMPLETED
        assert isinstance(snapshot.result, SpeechScanResult)
        assessments = list(snapshot.result.assessments.values())
        assert assessments[0].kind == SpeechAssessmentKind.FAILED
        assert assessments[1].kind == SpeechAssessmentKind.SPEECH_RECOGNIZED


@pytest.mark.parametrize("workers", [1, 2, 4])
def test_workers_are_bounded_and_apply_outcomes_in_occurrence_order(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, workers: int
) -> None:
    for index in range(4):
        write_ast(tmp_path / f"clip-{index}.ast", left=40 + index)
    performance = PerformanceSettings(
        RecommendedSettings(1, 1, 1),
        worker_override=workers,
        threads_override=1,
    )
    observed: list[SpeechPlan] = []
    active = maximum_active = 0
    invocation_count = 0
    active_lock = Lock()
    gate = Barrier(workers)
    started: set[str] = set()
    started_lock = Lock()
    all_started = Event()
    reached_worker_limit = Event()
    order: list[str] = []

    def controlled_analysis(
        key: SegmentKey,
        _samples: Samples,
        _duration: float,
        _pipeline: SpeechPipeline,
        _cancelled: Cancelled,
    ) -> tuple[SpeechAssessment, SpeechAnalysisResult | None]:
        nonlocal active, maximum_active, invocation_count
        with active_lock:
            active += 1
            invocation_count += 1
            invocation = invocation_count
            maximum_active = max(maximum_active, active)
            if active == workers:
                reached_worker_limit.set()
        try:
            if invocation <= workers:
                gate.wait(timeout=5)
            with started_lock:
                started.add(key.segment_id)
                if len(started) == 4:
                    all_started.set()
            if workers > 1 and key.segment_id.endswith("clip-0.ast"):
                assert all_started.wait(5)
            with started_lock:
                order.append(key.segment_id)
            return SpeechAssessment(
                SpeechAssessmentKind.NOT_ASSESSED, key.segment_id
            ), None
        finally:
            with active_lock:
                active -= 1

    monkeypatch.setattr(
        "muteinous.plugins.video_games.scanning.speech.analyze_clip",
        controlled_analysis,
    )
    with _setup(
        tmp_path,
        performance=performance,
        on_factory=observed.append,
    ) as (queue, scan, job, pipe, *_):
        assert queue.drain(10)
        snapshot = queue.snapshot(job)
        assert snapshot.state == JobState.COMPLETED
        assert reached_worker_limit.is_set()
        assert isinstance(snapshot.result, SpeechScanResult)
        result = snapshot.result
        expected_order = [segment.id for segment in scan.segments]
        assert list(result.assessments) == expected_order
        assert [
            result.assessments[key].detail for key in expected_order
        ] == expected_order
        assert maximum_active == workers
        assert observed[0].workers == workers
        assert observed[0].threads == 1
        if workers > 1:
            assert snapshot.progress.stage is not None
            assert "exceeds the RAM-derived default cap" in snapshot.progress.stage
        assert snapshot.progress.overall_count is not None
        assert snapshot.progress.overall_count.completed == len(expected_order)
        assert snapshot.progress.overall_count.reliable
        assert result.signature == pipe.signature
        assert replace(observed[0], workers=1, threads=2).signature == result.signature
        if workers > 1:
            assert order[-1].endswith("clip-0.ast")


def test_cancellation_joins_all_in_flight_workers(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    write_ast(tmp_path / "first.ast")
    write_ast(tmp_path / "second.ast", left=52)
    performance = PerformanceSettings(
        RecommendedSettings(2, 1, 2),
        worker_override=2,
        threads_override=1,
    )
    both_started = Barrier(2)
    workers_entered = Event()
    release = Event()
    all_left = Event()
    active = 0
    active_lock = Lock()

    def blocked_analysis(
        _key: SegmentKey,
        _samples: Samples,
        _duration: float,
        _pipeline: SpeechPipeline,
        cancelled: Cancelled,
    ) -> tuple[SpeechAssessment, SpeechAnalysisResult | None]:
        nonlocal active
        with active_lock:
            active += 1
            if active == 2:
                workers_entered.set()
        both_started.wait(timeout=5)
        try:
            assert release.wait(5)
            if cancelled():
                raise AnalysisCancelled("cancelled")
            raise AssertionError("cancelled callbacks should stop analysis")
        finally:
            with active_lock:
                active -= 1
                if active == 0:
                    all_left.set()

    monkeypatch.setattr(
        "muteinous.plugins.video_games.scanning.speech.analyze_clip",
        blocked_analysis,
    )
    with _setup(tmp_path, performance=performance) as (queue, _scan, job, *_):
        try:
            assert workers_entered.wait(5)
            assert queue.cancel(job)
        finally:
            release.set()
        assert queue.drain(5)
        snapshot = queue.snapshot(job)
        assert snapshot.state == JobState.CANCELLED
        assert snapshot.result is None
        assert not snapshot.physical_running
        assert all_left.is_set()
        assert active == 0


def test_worker_failure_stops_and_joins_others_and_surfaces_original(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    write_ast(tmp_path / "first.ast")
    write_ast(tmp_path / "second.ast", left=52)
    performance = PerformanceSettings(
        RecommendedSettings(2, 1, 2),
        worker_override=2,
        threads_override=1,
    )
    both_started = Barrier(2)
    workers_entered = Event()
    second_blocked = Event()
    release_second = Event()
    error_raised = Event()
    second_left = Event()
    active = 0
    active_lock = Lock()

    def failing_analysis(
        key: SegmentKey,
        _samples: Samples,
        _duration: float,
        _pipeline: SpeechPipeline,
        cancelled: Cancelled,
    ) -> tuple[SpeechAssessment, SpeechAnalysisResult | None]:
        nonlocal active
        with active_lock:
            active += 1
            if active == 2:
                workers_entered.set()
        both_started.wait(timeout=5)
        try:
            if key.segment_id.endswith("first.ast"):
                error_raised.set()
                raise PlacementError("provider placement failure")
            second_blocked.set()
            assert release_second.wait(5)
            assert cancelled()
            raise AnalysisCancelled("stopped after peer failure")
        finally:
            with active_lock:
                active -= 1
                if active == 0:
                    second_left.set()

    monkeypatch.setattr(
        "muteinous.plugins.video_games.scanning.speech.analyze_clip",
        failing_analysis,
    )
    with _setup(tmp_path, performance=performance) as (queue, _scan, job, *_):
        try:
            assert workers_entered.wait(5)
            assert error_raised.wait(5)
            assert second_blocked.wait(5)
        finally:
            release_second.set()
        assert queue.drain(5)
        snapshot = queue.snapshot(job)
        assert snapshot.state == JobState.FAILED
        assert snapshot.result is None
        assert "PlacementError" in (snapshot.detail or "")
        assert second_left.is_set()
        assert active == 0


def test_unusable_thread_override_needs_attention_without_factory_call(
    tmp_path: Path,
) -> None:
    write_ast(tmp_path / "voice.ast")
    performance = PerformanceSettings(RecommendedSettings(1, 2, 1), threads_override=9)
    factory_calls: list[SpeechPlan] = []
    with _setup(
        tmp_path,
        performance=performance,
        on_factory=factory_calls.append,
    ) as (queue, _scan, job, *_):
        assert queue.drain(5)
        snapshot = queue.snapshot(job)
        assert snapshot.state == JobState.NEEDS_ATTENTION
        assert "9 threads per worker" in (snapshot.detail or "")
        assert factory_calls == []
        assert (
            validate_speech_plan(snapshot.plan, originals, lambda _plan: None)
            == snapshot.detail
        )


def test_cancellation_mid_clip_publishes_no_result(tmp_path: Path) -> None:
    write_ast(tmp_path / "voice.ast")
    entered, release = Event(), Event()
    recognizer = FakeRecognizer("blocked", entered, release)
    with _setup(tmp_path, recognizer=recognizer) as (queue, _scan, job, *_):
        try:
            assert entered.wait(5)
            assert queue.cancel(job)
        finally:
            release.set()
        assert queue.drain(5)
        snapshot = queue.snapshot(job)
        assert snapshot.state == JobState.CANCELLED
        assert snapshot.result is None
        assert not snapshot.physical_running


def test_validator_and_coverage_include_uninspected_assets(tmp_path: Path) -> None:
    write_ast(tmp_path / "voice.ast")
    (tmp_path / "unsupported.ast").write_bytes(b"STRM")
    with _setup(tmp_path, models_available=lambda _plan: "models unavailable") as (
        queue,
        scan,
        job,
        pipe,
        namespace,
        plan,
    ):
        # The queue validator rejects dispatch before the worker starts.
        assert queue.drain(5)
        assert queue.snapshot(job).state == JobState.NEEDS_ATTENTION
        assert (
            validate_speech_plan(
                queue.snapshot(job).plan, originals, lambda _plan: "models unavailable"
            )
            == "models unavailable"
        )
        empty_result = SpeechScanResult(
            scan.content_id, scan.source_id, pipe.signature, {}, {}, {}
        )
        counts = speech_coverage(scan, empty_result)
        assert counts["unsupported/uninspected"] == len(scan.failures) + len(
            scan.enumeration_failures
        )


def test_silent_clip_skips_recognizer(tmp_path: Path) -> None:
    (tmp_path / "silent.fake").write_bytes(bytes(16))
    recognizer = FakeRecognizer()
    with _setup(tmp_path, recognizer=recognizer) as (queue, _scan, job, _pipe, *_):
        assert queue.drain(5)
        result = queue.snapshot(job).result
        assert isinstance(result, SpeechScanResult)
        assert (
            next(iter(result.assessments.values())).kind == SpeechAssessmentKind.SILENT
        )
        assert recognizer.calls == 0


def test_over_limit_is_skipped_before_source_open(tmp_path: Path) -> None:
    write_ast(tmp_path / "long.ast")
    # Submission pins scan metadata; replace it with an otherwise valid large
    # duration so the worker must skip before opening/decoding the source.
    namespace = ProvisionalNamespace("video-games", "known-originals")
    with make_queue() as queue:
        scan = scan_result(
            queue,
            submit_scan(
                queue,
                namespace=namespace,
                root=tmp_path,
                check_original=originals,
                formats=(AST_FORMAT,),
            ),
        )
    segment_id = scan.segments[0].id
    audio = dict(scan.audio)
    audio[segment_id] = replace(
        audio[segment_id], pcm=PCMFormat(8000, 2, "s16", 16000, 3)
    )
    scan = replace(scan, audio=audio)
    recognizer = FakeRecognizer()
    # Analysis submit itself does not decode; a source replacement proves the
    # duration guard occurs before opening.
    (tmp_path / "long.ast").unlink()
    pipe = _pipeline(recognizer)
    plan = SpeechPlan("parakeet", None, (), None, pipe.signature)
    with _queue() as queue:
        job = submit_speech_analysis(
            queue,
            namespace=namespace,
            scan=scan,
            root=tmp_path,
            check_original=originals,
            plan=plan,
            performance=PERFORMANCE,
            pipeline_factory=lambda _plan: pipe,
            formats=(AST_FORMAT,),
        )
        assert queue.drain(5)
        result = queue.snapshot(job).result
        assert isinstance(result, SpeechScanResult)
        assert result.assessments[segment_id].kind == SpeechAssessmentKind.NOT_ASSESSED
        assert recognizer.calls == 0
