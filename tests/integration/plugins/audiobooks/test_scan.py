from __future__ import annotations

import struct
from fractions import Fraction
from pathlib import Path
from threading import Event
from typing import cast

import pytest

from muteinous.core.scan import ScanFailureKind
from muteinous.infrastructure.jobs.queue import JobQueue, JobState
from muteinous.infrastructure.sources.fingerprints import fingerprint_file
from muteinous.infrastructure.sources.scheduled import (
    OriginalCheck,
    source_verification_capacities,
)
from muteinous.models.source import SourceAssetId
from muteinous.plugins.audiobooks.container import Profile
from muteinous.plugins.audiobooks.scan import (
    SCAN_BACKEND,
    AudiobookScan,
    submit_audiobook_scan,
    validate_audiobook_scan_plan,
)
from muteinous.plugins.audiobooks.tools import ToolIdentity
from muteinous.plugins.video_games.scanning.job import ProvisionalNamespace
from tests.support.audiobook_mp4 import box, make_mp4, metadata_atoms


def known_original(provider: str, source_id: str, root: Path) -> str | None:
    return None if provider == "audiobooks" and source_id == "original" else "unknown"


def make_queue(check: OriginalCheck = known_original) -> JobQueue:
    return JobQueue(
        source_verification_capacities({"cpu": 1}),
        lambda plan: (
            validate_audiobook_scan_plan(plan, check)
            if plan.backend == SCAN_BACKEND
            else None
        ),
    )


def fake_tool() -> ToolIdentity:
    return ToolIdentity(
        Path("C:/tools/ffmpeg.exe"), "0" * 64, "ffmpeg 9.1", "", frozenset(), True
    )


def test_scan_builds_audio_and_text_segments_without_modifying_source(
    tmp_path: Path,
) -> None:
    source = tmp_path / "book.m4b"
    source.write_bytes(make_mp4(metadata=metadata_atoms(cover=True), chapters=True))
    before = source.stat()
    tool = fake_tool()

    def decoder(
        ffmpeg: Path, selected: Path, profile: Profile, *, cancelled: object
    ) -> int:
        assert selected == source
        return profile.presentation_frames

    queue = make_queue()
    try:
        job = submit_audiobook_scan(
            queue,
            namespace=ProvisionalNamespace("audiobooks", "original"),
            path=source,
            check_original=known_original,
            ffmpeg=tool,
            decoder=decoder,
        )
        assert queue.drain(5)
        snapshot = queue.snapshot(job)
        assert snapshot.state == JobState.COMPLETED
        scanned = cast(AudiobookScan, snapshot.result)
    finally:
        queue.close()

    result = scanned.result
    assert result.complete
    assert {segment.id for segment in result.segments} == {
        "audio",
        "field:©nam",
        "chapter:0",
        "chapter:1",
    }
    assert scanned.texts == {
        "field:©nam": "cafe\u0301  \U0001d11e",
        "chapter:0": "One",
        "chapter:1": "Two",
    }
    assert scanned.metadata.chapters[1].start == Fraction(1, 50)
    assert scanned.metadata.artwork
    assert result.audio["audio"].pcm.channels == 1
    asset = SourceAssetId("book.m4b")
    assert result.dependencies == {
        segment.id: frozenset({asset}) for segment in result.segments
    }
    assert str(result.fingerprints[asset]).startswith("blake3:")
    assert (source.stat().st_mtime_ns, source.read_bytes()) == (
        before.st_mtime_ns,
        make_mp4(metadata=metadata_atoms(cover=True), chapters=True),
    )


def test_stereo_scan_preserves_channel_layout(tmp_path: Path) -> None:
    source = tmp_path / "stereo.m4b"
    source.write_bytes(make_mp4(channels=2))
    queue = make_queue()
    try:
        job = submit_audiobook_scan(
            queue,
            namespace=ProvisionalNamespace("audiobooks", "original"),
            path=source,
            check_original=known_original,
            ffmpeg=fake_tool(),
            decoder=lambda ffmpeg, selected, profile, *, cancelled: (
                profile.presentation_frames
            ),
        )
        assert queue.drain(5)
        scanned = cast(AudiobookScan, queue.snapshot(job).result)
    finally:
        queue.close()
    assert scanned.result.complete
    assert {segment.id for segment in scanned.result.segments} == {"audio"}
    assert scanned.result.audio["audio"].pcm.channels == 2
    assert scanned.result.audio["audio"].pcm.channel_mask == 3


@pytest.mark.parametrize(
    ("payload", "kind"),
    [
        (make_mp4(encrypted_entry=True), ScanFailureKind.UNSUPPORTED),
        (
            make_mp4(extra_moov=box(b"mvex", b"")),
            ScanFailureKind.UNSUPPORTED,
        ),
        (make_mp4(video=True), ScanFailureKind.UNSUPPORTED),
        (make_mp4(second_audio=True), ScanFailureKind.UNSUPPORTED),
        (make_mp4()[:-1], ScanFailureKind.MALFORMED),
        (
            b"RIFF"
            + struct.pack("<I", 36)
            + b"WAVEfmt "
            + struct.pack("<IHHIIHH", 16, 1, 1, 8000, 8000, 1, 8)
            + b"data"
            + struct.pack("<I", 0),
            ScanFailureKind.MALFORMED,
        ),
    ],
    ids=(
        "encrypted",
        "fragmented",
        "video",
        "second-audio",
        "truncated",
        "wav-disguised",
    ),
)
def test_scan_refusals_return_failures_without_modifying_source(
    tmp_path: Path, payload: bytes, kind: ScanFailureKind
) -> None:
    source = tmp_path / "refused.m4b"
    source.write_bytes(payload)
    before = source.stat()
    queue = make_queue()
    try:
        job = submit_audiobook_scan(
            queue,
            namespace=ProvisionalNamespace("audiobooks", "original"),
            path=source,
            check_original=known_original,
            ffmpeg=fake_tool(),
        )
        assert queue.drain(5)
        scanned = cast(AudiobookScan, queue.snapshot(job).result)
    finally:
        queue.close()
    assert not scanned.result.complete
    assert not scanned.result.segments
    assert scanned.result.failures[SourceAssetId(source.name)].kind == kind
    assert source.read_bytes() == payload
    assert source.stat().st_mtime_ns == before.st_mtime_ns


@pytest.mark.parametrize(
    ("offset", "complete"),
    [(-1, False), (1023, True), (1024, False)],
    ids=("below-presentation", "max-padding-accepted", "padding-too-large"),
)
def test_decoded_frame_count_bounds(
    tmp_path: Path, offset: int, complete: bool
) -> None:
    source = tmp_path / "bad.m4b"
    source.write_bytes(make_mp4())

    def mismatch(
        ffmpeg: Path, selected: Path, profile: Profile, *, cancelled: object
    ) -> int:
        return profile.presentation_frames + offset

    queue = make_queue()
    try:
        job = submit_audiobook_scan(
            queue,
            namespace=ProvisionalNamespace("audiobooks", "original"),
            path=source,
            check_original=known_original,
            ffmpeg=fake_tool(),
            decoder=mismatch,
        )
        assert queue.drain(5)
        scanned = cast(AudiobookScan, queue.snapshot(job).result)
    finally:
        queue.close()
    assert scanned.result.complete is complete
    if complete:
        assert scanned.result.segments
        assert not scanned.result.failures
    else:
        assert not scanned.result.segments
        assert (
            scanned.result.failures[SourceAssetId("bad.m4b")].kind
            == ScanFailureKind.MALFORMED
        )


def test_source_changed_during_decode_is_unstable_without_segments(
    tmp_path: Path,
) -> None:
    source = tmp_path / "changed.m4b"
    source.write_bytes(make_mp4())

    def mutate(
        ffmpeg: Path, selected: Path, profile: Profile, *, cancelled: object
    ) -> int:
        with selected.open("ab") as target:
            target.write(b"changed")
        return profile.presentation_frames

    queue = make_queue()
    try:
        job = submit_audiobook_scan(
            queue,
            namespace=ProvisionalNamespace("audiobooks", "original"),
            path=source,
            check_original=known_original,
            ffmpeg=fake_tool(),
            decoder=mutate,
        )
        assert queue.drain(5)
        scanned = cast(AudiobookScan, queue.snapshot(job).result)
    finally:
        queue.close()
    failure = scanned.result.failures[SourceAssetId(source.name)]
    assert failure.kind == ScanFailureKind.UNSTABLE
    assert not scanned.result.segments


def test_original_refusal_prevents_scan(tmp_path: Path) -> None:
    source = tmp_path / "book.m4b"
    source.write_bytes(make_mp4())

    def refuse(provider: str, source_id: str, root: Path) -> str:
        return "not original"

    queue = make_queue(refuse)
    try:
        job = submit_audiobook_scan(
            queue,
            namespace=ProvisionalNamespace("audiobooks", "original"),
            path=source,
            check_original=refuse,
            ffmpeg=fake_tool(),
        )
        assert queue.drain(5)
        snapshot = queue.snapshot(job)
    finally:
        queue.close()
    assert snapshot.state == JobState.NEEDS_ATTENTION
    assert snapshot.result is None


def test_no_aac_capability_is_reported_as_unsupported(tmp_path: Path) -> None:
    source = tmp_path / "book.m4b"
    source.write_bytes(make_mp4())
    tool = fake_tool()
    unavailable = ToolIdentity(
        tool.path,
        tool.sha256,
        tool.version_banner,
        tool.configuration_line,
        tool.flags,
        False,
    )
    queue = make_queue()
    try:
        job = submit_audiobook_scan(
            queue,
            namespace=ProvisionalNamespace("audiobooks", "original"),
            path=source,
            check_original=known_original,
            ffmpeg=unavailable,
        )
        assert queue.drain(5)
        scanned = cast(AudiobookScan, queue.snapshot(job).result)
    finally:
        queue.close()
    failure = scanned.result.failures[SourceAssetId("book.m4b")]
    assert failure.kind == ScanFailureKind.UNSUPPORTED
    assert not scanned.result.segments


def test_distinct_namespaces_and_source_verification_invalidate_all_segments(
    tmp_path: Path,
) -> None:
    from muteinous.infrastructure.sources.validity import compare_source_evidence

    source = tmp_path / "book.m4b"
    source.write_bytes(make_mp4(metadata=metadata_atoms(), chapters=True))
    queue = make_queue()
    try:
        scans: list[AudiobookScan] = []
        for _ in range(2):
            job = submit_audiobook_scan(
                queue,
                namespace=ProvisionalNamespace("audiobooks", "original"),
                path=source,
                check_original=known_original,
                ffmpeg=fake_tool(),
                decoder=lambda ffmpeg, selected, profile, *, cancelled: (
                    profile.presentation_frames
                ),
            )
            assert queue.drain(5)
            scans.append(cast(AudiobookScan, queue.snapshot(job).result))
    finally:
        queue.close()
    previous, other = scans
    assert previous.result.content_id != other.result.content_id
    source.write_bytes(make_mp4(metadata=metadata_atoms(), chapters=True) + b"\x00")
    current = fingerprint_file(source)
    invalidated = compare_source_evidence(
        {segment.id: segment for segment in previous.result.segments},
        previous.result.dependencies,
        previous.result.dependencies,
        previous.result.fingerprints,
        {SourceAssetId("book.m4b"): current},
    )
    assert invalidated.invalidated == frozenset(
        segment.id for segment in previous.result.segments
    )


def test_cancellation_publishes_no_scan_result_and_preserves_source(
    tmp_path: Path,
) -> None:
    source = tmp_path / "book.m4b"
    original = make_mp4()
    source.write_bytes(original)
    before = source.stat()
    entered, release = Event(), Event()

    def blocked(
        ffmpeg: Path, selected: Path, profile: Profile, *, cancelled: object
    ) -> int:
        entered.set()
        assert release.wait(5)
        return profile.presentation_frames

    queue = make_queue()
    try:
        job = submit_audiobook_scan(
            queue,
            namespace=ProvisionalNamespace("audiobooks", "original"),
            path=source,
            check_original=known_original,
            ffmpeg=fake_tool(),
            decoder=blocked,
        )
        assert entered.wait(5)
        assert queue.cancel(job)
        release.set()
        assert queue.drain(5)
        snapshot = queue.snapshot(job)
    finally:
        release.set()
        queue.close()
    assert snapshot.state == JobState.CANCELLED
    assert snapshot.result is None
    assert source.read_bytes() == original
    assert source.stat().st_mtime_ns == before.st_mtime_ns
