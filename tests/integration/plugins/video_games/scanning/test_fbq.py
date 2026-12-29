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
from tests.support.fbq import build_fbq
from tests.support.scanning import make_queue, originals, write_wav
from tests.support.speech import FakeAligner, FakeRecognizer, speech_pipeline
from tests.support.wwise import build_wem, stand_in_provider
from tests.support.wwise_banks import build_bank


def test_fbq_scan_rescan_and_speech_stable_identities(tmp_path: Path) -> None:
    root = tmp_path / "install"
    root.mkdir()
    wav = write_wav(tmp_path / "voice.wav", data=b"\0\0" * 1000)
    bank = build_bank([(17, build_wem(b"\x01\x00\x02\x00"))])
    (root / "audio.fbq").write_bytes(
        build_fbq(
            [
                ("stored.wav", wav, 1),
                ("compressed.wav", wav, 2),
                ("bank.bnk", bank, 1),
            ],
            version=3,
        )
    )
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
    expected = {
        "fbq:audio.fbq::stored.wav",
        "fbq:audio.fbq::compressed.wav",
        "fbq:audio.fbq::bank.bnk::17",
    }
    assert isinstance(scan, ScanResult)
    assert isinstance(repeated, ScanResult)
    assert {item.id for item in scan.segments} == expected
    assert {item.id for item in repeated.segments} == expected
    assert isinstance(speech, SpeechScanResult)
    assert all(
        item.kind == SpeechAssessmentKind.SPEECH_RECOGNIZED
        for item in speech.assessments.values()
    )
