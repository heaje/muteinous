"""Explicit discovery, scan, speech, restart and verified reuse."""

import os
from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path
from typing import Any, BinaryIO

import pytest

from muteinous.core.audio import limits as limits_module
from muteinous.core.audio.limits import DEFAULT_LIMITS, AudioLimits
from muteinous.core.scan import ScanFailureKind, ScanResult
from muteinous.core.speech.analysis import SpeechAssessmentKind
from muteinous.core.speech.results import SpeechScanResult
from muteinous.infrastructure.inference.pipeline import SpeechPlan
from muteinous.infrastructure.installation import originals as installation_originals
from muteinous.infrastructure.jobs.queue import JobQueue, JobState
from muteinous.infrastructure.persistence.performance_settings import (
    PerformanceSettings,
    RecommendedSettings,
)
from muteinous.infrastructure.sources.fingerprints import (
    UnstableSourceError,
    open_stable_source,
)
from muteinous.infrastructure.sources.paths import source_path
from muteinous.infrastructure.storage._filesystem import StorageError
from muteinous.infrastructure.storage.bundles import ResultStore, Selection
from muteinous.models.source import SourceAssetId
from muteinous.plugins.video_games.discovery import probe_installation, select_folder
from muteinous.plugins.video_games.scanning import job as scan_job
from muteinous.plugins.video_games.scanning import speech as speech_job
from muteinous.plugins.video_games.scanning.job import submit_scan
from muteinous.plugins.video_games.scanning.persistence import InstallationPersistence
from tests.support.job_queue import ControlledWorker, plan
from tests.support.scanning import (
    make_queue,
    originals,
    write_ast,
    write_wav,
)
from tests.support.speech import (
    FakeRecognizer,
    speech_pipeline,
    speech_queue,
)
from tests.support.wwise import build_wem
from tests.support.wwise_banks import build_bank

pytestmark = pytest.mark.portable


def _installation(
    queue: JobQueue, root: Path, storage: Path, source_id: str = "known-originals"
) -> InstallationPersistence:
    return InstallationPersistence(
        ResultStore(storage, atomic_rename_supported=True),
        queue,
        provider="video-games",
        source_id=source_id,
        root=root,
        check_original=originals,
    )


def _scan(installation: InstallationPersistence) -> ScanResult:
    job = installation.start_scan()
    assert installation.queue.drain(5)
    assert installation.queue.snapshot(job).state == JobState.COMPLETED
    return installation.publish_scan(job)


def _speech(
    installation: InstallationPersistence,
    scan: ScanResult,
    recognizer: FakeRecognizer,
    limits: AudioLimits = DEFAULT_LIMITS,
) -> SpeechScanResult:
    pipeline = speech_pipeline(recognizer)
    plan = SpeechPlan(engine="parakeet", models=(), signature=pipeline.signature)
    job = installation.start_speech(
        scan,
        plan,
        lambda _plan: pipeline,
        performance=PerformanceSettings(RecommendedSettings(1, 2, 1)),
        limits=limits,
    )
    assert installation.queue.drain(5)
    installation.publish_speech(job)
    result = installation.queue.snapshot(job).result
    assert isinstance(result, SpeechScanResult)
    return result


def test_restart_revalidates_native_inventory_and_reuses_only_unchanged_speech(
    tmp_path: Path,
) -> None:
    root = tmp_path / "original"
    root.mkdir()
    storage = tmp_path / "storage"
    storage.mkdir()
    first = root / "first.ast"
    write_ast(first)
    write_ast(root / "second.ast", left=52)
    write_wav(root / "removed.wav", data=b"\x80\x81")
    candidates = select_folder(root).candidates
    assert len(candidates) == 1
    assert probe_installation(candidates[0]).ast_signature

    with speech_queue() as queue:
        initial = _installation(queue, root, storage)
        scan = _scan(initial)
        speech = _speech(initial, scan, FakeRecognizer())
        assert set(speech.analyses) == {
            "ast:first.ast",
            "ast:second.ast",
            "wav:removed.wav",
        }

    with speech_queue() as queue:
        restarted = _installation(queue, root, storage)
        restarted.persistence.store.cleanup_abandoned()
        assert restarted.namespace.content_id == scan.content_id
        assert restarted.persistence.load_scan(restarted.configuration) == scan
        assert restarted.persistence.load_speech(
            speech.signature, restarted.configuration
        ) == (scan, speech)
        assert (
            restarted.persistence.load_speech(speech.signature, "other-config") is None
        )
        same = _scan(restarted)
        unused = FakeRecognizer("clip")
        assert _speech(restarted, same, unused) == speech
        assert unused.calls == 0

    before = first.stat()
    write_ast(first, left=44)
    os.utime(first, ns=(before.st_atime_ns, before.st_mtime_ns))
    (root / "removed.wav").unlink()
    write_wav(root / "added.wav", data=b"\x80\x81")
    with speech_queue() as queue:
        restarted = _installation(queue, root, storage)
        refreshed = _scan(restarted)
        assert refreshed.content_id == scan.content_id
        assert refreshed.fingerprints != scan.fingerprints
        assert set(refreshed.audio) == {
            "ast:first.ast",
            "ast:second.ast",
            "wav:added.wav",
        }
        recognizer = FakeRecognizer()
        updated = _speech(restarted, refreshed, recognizer)
        assert recognizer.calls == 2
        assert updated.analyses["ast:second.ast"] == speech.analyses["ast:second.ast"]
        assert "wav:removed.wav" not in updated.analyses

        changed = FakeRecognizer()
        changed.identity = {"recognizer": "different"}
        replacement = _speech(restarted, refreshed, changed)
        assert replacement.signature != updated.signature
        assert changed.calls == 3
        assert restarted.persistence.load_scan(restarted.configuration) == refreshed


def test_legacy_scan_rescan_reuses_saved_speech_without_inference(
    tmp_path: Path,
) -> None:
    root = tmp_path / "original"
    root.mkdir()
    storage = tmp_path / "storage"
    storage.mkdir()
    write_wav(root / "voice.wav", data=b"\x81" * 8000)
    with speech_queue() as queue:
        installation = _installation(queue, root, storage)
        initial = _scan(installation)
        legacy = replace(initial, unused_chunks=None)
        old_recognizer = FakeRecognizer()
        old_speech = _speech(installation, legacy, old_recognizer)
        assert old_recognizer.calls == 1
        rescan_job = submit_scan(
            queue,
            namespace=installation.namespace,
            root=root,
            check_original=originals,
            formats=installation.formats,
            previous=legacy,
        )
        assert queue.drain(5)
        refreshed = queue.snapshot(rescan_job).result
        assert isinstance(refreshed, ScanResult)
        recognizer = FakeRecognizer("must-not-run")
        reused = _speech(installation, refreshed, recognizer)
    assert reused == old_speech
    assert recognizer.calls == 0


def test_reader_revision_change_rescans_and_reanalyzes_published_results(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "original"
    root.mkdir()
    storage = tmp_path / "storage"
    storage.mkdir()
    write_wav(root / "voice.wav", data=b"\x81" * 8000)
    with speech_queue() as queue:
        installation = _installation(queue, root, storage)
        saved = _scan(installation)
        first_recognizer = FakeRecognizer()
        _speech(installation, saved, first_recognizer)
        assert first_recognizer.calls == 1

        assert saved.reader_revision is not None
        next_revision = saved.reader_revision + 1
        monkeypatch.setattr(scan_job, "READER_REVISION", next_revision)
        monkeypatch.setattr(speech_job, "READER_REVISION", next_revision)

        opened: list[str] = []
        scan = installation.start_scan(
            on_read=lambda _fmt, asset: opened.append(str(asset))
        )
        assert queue.drain(5)
        refreshed = installation.publish_scan(scan)
        assert opened
        assert refreshed.reader_revision == next_revision

        recognizer = FakeRecognizer()
        speech = _speech(installation, refreshed, recognizer)
    assert recognizer.calls == 1
    assert speech.analyses


def test_persisted_speech_limit_raise_lower_and_reanalysis(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setitem(
        limits_module.LIMIT_RANGES, "max_speech_clip_seconds", (1, 7200)
    )
    root = tmp_path / "original"
    root.mkdir()
    storage = tmp_path / "storage"
    storage.mkdir()
    write_wav(root / "short.wav", data=b"\x81" * 8000)
    write_wav(root / "long.wav", data=b"\x81" * 16000)
    low = AudioLimits(max_speech_clip_seconds=1)
    raised = AudioLimits(max_speech_clip_seconds=2)

    with speech_queue() as queue:
        installation = _installation(queue, root, storage)
        scan = _scan(installation)
        first_recognizer = FakeRecognizer()
        first = _speech(installation, scan, first_recognizer, low)
        assert first_recognizer.calls == 1
        assert (
            first.assessments["wav:short.wav"].kind
            is SpeechAssessmentKind.SPEECH_RECOGNIZED
        )
        assert (
            first.assessments["wav:long.wav"].kind is SpeechAssessmentKind.NOT_ASSESSED
        )
        assert "wav:long.wav" not in first.analyses

        raised_recognizer = FakeRecognizer()
        second = _speech(installation, scan, raised_recognizer, raised)
        # The 2 s clip is quiet-boundary split into three pieces of at most 1 s.
        assert raised_recognizer.calls == 3
        assert second.signature == first.signature
        assert second.analyses["wav:short.wav"] == first.analyses["wav:short.wav"]
        assert (
            second.assessments["wav:long.wav"].kind
            is SpeechAssessmentKind.SPEECH_RECOGNIZED
        )
        assert "wav:long.wav" in second.analyses

        lowered_recognizer = FakeRecognizer()
        third = _speech(installation, scan, lowered_recognizer, low)
        assert lowered_recognizer.calls == 0
        assert third.analyses["wav:short.wav"] == first.analyses["wav:short.wav"]
        assert (
            third.assessments["wav:long.wav"].kind is SpeechAssessmentKind.NOT_ASSESSED
        )
        assert "wav:long.wav" not in third.analyses

        raised_again_recognizer = FakeRecognizer()
        fourth = _speech(installation, scan, raised_again_recognizer, raised)
        assert raised_again_recognizer.calls == 3
        assert fourth.analyses["wav:long.wav"] is not None


@pytest.mark.parametrize(
    ("error", "kind"),
    [
        (PermissionError, ScanFailureKind.INACCESSIBLE),
        (UnstableSourceError, ScanFailureKind.UNSTABLE),
    ],
)
def test_unverified_dependency_does_not_discard_verified_other_asset(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    error: type[OSError],
    kind: ScanFailureKind,
) -> None:
    root = tmp_path / "original"
    root.mkdir()
    storage = tmp_path / "storage"
    storage.mkdir()
    write_ast(root / "unreadable.ast")
    write_ast(root / "other.ast")
    with speech_queue() as queue:
        installation = _installation(queue, root, storage)
        scan = _scan(installation)
        old = _speech(installation, scan, FakeRecognizer())

    def deny(root: Path, relative: Path, *, directory: bool = False) -> Path:
        if relative.name == "unreadable.ast":
            raise error("synthetic unavailable original")
        return source_path(root, relative, directory=directory)

    enumerate_candidates = getattr(scan_job, "enumerate_candidates")

    def enumerate_then_deny(*args: Any, **kwargs: Any) -> Any:
        selected = enumerate_candidates(*args, **kwargs)
        monkeypatch.setattr(installation_originals, "source_path", deny)
        return selected

    monkeypatch.setattr(scan_job, "enumerate_candidates", enumerate_then_deny)
    with speech_queue() as queue:
        installation = _installation(queue, root, storage)
        refreshed = _scan(installation)
        assert not refreshed.complete
        assert {item.kind for item in refreshed.failures.values()} == {kind}
        assert set(refreshed.audio) == {"ast:other.ast"}
        recognizer = FakeRecognizer("clip")
        new = _speech(installation, refreshed, recognizer)
        assert recognizer.calls == 0
        assert new.analyses["ast:other.ast"] == old.analyses["ast:other.ast"]


@pytest.mark.parametrize(
    "contents",
    [
        build_bank([], extra_chunks=[(b"HIRC", b"events only")]),
        build_bank([(52, build_wem(b"\x01\x00\x02\x00")[:-1])]),
        build_bank([(53, b"not RIFF audio")]),
    ],
    ids=("events-only", "prefetch-only", "all-sounds-fail"),
)
def test_segmentless_container_scan_round_trips_through_persistence(
    tmp_path: Path, contents: bytes
) -> None:
    root = tmp_path / "original"
    root.mkdir()
    storage = tmp_path / "storage"
    storage.mkdir()
    (root / "empty.bnk").write_bytes(contents)
    with speech_queue() as queue:
        installation = _installation(queue, root, storage)
        result = _scan(installation)
        assert not result.segments
    with speech_queue() as queue:
        restarted = _installation(queue, root, storage)
        assert restarted.persistence.load_scan(restarted.configuration) == result


def test_container_source_change_discards_local_sounds_and_keeps_asset_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from contextlib import contextmanager

    root = tmp_path / "original"
    root.mkdir()
    storage = tmp_path / "storage"
    storage.mkdir()
    path = root / "changing.bnk"
    original = build_bank(
        [(61, build_wem(b"\x01\x00\x02\x00")), (62, build_wem(b"\x03\x00\x04\x00"))]
    )
    path.write_bytes(original)

    @contextmanager
    def change_on_close(source: Path) -> Iterator[tuple[BinaryIO, int]]:
        with open_stable_source(source) as opened:
            yield opened
            source.write_bytes(original + b"x")

    monkeypatch.setattr(
        "muteinous.plugins.video_games.scanning.job.open_stable_source",
        change_on_close,
    )
    with speech_queue() as queue:
        installation = _installation(queue, root, storage)
        job = installation.start_scan()
        assert queue.drain(5)
        snapshot = queue.snapshot(job)
        assert snapshot.state == JobState.COMPLETED
        result = snapshot.result
        assert isinstance(result, ScanResult)
        assert not result.segments
        assert not result.audio
        assert not result.dependencies
        assert not result.fingerprints
        assert set(result.failures) == {SourceAssetId("changing.bnk")}


def test_cancelled_scan_cannot_replace_previous_commit(tmp_path: Path) -> None:
    root = tmp_path / "original"
    root.mkdir()
    storage = tmp_path / "storage"
    storage.mkdir()
    write_ast(root / "first.ast")
    with make_queue() as queue:
        installation = _installation(queue, root, storage)
        old = _scan(installation)
        selected = installation.persistence.scan_selection()

    with make_queue() as queue:
        blocker = ControlledWorker()
        queue.submit(plan("other"), blocker)
        try:
            assert blocker.entered.wait(5)
            restarted = _installation(queue, root, storage)
            job = restarted.start_scan()
            assert queue.cancel(job)
        finally:
            blocker.release.set()
        assert queue.drain(5)
        with pytest.raises(StorageError):
            restarted.publish_scan(job)
        assert restarted.persistence.scan_selection() == selected
        assert restarted.persistence.load_scan(restarted.configuration) == old
        other = _installation(queue, root, storage, "other-originals")
        assert other.namespace.content_id != old.content_id


def test_failed_publication_preserves_committed_scan(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "original"
    root.mkdir()
    storage = tmp_path / "storage"
    storage.mkdir()
    write_ast(root / "first.ast")
    with make_queue() as queue:
        installation = _installation(queue, root, storage)
        old = _scan(installation)
        selected = installation.persistence.scan_selection()
        write_ast(root / "first.ast", left=42)
        job = installation.start_scan()
        assert queue.drain(5)
        assert queue.snapshot(job).state == JobState.COMPLETED
        assert not queue.cancel(job)

        def interrupt(*args: object, **kwargs: object) -> None:
            raise OSError("synthetic manifest replacement failure")

        with monkeypatch.context() as patch:
            patch.setattr(os, "replace", interrupt)
            with pytest.raises(OSError):
                installation.publish_scan(job)
        assert installation.persistence.scan_selection() == selected

    with make_queue() as queue:
        restarted = _installation(queue, root, storage)
        assert restarted.persistence.load_scan(restarted.configuration) == old
        assert _scan(restarted).fingerprints != old.fingerprints


def test_damaged_result_is_not_used_and_requires_explicit_regeneration(
    tmp_path: Path,
) -> None:
    root = tmp_path / "original"
    root.mkdir()
    storage = tmp_path / "storage"
    storage.mkdir()
    write_ast(root / "first.ast")
    write_ast(root / "second.ast")
    with make_queue() as queue:
        installation = _installation(queue, root, storage)
        old = _scan(installation)
        selected = installation.persistence.scan_selection()
        assert isinstance(selected, Selection)
        payload = storage / "bundles" / selected.bundle / "result.json"
        payload.write_bytes(b"{}")

    with make_queue() as queue:
        restarted = _installation(queue, root, storage)
        assert restarted.namespace.content_id == old.content_id
        with pytest.raises(StorageError):
            restarted.start_scan()
        assert restarted.persistence.scan_selection() == selected
        job = restarted.start_scan(reuse=False)
        assert queue.drain(5)
        assert restarted.publish_scan(job) == old


def test_cached_speech_rechecks_source_changed_after_refresh(tmp_path: Path) -> None:
    root = tmp_path / "original"
    root.mkdir()
    storage = tmp_path / "storage"
    storage.mkdir()
    first = root / "first.ast"
    write_ast(first)
    write_ast(root / "second.ast", left=52)
    with speech_queue() as queue:
        initial = _installation(queue, root, storage)
        scan = _scan(initial)
        old = _speech(initial, scan, FakeRecognizer())
        assert set(old.analyses) == {"ast:first.ast", "ast:second.ast"}

    with speech_queue() as queue:
        restarted = _installation(queue, root, storage)
        refreshed = _scan(restarted)
        assert refreshed == scan
        before = first.stat()
        write_ast(first, left=44)
        os.utime(first, ns=(before.st_atime_ns, before.st_mtime_ns))

        recognizer = FakeRecognizer("clip")
        updated = _speech(restarted, refreshed, recognizer)
        assert updated.signature == old.signature
        assert updated.assessments["ast:first.ast"].kind == (
            SpeechAssessmentKind.STALE_SOURCE
        )
        assert set(updated.analyses) == {"ast:second.ast"}
        unchanged = "ast:second.ast"
        assert updated.analyses[unchanged] == old.analyses[unchanged]
        assert updated.assessments[unchanged] == old.assessments[unchanged]
        assert updated.source_fingerprints == {
            SourceAssetId("second.ast"): scan.fingerprints[SourceAssetId("second.ast")]
        }
        assert recognizer.calls == 0

    with speech_queue() as queue:
        restarted = _installation(queue, root, storage)
        assert restarted.persistence.load_speech(
            updated.signature, restarted.configuration
        ) == (refreshed, updated)


def test_completed_scan_superseded_before_publication(tmp_path: Path) -> None:
    root = tmp_path / "original"
    root.mkdir()
    storage = tmp_path / "storage"
    storage.mkdir()
    first = root / "first.ast"
    write_ast(first)
    with make_queue() as queue:
        installation = _installation(queue, root, storage)
        baseline = _scan(installation)
        persistence = installation.persistence
        selected = persistence.scan_selection()
        write_ast(first, left=42)
        older = installation.start_scan()
        assert queue.drain(5)
        assert queue.snapshot(older).state == JobState.COMPLETED

        write_ast(first, left=44)
        newer = installation.start_scan()
        with pytest.raises(ValueError):
            installation.publish_scan(older)
        assert persistence.scan_selection() == selected
        assert persistence.load_scan(installation.configuration) == baseline

        assert queue.drain(5)
        assert queue.snapshot(newer).state == JobState.COMPLETED
        replacement = installation.publish_scan(newer)
        assert replacement.fingerprints != baseline.fingerprints
        assert persistence.scan_selection() != selected
        assert persistence.load_scan(installation.configuration) == replacement
