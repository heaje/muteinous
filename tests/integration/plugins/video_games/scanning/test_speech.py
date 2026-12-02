from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path
from threading import Event

import pytest

from muteinous.core.audio.pcm import PCMFormat
from muteinous.core.scan import ScanResult
from muteinous.core.speech.analysis import SpeechAssessmentKind, SpeechPipeline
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
from muteinous.infrastructure.sources.scheduled import source_verification_capacities
from muteinous.infrastructure.storage.scan_persistence import ProvisionalNamespace
from muteinous.models.segment import SegmentKey
from muteinous.models.source import SourceAssetId
from muteinous.models.speech import WordTiming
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
        source_verification_capacities({"cpu": 1, "speech": 1}),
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
        plan = SpeechPlan("parakeet", None, (), None, pipe.signature, ("cpu", "speech"))
        speech_job = submit_speech_analysis(
            queue,
            namespace=namespace,
            scan=scan,
            root=root,
            check_original=originals,
            plan=plan,
            pipeline_factory=lambda _plan: pipe,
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
    plan = SpeechPlan("parakeet", None, (), None, pipe.signature, ("cpu", "speech"))
    with _queue() as queue:
        job = submit_speech_analysis(
            queue,
            namespace=namespace,
            scan=scan,
            root=tmp_path,
            check_original=originals,
            plan=plan,
            pipeline_factory=lambda _plan: pipe,
            formats=(AST_FORMAT,),
        )
        assert queue.drain(5)
        result = queue.snapshot(job).result
        assert isinstance(result, SpeechScanResult)
        assert result.assessments[segment_id].kind == SpeechAssessmentKind.NOT_ASSESSED
        assert recognizer.calls == 0
