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
from tests.support.audio_banks import sead_bank
from tests.support.craf import build_craf
from tests.support.scanning import make_queue, originals
from tests.support.speech import FakeAligner, FakeRecognizer, speech_pipeline
from tests.support.wwise import stand_in_provider


def test_craf_scan_rescan_speech_and_encrypted_bank_refusal(tmp_path: Path) -> None:
    root = tmp_path / "install"
    root.mkdir()
    banks = [sead_bank(), sead_bank(flag=1), sead_bank(b"mabf")]
    archive, positions = build_craf(
        [(banks[0], True), (banks[1], False), (banks[2], False)], chunk_size=24
    )
    (root / "voice.data").write_bytes(archive)
    namespace = ProvisionalNamespace("video-games", "known-originals")
    formats = audio_formats(stand_in_provider())
    pipeline = speech_pipeline(FakeRecognizer(), FakeAligner())
    with make_queue() as queue:
        scan_job = submit_scan(
            queue,
            namespace=namespace,
            root=root,
            check_original=originals,
            formats=formats,
        )
        assert queue.drain(10)
        scan = queue.snapshot(scan_job).result
        assert isinstance(scan, ScanResult)
        rescan_job = submit_scan(
            queue,
            namespace=namespace,
            root=root,
            check_original=originals,
            formats=formats,
            previous=scan,
        )
        assert queue.drain(10)
        rescanned = queue.snapshot(rescan_job).result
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
    identities = {
        f"craf:voice.data::{position}::0/1" for position in (positions[0], positions[2])
    }
    assert {segment.id for segment in scan.segments} == identities
    encrypted_failure = next(
        failure
        for asset, failure in scan.failures.items()
        if str(asset).startswith(f"voice.data::{positions[1]}")
    )
    assert "encrypted SEAD" in encrypted_failure.detail
    assert isinstance(rescanned, ScanResult)
    assert {segment.id for segment in rescanned.segments} == identities
    assert isinstance(speech, SpeechScanResult)
    assert set(speech.assessments) == identities
    assert all(
        assessment.kind == SpeechAssessmentKind.SPEECH_RECOGNIZED
        for assessment in speech.assessments.values()
    )
