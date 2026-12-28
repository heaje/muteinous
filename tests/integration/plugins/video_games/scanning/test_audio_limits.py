from __future__ import annotations

import sys
import zipfile
from pathlib import Path

import pytest

from muteinous.core.audio import limits as limits_module
from muteinous.core.audio.limits import AudioLimits
from muteinous.core.scan import ScanResult
from muteinous.core.speech.analysis import SpeechAssessmentKind
from muteinous.core.speech.results import SpeechScanResult
from muteinous.infrastructure.inference.pipeline import SpeechPlan
from muteinous.infrastructure.persistence.performance_settings import (
    PerformanceSettings,
    RecommendedSettings,
)
from muteinous.infrastructure.storage.scan_persistence import ProvisionalNamespace
from muteinous.infrastructure.tools.vgmstream import VgmstreamDecoder
from muteinous.plugins.video_games.formats.audio.supported import audio_formats
from muteinous.plugins.video_games.scanning.job import submit_scan
from muteinous.plugins.video_games.scanning.speech import submit_speech_analysis
from tests.support.audio_banks import fsb5
from tests.support.scanning import make_queue, originals
from tests.support.speech import FakeAligner, FakeRecognizer, speech_pipeline
from tests.support.wwise import build_wem, stand_in_provider


def _limits(monkeypatch: pytest.MonkeyPatch, **values: int) -> AudioLimits:
    for name in values:
        value_range = (1, 10) if name == "decoder_timeout_seconds" else (1, 4096)
        monkeypatch.setitem(limits_module.LIMIT_RANGES, name, value_range)
    return AudioLimits(**values)


def test_zip_scan_can_raise_and_restore_sound_limit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    low = _limits(monkeypatch, max_sound_bytes=60)
    raised = AudioLimits(max_sound_bytes=4096)
    root = tmp_path / "install"
    root.mkdir()
    archive_path = root / "voices.zip"
    with zipfile.ZipFile(archive_path, "w") as archive:
        archive.writestr("small.wem", build_wem())
        archive.writestr("large.wem", build_wem(bytes(100)))
    namespace = ProvisionalNamespace("video-games", "known-originals")
    reads: list[str] = []
    with make_queue() as queue:
        first_job = submit_scan(
            queue,
            namespace=namespace,
            root=root,
            check_original=originals,
            formats=audio_formats(stand_in_provider(), low),
        )
        assert queue.drain(10)
        first = queue.snapshot(first_job).result
        assert isinstance(first, ScanResult)
        failure = next(
            value for key, value in first.failures.items() if "large.wem" in str(key)
        )
        assert "ZIP audio entry exceeds the 60 bytes limit" in failure.detail
        assert {segment.id for segment in first.segments} == {
            "zip:voices.zip::small.wem"
        }
        second_job = submit_scan(
            queue,
            namespace=namespace,
            root=root,
            check_original=originals,
            formats=audio_formats(stand_in_provider(), raised),
            previous=first,
        )
        assert queue.drain(10)
        second = queue.snapshot(second_job).result
        assert isinstance(second, ScanResult)
        assert {segment.id for segment in second.segments} == {
            "zip:voices.zip::small.wem",
            "zip:voices.zip::large.wem",
        }
        assert not second.failures
        third_job = submit_scan(
            queue,
            namespace=namespace,
            root=root,
            check_original=originals,
            formats=audio_formats(stand_in_provider(), low),
            previous=second,
            on_read=lambda *_args: reads.append("read"),
        )
        assert queue.drain(10)
        third = queue.snapshot(third_job).result
    assert isinstance(third, ScanResult)
    assert {segment.id for segment in third.segments} == {
        "zip:voices.zip::small.wem",
        "zip:voices.zip::large.wem",
    }
    assert not third.failures
    assert reads == []


def test_scan_and_speech_share_configured_sound_and_bank_limits(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    low = _limits(monkeypatch, max_sound_bytes=60, max_bank_bytes=60)
    raised = AudioLimits(max_sound_bytes=4096, max_bank_bytes=4096)
    root = tmp_path / "install"
    root.mkdir()
    (root / "voice.wem").write_bytes(build_wem(bytes(100)))
    (root / "music.fsb").write_bytes(fsb5())
    namespace = ProvisionalNamespace("video-games", "known-originals")
    pipeline = speech_pipeline(FakeRecognizer(), FakeAligner())
    plan = SpeechPlan(engine="parakeet", models=(), signature=pipeline.signature)
    with make_queue() as queue:
        scan_job = submit_scan(
            queue,
            namespace=namespace,
            root=root,
            check_original=originals,
            formats=audio_formats(stand_in_provider(), raised),
        )
        assert queue.drain(10)
        scan = queue.snapshot(scan_job).result
        assert isinstance(scan, ScanResult)
        sound_id = "wem:voice.wem"
        speech_job = submit_speech_analysis(
            queue,
            namespace=namespace,
            scan=scan,
            root=root,
            check_original=originals,
            plan=plan,
            performance=PerformanceSettings(RecommendedSettings(2, 2, 1)),
            pipeline_factory=lambda _plan: pipeline,
            formats=audio_formats(stand_in_provider(), raised),
        )
        assert queue.drain(10)
        success = queue.snapshot(speech_job).result
        assert isinstance(success, SpeechScanResult)
        assert success.assessments[sound_id].kind is not SpeechAssessmentKind.FAILED
        low_speech_job = submit_speech_analysis(
            queue,
            namespace=namespace,
            scan=scan,
            root=root,
            check_original=originals,
            plan=plan,
            performance=PerformanceSettings(RecommendedSettings(2, 2, 1)),
            pipeline_factory=lambda _plan: pipeline,
            formats=audio_formats(stand_in_provider(), low),
        )
        assert queue.drain(10)
        limited_speech = queue.snapshot(low_speech_job).result
    assert isinstance(limited_speech, SpeechScanResult)
    assessment = limited_speech.assessments[sound_id]
    assert assessment.kind is SpeechAssessmentKind.FAILED
    assert assessment.detail is not None
    assert "60 bytes limit" in assessment.detail

    bank_root = tmp_path / "bank-install"
    bank_root.mkdir()
    bank_path = bank_root / "music.fsb"
    bank_path.write_bytes(fsb5())
    with make_queue() as queue:
        low_job = submit_scan(
            queue,
            namespace=namespace,
            root=bank_root,
            check_original=originals,
            formats=audio_formats(stand_in_provider(), low),
        )
        assert queue.drain(10)
        low_scan = queue.snapshot(low_job).result
        raised_job = submit_scan(
            queue,
            namespace=namespace,
            root=bank_root,
            check_original=originals,
            formats=audio_formats(stand_in_provider(), raised),
        )
        assert queue.drain(10)
        raised_scan = queue.snapshot(raised_job).result
    assert isinstance(low_scan, ScanResult)
    assert any(
        "bank exceeds the 60 bytes limit" in failure.detail
        for failure in low_scan.failures.values()
    )
    assert isinstance(raised_scan, ScanResult)
    assert any(
        segment.id.startswith("fsb:music.fsb") for segment in raised_scan.segments
    )


def test_decoder_timeout_limit_reaches_scan_decoder(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    limits = _limits(monkeypatch, decoder_timeout_seconds=1)
    script = tmp_path / "sleep_decoder.py"
    script.write_text("import time; time.sleep(30)\n", encoding="utf-8")
    interpreter = getattr(sys, "_base_executable", sys.executable)

    def decoder() -> VgmstreamDecoder:
        return VgmstreamDecoder((interpreter, "-I", str(script)))

    root = tmp_path / "install"
    root.mkdir()
    (root / "voice.wem").write_bytes(build_wem())
    with make_queue() as queue:
        job = submit_scan(
            queue,
            namespace=ProvisionalNamespace("video-games", "known-originals"),
            root=root,
            check_original=originals,
            formats=audio_formats(decoder, limits),
        )
        assert queue.drain(10)
        result = queue.snapshot(job).result
    assert isinstance(result, ScanResult)
    assert any(
        "1-second time limit" in failure.detail for failure in result.failures.values()
    )
