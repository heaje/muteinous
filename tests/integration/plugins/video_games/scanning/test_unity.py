import os
import zipfile
from pathlib import Path
from typing import Any

from muteinous.core.scan import ScanFailureKind, ScanResult
from muteinous.core.speech.analysis import SpeechAssessmentKind
from muteinous.core.speech.results import SpeechScanResult
from muteinous.infrastructure.inference.pipeline import SpeechPlan
from muteinous.infrastructure.jobs.queue import JobState
from muteinous.infrastructure.persistence.performance_settings import (
    PerformanceSettings,
    RecommendedSettings,
)
from muteinous.infrastructure.storage.scan_persistence import ProvisionalNamespace
from muteinous.models.source import SourceAssetId
from muteinous.plugins.video_games.formats.audio.base import AudioFormat
from muteinous.plugins.video_games.formats.audio.supported import audio_formats
from muteinous.plugins.video_games.formats.audio.unity import unity_format
from muteinous.plugins.video_games.scanning import job as job_module
from muteinous.plugins.video_games.scanning.job import submit_scan
from muteinous.plugins.video_games.scanning.speech import submit_speech_analysis
from tests.integration.plugins.video_games.scanning.test_scan import (
    make_queue,
    originals,
)
from tests.integration.plugins.video_games.scanning.test_speech import (
    FakeAligner,
    FakeRecognizer,
    _pipeline,
)
from tests.support.audio_banks import fsb5, marker
from tests.support.unity import audio_clip, serialized_file, unity_bundle
from tests.support.wwise import stand_in_provider


def _source() -> bytes:
    bank = fsb5(marker(["01000200"]))
    return unity_bundle(
        [
            (
                "assets/main.assets",
                serialized_file([(71, audio_clip("voice.resource", len(bank)))]),
                4,
            ),
            ("voice.resource", bank, 0),
        ],
        block_size=29,
        flags=0x200,
    )


def _format(stage_calls: list[Path] | None = None) -> AudioFormat:
    base = unity_format(stand_in_provider())
    if stage_calls is None:
        return base
    original = base.stage
    assert original is not None

    def stage(*args: Any, **kwargs: Any) -> Any:
        result = original(*args, **kwargs)
        stage_calls.append(result.path)  # type: ignore[attr-defined]
        return result

    from dataclasses import replace

    return replace(base, stage=stage)


def test_extensionless_unity_scan_reuse_and_speech(tmp_path: Path) -> None:
    root = tmp_path / "install"
    root.mkdir()
    (root / "bundle").write_bytes(_source())
    namespace = ProvisionalNamespace("video-games", "known-originals")
    stages: list[Path] = []
    fmt = _format(stages)
    with make_queue() as queue:
        job = submit_scan(
            queue,
            namespace=namespace,
            root=root,
            check_original=originals,
            formats=(fmt,),
        )
        assert queue.drain(10)
        scan = queue.snapshot(job).result
        assert isinstance(scan, ScanResult)
        assert [segment.id for segment in scan.segments] == [
            "unity:bundle::assets/main.assets/71/1"
        ]
        before = len(stages)
        reused_job = submit_scan(
            queue,
            namespace=namespace,
            root=root,
            check_original=originals,
            formats=(fmt,),
            previous=scan,
        )
        assert queue.drain(10)
        reused = queue.snapshot(reused_job)
        assert reused.state == JobState.COMPLETED
        assert isinstance(reused.result, ScanResult)
        assert reused.result.segments == scan.segments
        assert len(stages) == before

        pipeline = _pipeline(FakeRecognizer(), FakeAligner())
        speech_job = submit_speech_analysis(
            queue,
            namespace=namespace,
            scan=scan,
            root=root,
            check_original=originals,
            plan=SpeechPlan(engine="parakeet", models=(), signature=pipeline.signature),
            performance=PerformanceSettings(RecommendedSettings(1, 2, 1)),
            logical_cpu_count=4,
            max_in_flight_seconds=120,
            pipeline_factory=lambda _plan: pipeline,
            formats=(fmt,),
        )
        assert queue.drain(10)
        speech = queue.snapshot(speech_job).result
        assert isinstance(speech, SpeechScanResult)
        assert (
            speech.assessments["unity:bundle::assets/main.assets/71/1"].kind
            == SpeechAssessmentKind.SPEECH_RECOGNIZED
        )


def test_bundle_changed_after_fingerprinting_is_not_accepted(
    tmp_path: Path, monkeypatch: Any
) -> None:
    root = tmp_path / "install"
    root.mkdir()
    path = root / "bundle"
    path.write_bytes(_source())
    fingerprint = getattr(job_module, "fingerprint_container")

    def fingerprint_then_edit(*args: Any, **kwargs: Any) -> Any:
        evidence = fingerprint(*args, **kwargs)
        before = path.stat()
        data = bytearray(path.read_bytes())
        data[-1] ^= 1
        path.write_bytes(data)
        os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns))
        return evidence

    monkeypatch.setattr(job_module, "fingerprint_container", fingerprint_then_edit)
    with make_queue() as queue:
        job = submit_scan(
            queue,
            namespace=ProvisionalNamespace("video-games", "known-originals"),
            root=root,
            check_original=originals,
            formats=(_format(),),
        )
        assert queue.drain(10)
        result = queue.snapshot(job).result
    assert isinstance(result, ScanResult)
    assert not result.segments
    assert SourceAssetId("bundle") in result.failures


def test_unity_bundle_inside_zip_is_unsupported(tmp_path: Path) -> None:
    root = tmp_path / "install"
    root.mkdir()
    archive_path = root / "voices.zip"
    with zipfile.ZipFile(archive_path, "w") as archive:
        archive.writestr("nested.unity3d", _source())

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
    assert not result.segments
    failure = result.failures[SourceAssetId("voices.zip::nested.unity3d")]
    assert failure.kind == ScanFailureKind.UNSUPPORTED
