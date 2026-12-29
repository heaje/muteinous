from __future__ import annotations

import sys
import zlib
from pathlib import Path
from types import ModuleType

import pytest

from muteinous.core.scan import ScanResult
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
from tests.support.iostore import IoStoreFixtureEntry, build_iostore
from tests.support.scanning import make_queue, originals, write_wav
from tests.support.speech import FakeAligner, FakeRecognizer, speech_pipeline
from tests.support.wwise import build_wem, stand_in_provider
from tests.support.wwise_banks import build_bank


def test_iostore_scan_identity_volumes_reuse_and_speech(tmp_path: Path) -> None:
    root = tmp_path / "install"
    root.mkdir()
    first = write_wav(tmp_path / "voice.wav", data=b"\x01\x02" * 3000)
    bank = build_bank([(17, build_wem(b"\x01\x00\x02\x00"))])
    toc, volumes = build_iostore(
        (
            IoStoreFixtureEntry("Sound/voice.wav", first),
            IoStoreFixtureEntry("Sound/bank.bnk", bank),
        ),
        block_size=1024,
    )
    (root / "assets.utoc").write_bytes(toc)
    for index, data in volumes.items():
        name = "assets.ucas" if index == 0 else f"assets_s{index}.ucas"
        (root / name).write_bytes(data)
    namespace = ProvisionalNamespace("video-games", "known-originals")
    formats = audio_formats(stand_in_provider())
    events: list[str] = []
    with make_queue() as queue:
        scan_job = submit_scan(
            queue,
            namespace=namespace,
            root=root,
            check_original=originals,
            formats=formats,
            on_read=lambda fmt, asset: events.append(f"{fmt}:{asset}"),
        )
        assert queue.drain(10)
        scan = queue.snapshot(scan_job).result
        assert isinstance(scan, ScanResult)
        assert {segment.id for segment in scan.segments} == {
            "iostore:assets.utoc::Sound/voice.wav",
            "iostore:assets.utoc::Sound/bank.bnk::17",
        }, scan.failures
        assert all("assets.ucas" not in segment.id for segment in scan.segments)
        events.clear()
        again_job = submit_scan(
            queue,
            namespace=namespace,
            root=root,
            check_original=originals,
            formats=formats,
            previous=scan,
            on_read=lambda fmt, asset: events.append(f"{fmt}:{asset}"),
        )
        assert queue.drain(10)
        again = queue.snapshot(again_job).result
        assert isinstance(again, ScanResult)
        assert again.segments == scan.segments
        assert not events

        pipeline = speech_pipeline(FakeRecognizer(), FakeAligner())
        speech_job = submit_speech_analysis(
            queue,
            namespace=namespace,
            scan=again,
            root=root,
            check_original=originals,
            plan=SpeechPlan(engine="parakeet", models=(), signature=pipeline.signature),
            performance=PerformanceSettings(RecommendedSettings(1, 2, 1)),
            pipeline_factory=lambda _plan: pipeline,
            formats=formats,
        )
        assert queue.drain(10)
        speech = queue.snapshot(speech_job).result
    assert isinstance(speech, SpeechScanResult)
    assert speech.assessments["iostore:assets.utoc::Sound/voice.wav"].kind == (
        SpeechAssessmentKind.SPEECH_RECOGNIZED
    )

    assert "iostore:assets.utoc::Sound/bank.bnk::17" in speech.assessments
    volume = bytearray((root / "assets.ucas").read_bytes())
    volume[0] ^= 1
    (root / "assets.ucas").write_bytes(volume)
    changed_events: list[str] = []
    with make_queue() as queue:
        changed_job = submit_scan(
            queue,
            namespace=namespace,
            root=root,
            check_original=originals,
            formats=formats,
            previous=again,
            on_read=lambda fmt, asset: changed_events.append(f"{fmt}:{asset}"),
        )
        assert queue.drain(10)
        changed_scan = queue.snapshot(changed_job).result
    assert isinstance(changed_scan, ScanResult)
    assert {segment.id for segment in changed_scan.segments} == {
        "iostore:assets.utoc::Sound/bank.bnk::17"
    }
    assert changed_events
    failure = changed_scan.failures[SourceAssetId("assets.utoc::Sound/voice.wav")]
    assert failure.kind.name == "MALFORMED"
    assert "hash mismatch" in failure.detail


def test_iostore_scans_multiple_partitions(tmp_path: Path) -> None:
    root = tmp_path / "install"
    root.mkdir()
    wav = write_wav(tmp_path / "voice.wav")
    toc, volumes = build_iostore(
        (
            IoStoreFixtureEntry("bulk/non-audio.bin", b"x" * 2048),
            IoStoreFixtureEntry("Sound/voice.wav", wav),
        ),
        block_size=1024,
        partition_size=1024,
    )
    (root / "assets.utoc").write_bytes(toc)
    for index, data in volumes.items():
        name = "assets.ucas" if index == 0 else f"assets_s{index}.ucas"
        (root / name).write_bytes(data)
    assert len(volumes) > 1
    with make_queue() as queue:
        job = submit_scan(
            queue,
            namespace=ProvisionalNamespace("video-games", "known-originals"),
            root=root,
            check_original=originals,
            formats=audio_formats(),
        )
        assert queue.drain(10)
        scan = queue.snapshot(job).result
    assert isinstance(scan, ScanResult)
    assert {segment.id for segment in scan.segments} == {
        "iostore:assets.utoc::Sound/voice.wav"
    }


def test_iostore_oodle_optional_decode_is_retried_and_hash_checked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "install"
    root.mkdir()
    good = write_wav(tmp_path / "good.wav")
    oodle = write_wav(tmp_path / "oodle.wav", data=b"\x05\x06" * 3000)
    (root / "good.utoc").write_bytes(
        build_iostore((IoStoreFixtureEntry("Sound/good.wav", good),))[0]
    )
    good_volumes = build_iostore((IoStoreFixtureEntry("Sound/good.wav", good),))[1]
    (root / "good.ucas").write_bytes(good_volumes[0])
    oodle_toc, oodle_volumes = build_iostore(
        (IoStoreFixtureEntry("Sound/oodle.wav", oodle, "Oodle"),),
        method="Oodle",
        compressor=zlib.compress,
    )
    (root / "oodle.utoc").write_bytes(oodle_toc)
    (root / "oodle.ucas").write_bytes(oodle_volumes[0])
    namespace = ProvisionalNamespace("video-games", "known-originals")
    formats = audio_formats()
    monkeypatch.setitem(sys.modules, "muteinous_oozextract", None)
    module = ModuleType("muteinous_oozextract")
    setattr(
        module,
        "decompress",
        lambda data, output_size: zlib.decompress(data),
    )
    reads: list[str] = []
    with make_queue() as queue:
        first_job = submit_scan(
            queue,
            namespace=namespace,
            root=root,
            check_original=originals,
            formats=formats,
            on_read=lambda fmt, asset: reads.append(f"{fmt}:{asset}"),
        )
        assert queue.drain(10)
        first = queue.snapshot(first_job).result
        assert isinstance(first, ScanResult)
        assert {segment.id for segment in first.segments} == {
            "iostore:good.utoc::Sound/good.wav"
        }
        assert SourceAssetId("oodle.utoc::Sound/oodle.wav") in first.failures
        reads.clear()
        monkeypatch.setitem(sys.modules, "muteinous_oozextract", module)
        second_job = submit_scan(
            queue,
            namespace=namespace,
            root=root,
            check_original=originals,
            formats=formats,
            previous=first,
            on_read=lambda fmt, asset: reads.append(f"{fmt}:{asset}"),
        )
        assert queue.drain(10)
        second = queue.snapshot(second_job).result
        assert isinstance(second, ScanResult)
        assert {segment.id for segment in second.segments} == {
            "iostore:good.utoc::Sound/good.wav",
            "iostore:oodle.utoc::Sound/oodle.wav",
        }
        assert "iostore:oodle.utoc" in reads

    assert "iostore:oodle.utoc::Sound/oodle.wav" in {
        segment.id for segment in second.segments
    }
