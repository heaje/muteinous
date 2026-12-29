from pathlib import Path

from muteinous.core.scan import ScanResult
from muteinous.core.speech.analysis import SpeechAssessmentKind
from muteinous.core.speech.results import SpeechScanResult
from muteinous.infrastructure.inference.pipeline import SpeechPlan
from muteinous.infrastructure.persistence.performance_settings import (
    PerformanceSettings,
    RecommendedSettings,
)
from muteinous.infrastructure.storage.scan_persistence import ProvisionalNamespace
from muteinous.plugins.video_games.formats.audio.supported import audio_formats
from muteinous.plugins.video_games.scanning.job import submit_scan
from muteinous.plugins.video_games.scanning.speech import submit_speech_analysis
from tests.support.scanning import make_queue, originals
from tests.support.speech import FakeAligner, FakeRecognizer, speech_pipeline
from tests.support.upk import build_upk, synthetic_ogg


def test_upk_package_sound_is_scanned(tmp_path: Path) -> None:
    root = tmp_path / "install"
    root.mkdir()
    (root / "sounds.upk").write_bytes(build_upk(synthetic_ogg(), compression="zlib"))
    namespace = ProvisionalNamespace("video-games", "known-originals")
    formats = audio_formats()
    pipeline = speech_pipeline(FakeRecognizer(), FakeAligner())
    with make_queue() as queue:
        job = submit_scan(
            queue,
            namespace=namespace,
            root=root,
            check_original=originals,
            formats=formats,
        )
        assert queue.drain(10)
        result = queue.snapshot(job).result
        assert isinstance(result, ScanResult)
        rescan_job = submit_scan(
            queue,
            namespace=namespace,
            root=root,
            check_original=originals,
            formats=formats,
            previous=result,
        )
        assert queue.drain(10)
        rescan = queue.snapshot(rescan_job).result
        speech_job = submit_speech_analysis(
            queue,
            namespace=namespace,
            scan=result,
            root=root,
            check_original=originals,
            plan=SpeechPlan(engine="parakeet", models=(), signature=pipeline.signature),
            performance=PerformanceSettings(RecommendedSettings(1, 2, 1)),
            pipeline_factory=lambda _plan: pipeline,
            formats=formats,
        )
        assert queue.drain(10)
        speech = queue.snapshot(speech_job).result
    assert isinstance(result, ScanResult)
    assert isinstance(rescan, ScanResult)
    assert len(result.segments) == 1
    assert {segment.id for segment in result.segments} == {
        segment.id for segment in rescan.segments
    }
    assert isinstance(speech, SpeechScanResult)
    assert all(
        assessment.kind == SpeechAssessmentKind.SPEECH_RECOGNIZED
        for assessment in speech.assessments.values()
    )
