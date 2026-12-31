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
from tests.support.bif import (
    build_bif,
    build_block_compressed_bif,
    build_compressed_bif,
)
from tests.support.scanning import make_queue, originals, write_wav
from tests.support.speech import FakeAligner, FakeRecognizer, speech_pipeline
from tests.support.wavc import build_oversized_raw_acm, build_wavc


def test_bif_scan_uses_archive_path_and_entry_index(tmp_path: Path) -> None:
    root = tmp_path / "install"
    root.mkdir()
    wav = write_wav(tmp_path / "sound.wav", data=b"\0\0" * 3000)
    (root / "sounds.bif").write_bytes(build_bif([(23, wav, 99)]))
    (root / "voice.acm").write_bytes(build_wavc()[28:])
    formats = audio_formats()
    pipeline = speech_pipeline(FakeRecognizer(), FakeAligner())
    namespace = ProvisionalNamespace("video-games", "known-originals")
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
    assert {segment.id for segment in result.segments} == {
        "bif:sounds.bif::23",
        "acm:voice.acm",
    }
    assert isinstance(speech, SpeechScanResult)
    assert (
        speech.assessments["bif:sounds.bif::23"].kind
        == SpeechAssessmentKind.SPEECH_RECOGNIZED
    )
    assert "acm:voice.acm" in speech.assessments


def test_bif_scan_keeps_wav_when_acm_fallback_is_unavailable(tmp_path: Path) -> None:
    root = tmp_path / "install"
    root.mkdir()
    wav = write_wav(tmp_path / "sound.wav", data=b"\0\0" * 3000)
    acm = build_oversized_raw_acm()
    (root / "mixed.bif").write_bytes(build_bif([(3, acm, 0), (8, wav, 4)]))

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
    assert {segment.id for segment in result.segments} == {"bif:mixed.bif::8"}
    assert (
        result.failures[SourceAssetId("mixed.bif::3")].kind
        == ScanFailureKind.UNSUPPORTED
    )


def test_compressed_bif_scan_and_speech_analysis(tmp_path: Path) -> None:
    root = tmp_path / "install"
    root.mkdir()
    wav = write_wav(tmp_path / "sound.wav", data=b"\0\0" * 3000)
    (root / "one.bif").write_bytes(build_compressed_bif([(23, wav, 99)]))
    (root / "two.cbf").write_bytes(build_block_compressed_bif([(24, wav, 99)]))
    formats = audio_formats()
    pipeline = speech_pipeline(FakeRecognizer(), FakeAligner())
    namespace = ProvisionalNamespace("video-games", "known-originals")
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
    assert {segment.id for segment in result.segments} == {
        "bif:one.bif::23",
        "bif:two.cbf::24",
    }
    assert isinstance(speech, SpeechScanResult)
    assert set(speech.assessments) == {"bif:one.bif::23", "bif:two.cbf::24"}
    assert all(
        item.kind == SpeechAssessmentKind.SPEECH_RECOGNIZED
        for item in speech.assessments.values()
    )


def test_damaged_compressed_bif_does_not_hide_good_archive(tmp_path: Path) -> None:
    root = tmp_path / "install"
    root.mkdir()
    wav = write_wav(tmp_path / "sound.wav", data=b"\0\0" * 3000)
    (root / "good.bif").write_bytes(build_compressed_bif([(23, wav, 99)]))
    (root / "bad.bif").write_bytes(build_compressed_bif([(24, wav, 99)])[:-2])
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
    assert isinstance(result, ScanResult), queue.snapshot(job).detail
    assert "bif:good.bif::23" in {segment.id for segment in result.segments}
    assert SourceAssetId("bad.bif") in result.failures
