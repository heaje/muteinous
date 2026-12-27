import os
import time
from collections.abc import Callable, Iterator
from concurrent.futures import Future, ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path
from threading import Barrier, Event, Lock
from typing import Any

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
    Aligner,
    AnalysisCancelled,
    Cancelled,
    ClipAnalysisError,
    Identity,
    Recognition,
    Recognizer,
    Samples,
)
from muteinous.infrastructure.inference.pipeline import SpeechPlan
from muteinous.infrastructure.inference.wav2vec2 import PlacementError
from muteinous.infrastructure.jobs.queue import JobQueue, JobState
from muteinous.infrastructure.persistence.performance_settings import (
    GIB,
    PerformanceSettings,
    RecommendedSettings,
    audio_in_flight_limit_seconds,
)
from muteinous.infrastructure.platform.hardware import HardwareInfo
from muteinous.infrastructure.storage.scan_persistence import ProvisionalNamespace
from muteinous.models.segment import SegmentKey
from muteinous.models.source import SourceAssetId
from muteinous.models.speech import SpeechAnalysisResult, WordTiming
from muteinous.plugins.video_games.formats.audio.ast import AST_FORMAT
from muteinous.plugins.video_games.formats.audio.base import AudioFormat, AudioReader
from muteinous.plugins.video_games.formats.audio.supported import audio_formats
from muteinous.plugins.video_games.formats.audio.wav import WAV_FORMAT
from muteinous.plugins.video_games.scanning import speech as speech_module
from muteinous.plugins.video_games.scanning.job import submit_scan
from muteinous.plugins.video_games.scanning.speech import (
    SPEECH_BACKEND,
    in_flight_duration_seconds,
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
from tests.support.wwise import build_wem, stand_in_provider
from tests.support.wwise_banks import build_bank
from tests.support.wwise_packages import build_package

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


class OrderedCompletion:
    def __init__(
        self,
        slow_samples: bytes | None = None,
        failure_samples: bytes | None = None,
    ) -> None:
        self.finished: list[str] = []
        self.finished_samples: list[bytes] = []
        self.lock = Lock()
        self.others_finished = Event()
        self.slow_name: str | None = None
        self.slow_samples = slow_samples
        self.failure_samples = failure_samples
        self.recognition_count = 0

    @staticmethod
    def clip_name(samples: Samples) -> str:
        return str(float(samples[0]))

    def complete(self, name: str, samples: Samples) -> None:
        with self.lock:
            self.finished.append(name)
            self.finished_samples.append(samples.tobytes())
            non_slow = sum(item != self.slow_samples for item in self.finished_samples)
            if non_slow == 3:
                self.others_finished.set()


class OrderedFakeRecognizer:
    identity: Identity = {"recognizer": "ordered-fake"}
    max_clip_seconds = 1.0

    def __init__(self, completion: OrderedCompletion, block_slow: bool) -> None:
        self.completion = completion
        self.block_slow = block_slow

    def recognize(self, samples: Samples, _cancelled: Cancelled) -> Recognition:
        name = self.completion.clip_name(samples)
        sample_bytes = samples.tobytes()
        with self.completion.lock:
            if self.completion.failure_samples is None:
                self.completion.recognition_count += 1
                if self.completion.recognition_count == 2:
                    self.completion.failure_samples = sample_bytes
            if self.completion.slow_samples is None:
                self.completion.slow_name = name
                self.completion.slow_samples = sample_bytes
            is_slow = sample_bytes == self.completion.slow_samples
            if is_slow:
                self.completion.slow_name = name
            is_failure = sample_bytes == self.completion.failure_samples
        if is_slow and self.block_slow:
            assert self.completion.others_finished.wait(5)
        if is_failure:
            self.completion.complete(name, samples)
            raise ClipAnalysisError("isolated clip failure")
        return Recognition("hello", ("hello",))


class OrderedFakeAligner:
    identity: Identity = {"aligner": "ordered-fake"}
    max_clip_seconds = 1.0

    def __init__(self, completion: OrderedCompletion) -> None:
        self.completion = completion

    def align(
        self, samples: Samples, words: tuple[str, ...], _cancelled: Cancelled
    ) -> tuple[WordTiming, ...]:
        duration = len(samples) / 16000
        self.completion.complete(self.completion.clip_name(samples), samples)
        return tuple(WordTiming(word, 0.0, duration) for word in words)


def _pipeline(
    recognizer: Recognizer | None = None, aligner: Aligner | None = None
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
    max_in_flight_seconds: float | None = 120,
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
        plan = SpeechPlan(engine="parakeet", models=(), signature=pipe.signature)

        def factory(pinned: SpeechPlan) -> SpeechPipeline:
            if on_factory is not None:
                on_factory(pinned)
            return pipe

        submit_kwargs: dict[str, Any] = {}
        if max_in_flight_seconds is not None:
            submit_kwargs["max_in_flight_seconds"] = max_in_flight_seconds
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
            **submit_kwargs,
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


def test_container_sound_range_change_after_proof_is_stale(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "voice.bnk"
    original = build_bank([(1, build_wem(b"\x01\x00\x02\x00"))])
    changed = build_bank([(1, build_wem(b"\x03\x00\x04\x00"))])
    path.write_bytes(original)
    formats = audio_formats(stand_in_provider())
    prove = speech_module._prove_container

    def prove_then_edit(*args: Any, **kwargs: Any) -> Any:
        proof = prove(*args, **kwargs)
        before = path.stat()
        path.write_bytes(changed)
        os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns))
        return proof

    monkeypatch.setattr(speech_module, "_prove_container", prove_then_edit)
    with _setup(tmp_path, formats=formats) as (queue, _scan, job, *_):
        assert queue.drain(5)
        snapshot = queue.snapshot(job)
        assert snapshot.state == JobState.COMPLETED
        result = snapshot.result
        assert isinstance(result, SpeechScanResult)
        assert (
            next(iter(result.assessments.values())).kind
            == SpeechAssessmentKind.STALE_SOURCE
        )


def test_container_block_boundary_change_after_proof_is_stale(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "voice.bnk"
    path.write_bytes(
        build_bank(
            [
                (1, build_wem(bytes(60_000))),
                (2, build_wem(bytes(12_000))),
            ]
        )
    )
    formats = audio_formats(stand_in_provider())
    prove = speech_module._prove_container

    def prove_then_edit(*args: Any, **kwargs: Any) -> Any:
        proof = prove(*args, **kwargs)
        sound = proof.sounds["2"]
        boundary = ((sound.offset // 65_536) + 1) * 65_536
        assert sound.offset < boundary - 1 < boundary < sound.offset + sound.size
        before = path.stat()
        data = bytearray(path.read_bytes())
        data[boundary - 1] ^= 0x01
        data[boundary] ^= 0x01
        path.write_bytes(data)
        os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns))
        return proof

    monkeypatch.setattr(speech_module, "_prove_container", prove_then_edit)
    with _setup(tmp_path, formats=formats) as (queue, _scan, job, *_):
        assert queue.drain(5)
        result = queue.snapshot(job).result
        assert isinstance(result, SpeechScanResult)
        assert (
            result.assessments[
                next(
                    segment.id
                    for segment in _scan.segments
                    if segment.id.endswith("::2")
                )
            ].kind
            == SpeechAssessmentKind.STALE_SOURCE
        )


def test_package_entries_sharing_range_are_each_assessed(
    tmp_path: Path,
) -> None:
    payload = build_wem(b"\x01\x00\x02\x00")
    package = bytearray(
        build_package(streams=((1, 0, payload), (2, 0, payload)), block_size=1)
    )
    language_row_size = 4 + 8 + len("English".encode("utf-16-le")) + 2
    streams_table = 28 + language_row_size + 4
    first_offset_field = streams_table + 4 + 12
    second_offset_field = streams_table + 4 + 20 + 12
    package[second_offset_field : second_offset_field + 4] = package[
        first_offset_field : first_offset_field + 4
    ]
    (tmp_path / "shared.pck").write_bytes(package)
    formats = audio_formats(stand_in_provider())

    with _setup(tmp_path, formats=formats) as (queue, scan, job, *_):
        assert queue.drain(5)
        result = queue.snapshot(job).result
        assert isinstance(result, SpeechScanResult)
        assert len(scan.segments) == 2
        for segment in scan.segments:
            assert (
                result.assessments[segment.id].kind
                == SpeechAssessmentKind.SPEECH_RECOGNIZED
            )
            assert segment.id in result.analyses


def test_changed_header_is_stale_before_blocks_are_decoded(
    tmp_path: Path,
) -> None:
    (tmp_path / "voice.fake").write_bytes(b"FAKEHEAD" + bytes(16000 - len(b"FAKEHEAD")))
    return_changed_header = False
    blocks_iterated = False

    class ChangedHeaderReader:
        def __init__(self, inner: AudioReader) -> None:
            self.inner = inner

        @property
        def info(self) -> PCMFormat:
            return replace(self.inner.info, frames=self.inner.info.frames + 8000)

        @property
        def loop(self) -> tuple[int, int] | None:
            return self.inner.loop

        @property
        def native_encoding(self) -> str:
            return self.inner.native_encoding

        def blocks(self) -> Iterator[bytes]:
            nonlocal blocks_iterated
            blocks_iterated = True
            yield from self.inner.blocks()

    def open_with_changed_header(*args: Any, **kwargs: Any) -> AudioReader:
        reader = FAKE_FORMAT.open(*args, **kwargs)
        return ChangedHeaderReader(reader) if return_changed_header else reader

    def change_header_after_scan(_scan: ScanResult) -> None:
        nonlocal return_changed_header
        return_changed_header = True

    changed_format = replace(FAKE_FORMAT, open=open_with_changed_header)
    with _setup(
        tmp_path, formats=(changed_format,), after_scan=change_header_after_scan
    ) as (
        queue,
        scan,
        job,
        *_,
    ):
        assert queue.drain(5)
        result = queue.snapshot(job).result
        assert isinstance(result, SpeechScanResult)
        segment_id = scan.segments[0].id
        assert result.assessments[segment_id].kind == SpeechAssessmentKind.STALE_SOURCE
        assert segment_id not in result.analyses
        assert not blocks_iterated


def test_submission_uses_detected_ram_for_duration_limit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "voice.fake").write_bytes(b"FAKEHEAD" + bytes(4000 - len(b"FAKEHEAD")))
    applied_limits: list[int] = []

    def observe_limit(memory_bytes: int | None) -> int:
        limit = audio_in_flight_limit_seconds(memory_bytes)
        applied_limits.append(limit)
        return limit

    monkeypatch.setattr(
        speech_module,
        "detect_hardware",
        lambda: HardwareInfo(8, 16 * GIB, 4),
    )
    monkeypatch.setattr(
        "muteinous.plugins.video_games.scanning.speech.audio_in_flight_limit_seconds",
        observe_limit,
    )
    with _setup(tmp_path, max_in_flight_seconds=None) as (queue, _scan, job, *_):
        assert applied_limits == [240]
        assert queue.drain(5)
        assert queue.snapshot(job).state == JobState.COMPLETED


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


def test_preparation_value_error_keeps_verified_source_fingerprint(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    write_ast(tmp_path / "voice.ast")
    monkeypatch.setattr(
        "muteinous.plugins.video_games.scanning.speech.prepare_analysis_audio",
        lambda _info, _blocks: (_ for _ in ()).throw(ValueError("invalid samples")),
    )
    with _setup(tmp_path) as (queue, scan, job, *_):
        assert queue.drain(5)
        result = queue.snapshot(job).result
        assert isinstance(result, SpeechScanResult)
        segment_id = scan.segments[0].id
        asset = next(iter(scan.dependencies[segment_id]))
        assert result.assessments[segment_id].kind == SpeechAssessmentKind.FAILED
        assert result.source_fingerprints[asset] == scan.fingerprints[asset]


def test_unexpected_analysis_cancelled_is_a_provider_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    write_ast(tmp_path / "voice.ast")

    def unexpectedly_cancelled(*_args: object) -> object:
        raise AnalysisCancelled("provider stopped unexpectedly")

    monkeypatch.setattr(
        "muteinous.plugins.video_games.scanning.speech.analyze_clip",
        unexpectedly_cancelled,
    )
    with _setup(tmp_path) as (queue, _scan, job, *_):
        assert queue.drain(5)
        snapshot = queue.snapshot(job)
        assert snapshot.state == JobState.FAILED
        assert "AnalysisCancelled: provider stopped unexpectedly" in (
            snapshot.detail or ""
        )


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
    other_clips_finished = Event()
    finished_others = 0
    reached_worker_limit = Event()
    order: list[str] = []

    def controlled_analysis(
        key: SegmentKey,
        _samples: Samples,
        _duration: float,
        _pipeline: SpeechPipeline,
        _cancelled: Cancelled,
    ) -> tuple[SpeechAssessment, SpeechAnalysisResult | None]:
        nonlocal active, maximum_active, invocation_count, finished_others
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
            if workers > 1 and key.segment_id.endswith("clip-0.ast"):
                assert other_clips_finished.wait(5)
            with active_lock:
                order.append(key.segment_id)
                if not key.segment_id.endswith("clip-0.ast"):
                    finished_others += 1
                    if finished_others == 3:
                        other_clips_finished.set()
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
        assert maximum_active <= workers
        assert observed[0].workers == workers
        assert observed[0].threads == 1
        if workers > 1:
            assert snapshot.progress.stage is not None
            assert "exceeds the RAM-derived default cap" in snapshot.progress.stage
        assert snapshot.progress.overall_count is not None
        assert snapshot.progress.overall_count.completed == len(expected_order)
        assert snapshot.progress.overall_count.reliable
        assert result.signature == pipe.signature
        if workers > 1:
            assert order[-1].endswith("clip-0.ast")


def test_audio_duration_limit_bounds_concurrency_and_completes_all_clips(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for index in range(4):
        (tmp_path / f"clip-{index}.fake").write_bytes(
            b"FAKEHEAD" + bytes(16000 - len(b"FAKEHEAD"))
        )
    performance = PerformanceSettings(
        RecommendedSettings(3, 1, 3), worker_override=3, threads_override=1
    )
    first_pair = Barrier(2)
    active_seconds = maximum_active_seconds = 0.0
    started = 0
    third_entered = Event()
    third_during_pair = Event()
    active_invocations: set[int] = set()
    completed: list[str] = []
    lock = Lock()

    def controlled_analysis(
        key: SegmentKey,
        _samples: Samples,
        duration: float,
        _pipeline: SpeechPipeline,
        _cancelled: Cancelled,
    ) -> tuple[SpeechAssessment, SpeechAnalysisResult | None]:
        nonlocal active_seconds, maximum_active_seconds, started
        with lock:
            started += 1
            invocation = started
            active_invocations.add(invocation)
            active_seconds += duration
            maximum_active_seconds = max(maximum_active_seconds, active_seconds)
            if invocation == 3:
                third_entered.set()
                if {1, 2} <= active_invocations:
                    third_during_pair.set()
        if invocation <= 2:
            first_pair.wait(timeout=5)
            third_entered.wait(0.5)
        try:
            with lock:
                completed.append(key.segment_id)
            return SpeechAssessment(SpeechAssessmentKind.NOT_ASSESSED), None
        finally:
            with lock:
                active_invocations.remove(invocation)
                active_seconds -= duration

    monkeypatch.setattr(
        "muteinous.plugins.video_games.scanning.speech.analyze_clip",
        controlled_analysis,
    )
    with _setup(tmp_path, performance=performance, max_in_flight_seconds=1.0) as (
        queue,
        scan,
        job,
        *_,
    ):
        # The fake format has 0.5-second clips; 1 second admits two together.
        assert queue.drain(10)
        result = queue.snapshot(job).result
        assert isinstance(result, SpeechScanResult)
        assert len(result.assessments) == len(scan.segments) == 4
        assert set(completed) == {segment.id for segment in scan.segments}
        assert maximum_active_seconds <= 1.0
        assert not third_during_pair.is_set()


def test_clip_longer_than_in_flight_limit_runs_alone_and_completes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "0-long.fake").write_bytes(
        b"FAKEHEAD" + bytes(16000 - len(b"FAKEHEAD"))
    )
    for index in range(1, 3):
        (tmp_path / f"{index}-short.fake").write_bytes(
            b"FAKEHEAD" + bytes(4000 - len(b"FAKEHEAD"))
        )
    performance = PerformanceSettings(
        RecommendedSettings(2, 1, 2), worker_override=2, threads_override=1
    )
    long_entered, release_long, short_entered, overlap = (
        Event(),
        Event(),
        Event(),
        Event(),
    )
    active_long = Event()

    def controlled_analysis(
        key: SegmentKey,
        _samples: Samples,
        _duration: float,
        _pipeline: SpeechPipeline,
        _cancelled: Cancelled,
    ) -> tuple[SpeechAssessment, SpeechAnalysisResult | None]:
        if key.segment_id.endswith("0-long.fake"):
            active_long.set()
            long_entered.set()
            assert release_long.wait(5)
            active_long.clear()
        else:
            short_entered.set()
            if active_long.is_set():
                overlap.set()
        return SpeechAssessment(SpeechAssessmentKind.NOT_ASSESSED, key.segment_id), None

    monkeypatch.setattr(
        "muteinous.plugins.video_games.scanning.speech.analyze_clip",
        controlled_analysis,
    )
    with _setup(tmp_path, performance=performance, max_in_flight_seconds=0.25) as (
        queue,
        scan,
        job,
        *_,
    ):
        try:
            assert long_entered.wait(5)
            assert not short_entered.wait(0.5)
        finally:
            release_long.set()
        assert queue.drain(10)
        result = queue.snapshot(job).result
        assert isinstance(result, SpeechScanResult)
        assert short_entered.is_set()
        assert not overlap.is_set()
        assert len(result.assessments) == len(scan.segments) == 3


def test_over_pipeline_limit_clip_counts_as_zero_toward_duration_budget(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(speech_module, "MAXIMUM_CLIP_SECONDS", 0.5)
    (tmp_path / "0-over-maximum.fake").write_bytes(
        b"FAKEHEAD" + bytes(48000 - len(b"FAKEHEAD"))
    )
    for index in range(1, 3):
        (tmp_path / f"{index}-short.fake").write_bytes(
            b"FAKEHEAD" + bytes(4000 - len(b"FAKEHEAD"))
        )
    performance = PerformanceSettings(
        RecommendedSettings(3, 1, 3), worker_override=3, threads_override=1
    )
    short_pair = Barrier(2)
    short_pair_entered = Event()
    short_started: list[str] = []
    lock = Lock()
    release_overmax = Event()

    class HoldOvermaxExecutor(ThreadPoolExecutor):
        def submit(
            self, fn: Callable[..., Any], /, *args: Any, **kwargs: Any
        ) -> Future[Any]:
            occurrence = args[0]
            assert isinstance(occurrence, dict)
            if str(occurrence["segment_id"]).endswith("0-over-maximum.fake"):
                return super().submit(self._run_held, fn, args, kwargs)
            return super().submit(fn, *args, **kwargs)

        @staticmethod
        def _run_held(
            fn: Callable[..., Any], args: tuple[Any, ...], kwargs: dict[str, Any]
        ) -> Any:
            assert release_overmax.wait(5)
            return fn(*args, **kwargs)

    monkeypatch.setattr(
        "muteinous.plugins.video_games.scanning.speech.ThreadPoolExecutor",
        HoldOvermaxExecutor,
    )

    def controlled_analysis(
        key: SegmentKey,
        _samples: Samples,
        _duration: float,
        _pipeline: SpeechPipeline,
        _cancelled: Cancelled,
    ) -> tuple[SpeechAssessment, SpeechAnalysisResult | None]:
        with lock:
            short_started.append(key.segment_id)
        if "short" in key.segment_id:
            short_pair.wait(timeout=5)
            short_pair_entered.set()
        return SpeechAssessment(SpeechAssessmentKind.NOT_ASSESSED), None

    monkeypatch.setattr(
        "muteinous.plugins.video_games.scanning.speech.analyze_clip",
        controlled_analysis,
    )
    with _setup(
        tmp_path,
        performance=performance,
        max_in_flight_seconds=1.0,
    ) as (queue, scan, job, *_):
        try:
            assert short_pair_entered.wait(5)
        finally:
            release_overmax.set()
        assert queue.drain(10)
        result = queue.snapshot(job).result
        assert isinstance(result, SpeechScanResult)
        assert len(result.assessments) == len(scan.segments) == 3
        assert set(short_started) == {
            segment.id for segment in scan.segments if "short" in segment.id
        }


def test_eligible_long_clip_counts_as_about_one_piece_in_flight() -> None:
    accounted = in_flight_duration_seconds(180, 60)

    assert accounted == pytest.approx(64)
    assert accounted < 180


def test_real_clip_analysis_is_equivalent_across_worker_counts(
    tmp_path: Path,
) -> None:
    write_ast(tmp_path / "clip-0.ast", left=-123)
    write_ast(tmp_path / "clip-1.ast", left=30000)
    write_ast(tmp_path / "clip-2.ast", left=10000)
    write_ast(tmp_path / "clip-3.ast", left=20000)
    results: list[SpeechScanResult] = []
    pinned_plans: list[SpeechPlan] = []
    completion_orders: list[list[str]] = []
    slow_names: list[str | None] = []
    slow_samples: bytes | None = None
    failure_samples: bytes | None = None
    namespace = ProvisionalNamespace("video-games", "known-originals")
    with _queue() as queue:
        scan_job = submit_scan(
            queue,
            namespace=namespace,
            root=tmp_path,
            check_original=originals,
        )
        assert queue.drain(5)
        scan = queue.snapshot(scan_job).result
        assert isinstance(scan, ScanResult)
        for workers, threads in ((1, 1), (4, 2)):
            completion = OrderedCompletion(slow_samples, failure_samples)
            performance = PerformanceSettings(
                RecommendedSettings(1, 2, 1),
                worker_override=workers,
                threads_override=threads,
            )
            pipe = _pipeline(
                OrderedFakeRecognizer(completion, block_slow=workers == 4),
                OrderedFakeAligner(completion),
            )
            plan = SpeechPlan(engine="parakeet", models=(), signature=pipe.signature)

            def factory(pinned: SpeechPlan) -> SpeechPipeline:
                pinned_plans.append(pinned)
                return pipe

            job = submit_speech_analysis(
                queue,
                namespace=namespace,
                scan=scan,
                root=tmp_path,
                check_original=originals,
                plan=plan,
                performance=performance,
                logical_cpu_count=8,
                max_in_flight_seconds=120,
                pipeline_factory=factory,
            )
            assert queue.drain(10)
            snapshot = queue.snapshot(job)
            assert snapshot.state == JobState.COMPLETED, snapshot.detail
            assert isinstance(snapshot.result, SpeechScanResult)
            results.append(snapshot.result)
            completion_orders.append(completion.finished)
            slow_names.append(completion.slow_name)
            slow_samples = completion.slow_samples
            failure_samples = completion.failure_samples

    assert results[0] == results[1]
    assert (
        sum(
            item.kind == SpeechAssessmentKind.FAILED
            for item in results[0].assessments.values()
        )
        == 1
    )
    assert pinned_plans[0].workers == 1
    assert pinned_plans[1].workers == 4
    assert pinned_plans[0].threads == 1
    assert pinned_plans[1].threads == 2
    assert pinned_plans[0].signature == pinned_plans[1].signature
    assert completion_orders[0] != completion_orders[1]
    assert slow_names[1] is not None
    assert completion_orders[1][-1] == slow_names[1]
    assert completion_orders[1][-1] == completion_orders[0][0]


def test_initial_progress_publishes_worker_resolution_before_completion(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    write_ast(tmp_path / "voice.ast")
    performance = PerformanceSettings(
        RecommendedSettings(1, 2, 1),
        worker_override=2,
        threads_override=1,
    )
    entered, release = Event(), Event()

    def blocked_analysis(
        key: SegmentKey,
        _samples: Samples,
        _duration: float,
        _pipeline: SpeechPipeline,
        _cancelled: Cancelled,
    ) -> tuple[SpeechAssessment, SpeechAnalysisResult | None]:
        entered.set()
        assert release.wait(5)
        return SpeechAssessment(SpeechAssessmentKind.NOT_ASSESSED, key.segment_id), None

    monkeypatch.setattr(
        "muteinous.plugins.video_games.scanning.speech.analyze_clip",
        blocked_analysis,
    )
    with _setup(tmp_path, performance=performance) as (queue, _scan, job, *_):
        try:
            assert entered.wait(5)
            progress = queue.snapshot(job).progress
            assert progress.stage is not None
            assert "Worker count reduced from 2 to 1" in progress.stage
            assert progress.overall_count is not None
            assert progress.overall_count.completed == 0
            assert progress.overall_count.total == 1
        finally:
            release.set()
        assert queue.drain(5)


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
            deadline = time.monotonic() + 5
            while not cancelled() and time.monotonic() < deadline:
                Event().wait(0.01)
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
        audio[segment_id], pcm=PCMFormat(8000, 2, "s16", 14_408_000, 3)
    )
    scan = replace(scan, audio=audio)
    recognizer = FakeRecognizer()
    # Analysis submit itself does not decode; a source replacement proves the
    # duration guard occurs before opening.
    (tmp_path / "long.ast").unlink()
    pipe = _pipeline(recognizer)
    plan = SpeechPlan(engine="parakeet", models=(), signature=pipe.signature)
    with _queue() as queue:
        job = submit_speech_analysis(
            queue,
            namespace=namespace,
            scan=scan,
            root=tmp_path,
            check_original=originals,
            plan=plan,
            performance=PERFORMANCE,
            max_in_flight_seconds=120,
            pipeline_factory=lambda _plan: pipe,
            formats=(AST_FORMAT,),
        )
        assert queue.drain(5)
        result = queue.snapshot(job).result
        assert isinstance(result, SpeechScanResult)
        assert result.assessments[segment_id].kind == SpeechAssessmentKind.NOT_ASSESSED
        assert recognizer.calls == 0
