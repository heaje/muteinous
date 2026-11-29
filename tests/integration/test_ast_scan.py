"""Actual shared-queue AST scans over known synthetic original assets."""

import os
import struct
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from threading import Event

import pytest

from muteinous.core.scan import ScanFailureKind, ScanResult
from muteinous.infrastructure.jobs.queue import JobQueue, JobState, WorkCount
from muteinous.infrastructure.sources.fingerprints import fingerprint_file
from muteinous.infrastructure.sources.scheduled import (
    SOURCE_RESOURCES,
    OriginalCheck,
    source_verification_capacities,
    validate_source_plan,
)
from muteinous.models.segment import SegmentKey
from muteinous.models.source import SourceAssetId
from muteinous.plugins.video_games.ast import ASTReader
from muteinous.plugins.video_games.discovery import probe_installation, select_folder
from muteinous.plugins.video_games.scan import (
    AST_BACKEND,
    submit_ast_scan,
    validate_ast_scan_plan,
)
from tests.support.job_queue import ControlledWorker, eventually, plan

pytestmark = pytest.mark.portable


def write_ast(path: Path, left: int = -123, *, codec: int = 1) -> bytes:
    body = (
        b"BLCK"
        + struct.pack(">I", 4)
        + bytes(24)
        + struct.pack(">hhhh", left, 32767, -32768, 42)
    )
    native = (
        struct.pack(">4sI4H5I", b"STRM", len(body), codec, 16, 2, 0, 8000, 2, 0, 2, 4)
        + bytes(4)
        + b"\x7f"
        + bytes(23)
        + body
    )
    path.write_bytes(native)
    return native


def originals(provider: str, source_id: str, root: Path) -> str | None:
    if provider == "video-games" and source_id == "known-originals" and root.is_dir():
        return None
    return "Unverified original context"


@contextmanager
def make_queue(
    check: OriginalCheck = originals, *, cpu: int = 1, source_io: int = 1
) -> Iterator[JobQueue]:
    queue = JobQueue(
        source_verification_capacities({"cpu": cpu, "source-io": source_io}),
        lambda submitted: (
            validate_ast_scan_plan(submitted, check)
            if submitted.backend == AST_BACKEND
            else validate_source_plan(submitted, check)
            if submitted.backend == "blake3"
            else None
        ),
    )
    try:
        yield queue
    finally:
        queue.close()


def submit(
    queue: JobQueue,
    root: Path,
    paths: list[str],
    *,
    content_id: str = "synthetic-compatible-content",
    check: OriginalCheck = originals,
) -> str:
    return submit_ast_scan(
        queue,
        provider="video-games",
        source_id="known-originals",
        content_id=content_id,
        root=root,
        relative_paths=[Path(path) for path in paths],
        check_original=check,
    )


def result(queue: JobQueue, job: str) -> ScanResult:
    assert queue.drain(5)
    snapshot = queue.snapshot(job)
    assert snapshot.state == JobState.COMPLETED
    assert isinstance(snapshot.result, ScanResult)
    return snapshot.result


def test_scan_is_explicit_compact_read_only_and_isolates_errors(
    tmp_path: Path,
) -> None:
    original = write_ast(tmp_path / "valid.ast")
    write_ast(tmp_path / "unsupported.ast", codec=0)
    (tmp_path / "bad.ast").write_bytes(b"STRM")
    (tmp_path / "outside").mkdir()
    outside = write_ast(tmp_path / "outside" / "external.ast")
    root = tmp_path / "selected"
    root.mkdir()
    for name in ("valid.ast", "unsupported.ast", "bad.ast"):
        (tmp_path / name).replace(root / name)

    with make_queue() as queue:
        job = submit(
            queue,
            root,
            [
                "valid.ast",
                "unsupported.ast",
                "bad.ast",
                "missing.ast",
                "../outside/external.ast",
            ],
        )
        scanned = result(queue, job)
        assert not scanned.complete
        assert len(scanned.segments) == 1
        segment = scanned.segments[0]
        asset = SourceAssetId("valid.ast")
        assert scanned.dependencies[segment.id] == frozenset({asset})
        assert scanned.fingerprints == {asset: fingerprint_file(root / "valid.ast")}
        audio = scanned.audio[segment.id]
        assert audio.pcm.frames == 2
        assert audio.pcm.channels == 2
        assert audio.pcm.rate == 8000
        assert audio.pcm.representation == "s16"
        assert audio.duration == 2 / 8000
        assert audio.loop is None
        assert audio.native_encoding == "ast-pcm-s16be-planar"
        assert {
            str(key): failure.kind for key, failure in scanned.failures.items()
        } == {
            "unsupported.ast": ScanFailureKind.UNSUPPORTED,
            "bad.ast": ScanFailureKind.MALFORMED,
            "missing.ast": ScanFailureKind.INACCESSIBLE,
            "../outside/external.ast": ScanFailureKind.INACCESSIBLE,
        }
        assert queue.snapshot(job).progress.overall_count is not None
        assert queue.snapshot(job).progress.overall_count == WorkCount(
            5, 5, reliable=True
        )
        complete = result(queue, submit(queue, root, ["valid.ast"]))
        assert complete.complete
        assert complete.segments == scanned.segments
    assert (root / "valid.ast").read_bytes() == original
    assert (tmp_path / "outside" / "external.ast").read_bytes() == outside
    assert sorted(path.name for path in root.iterdir()) == [
        "bad.ast",
        "unsupported.ast",
        "valid.ast",
    ]


def test_identity_is_relative_and_separate_from_content_validity(
    tmp_path: Path,
) -> None:
    first = tmp_path / "first"
    second = tmp_path / "second"
    first.mkdir()
    second.mkdir()
    write_ast(first / "voice.ast")
    write_ast(second / "voice.ast")
    with make_queue() as queue:
        original = result(queue, submit(queue, first, ["voice.ast"]))
        copied = result(queue, submit(queue, second, ["voice.ast"]))
        write_ast(second / "voice.ast", left=52)
        changed = result(queue, submit(queue, second, ["voice.ast"]))
        unrelated = result(
            queue,
            submit(queue, second, ["voice.ast"], content_id="different-content"),
        )
    assert original.segments == copied.segments == changed.segments
    assert original.fingerprints == copied.fingerprints
    assert changed.fingerprints != original.fingerprints
    assert SegmentKey(original.content_id, original.segments[0].id) != SegmentKey(
        unrelated.content_id, unrelated.segments[0].id
    )


def test_detectable_source_change_rejects_only_affected_asset(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    changing = tmp_path / "changing.ast"
    write_ast(changing)
    write_ast(tmp_path / "stable.ast")
    initial = changing.stat()
    original = ASTReader.blocks
    calls = 0

    def changed(reader: ASTReader) -> Iterator[bytes]:
        nonlocal calls
        calls += 1
        for block in original(reader):
            if calls == 1:
                os.utime(
                    changing,
                    ns=(initial.st_atime_ns, initial.st_mtime_ns + 2_000_000_000),
                )
            yield block

    monkeypatch.setattr(ASTReader, "blocks", changed)
    with make_queue() as queue:
        scanned = result(queue, submit(queue, tmp_path, ["changing.ast", "stable.ast"]))
    assert not scanned.complete
    assert (
        scanned.failures[SourceAssetId("changing.ast")].kind == ScanFailureKind.UNSTABLE
    )
    assert set(scanned.fingerprints) == {SourceAssetId("stable.ast")}
    assert len(scanned.segments) == 1


@pytest.mark.parametrize("resource", SOURCE_RESOURCES)
def test_scan_waits_for_shared_resources(tmp_path: Path, resource: str) -> None:
    write_ast(tmp_path / "voice.ast")
    blocker = ControlledWorker()
    with make_queue() as queue:
        try:
            queue.submit(plan(resource), blocker)
            assert blocker.entered.wait(5)
            job = submit(queue, tmp_path, ["voice.ast"])
            eventually(lambda: queue.snapshot(job).detail == f"Waiting for: {resource}")
            assert queue.snapshot(job).state == JobState.QUEUED
        finally:
            blocker.release.set()
        assert result(queue, job).complete


def test_cancellation_disallows_late_result(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    write_ast(tmp_path / "voice.ast")
    entered, release = Event(), Event()
    original = ASTReader.blocks

    def blocked(reader: ASTReader) -> Iterator[bytes]:
        entered.set()
        assert release.wait(5)
        yield from original(reader)

    monkeypatch.setattr(ASTReader, "blocks", blocked)
    with make_queue() as queue:
        job = submit(queue, tmp_path, ["voice.ast"])
        try:
            assert entered.wait(5)
            assert queue.cancel(job)
            assert queue.snapshot(job).physical_running
            assert queue.snapshot(job).result is None
        finally:
            release.set()
        assert queue.drain(5)
        assert queue.snapshot(job).state == JobState.CANCELLED
        assert queue.snapshot(job).result is None
        assert not queue.snapshot(job).physical_running


def test_original_context_refusal(tmp_path: Path) -> None:
    write_ast(tmp_path / "voice.ast")

    def refuse(provider: str, source_id: str, root: Path) -> str | None:
        return "Original provenance unavailable"

    with make_queue(refuse) as queue:
        job = submit(queue, tmp_path, ["voice.ast"], check=refuse)
        assert queue.drain(5)
        assert queue.snapshot(job).state == JobState.NEEDS_ATTENTION
        assert queue.snapshot(job).result is None


def test_discovery_probe_does_not_decode(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    write_ast(tmp_path / "voice.ast")

    def unexpected(*args: object, **kwargs: object) -> None:
        pytest.fail("Discovery or probing opened the AST decoder")

    monkeypatch.setattr(ASTReader, "__init__", unexpected)
    candidates = select_folder(tmp_path).candidates
    assert len(candidates) == 1
    assert probe_installation(candidates[0]).ast_signature


def test_original_context_rechecked_before_result_publication(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    write_ast(tmp_path / "voice.ast")
    eligible = True
    original = ASTReader.blocks

    def check(provider: str, source_id: str, root: Path) -> str | None:
        if not eligible:
            return "Original context changed"
        return originals(provider, source_id, root)

    def invalidate(reader: ASTReader) -> Iterator[bytes]:
        nonlocal eligible
        yield from original(reader)
        eligible = False

    monkeypatch.setattr(ASTReader, "blocks", invalidate)
    with make_queue(check) as queue:
        job = submit(queue, tmp_path, ["voice.ast"], check=check)
        assert queue.drain(5)
        assert queue.snapshot(job).state == JobState.FAILED
        assert queue.snapshot(job).result is None
