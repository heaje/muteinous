from pathlib import Path

from muteinous.core.scan import ScanResult
from muteinous.core.speech.results import SpeechScanResult
from muteinous.infrastructure.inference.pipeline import SpeechPlan
from muteinous.infrastructure.jobs.queue import JobState
from muteinous.infrastructure.persistence.performance_settings import (
    PerformanceSettings,
    RecommendedSettings,
)
from muteinous.infrastructure.storage.scan_persistence import ProvisionalNamespace
from muteinous.models.source import SourceAssetId
from muteinous.plugins.video_games.formats.audio.supported import audio_formats
from muteinous.plugins.video_games.scanning.job import submit_scan
from muteinous.plugins.video_games.scanning.speech import submit_speech_analysis
from tests.support.scanning import (
    make_queue,
    originals,
)
from tests.support.speech import (
    FakeAligner,
    FakeRecognizer,
    speech_pipeline,
)
from tests.support.wwise import build_wem, stand_in_provider


def test_scan_reads_loose_wem_and_reuses_content(tmp_path: Path) -> None:
    root = tmp_path / "install"
    root.mkdir()
    (root / "voice.wem").write_bytes(build_wem())
    formats = audio_formats(stand_in_provider())

    with make_queue() as queue:
        namespace = ProvisionalNamespace("video-games", "known-originals")
        first_job = submit_scan(
            queue,
            namespace=namespace,
            root=root,
            check_original=originals,
            formats=formats,
        )
        assert queue.drain(5)
        first = queue.snapshot(first_job).result
        assert isinstance(first, ScanResult)
        second_job = submit_scan(
            queue,
            namespace=namespace,
            root=root,
            check_original=originals,
            formats=formats,
            previous=first,
        )
        assert queue.drain(5)
        second = queue.snapshot(second_job)
        assert second.state == JobState.COMPLETED
        assert isinstance(second.result, ScanResult)
        assert second.result.segments == first.segments


def test_speech_analysis_reads_decoded_wem_and_missing_decoder_is_unsupported(
    tmp_path: Path,
) -> None:
    root = tmp_path / "install"
    root.mkdir()
    (root / "voice.wem").write_bytes(build_wem(b"\x01\x00\x02\x00" * 2000, rate=8000))
    formats = audio_formats(stand_in_provider())
    with make_queue() as queue:
        namespace = ProvisionalNamespace("video-games", "known-originals")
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
        pipeline = speech_pipeline(FakeRecognizer(), FakeAligner())
        plan = SpeechPlan(engine="parakeet", models=(), signature=pipeline.signature)
        speech_job = submit_speech_analysis(
            queue,
            namespace=namespace,
            scan=scan,
            root=root,
            check_original=originals,
            plan=plan,
            performance=PerformanceSettings(RecommendedSettings(1, 2, 1)),
            pipeline_factory=lambda _plan: pipeline,
            formats=formats,
        )
        assert queue.drain(5)
        speech = queue.snapshot(speech_job).result
        assert isinstance(speech, SpeechScanResult)
        segment_id = scan.segments[0].id
        assert segment_id in speech.analyses
        assert speech.analyses[segment_id].words[0].end == 0.5

    with make_queue() as queue:
        unsupported_job = submit_scan(
            queue,
            namespace=ProvisionalNamespace("video-games", "known-originals"),
            root=root,
            check_original=originals,
            formats=audio_formats(),
        )
        assert queue.drain(5)
        unsupported = queue.snapshot(unsupported_job).result
        assert isinstance(unsupported, ScanResult)
        assert (
            unsupported.failures[SourceAssetId("voice.wem")].kind.value == "unsupported"
        )


def test_afc_chain_scans_rescans_and_reaches_speech(tmp_path: Path) -> None:
    root = tmp_path / "install"
    root.mkdir()
    first = build_wem(b"\x01\x00\x02\x00" * 2000, rate=8000)
    second = build_wem(b"\x03\x00\x04\x00" * 2000, rate=8000)
    (root / "voices.data").write_bytes(first + second)
    formats = audio_formats(stand_in_provider())
    namespace = ProvisionalNamespace("video-games", "known-originals")
    pipeline = speech_pipeline(FakeRecognizer(), FakeAligner())
    with make_queue() as queue:
        job = submit_scan(
            queue,
            namespace=namespace,
            root=root,
            check_original=originals,
            formats=formats,
        )
        assert queue.drain(5)
        scan = queue.snapshot(job).result
        assert isinstance(scan, ScanResult)
        repeat = submit_scan(
            queue,
            namespace=namespace,
            root=root,
            check_original=originals,
            formats=formats,
            previous=scan,
        )
        assert queue.drain(5)
        repeated = queue.snapshot(repeat).result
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
        assert queue.drain(5)
        speech = queue.snapshot(speech_job).result
    ids = {segment.id for segment in scan.segments}
    assert ids == {
        SourceAssetId("wwise-chain:voices.data::0"),
        SourceAssetId("wwise-chain:voices.data::1"),
    }
    assert isinstance(repeated, ScanResult)
    assert {item.id for item in repeated.segments} == ids
    assert isinstance(speech, SpeechScanResult)
    assert ids <= set(speech.analyses)
