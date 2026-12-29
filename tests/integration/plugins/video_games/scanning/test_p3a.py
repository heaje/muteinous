from pathlib import Path

from muteinous.core.scan import ScanFailureKind, ScanResult
from muteinous.core.speech.analysis import SpeechAssessmentKind
from muteinous.core.speech.results import SpeechScanResult
from muteinous.infrastructure.inference.pipeline import SpeechPlan
from muteinous.infrastructure.persistence.performance_settings import (
    PerformanceSettings,
    RecommendedSettings,
)
from muteinous.infrastructure.storage.scan_persistence import ProvisionalNamespace
from muteinous.models.source import SourceAssetId
from muteinous.plugins.video_games.formats.audio.supported import audio_formats
from muteinous.plugins.video_games.scanning.job import submit_scan
from muteinous.plugins.video_games.scanning.speech import submit_speech_analysis
from tests.support.p3a import build_p3a
from tests.support.scanning import make_queue, originals, write_wav
from tests.support.speech import FakeAligner, FakeRecognizer, speech_pipeline
from tests.support.wwise import build_wem, stand_in_provider
from tests.support.wwise_banks import build_bank


def test_p3a_scan_rescan_and_speech_compressed_entries(tmp_path: Path) -> None:
    root = tmp_path / "install"
    root.mkdir()
    wav = write_wav(tmp_path / "voice.wav", data=b"\0\0" * 3000)
    dictionary = b"dictionary content"
    (root / "voices.p3a").write_bytes(
        build_p3a(
            [("stored", wav, 0), ("lz4", wav, 1), ("zstd", wav, 2), ("dict", wav, 3)],
            dictionary=dictionary,
        )
    )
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
    expected = {f"p3a:voices.p3a::{name}" for name in ("stored", "lz4", "zstd", "dict")}
    assert isinstance(repeated, ScanResult)
    assert {item.id for item in repeated.segments} == expected
    assert {item.id for item in scan.segments} == expected
    assert isinstance(speech, SpeechScanResult)
    assert all(
        item.kind == SpeechAssessmentKind.SPEECH_RECOGNIZED
        for item in speech.assessments.values()
    )


def test_p3a_compressed_bank_scan_and_speech(tmp_path: Path) -> None:
    root = tmp_path / "install"
    root.mkdir()
    bank = build_bank([(17, build_wem(b"\x01\x00\x02\x00"))])
    (root / "voices.p3a").write_bytes(build_p3a([("voice.bnk", bank, 2)]))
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
    identity = "p3a:voices.p3a::voice.bnk::17"
    assert {item.id for item in scan.segments} == {identity}
    assert isinstance(speech, SpeechScanResult)
    assert speech.assessments[identity].kind == SpeechAssessmentKind.SPEECH_RECOGNIZED


def test_corrupt_p3a_entry_fails_alone_during_scan(tmp_path: Path) -> None:
    root = tmp_path / "install"
    root.mkdir()
    wav = write_wav(tmp_path / "voice.wav", data=b"\0\0" * 1000)
    archive = bytearray(build_p3a([("bad.wav", wav, 0), ("good.wav", wav, 2)]))
    archive[48 + 2 * 304] ^= 1
    (root / "voices.p3a").write_bytes(archive)
    with make_queue() as queue:
        job = submit_scan(
            queue,
            namespace=ProvisionalNamespace("video-games", "known-originals"),
            root=root,
            check_original=originals,
            formats=audio_formats(),
        )
        assert queue.drain(10)
        result = queue.snapshot(job).result
    assert isinstance(result, ScanResult)
    assert {item.id for item in result.segments} == {"p3a:voices.p3a::good.wav"}
    assert (
        result.failures[SourceAssetId("voices.p3a::bad.wav")].kind
        == ScanFailureKind.MALFORMED
    )
