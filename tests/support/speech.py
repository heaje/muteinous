"""Shared speech-test fixtures and helpers."""

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from threading import Event
from typing import Any

from muteinous.core.audio.limits import DEFAULT_LIMITS, AudioLimits
from muteinous.core.scan import ScanResult
from muteinous.core.speech.analysis import SpeechPipeline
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
from muteinous.infrastructure.jobs.queue import JobQueue
from muteinous.infrastructure.persistence.performance_settings import (
    PerformanceSettings,
    RecommendedSettings,
)
from muteinous.infrastructure.storage.scan_persistence import ProvisionalNamespace
from muteinous.models.speech import WordTiming
from muteinous.plugins.video_games.formats.audio.ast import AST_FORMAT
from muteinous.plugins.video_games.formats.audio.base import AudioFormat
from muteinous.plugins.video_games.scanning.job import submit_scan
from muteinous.plugins.video_games.scanning.speech import (
    SPEECH_BACKEND,
    submit_speech_analysis,
    validate_speech_plan,
)
from tests.support.scanning import FAKE_FORMAT, originals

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


def speech_pipeline(
    recognizer: Recognizer | None = None, aligner: Aligner | None = None
) -> SpeechPipeline:
    return SpeechPipeline.create(
        recognizer or FakeRecognizer(), aligner or FakeAligner(), Gate()
    )


@contextmanager
def speech_queue(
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
def speech_setup(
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
    limits: AudioLimits = DEFAULT_LIMITS,
) -> Iterator[
    tuple[JobQueue, ScanResult, str, SpeechPipeline, ProvisionalNamespace, SpeechPlan]
]:
    namespace = ProvisionalNamespace("video-games", "known-originals")
    with speech_queue(models_available) as queue:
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
        pipe = speech_pipeline(recognizer, aligner)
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
            limits=limits,
            logical_cpu_count=8,
            pipeline_factory=factory,
            formats=formats,
            models_available=models_available,
            **submit_kwargs,
        )
        yield queue, scan, speech_job, pipe, namespace, plan
