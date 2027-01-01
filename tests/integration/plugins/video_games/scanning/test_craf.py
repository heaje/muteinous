import logging
import struct
import subprocess
from collections.abc import Callable, Sequence
from dataclasses import replace
from pathlib import Path
from typing import Any

from muteinous.core.scan import ScanFailure, ScanFailureKind, ScanResult
from muteinous.core.speech.analysis import SpeechAssessmentKind
from muteinous.core.speech.results import SpeechScanResult
from muteinous.infrastructure.inference.pipeline import SpeechPlan
from muteinous.infrastructure.jobs.queue import JobQueue
from muteinous.infrastructure.persistence.performance_settings import (
    PerformanceSettings,
    RecommendedSettings,
)
from muteinous.infrastructure.storage._filesystem import canonical_json
from muteinous.infrastructure.storage.scan_payloads import decode_scan, scan_value
from muteinous.infrastructure.storage.scan_persistence import ProvisionalNamespace
from muteinous.models.source import SourceAssetId
from muteinous.plugins.video_games.formats.audio.base import AudioFormat
from muteinous.plugins.video_games.formats.audio.supported import audio_formats
from muteinous.plugins.video_games.scanning.job import submit_scan
from muteinous.plugins.video_games.scanning.speech import submit_speech_analysis
from tests.support.audio_banks import sead_bank
from tests.support.craf import build_craf
from tests.support.scanning import make_queue, originals
from tests.support.speech import FakeAligner, FakeRecognizer, speech_pipeline
from tests.support.wwise import stand_in_provider


def _tracked_formats() -> tuple[tuple[AudioFormat, ...], Callable[[], int]]:
    listing_calls = 0
    formats = []
    for fmt in audio_formats(stand_in_provider()):
        if fmt.id == "craf":
            assert fmt.sounds is not None
            original = fmt.sounds

            def listing(
                *args: Any, _original: Callable[..., Any] = original, **kwargs: Any
            ) -> Any:
                nonlocal listing_calls
                listing_calls += 1
                return _original(*args, **kwargs)

            fmt = replace(fmt, sounds=listing)
        formats.append(fmt)
    return tuple(formats), lambda: listing_calls


def _scan(
    queue: JobQueue,
    namespace: ProvisionalNamespace,
    root: Path,
    formats: Sequence[AudioFormat],
    previous: ScanResult | None = None,
    on_read: Callable[[str, SourceAssetId], None] | None = None,
) -> ScanResult:
    job = submit_scan(
        queue,
        namespace=namespace,
        root=root,
        check_original=originals,
        formats=formats,
        previous=previous,
        on_read=on_read,
    )
    assert queue.drain(10)
    result = queue.snapshot(job).result
    assert isinstance(result, ScanResult)
    return result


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


def test_craf_empty_sounds_rescan_and_speech(tmp_path: Path, caplog: Any) -> None:
    root = tmp_path / "install"
    root.mkdir()
    archive, positions = build_craf(
        [
            (sead_bank(codecs=[7, 0]), False),
            (sead_bank(codecs=[0, 0]), True),
        ]
    )
    (root / "voice.data").write_bytes(archive)
    namespace = ProvisionalNamespace("video-games", "known-originals")
    formats, listing_count = _tracked_formats()
    reads: list[tuple[str, object]] = []
    caplog.set_level(logging.DEBUG, logger="muteinous.plugins.video_games.scanning.job")
    with make_queue() as queue:
        scan = _scan(
            queue, namespace, root, formats, on_read=lambda *item: reads.append(item)
        )
        listed = listing_count()
        reads.clear()
        rescanned = _scan(
            queue,
            namespace,
            root,
            formats,
            previous=scan,
            on_read=lambda *item: reads.append(item),
        )
        assert listing_count() == listed
        assert not reads
        pipeline = speech_pipeline(FakeRecognizer(), FakeAligner())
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
    real = {f"craf:voice.data::{positions[0]}::0/1"}
    assert {segment.id for segment in scan.segments} == real
    assert scan.failures == {}
    assert scan.skipped == {}
    assert {segment.id for segment in rescanned.segments} == real
    assert rescanned.skipped == {}
    assert [
        record.getMessage()
        for record in caplog.records
        if record.name == "muteinous.plugins.video_games.scanning.job"
        and record.levelno == logging.DEBUG
    ] == ["voice.data: 3 empty sounds"]
    assert isinstance(speech, SpeechScanResult)
    assert set(speech.assessments) == real


def test_craf_placeholder_first_keeps_real_sound_index(tmp_path: Path) -> None:
    root = tmp_path / "install"
    root.mkdir()
    archive, positions = build_craf([(sead_bank(codecs=[0, 7]), False)])
    (root / "voice.data").write_bytes(archive)
    namespace = ProvisionalNamespace("video-games", "known-originals")
    with make_queue() as queue:
        result = _scan(queue, namespace, root, audio_formats(stand_in_provider()))

    assert {segment.id for segment in result.segments} == {
        f"craf:voice.data::{positions[0]}::0/2"
    }
    assert result.failures == {}


def test_craf_all_placeholder_bank_starts_no_decoder_process(
    tmp_path: Path, monkeypatch: Any
) -> None:
    root = tmp_path / "install"
    root.mkdir()
    archive, _ = build_craf([(sead_bank(codecs=[0, 0]), False)])
    (root / "voice.data").write_bytes(archive)
    calls: list[object] = []
    real_popen = subprocess.Popen

    def tracked_popen(*args: Any, **kwargs: Any) -> subprocess.Popen[bytes]:
        calls.append(args[0])
        return real_popen(*args, **kwargs)

    monkeypatch.setattr(subprocess, "Popen", tracked_popen)
    with make_queue() as queue:
        result = _scan(
            queue,
            ProvisionalNamespace("video-games", "known-originals"),
            root,
            audio_formats(stand_in_provider()),
        )

    assert calls == []
    assert result.segments == ()
    assert result.failures == {}
    assert result.skipped == {}


def test_craf_empty_containers_reuse_change_and_persistence(tmp_path: Path) -> None:
    root = tmp_path / "install"
    root.mkdir()
    namespace = ProvisionalNamespace("video-games", "known-originals")
    formats, listing_count = _tracked_formats()
    no_banks, _ = build_craf([])
    (root / "no-banks.data").write_bytes(no_banks)
    empty_archive, _ = build_craf([(sead_bank(codec=0), False)])
    (root / "empty.data").write_bytes(empty_archive)
    with make_queue() as queue:
        first = _scan(queue, namespace, root, formats)
        assert set(first.empty_containers) == {
            SourceAssetId("no-banks.data"),
            SourceAssetId("empty.data"),
        }
        assert decode_scan(canonical_json(scan_value(first))) == first
        listed = listing_count()
        second = _scan(queue, namespace, root, formats, previous=first)
        assert listing_count() == listed
        assert second.empty_containers == first.empty_containers
        changed, _ = build_craf([(sead_bank(), False)])
        (root / "no-banks.data").write_bytes(changed)
        third = _scan(queue, namespace, root, formats, previous=second)
        assert listing_count() == listed + 1
        assert SourceAssetId("no-banks.data") not in third.empty_containers
        changed_empty, _ = build_craf([(sead_bank(codecs=[0, 0]), False)])
        (root / "empty.data").write_bytes(changed_empty)
        fourth = _scan(queue, namespace, root, formats, previous=third)
        assert listing_count() == listed + 2
        assert SourceAssetId("empty.data") in fourth.empty_containers


def test_craf_container_with_failure_is_listed_again(tmp_path: Path) -> None:
    root = tmp_path / "install"
    root.mkdir()
    failed_archive, _ = build_craf(
        [(sead_bank(codec=0, codec_zero_has_data=True), False)]
    )
    (root / "failed.data").write_bytes(failed_archive)
    namespace = ProvisionalNamespace("video-games", "known-originals")
    formats, listing_count = _tracked_formats()
    with make_queue() as queue:
        first = _scan(queue, namespace, root, formats)
        listed = listing_count()
        second = _scan(queue, namespace, root, formats, previous=first)
    assert listing_count() == listed + 1
    assert second.failures


def test_loose_sead_empty_sounds_rescan(tmp_path: Path, caplog: Any) -> None:
    root = tmp_path / "install"
    root.mkdir()
    (root / "music.mab").write_bytes(sead_bank(codecs=[7, 0, 0]))
    (root / "effects.sab").write_bytes(sead_bank(codecs=[0, 0]))
    namespace = ProvisionalNamespace("video-games", "known-originals")
    formats = audio_formats(stand_in_provider())
    reads: list[tuple[str, SourceAssetId]] = []
    caplog.set_level(logging.DEBUG, logger="muteinous.plugins.video_games.scanning.job")
    with make_queue() as queue:
        first = _scan(
            queue,
            namespace,
            root,
            formats,
            on_read=lambda format_id, asset: reads.append((format_id, asset)),
        )
        reads.clear()
        older = replace(
            first,
            skipped={
                SourceAssetId("music.mab"): "2 empty sounds",
                SourceAssetId("effects.sab"): "2 empty sounds",
            },
        )
        assert decode_scan(canonical_json(scan_value(older))) == older
        second = _scan(
            queue,
            namespace,
            root,
            formats,
            previous=older,
            on_read=lambda format_id, asset: reads.append((format_id, asset)),
        )
    assert {segment.id for segment in first.segments} == {"sead:music.mab::0/1"}
    assert first.failures == {}
    assert first.skipped == {}
    assert [
        record.getMessage()
        for record in caplog.records
        if record.name == "muteinous.plugins.video_games.scanning.job"
        and record.levelno == logging.DEBUG
    ] == ["effects.sab: 2 empty sounds", "music.mab: 2 empty sounds"]
    assert SourceAssetId("effects.sab") in first.empty_containers
    assert {segment.id for segment in second.segments} == {
        segment.id for segment in first.segments
    }
    assert second.skipped == {}
    assert second.empty_containers == first.empty_containers
    assert not reads


def test_loose_placeholder_sead_and_empty_isb_rescan(tmp_path: Path) -> None:
    root = tmp_path / "install"
    root.mkdir()
    sead = bytearray(sead_bank())
    struct.pack_into("<I", sead, 0x70, 0xFFFFFFFF)
    (root / "empty.sab").write_bytes(sead)
    empty_isb = b"RIFF" + struct.pack("<I", 4) + b"isbf"
    (root / "empty.isb").write_bytes(empty_isb)
    damaged = bytearray(sead_bank())
    struct.pack_into("<I", damaged, 0x0C, len(damaged) + 1)
    (root / "damaged.sab").write_bytes(damaged)
    namespace = ProvisionalNamespace("video-games", "known-originals")
    formats = audio_formats(stand_in_provider())
    reads: list[tuple[str, SourceAssetId]] = []
    with make_queue() as queue:
        first = _scan(
            queue,
            namespace,
            root,
            formats,
            on_read=lambda format_id, asset: reads.append((format_id, asset)),
        )
        reads.clear()
        old_empty_failures = {
            SourceAssetId("empty.sab::0"): ScanFailure(
                ScanFailureKind.MALFORMED, "old empty-bank failure"
            ),
            SourceAssetId("empty.isb::0"): ScanFailure(
                ScanFailureKind.MALFORMED, "old empty-bank failure"
            ),
        }
        previous = replace(
            first,
            failures={**first.failures, **old_empty_failures},
            empty_containers={},
        )
        second = _scan(
            queue,
            namespace,
            root,
            formats,
            previous=previous,
            on_read=lambda format_id, asset: reads.append((format_id, asset)),
        )
    assert first.segments == ()
    assert set(first.empty_containers) == {
        SourceAssetId("empty.sab"),
        SourceAssetId("empty.isb"),
    }
    assert SourceAssetId("damaged.sab") in first.failures
    assert (
        first.failures[SourceAssetId("damaged.sab")].kind is ScanFailureKind.MALFORMED
    )
    assert not reads
    assert SourceAssetId("empty.sab::0") not in second.failures
    assert SourceAssetId("empty.isb::0") not in second.failures
    assert second.empty_containers == first.empty_containers
    assert SourceAssetId("damaged.sab") in second.failures
    assert (
        second.failures[SourceAssetId("damaged.sab")].kind is ScanFailureKind.MALFORMED
    )
