import io
from pathlib import Path
from types import SimpleNamespace
from typing import cast

import numpy as np
import pytest

from muteinous.core.scan import ScanFailure, ScanResult
from muteinous.core.speech.analysis import SpeechAssessmentKind
from muteinous.core.speech.results import SpeechScanResult
from muteinous.infrastructure.inference.pipeline import SpeechPlan
from muteinous.infrastructure.jobs.queue import JobContext
from muteinous.infrastructure.persistence.performance_settings import (
    PerformanceSettings,
    RecommendedSettings,
)
from muteinous.infrastructure.sources.paths import ScanCancelled
from muteinous.infrastructure.storage.scan_persistence import ProvisionalNamespace
from muteinous.plugins.video_games.formats.audio.opus_packets import (
    OPUS_PACKETS_FORMAT,
)
from muteinous.plugins.video_games.formats.audio.supported import audio_formats
from muteinous.plugins.video_games.scanning.inventory import enumerate_candidates
from muteinous.plugins.video_games.scanning.job import submit_scan
from muteinous.plugins.video_games.scanning.speech import submit_speech_analysis
from tests.support.opus_packets import aligned_file, clip, opus_packets
from tests.support.scanning import make_queue, originals
from tests.support.speech import FakeAligner, FakeRecognizer, speech_pipeline
from tests.support.wwise import stand_in_provider
from tests.support.xbox_adpcm import encode_xbox_samples, xbox_sound


def test_opus_selection_requires_complete_first_clip(tmp_path: Path) -> None:
    long_packets = [bytes((0xF8,)) + bytes((index,)) * 1275 for index in range(9)]
    valid = clip(long_packets)
    assert len(valid) > OPUS_PACKETS_FORMAT.head_size
    (tmp_path / "valid.dat").write_bytes(valid)

    unterminated = b"".join(
        len(packet).to_bytes(2, "little", signed=True) + packet
        for packet in long_packets
    )
    (tmp_path / "unterminated.dat").write_bytes(unterminated)

    short_packets = [b"\xf8\x00"] * 8
    terminated = clip(short_packets)
    bad_padding = terminated + b"\x01" + bytes((-len(terminated) - 1) % 128)
    (tmp_path / "bad-padding.dat").write_bytes(bad_padding)

    context = cast(
        JobContext,
        SimpleNamespace(cancelled=False, report=lambda *_args, **_kwargs: None),
    )

    selected = enumerate_candidates(tmp_path, context, {}, kinds=audio_formats())

    assert [(path.name, kind.id) for path, kind in selected] == [
        ("valid.dat", "opus-packets")
    ]


@pytest.mark.parametrize("damaged_packet", [3, 40])
def test_opus_damaged_first_clip_is_selected_and_reported(
    tmp_path: Path, damaged_packet: int
) -> None:
    packets = opus_packets(count=48)
    damaged = bytearray(clip(packets))
    position = sum(2 + len(packet) for packet in packets[:damaged_packet])
    damaged[position : position + 2] = b"\0\0"
    raw = aligned_file(bytes(damaged), clip(opus_packets()), clip(opus_packets()))
    (tmp_path / "damaged.dat").write_bytes(raw)
    context = cast(
        JobContext,
        SimpleNamespace(cancelled=False, report=lambda *_args, **_kwargs: None),
    )
    selected = enumerate_candidates(tmp_path, context, {}, kinds=audio_formats())
    assert [(path.name, kind.id) for path, kind in selected] == [
        ("damaged.dat", "opus-packets")
    ]
    namespace = ProvisionalNamespace("video-games", "known-originals")
    with make_queue() as queue:
        job = submit_scan(
            queue,
            namespace=namespace,
            root=tmp_path,
            check_original=originals,
            formats=audio_formats(stand_in_provider()),
        )
        assert queue.drain(10)
        scan = queue.snapshot(job).result
        assert isinstance(scan, ScanResult)
        assert not scan.complete
        assert len(scan.segments) == 2
        assert any(
            "Opus packet data that is damaged or misaligned" in failure.detail
            for failure in scan.failures.values()
        )
        repeat_job = submit_scan(
            queue,
            namespace=namespace,
            root=tmp_path,
            check_original=originals,
            formats=audio_formats(stand_in_provider()),
            previous=scan,
        )
        assert queue.drain(10)
        repeated = queue.snapshot(repeat_job).result
    assert isinstance(repeated, ScanResult)
    assert {item.id for item in scan.segments} == {
        item.id for item in repeated.segments
    }
    assert repeated.failures


def test_opus_damaged_first_clip_and_one_later_clip_are_confirmed_and_reported(
    tmp_path: Path,
) -> None:
    packets = [
        packet[:1] + bytes((index,)) + packet[2:]
        for index, packet in enumerate(opus_packets(count=48))
    ]
    damaged = bytearray(clip(packets))
    packet_positions = []
    position = 0
    for packet in packets:
        packet_positions.append(position)
        position += 2 + len(packet)
    for packet_index in (8, 17, 27, 39):
        damaged[packet_positions[packet_index] : packet_positions[packet_index] + 2] = (
            b"\0\0"
        )
    raw = aligned_file(bytes(damaged), clip(opus_packets()))
    path = tmp_path / "damaged-and-one-good.dat"
    path.write_bytes(raw)
    context = cast(
        JobContext,
        SimpleNamespace(cancelled=False, report=lambda *_args, **_kwargs: None),
    )
    selected = enumerate_candidates(tmp_path, context, {}, kinds=audio_formats())
    assert [(candidate.name, kind.id) for candidate, kind in selected] == [
        (path.name, "opus-packets")
    ]
    namespace = ProvisionalNamespace("video-games", "known-originals")
    with make_queue() as queue:
        job = submit_scan(
            queue,
            namespace=namespace,
            root=tmp_path,
            check_original=originals,
            formats=audio_formats(stand_in_provider()),
        )
        assert queue.drain(10)
        scan = queue.snapshot(job).result
    assert isinstance(scan, ScanResult)
    assert not scan.complete
    assert len(scan.segments) == 1
    assert any(
        "damaged or misaligned" in failure.detail and "not censored" in failure.detail
        for failure in scan.failures.values()
    )


def test_mostly_unread_opus_file_keeps_segments_and_marks_scan_incomplete(
    tmp_path: Path,
) -> None:
    root = tmp_path / "install"
    root.mkdir()
    clips = aligned_file(clip(opus_packets()), clip(opus_packets()))
    (root / "voice.dat").write_bytes(clips + bytes(16_384))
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
        scan = queue.snapshot(job).result

    assert isinstance(scan, ScanResult)
    assert not scan.complete
    assert len(scan.segments) == 2
    assert any(
        "not turned into clips; what that part holds is not known" in failure.detail
        for failure in scan.failures.values()
    )


def test_opus_confirmation_cancellation_stops_enumeration(tmp_path: Path) -> None:
    packets = [bytes((0xF8,)) + bytes((index,)) * 1275 for index in range(9)]
    (tmp_path / "long.dat").write_bytes(clip(packets))

    class CancelAfterChecks:
        checks = 0

        @property
        def cancelled(self) -> bool:
            self.checks += 1
            return self.checks >= 5

        def report(self, *_args: object, **_kwargs: object) -> None:
            pass

    context = cast(JobContext, CancelAfterChecks())
    failures: dict[str, ScanFailure] = {}

    with pytest.raises(ScanCancelled):
        enumerate_candidates(tmp_path, context, failures, kinds=audio_formats())

    assert failures == {}


def test_opus_requires_two_later_clips_to_confirm(tmp_path: Path) -> None:
    packets = opus_packets(count=48)
    later = clip(packets)
    raw = b"\x91" * 128 + later
    path = tmp_path / "one-later-clip.dat"
    path.write_bytes(raw)
    assert OPUS_PACKETS_FORMAT.matches_head(raw[: OPUS_PACKETS_FORMAT.head_size])
    context = cast(
        JobContext,
        SimpleNamespace(cancelled=False, report=lambda *_args, **_kwargs: None),
    )
    assert enumerate_candidates(tmp_path, context, {}, kinds=audio_formats()) == []


def test_large_unclaimed_file_uses_confirmation_but_small_one_does_not(
    tmp_path: Path,
) -> None:
    context = cast(
        JobContext,
        SimpleNamespace(cancelled=False, report=lambda *_args, **_kwargs: None),
    )
    clips = aligned_file(clip(opus_packets()), clip(opus_packets()))

    def create(path: Path, size: int) -> None:
        with path.open("wb") as stream:
            stream.write(b"x" * (512 * 1024))
            stream.write(bytes((-stream.tell()) % 128))
            stream.write(clips)
            stream.truncate(size)

    large = tmp_path / "large.dat"
    small = tmp_path / "small.dat"
    create(large, 256 * 1024 * 1024)
    create(small, 2 * 1024 * 1024)

    selected = enumerate_candidates(tmp_path, context, {}, kinds=audio_formats())

    assert [(path.name, kind.id) for path, kind in selected] == [
        ("large.dat", "opus-packets")
    ]


def test_headerless_opus_loose_file_scan_rescan_and_speech(tmp_path: Path) -> None:
    root = tmp_path / "install"
    root.mkdir()
    data = aligned_file(
        clip(opus_packets()), clip(opus_packets(channels=2)), gap=b"\x9a"
    )
    (root / "voice.dat").write_bytes(data)
    namespace = ProvisionalNamespace("video-games", "known-originals")
    formats = audio_formats(stand_in_provider())
    pipeline = speech_pipeline(FakeRecognizer(), FakeAligner())
    with make_queue() as queue:
        job = submit_scan(
            queue,
            namespace=namespace,
            root=root,
            check_original=originals,
            formats=formats,
        )
        assert queue.drain(10)
        scan = queue.snapshot(job).result
        assert isinstance(scan, ScanResult)
        repeat_job = submit_scan(
            queue,
            namespace=namespace,
            root=root,
            check_original=originals,
            formats=formats,
            previous=scan,
        )
        assert queue.drain(10)
        repeated = queue.snapshot(repeat_job).result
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
    assert isinstance(scan, ScanResult)
    assert isinstance(repeated, ScanResult)
    ids = {item.id for item in scan.segments}
    assert len(ids) == 2 and all("voice.dat" in item for item in ids)
    assert ids == {item.id for item in repeated.segments}
    assert isinstance(speech, SpeechScanResult)
    assert set(speech.assessments) == ids
    assert all(
        item.kind == SpeechAssessmentKind.SPEECH_RECOGNIZED
        for item in speech.assessments.values()
    )


def test_mixed_opus_and_xbox_scan_rescan_speech_and_selection(tmp_path: Path) -> None:
    root = tmp_path / "install"
    root.mkdir()
    opus = aligned_file(clip(opus_packets()), clip(opus_packets(channels=2)))
    sample_time = np.arange(56_448) / 44_100
    adpcm = encode_xbox_samples(
        (12_000 * np.sin(2 * np.pi * 440 * sample_time)).astype(np.int16).reshape(-1, 1)
    )
    raw = opus + bytes((-len(opus)) % 128) + adpcm
    (root / "mixed.dat").write_bytes(raw)
    (root / "adpcm-only.dat").write_bytes(xbox_sound(2))
    namespace = ProvisionalNamespace("video-games", "known-originals")
    formats = audio_formats(stand_in_provider())
    pipeline = speech_pipeline(FakeRecognizer(), FakeAligner())
    context = cast(
        JobContext,
        SimpleNamespace(cancelled=False, report=lambda *_args, **_kwargs: None),
    )
    selected = enumerate_candidates(root, context, {}, kinds=formats)
    assert [(path.name, fmt.id) for path, fmt in selected] == [
        ("mixed.dat", "opus-packets")
    ]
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
        repeated = queue.snapshot(rescan_job).result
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
    assert isinstance(repeated, ScanResult)
    assert isinstance(speech, SpeechScanResult)
    assert len(scan.segments) == 3
    assert {item.id for item in scan.segments} == {
        item.id for item in repeated.segments
    }
    assert OPUS_PACKETS_FORMAT.sounds is not None
    opus_listing = OPUS_PACKETS_FORMAT.sounds(io.BytesIO(opus), len(opus))
    assert opus_listing is not None
    expected_opus_ids = {
        f"opus-packets:mixed.dat::{sound.offset}" for sound in opus_listing.sounds
    }
    assert expected_opus_ids <= {segment.id for segment in scan.segments}
    assert "xbox-adpcm" in {item.native_encoding for item in scan.audio.values()}
    assert set(speech.assessments) == {item.id for item in scan.segments}
    assert all(
        item.kind == SpeechAssessmentKind.SPEECH_RECOGNIZED
        for item in speech.assessments.values()
    )


def test_opus_decode_failure_is_reported_by_speech_job(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "install"
    root.mkdir()
    (root / "voice.dat").write_bytes(clip(opus_packets()))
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
        assert len(scan.segments) == 1

        import muteinous.plugins.video_games.formats.audio.opus_packets as module

        monkeypatch.setattr(module, "decode_packet", lambda *_args: [])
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

    assert isinstance(speech, SpeechScanResult)
    segment_id = scan.segments[0].id
    assert speech.assessments[segment_id].kind == SpeechAssessmentKind.FAILED
