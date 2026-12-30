from __future__ import annotations

import zipfile
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from muteinous.core.scan import ScanResult
from muteinous.infrastructure.jobs.queue import JobState
from muteinous.infrastructure.storage.scan_persistence import ProvisionalNamespace
from muteinous.models.source import SourceAssetId
from muteinous.plugins.video_games.formats.audio import supported as supported_module
from muteinous.plugins.video_games.formats.audio.containers import bank_format
from muteinous.plugins.video_games.formats.audio.fsb import fmod_format
from muteinous.plugins.video_games.formats.audio.supported import audio_formats
from muteinous.plugins.video_games.formats.errors import MalformedFormat
from muteinous.plugins.video_games.scanning import job as job_module
from muteinous.plugins.video_games.scanning.job import submit_scan
from tests.support.audio_banks import fmod_container, fsb5, marker
from tests.support.scanning import make_queue, originals, write_ast, write_wav
from tests.support.vpk import build_vpk
from tests.support.wwise import build_wem, stand_in_provider
from tests.support.wwise_banks import build_bank


def test_reader_revision_change_rereads_loose_file_and_keeps_language_hints(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "install"
    root.mkdir()
    write_ast(root / "voice.ast")
    namespace = ProvisionalNamespace("video-games", "known-originals")
    with make_queue() as queue:
        first_job = submit_scan(
            queue, namespace=namespace, root=root, check_original=originals
        )
        assert queue.drain(5)
        first = queue.snapshot(first_job).result
        assert isinstance(first, ScanResult)
        assert first.reader_revision == supported_module.READER_REVISION
        assert first.reader_revision is not None

        monkeypatch.setattr(
            "muteinous.plugins.video_games.scanning.job.READER_REVISION",
            first.reader_revision + 1,
        )
        opened: list[str] = []
        changed_job = submit_scan(
            queue,
            namespace=namespace,
            root=root,
            check_original=originals,
            previous=replace(first, segment_language_hints={"ast:voice.ast": "ja"}),
            on_read=lambda _fmt, asset: opened.append(str(asset)),
        )
        assert queue.drain(5)
        changed = queue.snapshot(changed_job).result
        assert isinstance(changed, ScanResult)
        assert opened
        assert changed.reader_revision == first.reader_revision + 1
        assert changed.segment_language_hints == {"ast:voice.ast": "ja"}

        same_reads: list[str] = []
        same_job = submit_scan(
            queue,
            namespace=namespace,
            root=root,
            check_original=originals,
            previous=changed,
            on_read=lambda _fmt, asset: same_reads.append(str(asset)),
        )
        assert queue.drain(5)
        same = queue.snapshot(same_job).result
        assert isinstance(same, ScanResult)
        assert same_reads == []

        unrecorded_reads: list[str] = []
        legacy_job = submit_scan(
            queue,
            namespace=namespace,
            root=root,
            check_original=originals,
            previous=replace(changed, reader_revision=None),
            on_read=lambda _fmt, asset: unrecorded_reads.append(str(asset)),
        )
        assert queue.drain(5)
        assert isinstance(queue.snapshot(legacy_job).result, ScanResult)
        assert unrecorded_reads


def test_reader_revision_change_rereads_container(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "install"
    root.mkdir()
    (root / "voice.bnk").write_bytes(build_bank([(17, build_wem(b"\x01\x00\x02\x00"))]))
    namespace = ProvisionalNamespace("video-games", "known-originals")
    formats = audio_formats(stand_in_provider())
    with make_queue() as queue:
        initial_job = submit_scan(
            queue,
            namespace=namespace,
            root=root,
            check_original=originals,
            formats=formats,
        )
        assert queue.drain(5)
        initial = queue.snapshot(initial_job).result
        assert isinstance(initial, ScanResult)
        assert initial.reader_revision is not None
        monkeypatch.setattr(
            "muteinous.plugins.video_games.scanning.job.READER_REVISION",
            initial.reader_revision + 1,
        )
        opened: list[str] = []
        changed_job = submit_scan(
            queue,
            namespace=namespace,
            root=root,
            check_original=originals,
            formats=formats,
            previous=initial,
            on_read=lambda _fmt, asset: opened.append(str(asset)),
        )
        assert queue.drain(5)
        changed = queue.snapshot(changed_job).result
    assert isinstance(changed, ScanResult)
    assert opened
    assert changed.reader_revision == initial.reader_revision + 1


def _assert_fresh_equivalent(rescan: ScanResult, fresh: ScanResult) -> None:
    assert rescan.segments == fresh.segments
    assert rescan.audio == fresh.audio
    assert rescan.dependencies == fresh.dependencies
    assert rescan.fingerprints == fresh.fingerprints
    assert rescan.failures == fresh.failures
    assert rescan.unused_chunks == fresh.unused_chunks


def test_loose_wwise_bank_retries_only_failed_media(
    tmp_path: Path, monkeypatch: Any
) -> None:
    root = tmp_path / "install"
    root.mkdir()
    (root / "voice.bnk").write_bytes(
        build_bank(
            [(17, build_wem(b"\x01\x00\x02\x00")), (18, build_wem(b"\x03\x00\x04\x00"))]
        )
    )
    original = getattr(job_module, "read_listed_sound")
    fail = True
    attempts: list[str] = []

    def reader(fmt: Any, view: Any, sound: Any, **kwargs: Any) -> Any:
        nonlocal fail
        attempts.append(sound.key)
        if sound.key == "18" and fail:
            raise MalformedFormat("synthetic first-pass media failure")
        return original(fmt, view, sound, **kwargs)

    monkeypatch.setattr(job_module, "read_listed_sound", reader)
    namespace = ProvisionalNamespace("video-games", "known-originals")
    formats = audio_formats(stand_in_provider())
    with make_queue() as queue:
        first_job = submit_scan(
            queue,
            namespace=namespace,
            root=root,
            check_original=originals,
            formats=formats,
        )
        assert queue.drain(5)
        first = queue.snapshot(first_job).result
        assert isinstance(first, ScanResult)
        attempts.clear()
        fail = False
        opened: list[str] = []
        rescan_job = submit_scan(
            queue,
            namespace=namespace,
            root=root,
            check_original=originals,
            formats=formats,
            previous=first,
            on_read=lambda _fmt, _asset: opened.append("reader"),
        )
        assert queue.drain(5)
        rescan = queue.snapshot(rescan_job).result
        rescan_reads = list(attempts)
        fresh_job = submit_scan(
            queue,
            namespace=namespace,
            root=root,
            check_original=originals,
            formats=formats,
        )
        assert queue.drain(5)
        fresh = queue.snapshot(fresh_job).result
    assert isinstance(rescan, ScanResult)
    assert isinstance(fresh, ScanResult)
    assert rescan_reads == ["18"]
    assert opened == ["reader"]
    _assert_fresh_equivalent(rescan, fresh)


def test_loose_fmod_rescan_stages_only_partial_bank_and_reads_failed_subsong(
    tmp_path: Path, monkeypatch: Any
) -> None:
    root = tmp_path / "install"
    root.mkdir()
    (root / "multi.bank").write_bytes(
        fmod_container(
            [
                fsb5(marker(["01000200", "03000400"]), count=2),
                fsb5(marker(["05000600"]), count=1),
            ]
        )
    )
    base = fmod_format(stand_in_provider())
    stage = base.stage
    assert stage is not None
    staged_keys: list[str] = []

    def counted_stage(*args: Any, **kwargs: Any) -> Any:
        bank = stage(*args, **kwargs)
        staged_keys.append(str(getattr(bank, "path")))
        return bank

    formats = (replace(base, stage=counted_stage),)
    original_read = getattr(job_module, "read_bank_sound")
    fail = True

    def read_bank(staged: Any, index: int, **kwargs: Any) -> Any:
        nonlocal fail
        if index == 2 and fail:
            raise MalformedFormat("synthetic first-pass subsong failure")
        return original_read(staged, index, **kwargs)

    monkeypatch.setattr(job_module, "read_bank_sound", read_bank)
    namespace = ProvisionalNamespace("video-games", "known-originals")
    with make_queue() as queue:
        first_job = submit_scan(
            queue,
            namespace=namespace,
            root=root,
            check_original=originals,
            formats=formats,
        )
        assert queue.drain(10)
        first = queue.snapshot(first_job).result
        assert isinstance(first, ScanResult)
        staged_keys.clear()
        fail = False
        opened: list[str] = []
        rescan_job = submit_scan(
            queue,
            namespace=namespace,
            root=root,
            check_original=originals,
            formats=formats,
            previous=first,
            on_read=lambda _fmt, asset: opened.append(str(asset)),
        )
        assert queue.drain(10)
        rescan = queue.snapshot(rescan_job).result
        rescan_stages = list(staged_keys)
        fresh_job = submit_scan(
            queue,
            namespace=namespace,
            root=root,
            check_original=originals,
            formats=formats,
        )
        assert queue.drain(10)
        fresh = queue.snapshot(fresh_job).result
    assert isinstance(rescan, ScanResult)
    assert isinstance(fresh, ScanResult)
    assert len(rescan_stages) == 1
    assert opened == ["multi.bank"]
    _assert_fresh_equivalent(rescan, fresh)


def test_nested_wwise_bank_retries_only_failed_media(
    tmp_path: Path, monkeypatch: Any
) -> None:
    root = tmp_path / "install"
    root.mkdir()
    with zipfile.ZipFile(root / "banks.zip", "w") as archive:
        archive.writestr(
            "voice.bnk",
            build_bank(
                [
                    (17, build_wem(b"\x01\x00\x02\x00")),
                    (18, build_wem(b"\x03\x00\x04\x00")),
                ]
            ),
        )
    original = getattr(job_module, "read_inner_sound")
    fail = True
    attempts: list[str] = []

    def reader(view: Any, sound: Any, **kwargs: Any) -> Any:
        nonlocal fail
        attempts.append(sound.key)
        if fail:
            fail = False
            raise MalformedFormat("synthetic nested-media failure")
        return original(view, sound, **kwargs)

    monkeypatch.setattr(job_module, "read_inner_sound", reader)
    namespace = ProvisionalNamespace("video-games", "known-originals")
    formats = audio_formats(stand_in_provider())
    with make_queue() as queue:
        first_job = submit_scan(
            queue,
            namespace=namespace,
            root=root,
            check_original=originals,
            formats=formats,
        )
        assert queue.drain(5)
        first = queue.snapshot(first_job).result
        assert isinstance(first, ScanResult)
        attempts.clear()
        fail = False
        opened: list[str] = []
        rescan_job = submit_scan(
            queue,
            namespace=namespace,
            root=root,
            check_original=originals,
            formats=formats,
            previous=first,
            on_read=lambda _fmt, asset: opened.append(str(asset)),
        )
        assert queue.drain(5)
        rescan = queue.snapshot(rescan_job).result
        rescan_reads = list(attempts)
        fresh_job = submit_scan(
            queue,
            namespace=namespace,
            root=root,
            check_original=originals,
            formats=formats,
        )
        assert queue.drain(5)
        fresh = queue.snapshot(fresh_job).result
    assert isinstance(rescan, ScanResult)
    assert isinstance(fresh, ScanResult)
    assert len(rescan_reads) == 1
    assert opened == ["banks.zip"]
    _assert_fresh_equivalent(rescan, fresh)


def test_changed_container_after_failure_rereads_every_sound(
    tmp_path: Path, monkeypatch: Any
) -> None:
    root = tmp_path / "install"
    root.mkdir()
    wav = write_wav(tmp_path / "source.wav")
    archive_path = root / "voices.zip"
    with zipfile.ZipFile(archive_path, "w") as archive:
        archive.writestr("one.wav", wav)
        archive.writestr("two.wav", wav)
    namespace = ProvisionalNamespace("video-games", "known-originals")
    original = getattr(job_module, "read_listed_sound")
    fail = True

    def reader(fmt: Any, view: Any, sound: Any, **kwargs: Any) -> Any:
        nonlocal fail
        if sound.key == "two.wav" and fail:
            raise MalformedFormat("synthetic first-pass failure")
        return original(fmt, view, sound, **kwargs)

    monkeypatch.setattr(job_module, "read_listed_sound", reader)
    formats = audio_formats()
    with make_queue() as queue:
        first_job = submit_scan(
            queue,
            namespace=namespace,
            root=root,
            check_original=originals,
            formats=formats,
        )
        assert queue.drain(5)
        first = queue.snapshot(first_job).result
        assert isinstance(first, ScanResult)
        with zipfile.ZipFile(archive_path, "w") as archive:
            archive.writestr("one.wav", wav)
            archive.writestr(
                "two.wav", write_wav(tmp_path / "changed.wav", data=b"\x03\x04")
            )
        fail = False
        read_keys: list[str] = []

        def count_reader(fmt: Any, view: Any, sound: Any, **kwargs: Any) -> Any:
            read_keys.append(sound.key)
            return reader(fmt, view, sound, **kwargs)

        monkeypatch.setattr(job_module, "read_listed_sound", count_reader)
        rescan_job = submit_scan(
            queue,
            namespace=namespace,
            root=root,
            check_original=originals,
            formats=formats,
            previous=first,
        )
        assert queue.drain(5)
        rescan = queue.snapshot(rescan_job).result
        rescan_reads = list(read_keys)
        fresh_job = submit_scan(
            queue,
            namespace=namespace,
            root=root,
            check_original=originals,
            formats=formats,
        )
        assert queue.drain(5)
        fresh = queue.snapshot(fresh_job).result
    assert isinstance(rescan, ScanResult)
    assert isinstance(fresh, ScanResult)
    assert rescan_reads == ["one.wav", "two.wav"]
    assert read_keys == ["one.wav", "two.wav", "one.wav", "two.wav"]
    _assert_fresh_equivalent(rescan, fresh)


def test_nested_bank_listing_failure_is_retried_without_rereading_neighbor(
    tmp_path: Path, monkeypatch: Any
) -> None:
    root = tmp_path / "install"
    root.mkdir()
    wav = write_wav(tmp_path / "neighbor.wav")
    with zipfile.ZipFile(root / "mixed.zip", "w") as archive:
        archive.writestr(
            "voice.bnk", build_bank([(17, build_wem(b"\x01\x00\x02\x00"))])
        )
        archive.writestr("neighbor.wav", wav)
    base = bank_format(stand_in_provider())
    original_sounds = base.sounds
    assert original_sounds is not None
    fail_listing = True

    def sounds(*args: Any, **kwargs: Any) -> Any:
        nonlocal fail_listing
        if fail_listing:
            fail_listing = False
            raise MalformedFormat("synthetic nested-bank listing failure")
        return original_sounds(*args, **kwargs)

    monkeypatch.setattr(
        supported_module,
        "bank_format",
        lambda _decoder=None, _limits=None: replace(base, sounds=sounds),
    )
    formats = supported_module.audio_formats(stand_in_provider())
    original_reader = getattr(job_module, "read_listed_sound")
    read_keys: list[str] = []

    def reader(fmt: Any, view: Any, sound: Any, **kwargs: Any) -> Any:
        read_keys.append(sound.key)
        return original_reader(fmt, view, sound, **kwargs)

    monkeypatch.setattr(job_module, "read_listed_sound", reader)
    namespace = ProvisionalNamespace("video-games", "known-originals")
    with make_queue() as queue:
        first_job = submit_scan(
            queue,
            namespace=namespace,
            root=root,
            check_original=originals,
            formats=formats,
        )
        assert queue.drain(5)
        first = queue.snapshot(first_job).result
        assert isinstance(first, ScanResult)
        read_keys.clear()
        rescan_job = submit_scan(
            queue,
            namespace=namespace,
            root=root,
            check_original=originals,
            formats=formats,
            previous=first,
        )
        assert queue.drain(5)
        rescan = queue.snapshot(rescan_job).result
        rescan_reads = list(read_keys)
        fresh_job = submit_scan(
            queue,
            namespace=namespace,
            root=root,
            check_original=originals,
            formats=formats,
        )
        assert queue.drain(5)
        fresh = queue.snapshot(fresh_job).result
    assert isinstance(rescan, ScanResult)
    assert isinstance(fresh, ScanResult)
    assert "zip:mixed.zip::voice.bnk::17" in {segment.id for segment in rescan.segments}
    assert rescan_reads.count("neighbor.wav") == 0
    _assert_fresh_equivalent(rescan, fresh)


def test_failed_fmod_rescan_keeps_up_front_temporary_space_stage(
    tmp_path: Path, monkeypatch: Any
) -> None:
    root = tmp_path / "install"
    root.mkdir()
    (root / "voice.bank").write_bytes(
        fmod_container([fsb5(marker(["01000200", "03000400"]), count=2)])
    )
    base = fmod_format(stand_in_provider())
    formats = (replace(base, minimum_temporary=lambda *_args, **_kwargs: 4096),)
    original = getattr(job_module, "read_bank_sound")
    fail = True

    def reader(staged: Any, index: int, **kwargs: Any) -> Any:
        nonlocal fail
        if index == 2 and fail:
            raise MalformedFormat("synthetic first-pass subsong failure")
        return original(staged, index, **kwargs)

    monkeypatch.setattr(job_module, "read_bank_sound", reader)
    namespace = ProvisionalNamespace("video-games", "known-originals")
    with make_queue() as queue:
        first_job = submit_scan(
            queue,
            namespace=namespace,
            root=root,
            check_original=originals,
            formats=formats,
        )
        assert queue.drain(10)
        first = queue.snapshot(first_job).result
        assert isinstance(first, ScanResult)
        fail = False
        job_id = ""
        observed: list[str | None] = []

        def on_read(_fmt: str, _asset: Any) -> None:
            observed.append(queue.snapshot(job_id).progress.stage)

        job_id = submit_scan(
            queue,
            namespace=namespace,
            root=root,
            check_original=originals,
            formats=formats,
            previous=first,
            on_read=on_read,
        )
        assert queue.drain(10)
        snapshot = queue.snapshot(job_id)
    assert snapshot.state is JobState.COMPLETED
    assert observed and all(
        stage is not None and "needs at least" in stage for stage in observed
    )


def test_cancel_during_partial_rescan_with_reuse_cancels_job(
    tmp_path: Path, monkeypatch: Any
) -> None:
    root = tmp_path / "install"
    root.mkdir()
    wav = write_wav(tmp_path / "voice.wav")
    with zipfile.ZipFile(root / "voices.zip", "w") as archive:
        archive.writestr("good.wav", wav)
        archive.writestr("retry.wav", wav)
    original = getattr(job_module, "read_listed_sound")
    fail = True

    def reader(fmt: Any, view: Any, sound: Any, **kwargs: Any) -> Any:
        nonlocal fail
        if sound.key == "retry.wav" and fail:
            raise MalformedFormat("synthetic first-pass failure")
        return original(fmt, view, sound, **kwargs)

    monkeypatch.setattr(job_module, "read_listed_sound", reader)
    namespace = ProvisionalNamespace("video-games", "known-originals")
    formats = audio_formats()
    with make_queue() as queue:
        first_job = submit_scan(
            queue,
            namespace=namespace,
            root=root,
            check_original=originals,
            formats=formats,
        )
        assert queue.drain(5)
        first = queue.snapshot(first_job).result
        assert isinstance(first, ScanResult)
        fail = False
        job_id = ""

        def cancel_on_retry(_fmt: str, asset: Any) -> None:
            if str(asset) == "voices.zip":
                queue.cancel(job_id)

        job_id = submit_scan(
            queue,
            namespace=namespace,
            root=root,
            check_original=originals,
            formats=formats,
            previous=first,
            on_read=cancel_on_retry,
        )
        assert queue.drain(5)
        snapshot = queue.snapshot(job_id)
    assert snapshot.state is JobState.CANCELLED


def test_rescan_reuses_successful_zip_sound_and_retries_failed_sound(
    tmp_path: Path, monkeypatch: Any
) -> None:
    root = tmp_path / "install"
    root.mkdir()
    wav = write_wav(tmp_path / "fixture.wav")
    with zipfile.ZipFile(root / "voices.zip", "w") as archive:
        archive.writestr("good.wav", wav)
        archive.writestr("retry.wav", wav)
    namespace = ProvisionalNamespace("video-games", "known-originals")
    original_reader = getattr(job_module, "read_listed_sound")
    fail_retry = True

    def reader(fmt: Any, view: Any, sound: Any, **kwargs: Any) -> Any:
        nonlocal fail_retry
        if sound.key == "retry.wav" and fail_retry:
            raise MalformedFormat("synthetic first-pass failure")
        return original_reader(fmt, view, sound, **kwargs)

    monkeypatch.setattr(job_module, "read_listed_sound", reader)
    reads: list[str] = []
    with make_queue() as queue:
        first_job = submit_scan(
            queue,
            namespace=namespace,
            root=root,
            check_original=originals,
            formats=audio_formats(),
            on_read=lambda _fmt, asset: reads.append(str(asset)),
        )
        assert queue.drain(5)
        first = queue.snapshot(first_job).result
        assert isinstance(first, ScanResult)
        assert "zip:voices.zip::good.wav" in first.audio
        assert any(str(key) == "voices.zip::retry.wav" for key in first.failures)
        reads.clear()
        fail_retry = False
        second_job = submit_scan(
            queue,
            namespace=namespace,
            root=root,
            check_original=originals,
            formats=audio_formats(),
            previous=first,
            on_read=lambda _fmt, asset: reads.append(str(asset)),
        )
        assert queue.drain(5)
        second = queue.snapshot(second_job).result
        rescan_reads = list(reads)
        fresh_job = submit_scan(
            queue,
            namespace=namespace,
            root=root,
            check_original=originals,
            formats=audio_formats(),
        )
        assert queue.drain(5)
        fresh = queue.snapshot(fresh_job).result
    assert isinstance(second, ScanResult)
    assert isinstance(fresh, ScanResult)
    assert rescan_reads == ["voices.zip"]
    assert [segment.id for segment in second.segments] == [
        "zip:voices.zip::good.wav",
        "zip:voices.zip::retry.wav",
    ]
    assert second.failures == {}
    _assert_fresh_equivalent(second, fresh)


def test_zip_reuses_complete_staged_bank_without_copy_or_stage_and_retries_partial(
    tmp_path: Path, monkeypatch: Any
) -> None:
    root = tmp_path / "install"
    root.mkdir()
    with zipfile.ZipFile(root / "banks.zip", "w") as archive:
        archive.writestr("good.bank", fmod_container([fsb5(marker(["01000200"]))]))
        archive.writestr(
            "partial.bank",
            fmod_container([fsb5(marker(["03000400", "05000600"]), count=2)]),
        )
    formats = audio_formats(stand_in_provider())
    namespace = ProvisionalNamespace("video-games", "known-originals")
    original_read = getattr(job_module, "read_bank_sound")
    fail = True

    def read_bank(staged: Any, index: int, **kwargs: Any) -> Any:
        nonlocal fail
        if index == 2 and fail:
            raise MalformedFormat("synthetic first-pass failure")
        return original_read(staged, index, **kwargs)

    stage_calls: list[str] = []
    original_stage = getattr(job_module, "stage_inner_bank")

    def stage(copied: Any, sound: Any, **kwargs: Any) -> Any:
        stage_calls.append(sound.key)
        return original_stage(copied, sound, **kwargs)

    copy_calls: list[str] = []
    original_copy = getattr(job_module, "copy_bank_entry")

    def copy(copy_entry: Any, view: Any, sound: Any, **kwargs: Any) -> Any:
        copy_calls.append(sound.key)
        return original_copy(copy_entry, view, sound, **kwargs)

    monkeypatch.setattr(job_module, "read_bank_sound", read_bank)
    monkeypatch.setattr(job_module, "stage_inner_bank", stage)
    monkeypatch.setattr(job_module, "copy_bank_entry", copy)
    with make_queue() as queue:
        first_job = submit_scan(
            queue,
            namespace=namespace,
            root=root,
            check_original=originals,
            formats=formats,
        )
        assert queue.drain(10)
        first = queue.snapshot(first_job).result
        assert isinstance(first, ScanResult)
        stage_calls.clear()
        copy_calls.clear()
        fail = False
        second_job = submit_scan(
            queue,
            namespace=namespace,
            root=root,
            check_original=originals,
            formats=formats,
            previous=first,
        )
        assert queue.drain(10)
        second = queue.snapshot(second_job).result
        rescan_stages = list(stage_calls)
        rescan_copies = list(copy_calls)
        fresh_job = submit_scan(
            queue,
            namespace=namespace,
            root=root,
            check_original=originals,
            formats=formats,
        )
        assert queue.drain(10)
        fresh = queue.snapshot(fresh_job).result
    assert isinstance(second, ScanResult)
    assert isinstance(fresh, ScanResult)
    assert rescan_stages == ["partial.bank::0"]
    assert "good.bank::0" not in rescan_copies
    assert rescan_copies.count("partial.bank::0") == 1
    assert [segment.id for segment in second.segments] == [
        "zip:banks.zip::good.bank::0/1",
        "zip:banks.zip::partial.bank::0/1",
        "zip:banks.zip::partial.bank::0/2",
    ]
    _assert_fresh_equivalent(second, fresh)


@pytest.mark.parametrize(
    ("fail_embedded_first", "expected_reads"),
    [
        (True, ["chunked.wav", "embedded.wav"]),
        (False, ["chunked.wav"]),
    ],
)
def test_changed_vpk_chunk_rereads_only_its_sound(
    tmp_path: Path,
    monkeypatch: Any,
    fail_embedded_first: bool,
    expected_reads: list[str],
) -> None:
    root = tmp_path / "install"
    root.mkdir()
    wav = write_wav(tmp_path / "vpk.wav")
    directory, chunk = build_vpk(
        "chunked.wav",
        wav,
        version=2,
        chunked=True,
        entries=[
            ("chunked.wav", wav, 0, True),
            ("embedded.wav", wav, 0, False),
            ("healthy.wav", wav, 0, False),
        ],
    )
    (root / "voices_dir.vpk").write_bytes(directory)
    assert chunk is not None
    chunk_path = root / "voices_000.vpk"
    chunk_path.write_bytes(chunk)
    namespace = ProvisionalNamespace("video-games", "known-originals")
    formats = audio_formats()
    fail_embedded = fail_embedded_first
    read_keys: list[str] = []
    original_reader = getattr(job_module, "read_listed_sound")

    def reader(fmt: Any, view: Any, sound: Any, **kwargs: Any) -> Any:
        nonlocal fail_embedded
        read_keys.append(sound.key)
        if sound.key == "embedded.wav" and fail_embedded:
            raise MalformedFormat("synthetic first-pass VPK sound failure")
        return original_reader(fmt, view, sound, **kwargs)

    monkeypatch.setattr(job_module, "read_listed_sound", reader)
    with make_queue() as queue:
        first_job = submit_scan(
            queue,
            namespace=namespace,
            root=root,
            check_original=originals,
            formats=formats,
        )
        assert queue.drain(5)
        first = queue.snapshot(first_job).result
        assert isinstance(first, ScanResult)
        fail_embedded = False
        chunk_path.write_bytes(bytes([chunk[0] ^ 1]) + chunk[1:])
        read_keys.clear()
        changed_job = submit_scan(
            queue,
            namespace=namespace,
            root=root,
            check_original=originals,
            formats=formats,
            previous=first,
        )
        assert queue.drain(5)
        changed = queue.snapshot(changed_job).result
        changed_read_keys = list(read_keys)
        fresh_job = submit_scan(
            queue,
            namespace=namespace,
            root=root,
            check_original=originals,
            formats=formats,
        )
        assert queue.drain(5)
        fresh = queue.snapshot(fresh_job).result
    assert isinstance(changed, ScanResult)
    assert isinstance(fresh, ScanResult)
    assert changed_read_keys == expected_reads
    _assert_fresh_equivalent(changed, fresh)


def test_changed_vpk_chunk_retries_left_out_prefetch(
    tmp_path: Path,
) -> None:
    root, chunk_path, chunk, namespace, formats = _left_out_vpk(tmp_path)
    with make_queue() as queue:
        first_job = submit_scan(
            queue,
            namespace=namespace,
            root=root,
            check_original=originals,
            formats=formats,
        )
        assert queue.drain(5)
        first = queue.snapshot(first_job).result
        assert isinstance(first, ScanResult)
        chunk_path.write_bytes(bytes([chunk[0] ^ 1]) + chunk[1:])
        changed_job = submit_scan(
            queue,
            namespace=namespace,
            root=root,
            check_original=originals,
            formats=formats,
            previous=first,
        )
        assert queue.drain(5)
        changed = queue.snapshot(changed_job).result
        fresh_job = submit_scan(
            queue,
            namespace=namespace,
            root=root,
            check_original=originals,
            formats=formats,
        )
        assert queue.drain(5)
        fresh = queue.snapshot(fresh_job).result
    assert isinstance(changed, ScanResult)
    assert isinstance(fresh, ScanResult)
    _assert_fresh_equivalent(changed, fresh)


def test_changed_vpk_event_only_bank_chunk_retries(
    tmp_path: Path,
) -> None:
    root, chunk_path, chunk, namespace, formats = _left_out_vpk(
        tmp_path, event_only=True
    )
    with make_queue() as queue:
        first_job = submit_scan(
            queue,
            namespace=namespace,
            root=root,
            check_original=originals,
            formats=formats,
        )
        assert queue.drain(5)
        first = queue.snapshot(first_job).result
        assert isinstance(first, ScanResult)
        chunk_path.write_bytes(bytes([chunk[0] ^ 1]) + chunk[1:])
        rescan_job = submit_scan(
            queue,
            namespace=namespace,
            root=root,
            check_original=originals,
            formats=formats,
            previous=first,
        )
        assert queue.drain(5)
        rescan = queue.snapshot(rescan_job).result
        fresh_job = submit_scan(
            queue,
            namespace=namespace,
            root=root,
            check_original=originals,
            formats=formats,
        )
        assert queue.drain(5)
        fresh = queue.snapshot(fresh_job).result
    assert isinstance(rescan, ScanResult)
    assert isinstance(fresh, ScanResult)
    _assert_fresh_equivalent(rescan, fresh)


@pytest.mark.parametrize("remove_chunk", [False, True])
def test_vpk_event_only_chunk_is_verified_after_listing(
    tmp_path: Path, remove_chunk: bool
) -> None:
    root, chunk_path, chunk, namespace, base_formats = _left_out_vpk(
        tmp_path, event_only=True
    )
    vpk = next(fmt for fmt in base_formats if fmt.id == "vpk")
    assert vpk.sounds is not None
    original_sounds = vpk.sounds
    changed = False

    def sounds(*args: Any, **kwargs: Any) -> Any:
        nonlocal changed
        listing = original_sounds(*args, **kwargs)
        if not changed:
            changed = True
            if remove_chunk:
                chunk_path.unlink()
            else:
                chunk_path.write_bytes(bytes([chunk[0] ^ 1]) + chunk[1:])
        return listing

    formats = tuple(
        replace(fmt, sounds=sounds) if fmt.id == "vpk" else fmt for fmt in base_formats
    )
    with make_queue() as queue:
        job = submit_scan(
            queue,
            namespace=namespace,
            root=root,
            check_original=originals,
            formats=formats,
        )
        assert queue.drain(5)
        result = queue.snapshot(job).result
    assert isinstance(result, ScanResult)
    assert SourceAssetId("voices_dir.vpk::events.bnk") in result.failures


def test_unchanged_vpk_left_out_chunk_is_reused(tmp_path: Path) -> None:
    root, _, _, namespace, formats = _left_out_vpk(tmp_path)
    with make_queue() as queue:
        first_job = submit_scan(
            queue,
            namespace=namespace,
            root=root,
            check_original=originals,
            formats=formats,
        )
        assert queue.drain(5)
        first = queue.snapshot(first_job).result
        assert isinstance(first, ScanResult)
        reads: list[str] = []
        second_job = submit_scan(
            queue,
            namespace=namespace,
            root=root,
            check_original=originals,
            formats=formats,
            previous=first,
            on_read=lambda _fmt, asset: reads.append(str(asset)),
        )
        assert queue.drain(5)
        second = queue.snapshot(second_job).result
    assert isinstance(second, ScanResult)
    assert reads == []
    assert second.unused_chunks == first.unused_chunks


def test_legacy_vpk_scan_rereads_once_then_reuses(tmp_path: Path) -> None:
    root, _, _, namespace, formats = _left_out_vpk(tmp_path)
    with make_queue() as queue:
        first_job = submit_scan(
            queue,
            namespace=namespace,
            root=root,
            check_original=originals,
            formats=formats,
        )
        assert queue.drain(5)
        first = queue.snapshot(first_job).result
        assert isinstance(first, ScanResult)
        legacy = replace(first, unused_chunks=None)
        reread: list[str] = []
        second_job = submit_scan(
            queue,
            namespace=namespace,
            root=root,
            check_original=originals,
            formats=formats,
            previous=legacy,
            on_read=lambda _fmt, asset: reread.append(str(asset)),
        )
        assert queue.drain(5)
        second = queue.snapshot(second_job).result
        assert isinstance(second, ScanResult)
        reused: list[str] = []
        third_job = submit_scan(
            queue,
            namespace=namespace,
            root=root,
            check_original=originals,
            formats=formats,
            previous=second,
            on_read=lambda _fmt, asset: reused.append(str(asset)),
        )
        assert queue.drain(5)
        third = queue.snapshot(third_job).result
    assert isinstance(second, ScanResult)
    assert isinstance(third, ScanResult)
    assert reread and set(reread) == {"voices_dir.vpk"}
    assert reused == []
    _assert_fresh_equivalent(second, third)


def _left_out_vpk(
    tmp_path: Path,
    *,
    event_only: bool = False,
) -> tuple[
    Path,
    Path,
    bytes,
    ProvisionalNamespace,
    tuple[Any, ...],
]:
    root = tmp_path / "install"
    root.mkdir()
    good = build_wem(b"\x01\x00\x02\x00")
    incomplete = (
        build_bank([], extra_chunks=[(b"EVNT", b"event-only")])
        if event_only
        else build_bank([(52, build_wem(b"\x03\x00\x04\x00")[:-1])])
    )
    directory, chunk = build_vpk(
        "voices",
        good,
        version=2,
        chunked=True,
        entries=[
            ("good.wav", good, 0, False),
            ("events.bnk" if event_only else "prefetch.bnk", incomplete, 0, True),
        ],
    )
    (root / "voices_dir.vpk").write_bytes(directory)
    assert chunk is not None
    chunk_path = root / "voices_000.vpk"
    chunk_path.write_bytes(chunk)
    return (
        root,
        chunk_path,
        chunk,
        ProvisionalNamespace("video-games", "known-originals"),
        audio_formats(stand_in_provider()),
    )
