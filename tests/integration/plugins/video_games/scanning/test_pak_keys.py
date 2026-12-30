"""Synthetic encrypted-pak key handling in installation scans."""

from pathlib import Path

import pytest

from muteinous.core.archive_key import ArchiveKey
from muteinous.core.scan import ScanFailureKind, ScanResult
from muteinous.core.speech.analysis import SpeechAssessmentKind
from muteinous.core.speech.results import SpeechScanResult
from muteinous.infrastructure.inference.pipeline import SpeechPlan
from muteinous.infrastructure.jobs.queue import JobState
from muteinous.infrastructure.persistence.performance_settings import (
    PerformanceSettings,
    RecommendedSettings,
)
from muteinous.infrastructure.storage.scan_payloads import decode_scan, scan_value
from muteinous.infrastructure.storage.scan_persistence import ProvisionalNamespace
from muteinous.models.source import SourceAssetId
from muteinous.plugins.video_games.formats.audio.supported import audio_formats
from muteinous.plugins.video_games.scanning.job import submit_scan
from muteinous.plugins.video_games.scanning.speech import submit_speech_analysis
from tests.support.pak import PakFixtureEntry, build_pak
from tests.support.scanning import make_queue, originals, write_wav
from tests.support.speech import FakeAligner, FakeRecognizer, speech_pipeline

pytestmark = pytest.mark.portable

KEY_BYTES = bytes(range(32))
WRONG_KEY_BYTES = bytes(reversed(range(32)))


def write_encrypted_index_pak(root: Path) -> None:
    (root / "sounds.pak").write_bytes(
        build_pak(
            (PakFixtureEntry("Audio/test.wav", write_wav(root.parent / "inner.wav")),),
            encrypted_index=True,
            key=KEY_BYTES,
        )
    )


def write_entry_only_pak(root: Path) -> None:
    (root / "entry-only.pak").write_bytes(
        build_pak(
            (
                PakFixtureEntry(
                    "Audio/test.wav",
                    write_wav(root.parent / "entry-inner.wav"),
                    encrypted=True,
                ),
            ),
            key=KEY_BYTES,
        )
    )


def scan(
    root: Path,
    *,
    key: bytes | None,
    namespace: ProvisionalNamespace,
    previous: ScanResult | None = None,
) -> ScanResult:
    formats = audio_formats(archive_key=None if key is None else ArchiveKey(key))
    with make_queue() as queue:
        job = submit_scan(
            queue,
            namespace=namespace,
            root=root,
            check_original=originals,
            formats=formats,
            previous=previous,
        )
        assert queue.drain(5)
        result = queue.snapshot(job).result
        assert isinstance(result, ScanResult)
        return result


def test_encrypted_index_failures_and_rescan_with_key(tmp_path: Path) -> None:
    write_encrypted_index_pak(tmp_path)
    namespace = ProvisionalNamespace("video-games", "known-originals")
    missing = scan(tmp_path, key=None, namespace=namespace)
    archive = SourceAssetId("sounds.pak")
    assert missing.failures[archive].kind == ScanFailureKind.KEY_REQUIRED
    assert KEY_BYTES.hex() not in missing.failures[archive].detail
    from muteinous.infrastructure.storage._filesystem import canonical_json

    assert decode_scan(canonical_json(scan_value(missing))) == missing

    opened = scan(tmp_path, key=KEY_BYTES, namespace=namespace, previous=missing)
    assert opened.failures == {}
    assert opened.segments
    pipeline = speech_pipeline(FakeRecognizer(), FakeAligner())
    plan = SpeechPlan(engine="parakeet", models=(), signature=pipeline.signature)
    with make_queue() as queue:
        job = submit_speech_analysis(
            queue,
            namespace=namespace,
            scan=opened,
            root=tmp_path,
            check_original=originals,
            plan=plan,
            performance=PerformanceSettings(RecommendedSettings(1, 2, 1)),
            pipeline_factory=lambda _plan: pipeline,
            formats=audio_formats(archive_key=ArchiveKey(KEY_BYTES)),
        )
        assert queue.drain(5)
        snapshot = queue.snapshot(job)
        assert snapshot.state == JobState.COMPLETED, snapshot.detail
        assert isinstance(snapshot.result, SpeechScanResult)
        assert all(
            assessment.kind != SpeechAssessmentKind.FAILED
            for assessment in snapshot.result.assessments.values()
        )

    with make_queue() as queue:
        job = submit_speech_analysis(
            queue,
            namespace=namespace,
            scan=opened,
            root=tmp_path,
            check_original=originals,
            plan=plan,
            performance=PerformanceSettings(RecommendedSettings(1, 2, 1)),
            pipeline_factory=lambda _plan: pipeline,
            formats=audio_formats(),
        )
        assert queue.drain(5)
        snapshot = queue.snapshot(job)
        assert snapshot.state == JobState.COMPLETED, snapshot.detail
        assert isinstance(snapshot.result, SpeechScanResult)
        failed = [
            assessment
            for assessment in snapshot.result.assessments.values()
            if assessment.kind == SpeechAssessmentKind.FAILED
        ]
        assert failed
        assert all(
            assessment.detail == "Archive key is required" for assessment in failed
        ), failed
        assert all(
            assessment.detail is not None and KEY_BYTES.hex() not in assessment.detail
            for assessment in failed
        )


def test_encrypted_index_rejects_wrong_key_and_does_not_reuse_empty_scan(
    tmp_path: Path,
) -> None:
    write_encrypted_index_pak(tmp_path)
    namespace = ProvisionalNamespace("video-games", "known-originals")
    missing = scan(tmp_path, key=None, namespace=namespace)
    wrong = scan(tmp_path, key=WRONG_KEY_BYTES, namespace=namespace, previous=missing)
    failure = wrong.failures[SourceAssetId("sounds.pak")]
    assert failure.kind == ScanFailureKind.KEY_INCORRECT
    assert WRONG_KEY_BYTES.hex() not in failure.detail
    assert KEY_BYTES.hex() not in failure.detail


def test_entry_only_key_reuse_requires_the_current_key(tmp_path: Path) -> None:
    write_entry_only_pak(tmp_path)
    namespace = ProvisionalNamespace("video-games", "known-originals")
    keyed = scan(tmp_path, key=KEY_BYTES, namespace=namespace)
    assert keyed.segments

    missing = scan(tmp_path, key=None, namespace=namespace, previous=keyed)
    assert not missing.segments
    assert any(
        failure.kind == ScanFailureKind.KEY_REQUIRED
        for failure in missing.failures.values()
    )

    wrong = scan(
        tmp_path,
        key=WRONG_KEY_BYTES,
        namespace=namespace,
        previous=keyed,
    )
    assert not wrong.segments
    assert any(
        failure.kind == ScanFailureKind.KEY_INCORRECT
        for failure in wrong.failures.values()
    )

    same = scan(tmp_path, key=KEY_BYTES, namespace=namespace, previous=keyed)
    assert same.segments == keyed.segments
    assert same.failures == keyed.failures
