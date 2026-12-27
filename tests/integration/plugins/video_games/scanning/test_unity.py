import io
import os
import tempfile
import zipfile
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from muteinous.core.scan import ScanResult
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
from muteinous.plugins.video_games.formats.audio.archives import zip_format
from muteinous.plugins.video_games.formats.audio.base import AudioFormat
from muteinous.plugins.video_games.formats.audio.supported import audio_formats
from muteinous.plugins.video_games.formats.audio.unity import unity_format
from muteinous.plugins.video_games.formats.audio.vpk import vpk_format
from muteinous.plugins.video_games.formats.errors import UnsupportedFormat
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
from tests.support.vpk import build_vpk
from tests.support.wwise import stand_in_provider


def _source(compression: int = 2) -> bytes:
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
        compression=compression,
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


def _lookup_bundle() -> bytes:
    short_bank = fsb5(marker(["01000200"]))
    long_bank = fsb5(marker(["03000400" * 10]))
    return unity_bundle(
        [
            (
                "x",
                serialized_file([(5, audio_clip("short.resource", len(short_bank)))]),
                4,
            ),
            (
                "x/5",
                serialized_file([(1, audio_clip("long.resource", len(long_bank)))]),
                4,
            ),
            ("long.resource", long_bank, 0),
            ("short.resource", short_bank, 0),
        ],
        block_size=4096,
    )


@pytest.mark.parametrize("compression", [2, 1])
def test_extensionless_unity_scan_reuse_and_speech(
    tmp_path: Path, compression: int
) -> None:
    root = tmp_path / "install"
    root.mkdir()
    (root / "bundle").write_bytes(_source(compression))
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


@pytest.mark.parametrize("compression", [0, 2, 1])
def test_unity_bundle_inside_zip_scan_and_speech(
    tmp_path: Path, compression: int
) -> None:
    root = tmp_path / "install"
    root.mkdir()
    archive_path = root / "voices.zip"
    with zipfile.ZipFile(archive_path, "w") as archive:
        archive.writestr("extensionless", _source(compression))

    namespace = ProvisionalNamespace("video-games", "known-originals")
    with make_queue() as queue:
        job = submit_scan(
            queue,
            namespace=namespace,
            root=root,
            check_original=originals,
            formats=audio_formats(stand_in_provider()),
        )
        assert queue.drain(10)
        result = queue.snapshot(job).result

    assert isinstance(result, ScanResult)
    assert [segment.id for segment in result.segments] == [
        "zip:voices.zip::extensionless::assets/main.assets/71/1"
    ]
    pipeline = _pipeline(FakeRecognizer(), FakeAligner())
    with make_queue() as queue:
        speech_job = submit_speech_analysis(
            queue,
            namespace=namespace,
            scan=result,
            root=root,
            check_original=originals,
            plan=SpeechPlan(engine="parakeet", models=(), signature=pipeline.signature),
            performance=PerformanceSettings(RecommendedSettings(1, 2, 1)),
            logical_cpu_count=4,
            max_in_flight_seconds=120,
            pipeline_factory=lambda _plan: pipeline,
            formats=audio_formats(stand_in_provider()),
        )
        assert queue.drain(10)
        speech = queue.snapshot(speech_job).result
    assert isinstance(speech, SpeechScanResult)
    assert (
        speech.assessments[
            "zip:voices.zip::extensionless::assets/main.assets/71/1"
        ].kind
        == SpeechAssessmentKind.SPEECH_RECOGNIZED
    )


def test_archive_speech_prefers_shortened_staged_sound_key(tmp_path: Path) -> None:
    root = tmp_path / "install"
    root.mkdir()
    with zipfile.ZipFile(root / "voices.zip", "w") as archive:
        archive.writestr("extensionless", _lookup_bundle())
    namespace = ProvisionalNamespace("video-games", "known-originals")
    formats = audio_formats(stand_in_provider())
    with make_queue() as queue:
        scan_job = submit_scan(
            queue,
            namespace=namespace,
            root=root,
            check_original=originals,
            formats=formats,
        )
        assert queue.drain(30)
        scan = queue.snapshot(scan_job).result
        assert isinstance(scan, ScanResult)
        x_node_id = "zip:voices.zip::extensionless::x/5/1"
        x_slash_5_node_id = "zip:voices.zip::extensionless::x/5/1/1"
        assert (
            scan.audio[x_node_id].pcm.frames < scan.audio[x_slash_5_node_id].pcm.frames
        )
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
            formats=formats,
        )
        assert queue.drain(30)
        speech = queue.snapshot(speech_job).result
    assert isinstance(speech, SpeechScanResult)
    assert speech.assessments[x_node_id].kind == SpeechAssessmentKind.SPEECH_RECOGNIZED
    assert (
        speech.assessments[x_slash_5_node_id].kind
        == SpeechAssessmentKind.SPEECH_RECOGNIZED
    )


def test_archive_unity_entry_size_limits_are_reported_by_name() -> None:
    limited = replace(_format(), max_entry_bytes=16)
    bundle = _source()
    with tempfile.SpooledTemporaryFile() as archive_file:
        with zipfile.ZipFile(archive_file, "w") as archive:
            archive.writestr("extensionless", bundle)
        archive_file.seek(0, 2)
        size = archive_file.tell()
        archive_file.seek(0)
        zip_sounds = zip_format((limited,)).sounds
        assert zip_sounds is not None
        listing = zip_sounds(archive_file, size)
    assert listing is not None
    assert len(listing.problems) == 1
    assert listing.problems[0].key == "extensionless"
    assert isinstance(listing.problems[0].error, UnsupportedFormat)

    vpk_data, _ = build_vpk("extensionless", bundle)
    vpk_listing = vpk_format((limited,)).sounds
    assert vpk_listing is not None
    listing = vpk_listing(io.BytesIO(vpk_data), len(vpk_data))
    assert len(listing.problems) == 1
    assert listing.problems[0].key == "extensionless"
    assert isinstance(listing.problems[0].error, UnsupportedFormat)


def test_lzma_spools_release_during_scan_and_single_worker_speech(
    tmp_path: Path, monkeypatch: Any
) -> None:
    original_spool = tempfile.SpooledTemporaryFile
    spools: list[Any] = []

    class RecordingSpool(original_spool):  # type: ignore[misc, valid-type]
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            assert all(spool.closed for spool in spools)
            super().__init__(*args, **kwargs)
            spools.append(self)

    monkeypatch.setattr(tempfile, "SpooledTemporaryFile", RecordingSpool)
    root = tmp_path / "install"
    root.mkdir()
    (root / "bundle-a").write_bytes(_source(compression=1))
    (root / "bundle-b").write_bytes(_source(compression=1))
    namespace = ProvisionalNamespace("video-games", "known-originals")
    fmt = _format()
    pipeline = _pipeline(FakeRecognizer(), FakeAligner())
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
        assert len(spools) == 2
        assert all(spool.closed for spool in spools)

        spools.clear()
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
        speech_snapshot = queue.snapshot(speech_job)
        assert speech_snapshot.state == JobState.COMPLETED, speech_snapshot.detail
        assert isinstance(speech_snapshot.result, SpeechScanResult)
        assert len(spools) == 2
        assert all(spool.closed for spool in spools)


def test_archive_lzma_spools_release_after_scan_and_speech(
    tmp_path: Path, monkeypatch: Any
) -> None:
    original_spool = tempfile.SpooledTemporaryFile
    spools: list[Any] = []

    class RecordingSpool(original_spool):  # type: ignore[misc, valid-type]
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            assert all(spool.closed for spool in spools)
            super().__init__(*args, **kwargs)
            spools.append(self)

    monkeypatch.setattr(tempfile, "SpooledTemporaryFile", RecordingSpool)
    root = tmp_path / "install"
    root.mkdir()
    with zipfile.ZipFile(root / "voices.zip", "w") as archive:
        archive.writestr("bundle-a", _source(compression=1))
        archive.writestr("bundle-b", _source(compression=1))
    namespace = ProvisionalNamespace("video-games", "known-originals")
    formats = audio_formats(stand_in_provider())
    pipeline = _pipeline(FakeRecognizer(), FakeAligner())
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
        assert len(spools) >= 2
        assert all(spool.closed for spool in spools)
        spools.clear()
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
            formats=formats,
        )
        assert queue.drain(10)
        speech = queue.snapshot(speech_job)
        assert speech.state == JobState.COMPLETED, speech.detail
        assert len(spools) >= 2
        assert all(spool.closed for spool in spools)
