from __future__ import annotations

import os
import struct
import zipfile
from collections import Counter
from pathlib import Path
from typing import Callable, cast

import pytest

from muteinous.core.scan import ScanFailureKind, ScanResult
from muteinous.core.speech.analysis import SpeechAssessmentKind
from muteinous.core.speech.results import SpeechScanResult
from muteinous.infrastructure.inference.pipeline import SpeechPlan
from muteinous.infrastructure.persistence.performance_settings import (
    PerformanceSettings,
    RecommendedSettings,
)
from muteinous.infrastructure.storage.scan_persistence import ProvisionalNamespace
from muteinous.models.source import SourceAssetId
from muteinous.plugins.video_games.formats.audio.containers import ContainerEvidence
from muteinous.plugins.video_games.formats.audio.supported import audio_formats
from muteinous.plugins.video_games.formats.containers import zip_archive
from muteinous.plugins.video_games.scanning import job as scan_job_module
from muteinous.plugins.video_games.scanning import speech as speech_module
from muteinous.plugins.video_games.scanning.job import submit_scan
from muteinous.plugins.video_games.scanning.speech import submit_speech_analysis
from scripts import verify_scan_persistence
from tests.integration.plugins.video_games.scanning.test_mp3_compressed_wav import (
    _adpcm_wav,
    _mp3,
)
from tests.integration.plugins.video_games.scanning.test_scan import (
    make_queue,
    originals,
    write_wav,
)
from tests.integration.plugins.video_games.scanning.test_speech import (
    FakeAligner,
    FakeRecognizer,
    _pipeline,
)
from tests.support.audio_banks import fmod_bank, fsb5, isb_bank, sead_bank
from tests.support.wwise import build_wem, stand_in_provider
from tests.support.wwise_banks import build_bank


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
        assert queue.drain(5)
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
        assert queue.drain(5)
        repeated = queue.snapshot(repeated_job).result
    assert isinstance(repeated, ScanResult)
    assert {item.id for item in first.segments} == {
        "zip:voices.zip::stored.wav",
        "zip:voices.zip::folder/extensionless.bin",
    }
    assert repeated.segments == first.segments


def test_zip_bank_entries_are_unsupported_beside_regular_audio(tmp_path: Path) -> None:
    root = tmp_path / "install"
    root.mkdir()
    normal_wav = write_wav(tmp_path / "normal.wav")
    archive = root / "voices.zip"
    _archive(
        archive,
        [
            ("normal.wav", normal_wav, zipfile.ZIP_STORED),
            ("nested.fsb", fsb5(), zipfile.ZIP_STORED),
            ("nested.bank", fmod_bank(), zipfile.ZIP_STORED),
            ("nested.isb", isb_bank(), zipfile.ZIP_STORED),
            ("nested.sab", sead_bank(), zipfile.ZIP_STORED),
        ],
    )
    with make_queue() as queue:
        job = submit_scan(
            queue,
            namespace=ProvisionalNamespace("video-games", "known-originals"),
            root=root,
            check_original=originals,
            formats=audio_formats(),
        )
        assert queue.drain(5)
        scan = queue.snapshot(job).result
    assert isinstance(scan, ScanResult)
    assert {item.id for item in scan.segments} == {"zip:voices.zip::normal.wav"}
    for name in ("nested.fsb", "nested.bank", "nested.isb", "nested.sab"):
        failure = scan.failures[SourceAssetId(f"voices.zip::{name}")]
        assert failure.kind == ScanFailureKind.UNSUPPORTED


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
    pipeline = _pipeline(FakeRecognizer(), FakeAligner())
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
        assert calls == 1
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
        assert queue.drain(10)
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
    pipeline = _pipeline(FakeRecognizer(), FakeAligner())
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
        assert queue.drain(10)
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
    pipeline = _pipeline(FakeRecognizer(), FakeAligner())
    with make_queue() as queue:
        scan_job = submit_scan(
            queue,
            namespace=namespace,
            root=root,
            check_original=originals,
            formats=formats,
        )
        assert queue.drain(5)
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
        assert queue.drain(5)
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
        assert queue.drain(5)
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
        assert queue.drain(5)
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
        assert queue.drain(5)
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
        assert queue.drain(5)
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
    pipeline = _pipeline(FakeRecognizer(), FakeAligner())
    with make_queue() as queue:
        job = submit_scan(
            queue,
            namespace=namespace,
            root=root,
            check_original=originals,
            formats=formats,
        )
        assert queue.drain(5)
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
        assert queue.drain(5)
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
        assert queue.drain(5)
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
        assert queue.drain(5)
        scan = queue.snapshot(job).result
    assert isinstance(scan, ScanResult)
    assert not scan.failures
    assert not scan.segments


def test_persistence_format_wrappers_count_zip_and_bank_opens(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "install"
    root.mkdir()
    _archive(
        root / "voices.zip",
        [("voice.wav", write_wav(tmp_path / "voice.wav"), zipfile.ZIP_STORED)],
    )
    (root / "voice.bnk").write_bytes(build_bank([(17, build_wem(b"\x01\x00\x02\x00"))]))
    monkeypatch.setattr(
        verify_scan_persistence, "AUDIO_FORMATS", audio_formats(stand_in_provider())
    )
    opens: Counter[str] = Counter()
    opened_assets: set[str] = set()
    formats = verify_scan_persistence._formats(root, opens, opened_assets)
    with make_queue() as queue:
        job = submit_scan(
            queue,
            namespace=ProvisionalNamespace("video-games", "known-originals"),
            root=root,
            check_original=originals,
            formats=formats,
        )
        assert queue.drain(5)
        scan = queue.snapshot(job).result
    assert isinstance(scan, ScanResult)
    assert opens["zip"] == 1
    assert opens["bnk"] == 1
    assert opened_assets == {"voices.zip", "voice.bnk"}
