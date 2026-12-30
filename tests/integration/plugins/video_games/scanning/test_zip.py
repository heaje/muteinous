from __future__ import annotations

import errno
import os
import struct
import tempfile
import zipfile
from dataclasses import replace
from pathlib import Path
from threading import Event, Lock
from types import SimpleNamespace
from typing import Any, BinaryIO, Callable, cast

import pytest

from muteinous.core.audio.limits import LIMIT_RANGES, AudioLimits
from muteinous.core.scan import ScanFailureKind, ScanResult
from muteinous.core.speech.analysis import SpeechAssessmentKind
from muteinous.core.speech.results import SpeechScanResult
from muteinous.core.temporary_space import format_bytes
from muteinous.infrastructure.inference.pipeline import SpeechPlan
from muteinous.infrastructure.jobs.queue import JobState
from muteinous.infrastructure.persistence.performance_settings import (
    PerformanceSettings,
    RecommendedSettings,
)
from muteinous.infrastructure.sources.fingerprints import UnstableSourceError
from muteinous.infrastructure.storage.scan_persistence import ProvisionalNamespace
from muteinous.infrastructure.tools.vgmstream import VgmstreamDecoder
from muteinous.models.source import SourceAssetId
from muteinous.plugins.video_games.formats.audio import archives as archives_module
from muteinous.plugins.video_games.formats.audio.containers import ContainerEvidence
from muteinous.plugins.video_games.formats.audio.embedded import EmbeddedEntryCopy
from muteinous.plugins.video_games.formats.audio.supported import audio_formats
from muteinous.plugins.video_games.formats.containers import zip_archive
from muteinous.plugins.video_games.formats.errors import (
    DecoderUnavailable,
    ReadCancelled,
    UnsupportedFormat,
)
from muteinous.plugins.video_games.scanning import job as scan_job_module
from muteinous.plugins.video_games.scanning import readers as readers_module
from muteinous.plugins.video_games.scanning import speech as speech_module
from muteinous.plugins.video_games.scanning.job import submit_scan
from muteinous.plugins.video_games.scanning.speech import submit_speech_analysis
from tests.integration.plugins.video_games.scanning.test_mp3_compressed_wav import (
    _adpcm_wav,
    _mp3,
)
from tests.support.audio_banks import (
    fmod_bank,
    fmod_container,
    fsb5,
    isb_bank,
    marker,
    sead_bank,
)
from tests.support.scanning import (
    JOB_HANG_SECONDS,
    make_queue,
    originals,
    write_wav,
)
from tests.support.speech import (
    FakeAligner,
    FakeRecognizer,
    speech_pipeline,
)
from tests.support.wwise import build_wem, stand_in_provider
from tests.support.wwise_banks import build_bank
from tests.support.wwise_packages import build_package


def _archive(path: Path, members: list[tuple[str, bytes, int]]) -> None:
    with zipfile.ZipFile(path, "w") as archive:
        for name, data, method in members:
            archive.writestr(
                name,
                data,
                compress_type=method,
            )


def test_zip_scan_lists_entries_and_reuses_ids(tmp_path: Path) -> None:
    root = tmp_path / "install"
    root.mkdir()
    fixtures = tmp_path / "fixtures"
    fixtures.mkdir()
    wav_path = fixtures / "voice.wav"
    stored = write_wav(wav_path)
    archive = root / "voices.zip"
    _archive(
        archive,
        [
            ("stored.wav", stored, zipfile.ZIP_STORED),
            ("folder/extensionless.bin", stored, zipfile.ZIP_DEFLATED),
        ],
    )
    namespace = ProvisionalNamespace("video-games", "known-originals")
    with make_queue() as queue:
        first_job = submit_scan(
            queue,
            namespace=namespace,
            root=root,
            check_original=originals,
            formats=audio_formats(),
        )
        assert queue.drain(JOB_HANG_SECONDS)
        first = queue.snapshot(first_job).result
        assert isinstance(first, ScanResult)
        repeated_job = submit_scan(
            queue,
            namespace=namespace,
            root=root,
            check_original=originals,
            formats=audio_formats(),
            previous=first,
        )
        assert queue.drain(JOB_HANG_SECONDS)
        repeated = queue.snapshot(repeated_job).result
    assert isinstance(repeated, ScanResult)
    assert {item.id for item in first.segments} == {
        "zip:voices.zip::stored.wav",
        "zip:voices.zip::folder/extensionless.bin",
    }
    assert repeated.segments == first.segments


def test_zip_entry_space_shortfall_preserves_other_sound(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    usage = type("Usage", (), {"total": 10**9, "used": 10**9 - 1, "free": 1})
    monkeypatch.setattr(
        "muteinous.infrastructure.storage.space.shutil.disk_usage",
        lambda _path: usage(),
    )
    root = tmp_path / "install"
    root.mkdir()
    normal = write_wav(tmp_path / "normal.wav")
    bank = build_bank([(17, build_wem(b"\x01\x00\x02\x00"))])
    archive = root / "voices.zip"
    _archive(
        archive,
        [
            ("normal.wav", normal, zipfile.ZIP_STORED),
            ("nested.bnk", bank, zipfile.ZIP_STORED),
        ],
    )
    namespace = ProvisionalNamespace("video-games", "known-originals")
    with make_queue() as queue:
        job = submit_scan(
            queue,
            namespace=namespace,
            root=root,
            check_original=originals,
            formats=audio_formats(stand_in_provider()),
        )
        assert queue.drain(JOB_HANG_SECONDS)
        result = queue.snapshot(job).result
    assert isinstance(result, ScanResult)
    assert "zip:voices.zip::normal.wav" in {segment.id for segment in result.segments}
    failure = result.failures[SourceAssetId("voices.zip::nested.bnk")]
    assert failure.kind is ScanFailureKind.INACCESSIBLE
    assert "Not enough temporary disk space" in failure.detail


def test_speech_reports_container_listing_shortfall_and_estimate_warning(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    usage = SimpleNamespace(total=10**12, used=0, free=10**12)
    monkeypatch.setattr(
        "muteinous.infrastructure.storage.space.shutil.disk_usage",
        lambda _path: usage,
    )
    root = tmp_path / "install"
    root.mkdir()
    normal = write_wav(tmp_path / "normal.wav")
    bank = build_bank([(17, build_wem(b"\x01\x00\x02\x00"))])
    _archive(
        root / "voices.zip",
        [
            ("normal.wav", normal, zipfile.ZIP_STORED),
            ("nested.bnk", bank, zipfile.ZIP_STORED),
        ],
    )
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
        assert queue.drain(JOB_HANG_SECONDS)
        scan = queue.snapshot(scan_job).result
        assert isinstance(scan, ScanResult)
        usage.free = 1
        speech_job = submit_speech_analysis(
            queue,
            namespace=namespace,
            scan=scan,
            root=root,
            check_original=originals,
            plan=SpeechPlan(engine="parakeet", models=(), signature=pipeline.signature),
            performance=PerformanceSettings(RecommendedSettings(2, 2, 1)),
            pipeline_factory=lambda _plan: pipeline,
            formats=formats,
        )
        assert queue.drain(JOB_HANG_SECONDS)
        snapshot = queue.snapshot(speech_job)
        speech = snapshot.result
    assert isinstance(speech, SpeechScanResult)
    segment_id = "zip:voices.zip::nested.bnk::17"
    assessment = speech.assessments[segment_id]
    assert assessment.kind is SpeechAssessmentKind.FAILED
    assert assessment.detail is not None
    assert "Not enough temporary disk space" in assessment.detail
    assert snapshot.progress.stage is not None
    assert "space may run short" in snapshot.progress.stage


def test_speech_reports_minimum_and_worker_estimate_with_space_available(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    usage = SimpleNamespace(total=10**12, used=0, free=10**12)
    monkeypatch.setattr(
        "muteinous.infrastructure.storage.space.shutil.disk_usage",
        lambda _path: usage,
    )
    root = tmp_path / "install"
    root.mkdir()
    bank = build_bank([(17, build_wem(bytes(256 * 1024)))])
    _archive(root / "voices.zip", [("nested.bnk", bank, zipfile.ZIP_STORED)])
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
        assert queue.drain(JOB_HANG_SECONDS)
        scan = queue.snapshot(scan_job).result
        assert isinstance(scan, ScanResult)
        speech_job = submit_speech_analysis(
            queue,
            namespace=namespace,
            scan=scan,
            root=root,
            check_original=originals,
            plan=SpeechPlan(engine="parakeet", models=(), signature=pipeline.signature),
            performance=PerformanceSettings(RecommendedSettings(2, 2, 1)),
            pipeline_factory=lambda _plan: pipeline,
            formats=formats,
        )
        assert queue.drain(JOB_HANG_SECONDS)
        snapshot = queue.snapshot(speech_job)
        speech = snapshot.result
    assert isinstance(speech, SpeechScanResult)
    segment_id = "zip:voices.zip::nested.bnk::17"
    pcm = scan.audio[segment_id].pcm
    pcm_size = pcm.frames * pcm.frame_bytes
    assert snapshot.progress.stage is not None
    assert f"at least {format_bytes(pcm_size)}" in snapshot.progress.stage
    assert f"about {format_bytes(pcm_size * 2)} estimated" in snapshot.progress.stage


def test_speech_warns_about_estimate_but_completes_when_short(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    usage = SimpleNamespace(total=10**12, used=0, free=10**12)
    monkeypatch.setattr(
        "muteinous.infrastructure.storage.space.shutil.disk_usage",
        lambda _path: usage,
    )
    root = tmp_path / "install"
    root.mkdir()
    bank = build_bank([(17, build_wem(bytes(256 * 1024)))])
    _archive(root / "voices.zip", [("nested.bnk", bank, zipfile.ZIP_STORED)])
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
        assert queue.drain(JOB_HANG_SECONDS)
        scan = queue.snapshot(scan_job).result
        assert isinstance(scan, ScanResult)
        pcm = scan.audio["zip:voices.zip::nested.bnk::17"].pcm
        pcm_size = pcm.frames * pcm.frame_bytes
        usage.free = max(pcm_size + 1, pcm_size * 3 // 2)
        speech_job = submit_speech_analysis(
            queue,
            namespace=namespace,
            scan=scan,
            root=root,
            check_original=originals,
            plan=SpeechPlan(engine="parakeet", models=(), signature=pipeline.signature),
            performance=PerformanceSettings(RecommendedSettings(2, 2, 1)),
            pipeline_factory=lambda _plan: pipeline,
            formats=formats,
        )
        assert queue.drain(JOB_HANG_SECONDS)
        snapshot = queue.snapshot(speech_job)
    assert snapshot.state is JobState.COMPLETED
    assert snapshot.progress.stage is not None
    assert f"{format_bytes(usage.free)} free" in snapshot.progress.stage
    assert "space may run short" in snapshot.progress.stage


def test_speech_loose_wav_copy_is_in_minimum_and_floor(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    usage = SimpleNamespace(total=10**12, used=0, free=10**12)
    monkeypatch.setattr(
        "muteinous.infrastructure.storage.space.shutil.disk_usage",
        lambda _path: usage,
    )
    root = tmp_path / "install"
    root.mkdir()
    data = bytes(4 * 1024 * 1024 + 4)
    fmt = struct.pack("<HHIIHH", 1, 2, 192000, 768000, 4, 16)
    payload = b"WAVE" + b"fmt " + struct.pack("<I", len(fmt)) + fmt
    payload += b"data" + struct.pack("<I", len(data)) + data
    (root / "voice.wav").write_bytes(
        b"RIFF" + struct.pack("<I", len(payload)) + payload
    )
    namespace = ProvisionalNamespace("video-games", "known-originals")
    pipeline = speech_pipeline(FakeRecognizer(), FakeAligner())
    with make_queue() as queue:
        scan_job = submit_scan(
            queue,
            namespace=namespace,
            root=root,
            check_original=originals,
            formats=audio_formats(stand_in_provider()),
        )
        assert queue.drain(JOB_HANG_SECONDS)
        scan = queue.snapshot(scan_job).result
        assert isinstance(scan, ScanResult)
        speech_job = submit_speech_analysis(
            queue,
            namespace=namespace,
            scan=scan,
            root=root,
            check_original=originals,
            plan=SpeechPlan(engine="parakeet", models=(), signature=pipeline.signature),
            performance=PerformanceSettings(RecommendedSettings(2, 2, 1)),
            pipeline_factory=lambda _plan: pipeline,
        )
        assert queue.drain(JOB_HANG_SECONDS)
        snapshot = queue.snapshot(speech_job)
    assert snapshot.progress.stage is not None
    assert "at least 4.0 MiB" in snapshot.progress.stage
    assert "about 4.0 MiB estimated" in snapshot.progress.stage


def test_speech_without_temporary_space_need_shows_no_space_text(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    usage = SimpleNamespace(total=10**12, used=0, free=10**12)
    monkeypatch.setattr(
        "muteinous.infrastructure.storage.space.shutil.disk_usage",
        lambda _path: usage,
    )
    root = tmp_path / "install"
    root.mkdir()
    write_wav(root / "voice.wav")
    namespace = ProvisionalNamespace("video-games", "known-originals")
    pipeline = speech_pipeline(FakeRecognizer(), FakeAligner())
    with make_queue() as queue:
        scan_job = submit_scan(
            queue,
            namespace=namespace,
            root=root,
            check_original=originals,
            formats=audio_formats(stand_in_provider()),
        )
        assert queue.drain(JOB_HANG_SECONDS)
        scan = queue.snapshot(scan_job).result
        assert isinstance(scan, ScanResult)
        speech_job = submit_speech_analysis(
            queue,
            namespace=namespace,
            scan=scan,
            root=root,
            check_original=originals,
            plan=SpeechPlan(engine="parakeet", models=(), signature=pipeline.signature),
            performance=PerformanceSettings(RecommendedSettings(2, 2, 1)),
            pipeline_factory=lambda _plan: pipeline,
        )
        assert queue.drain(JOB_HANG_SECONDS)
        snapshot = queue.snapshot(speech_job)
    assert snapshot.progress.stage is not None
    assert "Temporary disk space" not in snapshot.progress.stage


def test_overlong_loose_wav_has_no_space_text_and_is_not_assessed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setitem(LIMIT_RANGES, "max_speech_clip_seconds", (1, 7200))
    root = tmp_path / "install"
    root.mkdir()
    write_wav(root / "voice.wav", data=bytes(4 * 1024 * 1024 + 4))
    namespace = ProvisionalNamespace("video-games", "known-originals")
    pipeline = speech_pipeline(FakeRecognizer(), FakeAligner())
    with make_queue() as queue:
        scan_job = submit_scan(
            queue,
            namespace=namespace,
            root=root,
            check_original=originals,
            formats=audio_formats(stand_in_provider()),
        )
        assert queue.drain(JOB_HANG_SECONDS)
        scan = queue.snapshot(scan_job).result
        assert isinstance(scan, ScanResult)
        speech_job = submit_speech_analysis(
            queue,
            namespace=namespace,
            scan=scan,
            root=root,
            check_original=originals,
            plan=SpeechPlan(engine="parakeet", models=(), signature=pipeline.signature),
            performance=PerformanceSettings(RecommendedSettings(2, 2, 1)),
            pipeline_factory=lambda _plan: pipeline,
            limits=AudioLimits(max_speech_clip_seconds=1),
        )
        assert queue.drain(JOB_HANG_SECONDS)
        snapshot = queue.snapshot(speech_job)
        speech = snapshot.result
    assert isinstance(speech, SpeechScanResult)
    assessment = speech.assessments["wav:voice.wav"]
    assert assessment.kind is SpeechAssessmentKind.NOT_ASSESSED
    assert snapshot.progress.stage is not None
    assert "Temporary disk space" not in snapshot.progress.stage


def test_scan_disk_full_during_archive_copy_fails_without_result(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "install"
    root.mkdir()
    bank = build_bank([(17, build_wem(b"\x01\x00\x02\x00"))])
    _archive(root / "voices.zip", [("nested.bnk", bank, zipfile.ZIP_STORED)])

    def disk_full(*_args: object, **_kwargs: object) -> None:
        raise OSError(errno.ENOSPC, "simulated full disk")

    monkeypatch.setattr(archives_module, "copy_blocks", disk_full)
    with make_queue() as queue:
        job = submit_scan(
            queue,
            namespace=ProvisionalNamespace("video-games", "known-originals"),
            root=root,
            check_original=originals,
            formats=audio_formats(stand_in_provider()),
        )
        assert queue.drain(JOB_HANG_SECONDS)
        snapshot = queue.snapshot(job)
    assert snapshot.state is JobState.FAILED
    assert snapshot.result is None
    assert snapshot.detail is not None
    assert "Storage ran out of space" in snapshot.detail


def test_speech_disk_full_during_archive_copy_fails_without_result(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "install"
    root.mkdir()
    bank = build_bank([(17, build_wem(b"\x01\x00\x02\x00"))])
    _archive(root / "voices.zip", [("nested.bnk", bank, zipfile.ZIP_STORED)])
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
        assert queue.drain(JOB_HANG_SECONDS)
        scan = queue.snapshot(scan_job).result
        assert isinstance(scan, ScanResult)

        def disk_full(*_args: object, **_kwargs: object) -> None:
            raise OSError(errno.ENOSPC, "simulated full disk")

        monkeypatch.setattr(archives_module, "copy_blocks", disk_full)
        speech_job = submit_speech_analysis(
            queue,
            namespace=namespace,
            scan=scan,
            root=root,
            check_original=originals,
            plan=SpeechPlan(engine="parakeet", models=(), signature=pipeline.signature),
            performance=PerformanceSettings(RecommendedSettings(2, 2, 1)),
            pipeline_factory=lambda _plan: pipeline,
            formats=formats,
        )
        assert queue.drain(JOB_HANG_SECONDS)
        snapshot = queue.snapshot(speech_job)
    assert snapshot.state is JobState.FAILED
    assert snapshot.result is None
    assert snapshot.detail is not None
    assert "Storage ran out of space" in snapshot.detail


def test_scan_minimum_is_visible_before_zip_reader_opens(tmp_path: Path) -> None:
    root = tmp_path / "install"
    root.mkdir()
    wem = build_wem(bytes(8 * 1024 * 1024 + 1))
    _archive(root / "voices.zip", [("nested.wem", wem, zipfile.ZIP_STORED)])
    namespace = ProvisionalNamespace("video-games", "known-originals")
    observed: list[str | None] = []
    with make_queue() as queue:
        job_id = ""

        def on_read(_format: str, _asset: SourceAssetId) -> None:
            observed.append(queue.snapshot(job_id).progress.stage)

        job_id = submit_scan(
            queue,
            namespace=namespace,
            root=root,
            check_original=originals,
            formats=audio_formats(stand_in_provider()),
            on_read=on_read,
        )
        assert queue.drain(JOB_HANG_SECONDS)
        snapshot = queue.snapshot(job_id)
    assert snapshot.state is JobState.COMPLETED
    assert observed
    assert all(stage is not None and "needs at least" in stage for stage in observed)


def test_scan_without_known_minimum_keeps_plain_progress_stage(tmp_path: Path) -> None:
    root = tmp_path / "install"
    root.mkdir()
    _archive(
        root / "small.zip",
        [("voice.wem", build_wem(), zipfile.ZIP_STORED)],
    )
    observed: list[str | None] = []
    with make_queue() as queue:
        job_id = ""

        def on_read(_format: str, _asset: SourceAssetId) -> None:
            observed.append(queue.snapshot(job_id).progress.stage)

        job_id = submit_scan(
            queue,
            namespace=ProvisionalNamespace("video-games", "known-originals"),
            root=root,
            check_original=originals,
            formats=audio_formats(stand_in_provider()),
            on_read=on_read,
        )
        assert queue.drain(JOB_HANG_SECONDS)
        snapshot = queue.snapshot(job_id)
    assert snapshot.state is JobState.COMPLETED
    assert observed == ["Scanning candidates"]


def test_scan_minimum_progress_uses_stage_count_only(tmp_path: Path) -> None:
    root = tmp_path / "install"
    root.mkdir()
    (root / "a.wem").write_bytes(build_wem())
    (root / "b.wem").write_bytes(build_wem())
    formats = list(audio_formats(stand_in_provider()))
    wem_index = next(index for index, fmt in enumerate(formats) if fmt.id == "wem")
    original_minimum = formats[wem_index].minimum_temporary
    assert original_minimum is not None
    call_original_minimum = cast(Callable[..., int], original_minimum)
    second_candidate = Event()
    continue_pass = Event()
    calls = 0

    def minimum_temporary(stream: BinaryIO, size: int, **kwargs: object) -> int:
        nonlocal calls
        calls += 1
        requirement = call_original_minimum(stream, size, **kwargs)
        if calls == 2:
            second_candidate.set()
            assert continue_pass.wait(5)
        return requirement

    formats[wem_index] = replace(
        formats[wem_index], minimum_temporary=minimum_temporary
    )
    with make_queue() as queue:
        job = submit_scan(
            queue,
            namespace=ProvisionalNamespace("video-games", "known-originals"),
            root=root,
            check_original=originals,
            formats=formats,
        )
        assert second_candidate.wait(5)
        progress = queue.snapshot(job).progress
        continue_pass.set()
        assert queue.drain(JOB_HANG_SECONDS)
    assert progress.stage == "Checking temporary disk space"
    assert progress.stage_count is not None
    assert progress.stage_count.completed == 1
    assert progress.overall_count is None


def test_scan_above_free_minimum_is_advisory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "install"
    root.mkdir()
    write_wav(root / "voice.wav", data=bytes(4 * 1024 * 1024 + 1))
    usage = SimpleNamespace(total=10**9, used=10**9 - 1, free=1)
    monkeypatch.setattr(
        "muteinous.infrastructure.storage.space.shutil.disk_usage",
        lambda _path: usage,
    )
    with make_queue() as queue:
        job = submit_scan(
            queue,
            namespace=ProvisionalNamespace("video-games", "known-originals"),
            root=root,
            check_original=originals,
            formats=audio_formats(stand_in_provider()),
        )
        assert queue.drain(JOB_HANG_SECONDS)
        snapshot = queue.snapshot(job)
    assert snapshot.state is JobState.COMPLETED
    assert isinstance(snapshot.result, ScanResult)
    assert any(
        "Not enough temporary disk space" in failure.detail
        for failure in snapshot.result.failures.values()
    )


@pytest.mark.parametrize("method", [zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED])
def test_zip_bank_entries_are_scanned_and_analyzed(tmp_path: Path, method: int) -> None:
    root = tmp_path / "install"
    root.mkdir()
    normal_wav = write_wav(tmp_path / "normal.wav")
    archive = root / "voices.zip"
    bank = build_bank([(17, build_wem(b"\x01\x00\x02\x00"))])
    _archive(
        archive,
        [
            ("normal.wav", normal_wav, method),
            ("nested.bnk", bank, method),
            (
                "nested.pck",
                build_package(banks=[(1, 0, bank)]),
                method,
            ),
            ("nested.fsb", fsb5(), method),
            ("nested.bank", fmod_bank(), method),
            ("nested.isb", isb_bank(), method),
            ("nested.sab", sead_bank(), method),
        ],
    )
    formats = audio_formats(stand_in_provider())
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
        assert queue.drain(JOB_HANG_SECONDS)
        snapshot = queue.snapshot(job)
        scan = snapshot.result
        assert isinstance(scan, ScanResult)
        expected = {
            "zip:voices.zip::normal.wav",
            "zip:voices.zip::nested.bnk::17",
            "zip:voices.zip::nested.pck::bank:English:1:17",
            "zip:voices.zip::nested.fsb::0/1",
            "zip:voices.zip::nested.fsb::0/2",
            "zip:voices.zip::nested.bank::0/1",
            "zip:voices.zip::nested.bank::0/2",
            "zip:voices.zip::nested.isb::0/1",
            "zip:voices.zip::nested.isb::0/2",
            "zip:voices.zip::nested.sab::0/1",
        }
        assert {item.id for item in scan.segments} == expected
        speech_job = submit_speech_analysis(
            queue,
            namespace=namespace,
            scan=scan,
            root=root,
            check_original=originals,
            plan=SpeechPlan(engine="parakeet", models=(), signature=pipeline.signature),
            performance=PerformanceSettings(RecommendedSettings(2, 2, 1)),
            pipeline_factory=lambda _plan: pipeline,
            formats=formats,
        )
        assert queue.drain(JOB_HANG_SECONDS)
        speech = queue.snapshot(speech_job).result
    assert isinstance(speech, SpeechScanResult)
    assert set(speech.assessments) == expected
    assert {
        key: item
        for key, item in speech.assessments.items()
        if item.kind == SpeechAssessmentKind.FAILED
    } == {}


def test_zip_corrupt_bank_entry_fails_alone_beside_good_sounds(tmp_path: Path) -> None:
    root = tmp_path / "install"
    root.mkdir()
    wav = write_wav(tmp_path / "plain.wav")
    good_bank = build_bank([(17, build_wem(b"\x01\x00\x02\x00"))])
    _archive(
        root / "partial.zip",
        [
            ("bad.bnk", b"not a parseable sound bank", zipfile.ZIP_STORED),
            ("good.bnk", good_bank, zipfile.ZIP_STORED),
            ("plain.wav", wav, zipfile.ZIP_STORED),
        ],
    )
    with make_queue() as queue:
        job = submit_scan(
            queue,
            namespace=ProvisionalNamespace("video-games", "known-originals"),
            root=root,
            check_original=originals,
            formats=audio_formats(stand_in_provider()),
        )
        assert queue.drain(JOB_HANG_SECONDS)
        scan = queue.snapshot(job).result
    assert isinstance(scan, ScanResult)
    assert {segment.id for segment in scan.segments} == {
        "zip:partial.zip::good.bnk::17",
        "zip:partial.zip::plain.wav",
    }
    assert SourceAssetId("partial.zip::bad.bnk") in scan.failures


@pytest.mark.parametrize(
    ("bank_name", "bank"),
    [
        ("missing.bnk", build_bank([(17, build_wem(b"\x01\x00\x02\x00"))])),
        ("missing.fsb", fsb5()),
    ],
)
def test_zip_missing_bank_decoder_fails_only_bank(
    tmp_path: Path, bank_name: str, bank: bytes
) -> None:
    root = tmp_path / "install"
    root.mkdir()
    wav = write_wav(tmp_path / "plain.wav")
    _archive(
        root / "partial.zip",
        [
            (bank_name, bank, zipfile.ZIP_STORED),
            ("plain.wav", wav, zipfile.ZIP_STORED),
        ],
    )

    def unavailable() -> object:
        raise DecoderUnavailable("decoder unavailable in test")

    with make_queue() as queue:
        job = submit_scan(
            queue,
            namespace=ProvisionalNamespace("video-games", "known-originals"),
            root=root,
            check_original=originals,
            formats=audio_formats(unavailable),  # type: ignore[arg-type]
        )
        assert queue.drain(JOB_HANG_SECONDS)
        scan = queue.snapshot(job).result
    assert isinstance(scan, ScanResult)
    bank_failures = {
        failure
        for key, failure in scan.failures.items()
        if str(key).startswith(f"partial.zip::{bank_name}")
    }
    assert bank_failures
    assert all(failure.kind == ScanFailureKind.UNSUPPORTED for failure in bank_failures)
    assert {segment.id for segment in scan.segments} == {"zip:partial.zip::plain.wav"}


def test_zip_decoder_unavailable_during_speech_fails_only_bank_sounds(
    tmp_path: Path,
) -> None:
    root = tmp_path / "install"
    root.mkdir()
    bank = build_bank([(17, build_wem(b"\x01\x00\x02\x00"))])
    _archive(
        root / "voices.zip",
        [
            ("voice.bnk", bank, zipfile.ZIP_STORED),
            ("plain.wav", write_wav(tmp_path / "plain.wav"), zipfile.ZIP_STORED),
        ],
    )
    provider: list[Callable[[], VgmstreamDecoder] | None] = [stand_in_provider()]

    def current_provider() -> VgmstreamDecoder:
        active = provider[0]
        if active is not None:
            return active()
        raise DecoderUnavailable("decoder unavailable in test")

    formats = audio_formats(current_provider)
    pipeline = speech_pipeline(FakeRecognizer(), FakeAligner())
    namespace = ProvisionalNamespace("video-games", "known-originals")
    with make_queue() as queue:
        scan_job = submit_scan(
            queue,
            namespace=namespace,
            root=root,
            check_original=originals,
            formats=formats,
        )
        assert queue.drain(JOB_HANG_SECONDS)
        scan = queue.snapshot(scan_job).result
        assert isinstance(scan, ScanResult)
        provider[0] = None
        speech_job = submit_speech_analysis(
            queue,
            namespace=namespace,
            scan=scan,
            root=root,
            check_original=originals,
            plan=SpeechPlan(engine="parakeet", models=(), signature=pipeline.signature),
            performance=PerformanceSettings(RecommendedSettings(2, 2, 1)),
            pipeline_factory=lambda _plan: pipeline,
            formats=formats,
        )
        assert queue.drain(JOB_HANG_SECONDS)
        speech = queue.snapshot(speech_job).result
    assert isinstance(speech, SpeechScanResult)
    assert speech.assessments["zip:voices.zip::voice.bnk::17"].kind == (
        SpeechAssessmentKind.FAILED
    )
    assert speech.assessments["zip:voices.zip::plain.wav"].kind != (
        SpeechAssessmentKind.FAILED
    )


def test_zip_rescan_retains_failure_inside_bank(tmp_path: Path) -> None:
    root = tmp_path / "install"
    root.mkdir()
    bank = build_bank([(17, b"not Wwise media")])
    _archive(
        root / "partial.zip",
        [("bad.bnk", bank, zipfile.ZIP_STORED)],
    )
    formats = audio_formats(stand_in_provider())
    namespace = ProvisionalNamespace("video-games", "known-originals")
    with make_queue() as queue:
        first_job = submit_scan(
            queue,
            namespace=namespace,
            root=root,
            check_original=originals,
            formats=formats,
        )
        assert queue.drain(JOB_HANG_SECONDS)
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
        assert queue.drain(JOB_HANG_SECONDS)
        second = queue.snapshot(second_job).result
    assert isinstance(second, ScanResult)
    failure_key = SourceAssetId("partial.zip::bad.bnk::17")
    assert second.failures[failure_key].kind == ScanFailureKind.UNSUPPORTED


def test_zip_refuses_entry_identity_conflict_with_embedded_bank(
    tmp_path: Path,
) -> None:
    root = tmp_path / "install"
    root.mkdir()
    _archive(
        root / "identities.zip",
        [
            ("sound.bnk", build_bank([(17, build_wem())]), zipfile.ZIP_STORED),
            (
                "sound.bnk::something.wav",
                write_wav(tmp_path / "conflict.wav"),
                zipfile.ZIP_STORED,
            ),
        ],
    )
    with make_queue() as queue:
        job = submit_scan(
            queue,
            namespace=ProvisionalNamespace("video-games", "known-originals"),
            root=root,
            check_original=originals,
            formats=audio_formats(stand_in_provider()),
        )
        assert queue.drain(JOB_HANG_SECONDS)
        scan = queue.snapshot(job).result
    assert isinstance(scan, ScanResult)
    assert {segment.id for segment in scan.segments} == {
        "zip:identities.zip::sound.bnk::17"
    }
    conflict = SourceAssetId("identities.zip::sound.bnk::something.wav")
    assert scan.failures[conflict].kind == ScanFailureKind.UNSUPPORTED


def test_zip_fmod_and_chained_fsb_stage_each_inner_bank_slice(tmp_path: Path) -> None:
    root = tmp_path / "install"
    root.mkdir()
    first = fsb5(marker(["0100"]))
    second = fsb5(marker(["010002000300"]))
    archive = root / "multi.zip"
    _archive(
        archive,
        [
            ("multi.bank", fmod_container([first, second]), zipfile.ZIP_STORED),
            ("chained.fsb", first + second, zipfile.ZIP_STORED),
        ],
    )
    with make_queue() as queue:
        job = submit_scan(
            queue,
            namespace=ProvisionalNamespace("video-games", "known-originals"),
            root=root,
            check_original=originals,
            formats=audio_formats(stand_in_provider()),
        )
        assert queue.drain(JOB_HANG_SECONDS)
        scan = queue.snapshot(job).result
    assert isinstance(scan, ScanResult)
    assert {
        segment.id: scan.audio[segment.id].pcm.frames for segment in scan.segments
    } == {
        "zip:multi.zip::multi.bank::0/1": 1,
        "zip:multi.zip::multi.bank::1/1": 3,
        "zip:multi.zip::chained.fsb::0/1": 1,
        "zip:multi.zip::chained.fsb::1/1": 3,
    }


def test_zip_separate_staged_banks_keep_distinct_speech_cache_entries(
    tmp_path: Path,
) -> None:
    root = tmp_path / "install"
    root.mkdir()
    archive = root / "banks.zip"
    _archive(
        archive,
        [
            (
                "a.fsb",
                fsb5(marker(["0100", "01000200"])),
                zipfile.ZIP_STORED,
            ),
            (
                "dir/v.fsb",
                fsb5(marker(["010002000300", "0100020003000400"])),
                zipfile.ZIP_STORED,
            ),
        ],
    )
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
        assert queue.drain(JOB_HANG_SECONDS)
        scan = queue.snapshot(job).result
        assert isinstance(scan, ScanResult)
        assert {
            segment.id: scan.audio[segment.id].pcm.frames for segment in scan.segments
        } == {
            "zip:banks.zip::a.fsb::0/1": 1,
            "zip:banks.zip::a.fsb::0/2": 2,
            "zip:banks.zip::dir/v.fsb::0/1": 3,
            "zip:banks.zip::dir/v.fsb::0/2": 4,
        }
        speech_job = submit_speech_analysis(
            queue,
            namespace=namespace,
            scan=scan,
            root=root,
            check_original=originals,
            plan=SpeechPlan(engine="parakeet", models=(), signature=pipeline.signature),
            performance=PerformanceSettings(RecommendedSettings(2, 2, 1)),
            pipeline_factory=lambda _plan: pipeline,
            formats=formats,
        )
        assert queue.drain(JOB_HANG_SECONDS)
        speech = queue.snapshot(speech_job).result
    assert isinstance(speech, SpeechScanResult)
    assert set(speech.assessments) == {segment.id for segment in scan.segments}
    assert all(
        assessment.kind
        not in {SpeechAssessmentKind.FAILED, SpeechAssessmentKind.STALE_SOURCE}
        for assessment in speech.assessments.values()
    )


def test_zip_releases_each_embedded_stage_after_its_sounds(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "install"
    root.mkdir()
    archive = root / "multi.zip"
    _archive(
        archive,
        [
            (
                "multi.bank",
                fmod_container([fsb5(marker(["0100", "01000200"])) for _ in range(3)]),
                zipfile.ZIP_STORED,
            )
        ],
    )
    namespace = ProvisionalNamespace("video-games", "known-originals")
    formats = audio_formats(stand_in_provider())
    pipeline = speech_pipeline(FakeRecognizer(), FakeAligner())
    paths: list[Path] = []
    entry_paths: list[Path] = []
    prior_stage_path: Path | None = None
    original_stage = cast(
        Callable[..., Any], getattr(speech_module, "stage_inner_bank")
    )
    first_stage_failed = False
    observations: list[tuple[bool, bool]] = []

    def stage(copied: EmbeddedEntryCopy, sound: Any, **kwargs: Any) -> Any:
        nonlocal first_stage_failed, prior_stage_path
        inner = getattr(sound, "inner")
        if inner.key == "0" and not first_stage_failed:
            first_stage_failed = True
            raise OSError("synthetic staging failure")
        staged = original_stage(copied, sound, **kwargs)
        entry_paths.append(copied.path)
        if prior_stage_path is not None:
            observations.append((not prior_stage_path.exists(), copied.path.exists()))
        prior_stage_path = staged.path
        paths.append(staged.path)
        return staged

    monkeypatch.setattr(speech_module, "stage_inner_bank", stage)
    with make_queue() as queue:
        scan_job = submit_scan(
            queue,
            namespace=namespace,
            root=root,
            check_original=originals,
            formats=formats,
        )
        assert queue.drain(JOB_HANG_SECONDS)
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
            logical_cpu_count=4,
            max_in_flight_seconds=120,
        )
        assert queue.drain(JOB_HANG_SECONDS)
        speech = queue.snapshot(speech_job).result
    assert isinstance(speech, SpeechScanResult)
    assert paths
    assert all(not stage_path.exists() for stage_path in paths)
    assert all(not entry_path.exists() for entry_path in entry_paths)
    assert observations and all(
        stage_gone and entry_live for stage_gone, entry_live in observations
    )
    assert all(
        speech.assessments[f"zip:multi.zip::multi.bank::{bank}/{index}"].kind
        == (
            SpeechAssessmentKind.FAILED
            if bank == 0
            else SpeechAssessmentKind.SPEECH_RECOGNIZED
        )
        for bank in range(3)
        for index in range(1, 3)
    )


def test_zip_keeps_shared_embedded_stage_until_all_workers_finish(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "install"
    root.mkdir()
    _archive(
        root / "multi.zip",
        [
            (
                "multi.bank",
                fmod_container([fsb5(marker(["0100", "01000200"])) for _ in range(2)]),
                zipfile.ZIP_STORED,
            )
        ],
    )
    namespace = ProvisionalNamespace("video-games", "known-originals")
    formats = audio_formats(stand_in_provider())
    pipeline = speech_pipeline(FakeRecognizer(), FakeAligner())
    first_open = Event()
    second_staged = Event()
    open_guard = Lock()
    observations: list[bool] = []
    staged_banks: list[bool] = []
    original_stage = cast(
        Callable[..., Any], getattr(speech_module, "stage_inner_bank")
    )

    class HeldStage:
        def __init__(self, bank: Any, first: bool) -> None:
            self.bank = bank
            self.path = cast(Any, bank).path
            self.first = first

        def count(
            self,
            *,
            cancelled: Callable[[], bool] | None = None,
            first_needed: bool = False,
        ) -> int:
            return cast(int, self.bank.count(cancelled=cancelled))

        def open(
            self, index: int, *, cancelled: Callable[[], bool] | None = None
        ) -> Any:
            with open_guard:
                hold_open = self.first and not first_open.is_set()
                if hold_open:
                    first_open.set()
            if hold_open:
                # Let the other worker finish this bank and stage the next one.
                if not second_staged.wait(5):
                    observations.append(False)
                else:
                    observations.append(self.path.exists())
            return self.bank.open(index, cancelled=cancelled)

        def close(self) -> None:
            self.bank.close()

    def stage(copied: EmbeddedEntryCopy, sound: Any, **kwargs: Any) -> Any:
        bank = original_stage(copied, sound, **kwargs)
        first = not staged_banks
        staged_banks.append(first)
        if not first:
            second_staged.set()
        return HeldStage(bank, first)

    monkeypatch.setattr(speech_module, "stage_inner_bank", stage)
    with make_queue() as queue:
        scan_job = submit_scan(
            queue,
            namespace=namespace,
            root=root,
            check_original=originals,
            formats=formats,
        )
        assert queue.drain(JOB_HANG_SECONDS)
        scan = queue.snapshot(scan_job).result
        assert isinstance(scan, ScanResult)
        speech_job = submit_speech_analysis(
            queue,
            namespace=namespace,
            scan=scan,
            root=root,
            check_original=originals,
            plan=SpeechPlan(engine="parakeet", models=(), signature=pipeline.signature),
            performance=PerformanceSettings(RecommendedSettings(2, 2, 1)),
            pipeline_factory=lambda _plan: pipeline,
            formats=formats,
            logical_cpu_count=4,
            max_in_flight_seconds=120,
        )
        assert queue.drain(JOB_HANG_SECONDS)
        speech = queue.snapshot(speech_job).result
    assert first_open.is_set()
    assert observations == [True]
    assert isinstance(speech, SpeechScanResult)
    assert all(
        assessment.kind == SpeechAssessmentKind.SPEECH_RECOGNIZED
        for assessment in speech.assessments.values()
    )


def test_embedded_copy_format_failure_is_scoped_to_that_sound(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "install"
    root.mkdir()
    _archive(
        root / "partial.zip",
        [
            ("bad.fsb", fsb5(), zipfile.ZIP_STORED),
            ("plain.wav", write_wav(tmp_path / "plain.wav"), zipfile.ZIP_STORED),
        ],
    )

    def fail_copy(*_args: object, **_kwargs: object) -> None:
        raise UnsupportedFormat("synthetic changed entry")

    monkeypatch.setattr(readers_module, "EmbeddedEntryCopy", fail_copy)
    with make_queue() as queue:
        job = submit_scan(
            queue,
            namespace=ProvisionalNamespace("video-games", "known-originals"),
            root=root,
            check_original=originals,
            formats=audio_formats(stand_in_provider()),
        )
        assert queue.drain(JOB_HANG_SECONDS)
        snapshot = queue.snapshot(job)
        scan = snapshot.result
    assert isinstance(scan, ScanResult), (snapshot.state, snapshot.detail)
    assert {segment.id for segment in scan.segments} == {"zip:partial.zip::plain.wav"}
    assert SourceAssetId("partial.zip::bad.fsb::0") in scan.failures


def test_zip_bank_listing_propagates_unstable_copy(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    archive_path = tmp_path / "changing.zip"
    _archive(archive_path, [("bank.fsb", fsb5(), zipfile.ZIP_STORED)])

    def unstable(*_args: object, **_kwargs: object) -> None:
        raise UnstableSourceError("synthetic source changed")

    monkeypatch.setattr(archives_module, "copy_blocks", unstable)
    zip_fmt = next(fmt for fmt in audio_formats() if fmt.id == "zip")
    assert zip_fmt.sounds is not None
    with archive_path.open("rb") as stream:
        with pytest.raises(UnstableSourceError):
            zip_fmt.sounds(stream, archive_path.stat().st_size)


def test_zip_embedded_copy_oserror_is_scoped_to_bank_entry(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "install"
    root.mkdir()
    _archive(
        root / "partial.zip",
        [
            (
                "bad.bnk",
                build_bank([(17, build_wem()), (18, build_wem())]),
                zipfile.ZIP_STORED,
            ),
            ("good.bnk", build_bank([(19, build_wem())]), zipfile.ZIP_STORED),
            ("plain.wav", write_wav(tmp_path / "plain.wav"), zipfile.ZIP_STORED),
        ],
    )
    real_copy = cast(
        Callable[..., EmbeddedEntryCopy], getattr(readers_module, "EmbeddedEntryCopy")
    )
    failed_attempts = 0

    def fail_bad_entry(
        copy_entry: object,
        source: object,
        entry: object,
        **kwargs: object,
    ) -> EmbeddedEntryCopy:
        nonlocal failed_attempts
        if getattr(entry, "key", None) == "bad.bnk":
            failed_attempts += 1
            raise OSError("synthetic bank copy failure")
        return real_copy(copy_entry, source, entry, **kwargs)

    monkeypatch.setattr(readers_module, "EmbeddedEntryCopy", fail_bad_entry)
    with make_queue() as queue:
        job = submit_scan(
            queue,
            namespace=ProvisionalNamespace("video-games", "known-originals"),
            root=root,
            check_original=originals,
            formats=audio_formats(stand_in_provider()),
        )
        assert queue.drain(JOB_HANG_SECONDS)
        scan = queue.snapshot(job).result
    assert isinstance(scan, ScanResult)
    assert failed_attempts == 1
    assert {segment.id for segment in scan.segments} == {
        "zip:partial.zip::good.bnk::19",
        "zip:partial.zip::plain.wav",
    }
    assert scan.failures[SourceAssetId("partial.zip::bad.bnk::17")].kind == (
        ScanFailureKind.INACCESSIBLE
    )
    assert scan.failures[SourceAssetId("partial.zip::bad.bnk::18")].kind == (
        ScanFailureKind.INACCESSIBLE
    )


def test_zip_embedded_stage_oserror_is_scoped_to_bank(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "install"
    root.mkdir()
    _archive(
        root / "partial.zip",
        [
            ("bad.fsb", fsb5(), zipfile.ZIP_STORED),
            ("good.bnk", build_bank([(19, build_wem())]), zipfile.ZIP_STORED),
            ("plain.wav", write_wav(tmp_path / "plain.wav"), zipfile.ZIP_STORED),
        ],
    )
    stage = getattr(scan_job_module, "stage_inner_bank")

    def fail_bad_stage(
        copied: object, sound: object, *, cancelled: Callable[[], bool]
    ) -> object:
        if getattr(copied, "path").name == "bank.bin" and getattr(copied, "size") > 0:
            if getattr(getattr(sound, "inner"), "key", None) == "0":
                raise OSError("synthetic stage failure")
        return stage(copied, sound, cancelled=cancelled)

    monkeypatch.setattr(scan_job_module, "stage_inner_bank", fail_bad_stage)
    with make_queue() as queue:
        job = submit_scan(
            queue,
            namespace=ProvisionalNamespace("video-games", "known-originals"),
            root=root,
            check_original=originals,
            formats=audio_formats(stand_in_provider()),
        )
        assert queue.drain(JOB_HANG_SECONDS)
        scan = queue.snapshot(job).result
    assert isinstance(scan, ScanResult)
    assert {segment.id for segment in scan.segments} == {
        "zip:partial.zip::good.bnk::19",
        "zip:partial.zip::plain.wav",
    }
    assert scan.failures[SourceAssetId("partial.zip::bad.fsb::0")].kind == (
        ScanFailureKind.INACCESSIBLE
    )


def test_zip_embedded_copy_unstable_source_marks_archive_unstable_in_scan(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "install"
    root.mkdir()
    _archive(
        root / "changing.zip",
        [("bank.bnk", build_bank([(17, build_wem())]), zipfile.ZIP_STORED)],
    )
    real_copy = cast(
        Callable[..., EmbeddedEntryCopy], getattr(readers_module, "EmbeddedEntryCopy")
    )

    def unstable_copy(
        copy_entry: object,
        source: object,
        entry: object,
        **kwargs: object,
    ) -> EmbeddedEntryCopy:
        if getattr(entry, "key", None) == "bank.bnk":
            raise UnstableSourceError("synthetic source changed during read")
        return real_copy(copy_entry, source, entry, **kwargs)

    monkeypatch.setattr(readers_module, "EmbeddedEntryCopy", unstable_copy)
    with make_queue() as queue:
        job = submit_scan(
            queue,
            namespace=ProvisionalNamespace("video-games", "known-originals"),
            root=root,
            check_original=originals,
            formats=audio_formats(stand_in_provider()),
        )
        assert queue.drain(JOB_HANG_SECONDS)
        scan = queue.snapshot(job).result
    assert isinstance(scan, ScanResult)
    assert scan.failures[SourceAssetId("changing.zip")].kind == ScanFailureKind.UNSTABLE


def test_zip_changed_bank_entries_before_speech_are_stale(tmp_path: Path) -> None:
    root = tmp_path / "install"
    root.mkdir()
    archive = root / "banks.zip"
    bnk = build_bank([(17, build_wem(b"\x01\x00\x02\x00"))])
    _archive(
        archive,
        [
            ("voice.bnk", bnk, zipfile.ZIP_STORED),
            ("voice.fsb", fsb5(marker(["0100"])), zipfile.ZIP_STORED),
        ],
    )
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
        assert queue.drain(JOB_HANG_SECONDS)
        scan = queue.snapshot(scan_job).result
        assert isinstance(scan, ScanResult)
        _archive(
            archive,
            [
                (
                    "voice.bnk",
                    build_bank([(17, build_wem(b"\x03\x00\x04\x00"))]),
                    zipfile.ZIP_STORED,
                ),
                ("voice.fsb", fsb5(marker(["0300"])), zipfile.ZIP_STORED),
            ],
        )
        speech_job = submit_speech_analysis(
            queue,
            namespace=namespace,
            scan=scan,
            root=root,
            check_original=originals,
            plan=SpeechPlan(engine="parakeet", models=(), signature=pipeline.signature),
            performance=PerformanceSettings(RecommendedSettings(2, 2, 1)),
            pipeline_factory=lambda _plan: pipeline,
            formats=formats,
        )
        assert queue.drain(JOB_HANG_SECONDS)
        speech = queue.snapshot(speech_job).result
    assert isinstance(speech, SpeechScanResult)
    bank_ids = {segment.id for segment in scan.segments}
    assert bank_ids == {
        "zip:banks.zip::voice.bnk::17",
        "zip:banks.zip::voice.fsb::0/1",
    }
    assert all(
        speech.assessments[key].kind == SpeechAssessmentKind.STALE_SOURCE
        for key in bank_ids
    )


def test_zip_cancel_during_embedded_bank_copy_cancels_scan(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "install"
    root.mkdir()
    _archive(
        root / "banks.zip",
        [("voice.fsb", fsb5(), zipfile.ZIP_STORED)],
    )
    entered_copy = Event()
    allow_copy = Event()
    copy_stopped = Event()
    original_copy = cast(Callable[..., None], getattr(archives_module, "copy_blocks"))

    def cancel_during_copy(*args: object, **kwargs: object) -> None:
        entered_copy.set()
        assert allow_copy.wait(5)
        try:
            original_copy(*args, **kwargs)
        except ReadCancelled:
            copy_stopped.set()
            raise

    # The worker is held inside the copy until its submitted job can be cancelled.
    monkeypatch.setattr(archives_module, "copy_blocks", cancel_during_copy)
    with make_queue() as queue:
        job = submit_scan(
            queue,
            namespace=ProvisionalNamespace("video-games", "known-originals"),
            root=root,
            check_original=originals,
            formats=audio_formats(stand_in_provider()),
        )
        assert entered_copy.wait(5)
        assert queue.cancel(job)
        allow_copy.set()
        assert queue.drain(JOB_HANG_SECONDS)
        snapshot = queue.snapshot(job)
    assert snapshot.state == JobState.CANCELLED
    assert copy_stopped.is_set()


@pytest.mark.parametrize(
    ("bank_name", "bank"),
    [
        ("voice.bnk", build_bank([(17, build_wem(b"\x01\x00\x02\x00"))])),
        ("voice.fsb", fsb5(marker(["0100"]))),
    ],
)
def test_zip_cancel_during_speech_embedded_bank_copy_cleans_temporary_directories(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    bank_name: str,
    bank: bytes,
) -> None:
    temp_root = tmp_path / "bank-temp"
    temp_root.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(temp_root))
    created: list[Path] = []
    real_temporary_directory = cast(
        Callable[..., tempfile.TemporaryDirectory[str]],
        tempfile.TemporaryDirectory,
    )

    def tracking_temporary_directory(
        *args: object, **kwargs: object
    ) -> tempfile.TemporaryDirectory[str]:
        directory = real_temporary_directory(*args, **kwargs)
        created.append(Path(directory.name))
        return directory

    monkeypatch.setattr(tempfile, "TemporaryDirectory", tracking_temporary_directory)
    root = tmp_path / "install"
    root.mkdir()
    _archive(root / "banks.zip", [(bank_name, bank, zipfile.ZIP_STORED)])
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
        assert queue.drain(JOB_HANG_SECONDS)
        scan = queue.snapshot(scan_job).result
        assert isinstance(scan, ScanResult)

        real_copy = cast(
            Callable[..., EmbeddedEntryCopy],
            getattr(readers_module, "EmbeddedEntryCopy"),
        )
        job_id: list[str] = []
        job_ready = Event()
        entered_read_copy = Event()
        copy_stopped = Event()

        def cancel_in_read_copy(
            copy_entry: object,
            source: object,
            entry: object,
            **kwargs: object,
        ) -> EmbeddedEntryCopy:
            def cancel_copy(
                source_stream: object,
                sound: object,
                write: object,
                **copy_kwargs: object,
            ) -> None:
                entered_read_copy.set()
                assert job_ready.wait(5)
                assert queue.cancel(job_id[0])
                try:
                    cast(Callable[..., None], copy_entry)(
                        source_stream, sound, write, **copy_kwargs
                    )
                except ReadCancelled:
                    copy_stopped.set()
                    raise

            return real_copy(
                cancel_copy,
                source,
                entry,
                **kwargs,
            )

        monkeypatch.setattr(readers_module, "EmbeddedEntryCopy", cancel_in_read_copy)
        speech_job = submit_speech_analysis(
            queue,
            namespace=namespace,
            scan=scan,
            root=root,
            check_original=originals,
            plan=SpeechPlan(engine="parakeet", models=(), signature=pipeline.signature),
            performance=PerformanceSettings(RecommendedSettings(2, 2, 1)),
            pipeline_factory=lambda _plan: pipeline,
            formats=formats,
        )
        job_id.append(speech_job)
        job_ready.set()
        assert entered_read_copy.wait(5)
        assert queue.drain(JOB_HANG_SECONDS)
        snapshot = queue.snapshot(speech_job)

    assert snapshot.state == JobState.CANCELLED
    assert copy_stopped.is_set()
    assert created
    assert all(path.parent == temp_root for path in created)
    assert all(not path.exists() for path in created)


@pytest.mark.parametrize("outcome", ["success", "failure", "cancelled"])
def test_zip_bank_temporary_directories_are_cleaned_for_all_outcomes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, outcome: str
) -> None:
    temp_root = tmp_path / "bank-temp"
    temp_root.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(temp_root))
    created: list[Path] = []
    real_temporary_directory = cast(
        Callable[..., tempfile.TemporaryDirectory[str]],
        tempfile.TemporaryDirectory,
    )

    def tracking_temporary_directory(
        *args: object, **kwargs: object
    ) -> tempfile.TemporaryDirectory[str]:
        directory = real_temporary_directory(*args, **kwargs)
        created.append(Path(directory.name))
        return directory

    monkeypatch.setattr(tempfile, "TemporaryDirectory", tracking_temporary_directory)
    root = tmp_path / "install"
    root.mkdir()
    good = build_bank([(17, build_wem(b"\x01\x00\x02\x00"))])
    members = (
        [
            ("first.bnk", good, zipfile.ZIP_STORED),
            ("second.fsb", fsb5(), zipfile.ZIP_STORED),
        ]
        if outcome == "success"
        else [
            ("bad.bnk", b"not a parseable bank", zipfile.ZIP_STORED),
            ("good.bnk", good, zipfile.ZIP_STORED),
        ]
    )
    _archive(root / "banks.zip", members)
    entered_copy = Event()
    allow_copy = Event()
    original_copy = cast(Callable[..., None], getattr(archives_module, "copy_blocks"))
    pipeline = speech_pipeline(FakeRecognizer(), FakeAligner())
    namespace = ProvisionalNamespace("video-games", "known-originals")
    formats = audio_formats(stand_in_provider())

    def controlled_copy(*args: object, **kwargs: object) -> None:
        if outcome == "cancelled":
            entered_copy.set()
            assert allow_copy.wait(5)
        original_copy(*args, **kwargs)

    if outcome == "cancelled":
        monkeypatch.setattr(archives_module, "copy_blocks", controlled_copy)
    with make_queue() as queue:
        job = submit_scan(
            queue,
            namespace=namespace,
            root=root,
            check_original=originals,
            formats=formats,
        )
        if outcome == "cancelled":
            assert entered_copy.wait(5)
            assert queue.cancel(job)
            allow_copy.set()
        assert queue.drain(JOB_HANG_SECONDS)
        snapshot = queue.snapshot(job)
        if outcome == "success":
            assert isinstance(snapshot.result, ScanResult)
            speech_job = submit_speech_analysis(
                queue,
                namespace=namespace,
                scan=snapshot.result,
                root=root,
                check_original=originals,
                plan=SpeechPlan(
                    engine="parakeet", models=(), signature=pipeline.signature
                ),
                performance=PerformanceSettings(RecommendedSettings(2, 2, 1)),
                pipeline_factory=lambda _plan: pipeline,
                formats=formats,
            )
            assert queue.drain(JOB_HANG_SECONDS)
            assert isinstance(queue.snapshot(speech_job).result, SpeechScanResult)
    assert created
    assert all(path.parent == temp_root for path in created)
    assert all(not path.exists() for path in created)
    if outcome == "cancelled":
        assert snapshot.state == JobState.CANCELLED
    elif outcome == "success":
        assert isinstance(snapshot.result, ScanResult)
    else:
        assert isinstance(snapshot.result, ScanResult)
        assert SourceAssetId("banks.zip::bad.bnk") in snapshot.result.failures


def test_one_zipfile_per_scan_and_speech_archive_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "install"
    root.mkdir()
    wav = write_wav(tmp_path / "voice.wav", data=b"\x01\x02" * 3000)
    archive = root / "voices.zip"
    _archive(
        archive,
        [(f"voice-{index}.wav", wav, zipfile.ZIP_DEFLATED) for index in range(3)],
    )
    zipfile_module = getattr(zip_archive, "zipfile")
    original = cast(Callable[..., zipfile.ZipFile], getattr(zipfile_module, "ZipFile"))
    calls = 0

    def count_zipfile(*args: object, **kwargs: object) -> zipfile.ZipFile:
        nonlocal calls
        calls += 1
        return original(*args, **kwargs)

    monkeypatch.setattr(zipfile_module, "ZipFile", count_zipfile)
    namespace = ProvisionalNamespace("video-games", "known-originals")
    formats = audio_formats()
    pipeline = speech_pipeline(FakeRecognizer(), FakeAligner())
    with make_queue() as queue:
        scan_job = submit_scan(
            queue,
            namespace=namespace,
            root=root,
            check_original=originals,
            formats=formats,
        )
        assert queue.drain(JOB_HANG_SECONDS)
        scan = queue.snapshot(scan_job).result
        assert isinstance(scan, ScanResult)
        assert calls == 2
        calls = 0
        speech_job = submit_speech_analysis(
            queue,
            namespace=namespace,
            scan=scan,
            root=root,
            check_original=originals,
            plan=SpeechPlan(engine="parakeet", models=(), signature=pipeline.signature),
            performance=PerformanceSettings(RecommendedSettings(2, 2, 1)),
            pipeline_factory=lambda _plan: pipeline,
            formats=formats,
        )
        assert queue.drain(JOB_HANG_SECONDS)
        speech = queue.snapshot(speech_job).result
    assert isinstance(speech, SpeechScanResult)
    assert len(speech.analyses) == 3
    assert calls == 1


def test_zip_mp3_and_compressed_wav_match_loose_readers_and_speech(
    tmp_path: Path,
) -> None:
    root = tmp_path / "install"
    root.mkdir()
    mp3 = _mp3()
    adpcm = _adpcm_wav()
    # The declared ID3 body exceeds the MP3 detection head, forcing suffix
    # recognition while leaving the native MP3 reader's input valid.
    body_size = 2000
    size_bytes = bytes(((body_size >> shift) & 0x7F) for shift in (21, 14, 7, 0))
    tagged_mp3 = b"ID3\x04\x00\x00" + size_bytes + bytes(body_size) + mp3
    damaged_mp3 = mp3[:-5]
    (root / "loose.mp3").write_bytes(mp3)
    (root / "loose.wav").write_bytes(adpcm)
    archive = root / "voices.zip"
    _archive(
        archive,
        [
            ("stored.mp3", mp3, zipfile.ZIP_STORED),
            ("deflated.bin", mp3, zipfile.ZIP_DEFLATED),
            ("large-tag.mp3", tagged_mp3, zipfile.ZIP_STORED),
            ("stored.wav", adpcm, zipfile.ZIP_STORED),
            ("deflated.wav", adpcm, zipfile.ZIP_DEFLATED),
            ("broken.mp3", damaged_mp3, zipfile.ZIP_DEFLATED),
        ],
    )
    formats = audio_formats()
    namespace = ProvisionalNamespace("video-games", "known-originals")
    pipeline = speech_pipeline(FakeRecognizer(), FakeAligner())
    with make_queue() as queue:
        scan_job = submit_scan(
            queue,
            namespace=namespace,
            root=root,
            check_original=originals,
            formats=formats,
        )
        assert queue.drain(JOB_HANG_SECONDS)
        scan = queue.snapshot(scan_job).result
        assert isinstance(scan, ScanResult)
        expected = {
            "zip:voices.zip::stored.mp3": ("mp3", scan.audio["mp3:loose.mp3"]),
            "zip:voices.zip::deflated.bin": ("mp3", scan.audio["mp3:loose.mp3"]),
            "zip:voices.zip::large-tag.mp3": ("mp3", scan.audio["mp3:loose.mp3"]),
            "zip:voices.zip::stored.wav": (
                "wav-ima-adpcm",
                scan.audio["wav:loose.wav"],
            ),
            "zip:voices.zip::deflated.wav": (
                "wav-ima-adpcm",
                scan.audio["wav:loose.wav"],
            ),
        }
        assert {
            key: (scan.audio[key].native_encoding, scan.audio[key].pcm)
            for key in expected
        } == {key: (encoding, loose.pcm) for key, (encoding, loose) in expected.items()}
        assert SourceAssetId("voices.zip::broken.mp3") in scan.failures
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
        assert queue.drain(JOB_HANG_SECONDS)
        speech = queue.snapshot(speech_job).result
    assert isinstance(speech, SpeechScanResult)
    assert set(speech.analyses) == set(expected) | {"mp3:loose.mp3", "wav:loose.wav"}
    assert all(
        speech.assessments[key].kind == SpeechAssessmentKind.SPEECH_RECOGNIZED
        for key in expected
    )
    assert all(
        assessment.kind
        not in (SpeechAssessmentKind.FAILED, SpeechAssessmentKind.STALE_SOURCE)
        for assessment in speech.assessments.values()
    )


def test_zip_speech_reads_sound_and_detects_changed_archive(tmp_path: Path) -> None:
    root = tmp_path / "install"
    root.mkdir()
    fixtures = tmp_path / "fixtures"
    fixtures.mkdir()
    wav_path = fixtures / "speech.wav"
    wav = write_wav(wav_path, data=b"\x01\x02" * 3000)
    archive = root / "voices.zip"
    _archive(archive, [("part::voice.wav", wav, zipfile.ZIP_DEFLATED)])
    formats = audio_formats()
    namespace = ProvisionalNamespace("video-games", "known-originals")
    pipeline = speech_pipeline(FakeRecognizer(), FakeAligner())
    with make_queue() as queue:
        scan_job = submit_scan(
            queue,
            namespace=namespace,
            root=root,
            check_original=originals,
            formats=formats,
        )
        assert queue.drain(JOB_HANG_SECONDS)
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
        assert queue.drain(JOB_HANG_SECONDS)
        speech = queue.snapshot(speech_job).result
    assert isinstance(speech, SpeechScanResult)
    assert "zip:voices.zip::part::voice.wav" in speech.analyses
    _archive(archive, [("part::voice.wav", wav + b"\0", zipfile.ZIP_DEFLATED)])
    with make_queue() as queue:
        stale_job = submit_speech_analysis(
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
        assert queue.drain(JOB_HANG_SECONDS)
        stale = queue.snapshot(stale_job).result
    assert isinstance(stale, SpeechScanResult)
    assert (
        stale.assessments["zip:voices.zip::part::voice.wav"].kind.value
        == "stale-source"
    )


def test_zip_reports_unreadable_entries_but_keeps_other_sounds(tmp_path: Path) -> None:
    root = tmp_path / "install"
    root.mkdir()
    fixtures = tmp_path / "fixtures"
    fixtures.mkdir()
    wav_path = fixtures / "failure.wav"
    wav = write_wav(wav_path)
    archive = root / "voices.zip"
    _archive(
        archive,
        [
            ("good.wav", wav, zipfile.ZIP_STORED),
            ("nested.zip", b"PK\x03\x04not-an-archive", zipfile.ZIP_STORED),
            ("decoder.wem", build_wem(), zipfile.ZIP_STORED),
            ("encrypted.wav", wav, zipfile.ZIP_STORED),
        ],
    )
    raw = bytearray(archive.read_bytes())
    for signature, flags_offset, name_offset, length_offset in (
        (b"PK\x03\x04", 6, 30, 26),
        (b"PK\x01\x02", 8, 46, 28),
    ):
        position = raw.find(signature)
        while position >= 0:
            name_length = struct.unpack_from("<H", raw, position + length_offset)[0]
            if (
                raw[position + name_offset : position + name_offset + name_length]
                == b"encrypted.wav"
            ):
                flags = struct.unpack_from("<H", raw, position + flags_offset)[0]
                struct.pack_into("<H", raw, position + flags_offset, flags | 1)
            position = raw.find(signature, position + 4)
    archive.write_bytes(raw)
    with make_queue() as queue:
        job = submit_scan(
            queue,
            namespace=ProvisionalNamespace("video-games", "known-originals"),
            root=root,
            check_original=originals,
            formats=audio_formats(),
        )
        assert queue.drain(JOB_HANG_SECONDS)
        scan = queue.snapshot(job).result
    assert isinstance(scan, ScanResult)
    assert {segment.id for segment in scan.segments} == {"zip:voices.zip::good.wav"}
    assert SourceAssetId("voices.zip::nested.zip") in scan.failures
    assert SourceAssetId("voices.zip::decoder.wem") in scan.failures
    assert SourceAssetId("voices.zip::encrypted.wav") in scan.failures
    assert (
        scan.failures[SourceAssetId("voices.zip::decoder.wem")].kind.value
        == "unsupported"
    )


def test_corrupt_zip_is_reported_as_archive_failure(tmp_path: Path) -> None:
    root = tmp_path / "install"
    root.mkdir()
    archive = root / "broken.zip"
    archive.write_bytes(b"PK\x03\x04broken")
    with make_queue() as queue:
        job = submit_scan(
            queue,
            namespace=ProvisionalNamespace("video-games", "known-originals"),
            root=root,
            check_original=originals,
            formats=audio_formats(),
        )
        assert queue.drain(JOB_HANG_SECONDS)
        scan = queue.snapshot(job).result
    assert isinstance(scan, ScanResult)
    assert SourceAssetId("broken.zip") in scan.failures


@pytest.mark.parametrize("method", [zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED])
def test_zip_changed_after_fingerprint_is_unstable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, method: int
) -> None:
    root = tmp_path / "install"
    root.mkdir()
    archive = root / "voices.zip"
    _archive(
        archive,
        [("voice.wav", write_wav(tmp_path / "voice.wav"), method)],
    )
    fingerprint = cast(
        Callable[..., ContainerEvidence],
        getattr(scan_job_module, "fingerprint_container"),
    )

    def fingerprint_then_edit(*args: object, **kwargs: object) -> ContainerEvidence:
        evidence = fingerprint(*args, **kwargs)
        before = archive.stat()
        data = bytearray(archive.read_bytes())
        data[0] ^= 1
        archive.write_bytes(data)
        os.utime(archive, ns=(before.st_atime_ns, before.st_mtime_ns))
        return evidence

    monkeypatch.setattr(scan_job_module, "fingerprint_container", fingerprint_then_edit)
    with make_queue() as queue:
        job = submit_scan(
            queue,
            namespace=ProvisionalNamespace("video-games", "known-originals"),
            root=root,
            check_original=originals,
            formats=audio_formats(),
        )
        assert queue.drain(JOB_HANG_SECONDS)
        scan = queue.snapshot(job).result
    assert isinstance(scan, ScanResult)
    assert scan.failures[SourceAssetId("voices.zip")].kind == ScanFailureKind.UNSTABLE


def test_zip_change_after_speech_proof_is_stale(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "install"
    root.mkdir()
    wav = write_wav(tmp_path / "voice.wav", data=b"\x01\x02" * 3000)
    archive = root / "voices.zip"
    _archive(archive, [("voice.wav", wav, zipfile.ZIP_STORED)])
    formats = audio_formats()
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
        assert queue.drain(JOB_HANG_SECONDS)
        scan = queue.snapshot(job).result
    assert isinstance(scan, ScanResult)
    prove = cast(Callable[..., object], getattr(speech_module, "_prove_container"))

    def prove_then_edit(*args: object, **kwargs: object) -> object:
        proof = prove(*args, **kwargs)
        before = archive.stat()
        data = bytearray(archive.read_bytes())
        data[-1] ^= 1
        archive.write_bytes(data)
        os.utime(archive, ns=(before.st_atime_ns, before.st_mtime_ns))
        return proof

    monkeypatch.setattr(speech_module, "_prove_container", prove_then_edit)
    with make_queue() as queue:
        job = submit_speech_analysis(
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
        assert queue.drain(JOB_HANG_SECONDS)
        speech = queue.snapshot(job).result
    assert isinstance(speech, SpeechScanResult)
    assert speech.assessments["zip:voices.zip::voice.wav"].kind.value == "stale-source"


def test_zip_entry_past_eof_fails_only_that_entry(tmp_path: Path) -> None:
    root = tmp_path / "install"
    root.mkdir()
    wav = write_wav(tmp_path / "voice.wav")
    archive = root / "voices.zip"
    _archive(
        archive,
        [("good.wav", wav, zipfile.ZIP_STORED), ("bad.wav", wav, zipfile.ZIP_STORED)],
    )
    data = bytearray(archive.read_bytes())
    for signature, name_offset, size_offset in (
        (b"PK\x03\x04", 30, 18),
        (b"PK\x01\x02", 46, 20),
    ):
        position = data.find(signature)
        while position >= 0:
            length_offset = 26 if signature == b"PK\x03\x04" else 28
            name_length = struct.unpack_from("<H", data, position + length_offset)[0]
            if (
                data[position + name_offset : position + name_offset + name_length]
                == b"bad.wav"
            ):
                struct.pack_into("<I", data, position + size_offset, len(data) * 2)
            position = data.find(signature, position + 4)
    archive.write_bytes(data)
    with make_queue() as queue:
        job = submit_scan(
            queue,
            namespace=ProvisionalNamespace("video-games", "known-originals"),
            root=root,
            check_original=originals,
            formats=audio_formats(),
        )
        assert queue.drain(JOB_HANG_SECONDS)
        scan = queue.snapshot(job).result
    assert isinstance(scan, ScanResult)
    assert {segment.id for segment in scan.segments} == {"zip:voices.zip::good.wav"}
    assert SourceAssetId("voices.zip::bad.wav") in scan.failures


def test_empty_zip_scans_without_failure(tmp_path: Path) -> None:
    root = tmp_path / "install"
    root.mkdir()
    with zipfile.ZipFile(root / "empty.zip", "w"):
        pass
    with make_queue() as queue:
        job = submit_scan(
            queue,
            namespace=ProvisionalNamespace("video-games", "known-originals"),
            root=root,
            check_original=originals,
            formats=audio_formats(),
        )
        assert queue.drain(JOB_HANG_SECONDS)
        scan = queue.snapshot(job).result
    assert isinstance(scan, ScanResult)
    assert not scan.failures
    assert not scan.segments
