from pathlib import Path
from types import SimpleNamespace
from typing import cast

from muteinous.core.scan import ScanResult
from muteinous.core.speech.analysis import SpeechAssessmentKind
from muteinous.core.speech.results import SpeechScanResult
from muteinous.infrastructure.inference.pipeline import SpeechPlan
from muteinous.infrastructure.jobs.queue import JobContext
from muteinous.infrastructure.persistence.performance_settings import (
    PerformanceSettings,
    RecommendedSettings,
)
from muteinous.infrastructure.storage.scan_persistence import ProvisionalNamespace
from muteinous.plugins.video_games.formats.audio.supported import audio_formats
from muteinous.plugins.video_games.scanning.inventory import enumerate_candidates
from muteinous.plugins.video_games.scanning.job import submit_scan
from muteinous.plugins.video_games.scanning.speech import submit_speech_analysis
from tests.support.opus_packets import aligned_file, clip, opus_packets
from tests.support.scanning import make_queue, originals
from tests.support.speech import FakeAligner, FakeRecognizer, speech_pipeline
from tests.support.wwise import stand_in_provider


def test_content_only_opus_does_not_override_suffix_claim(tmp_path: Path) -> None:
    data = clip(opus_packets())
    (tmp_path / "a.dat").write_bytes(data)
    (tmp_path / "b.fbq").write_bytes(data)
    context = cast(
        JobContext,
        SimpleNamespace(cancelled=False, report=lambda *_args, **_kwargs: None),
    )

    selected = enumerate_candidates(tmp_path, context, {}, kinds=audio_formats())

    assert {path.name: kind.id for path, kind in selected} == {
        "a.dat": "opus-packets",
        "b.fbq": "fbq",
    }


def test_headerless_opus_loose_file_scan_rescan_and_speech(tmp_path: Path) -> None:
    root = tmp_path / "install"
    root.mkdir()
    data = aligned_file(
        clip(opus_packets()), clip(opus_packets(channels=2)), gap=b"\x9a"
    )
    (root / "voice.dat").write_bytes(data)
    namespace = ProvisionalNamespace("video-games", "known-originals")
    formats = audio_formats(stand_in_provider())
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
        scan = queue.snapshot(job).result
        assert isinstance(scan, ScanResult)
        repeat_job = submit_scan(
            queue,
            namespace=namespace,
            root=root,
            check_original=originals,
            formats=formats,
            previous=scan,
        )
        assert queue.drain(10)
        repeated = queue.snapshot(repeat_job).result
        speech_job = submit_speech_analysis(
            queue,
            namespace=namespace,
            scan=scan,
            root=root,
            check_original=originals,
            plan=SpeechPlan(engine="parakeet", models=(), signature=pipeline.signature),
            performance=PerformanceSettings(RecommendedSettings(1, 2, 1)),
            pipeline_factory=lambda _plan: pipeline,
            formats=formats,
        )
        assert queue.drain(10)
        speech = queue.snapshot(speech_job).result
    assert isinstance(scan, ScanResult)
    assert isinstance(repeated, ScanResult)
    ids = {item.id for item in scan.segments}
    assert len(ids) == 2 and all("voice.dat" in item for item in ids)
    assert ids == {item.id for item in repeated.segments}
    assert isinstance(speech, SpeechScanResult)
    assert set(speech.assessments) == ids
    assert all(
        item.kind == SpeechAssessmentKind.SPEECH_RECOGNIZED
        for item in speech.assessments.values()
    )
