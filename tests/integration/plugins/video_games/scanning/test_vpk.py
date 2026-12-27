from __future__ import annotations

import io
import json
from pathlib import Path

import pytest

from muteinous.core.scan import ScanFailureKind, ScanResult
from muteinous.core.speech.analysis import SpeechAssessmentKind
from muteinous.core.speech.results import SpeechScanResult
from muteinous.infrastructure.inference.pipeline import SpeechPlan
from muteinous.infrastructure.persistence.performance_settings import (
    PerformanceSettings,
    RecommendedSettings,
)
from muteinous.infrastructure.sources.fingerprints import UnstableSourceError
from muteinous.infrastructure.storage.scan_payloads import (
    decode_scan,
    decode_speech,
    scan_value,
    speech_value,
)
from muteinous.infrastructure.storage.scan_persistence import ProvisionalNamespace
from muteinous.models.source import SourceAssetId
from muteinous.plugins.video_games.formats.audio import vpk as vpk_module
from muteinous.plugins.video_games.formats.audio.supported import audio_formats
from muteinous.plugins.video_games.formats.containers.vpk import read_directory
from muteinous.plugins.video_games.formats.errors import (
    MalformedFormat,
    ReadCancelled,
    UnsupportedFormat,
)
from muteinous.plugins.video_games.scanning.job import submit_scan
from muteinous.plugins.video_games.scanning.speech import submit_speech_analysis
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
from tests.support.audio_banks import fsb5
from tests.support.unity import audio_clip, serialized_file, unity_bundle
from tests.support.vpk import build_vpk
from tests.support.wwise import build_wem, stand_in_provider
from tests.support.wwise_banks import build_bank


def test_vpk_parser_versions_and_preload(tmp_path: Path) -> None:
    wav = write_wav(tmp_path / "voice.wav", data=b"\x01\x02" * 20)
    for version in (1, 2):
        data, _ = build_vpk("voice.wav", wav, version=version, preload_size=12)
        directory = read_directory(io.BytesIO(data), len(data))
        assert directory.version == version
        assert directory.entries[0].name == "voice.wav"
        assert directory.entries[0].preload == wav[:12]


def test_vpk_parser_refuses_bad_version_truncation_and_cancellation() -> None:
    with pytest.raises(UnsupportedFormat):
        read_directory(io.BytesIO(b"\x34\x12\xaa\x55" + b"\x03\0\0\0" + b"\0" * 4), 12)
    with pytest.raises(MalformedFormat):
        read_directory(
            io.BytesIO(b"\x34\x12\xaa\x55" + b"\x01\0\0\0" + b"\x08\0\0\0"), 12
        )
    with pytest.raises(ReadCancelled):
        read_directory(
            io.BytesIO(b"\0" * 12),
            12,
            cancelled=lambda: True,
        )


def test_vpk_split_scan_speech_and_chunk_owner(tmp_path: Path) -> None:
    root = tmp_path / "install"
    root.mkdir()
    wav = write_wav(tmp_path / "voice.wav", data=b"\x01\x02" * 3000)
    directory, chunk = build_vpk(
        "voices/voice.wav", wav, version=2, preload_size=24, chunked=True
    )
    (root / "voices_dir.vpk").write_bytes(directory)
    assert chunk is not None
    (root / "voices_000.vpk").write_bytes(chunk)
    # A volume-looking audio file is never independently scanned.
    (root / "orphan_001.vpk").write_bytes(wav)
    namespace = ProvisionalNamespace("video-games", "known-originals")
    formats = audio_formats()
    pipeline = _pipeline(FakeRecognizer(), FakeAligner())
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
        segment_id = "vpk:voices_dir.vpk::voices/voice.wav"
        assert {segment.id for segment in scan.segments} == {
            segment_id,
            "wav:orphan_001.vpk",
        }
        assert scan.dependencies[segment_id] == frozenset(
            {SourceAssetId("voices_dir.vpk"), SourceAssetId("voices_000.vpk")}
        )
        reuse_job = submit_scan(
            queue,
            namespace=namespace,
            root=root,
            check_original=originals,
            formats=formats,
            previous=scan,
        )
        assert queue.drain(10)
        reused = queue.snapshot(reuse_job).result
        assert isinstance(reused, ScanResult)
        assert reused.dependencies == scan.dependencies
        assert reused.fingerprints == scan.fingerprints
        speech_job = submit_speech_analysis(
            queue,
            namespace=namespace,
            scan=reused,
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
    assert set(speech.assessments) == {segment_id, "wav:orphan_001.vpk"}
    assert speech.assessments[segment_id].kind == SpeechAssessmentKind.SPEECH_RECOGNIZED
    assert set(speech.source_fingerprints) == {
        SourceAssetId("voices_dir.vpk"),
        SourceAssetId("voices_000.vpk"),
        SourceAssetId("orphan_001.vpk"),
    }
    required = {
        dependency for values in scan.dependencies.values() for dependency in values
    }
    assert required == set(scan.fingerprints), (
        required,
        set(scan.fingerprints),
        scan.failures,
    )
    assert (
        decode_scan(
            json.dumps(scan_value(scan), sort_keys=True, separators=(",", ":")).encode()
        ).dependencies
        == scan.dependencies
    )
    encoded_speech = json.dumps(
        speech_value(scan, speech), sort_keys=True, separators=(",", ":")
    ).encode()
    restored_scan, restored_speech = decode_speech(encoded_speech)
    assert restored_scan.dependencies == scan.dependencies
    assert restored_speech.source_fingerprints == speech.source_fingerprints


def test_vpk_single_file_and_crc_failure(tmp_path: Path) -> None:
    root = tmp_path / "install"
    root.mkdir()
    wav = write_wav(tmp_path / "voice.wav")
    archive, _ = build_vpk("voice.wav", wav, version=1)
    (root / "single.vpk").write_bytes(archive)
    formats = audio_formats()
    with make_queue() as queue:
        job = submit_scan(
            queue,
            namespace=ProvisionalNamespace("video-games", "known-originals"),
            root=root,
            check_original=originals,
            formats=formats,
        )
        assert queue.drain(10)
        scan = queue.snapshot(job).result
    assert isinstance(scan, ScanResult)
    assert {item.id for item in scan.segments} == {"vpk:single.vpk::voice.wav"}
    damaged = bytearray(archive)
    damaged[-1] ^= 1
    (root / "single.vpk").write_bytes(damaged)
    with make_queue() as queue:
        job = submit_scan(
            queue,
            namespace=ProvisionalNamespace("video-games", "known-originals"),
            root=root,
            check_original=originals,
            formats=formats,
        )
        assert queue.drain(10)
        broken = queue.snapshot(job).result
    assert isinstance(broken, ScanResult)
    assert SourceAssetId("single.vpk::voice.wav") in broken.failures


def test_vpk_missing_and_changed_chunk_fail_only_sound(tmp_path: Path) -> None:
    root = tmp_path / "install"
    root.mkdir()
    wav = write_wav(tmp_path / "voice.wav")
    second_wav = write_wav(tmp_path / "other.wav", data=b"\x03\x04" * 3000)
    directory, chunk = build_vpk(
        "voice.wav",
        wav,
        version=2,
        entries=(
            ("voice.wav", wav, 8, True),
            ("other.wav", second_wav, 0, False),
        ),
    )
    (root / "voices_dir.vpk").write_bytes(directory)
    assert chunk is not None
    chunk_path = root / "voices_000.vpk"
    chunk_path.write_bytes(chunk)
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
        assert queue.drain(10)
        first = queue.snapshot(first_job).result
        assert isinstance(first, ScanResult)
        chunk_path.unlink()
        missing_job = submit_scan(
            queue,
            namespace=namespace,
            root=root,
            check_original=originals,
            formats=formats,
            previous=first,
        )
        assert queue.drain(10)
        missing = queue.snapshot(missing_job).result
    assert isinstance(missing, ScanResult)
    sound_failure = SourceAssetId("voices_dir.vpk::voice.wav")
    assert sound_failure in missing.failures
    assert missing.failures[sound_failure].kind.name == "INACCESSIBLE"
    assert {segment.id for segment in missing.segments} == {
        "vpk:voices_dir.vpk::other.wav"
    }

    new_voice = write_wav(tmp_path / "changed.wav", data=b"\x09\x0a" * 3000)
    directory, changed_chunk = build_vpk(
        "voice.wav",
        new_voice,
        version=2,
        entries=(
            ("voice.wav", new_voice, 8, True),
            ("other.wav", second_wav, 0, False),
        ),
    )
    (root / "voices_dir.vpk").write_bytes(directory)
    assert changed_chunk is not None
    chunk_path.write_bytes(changed_chunk)
    with make_queue() as queue:
        changed_job = submit_scan(
            queue,
            namespace=namespace,
            root=root,
            check_original=originals,
            formats=formats,
            previous=first,
        )
        assert queue.drain(10)
        changed = queue.snapshot(changed_job).result
    assert isinstance(changed, ScanResult)
    assert not changed.failures
    assert {segment.id for segment in changed.segments} == {
        "vpk:voices_dir.vpk::voice.wav",
        "vpk:voices_dir.vpk::other.wav",
    }
    assert (
        changed.fingerprints[SourceAssetId("voices_000.vpk")]
        != first.fingerprints[SourceAssetId("voices_000.vpk")]
    )


def test_vpk_non_dir_chunk_failure_does_not_block_embedded_sound(
    tmp_path: Path,
) -> None:
    root = tmp_path / "install"
    root.mkdir()
    chunked_wav = write_wav(tmp_path / "chunked.wav", data=b"\x01\x02" * 3000)
    embedded_wav = write_wav(tmp_path / "embedded.wav", data=b"\x03\x04" * 3000)
    archive, chunk = build_vpk(
        "chunked.wav",
        chunked_wav,
        version=2,
        entries=(
            ("chunked.wav", chunked_wav, 0, True),
            ("embedded.wav", embedded_wav, 0, False),
        ),
    )
    (root / "single.vpk").write_bytes(archive)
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
    assert {segment.id for segment in scan.segments} == {"vpk:single.vpk::embedded.wav"}
    failure = scan.failures[SourceAssetId("single.vpk::chunked.wav")]
    assert failure.kind.name == "MALFORMED"


def test_vpk_changed_chunk_before_speech_is_stale(tmp_path: Path) -> None:
    root = tmp_path / "install"
    root.mkdir()
    wav = write_wav(tmp_path / "voice.wav", data=b"\x01\x02" * 3000)
    directory, chunk = build_vpk(
        "voice.wav", wav, version=2, preload_size=8, chunked=True
    )
    (root / "voices_dir.vpk").write_bytes(directory)
    assert chunk is not None
    chunk_path = root / "voices_000.vpk"
    chunk_path.write_bytes(chunk)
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
        chunk_path.write_bytes(chunk[:-1] + bytes([chunk[-1] ^ 1]))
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
    assert speech.assessments["vpk:voices_dir.vpk::voice.wav"].kind == (
        SpeechAssessmentKind.STALE_SOURCE
    )


def test_vpk_refuses_nested_archives_and_reads_banks(tmp_path: Path) -> None:
    root = tmp_path / "install"
    root.mkdir()
    archive, chunk = build_vpk(
        "nested.zip",
        b"PK\x03\x04" + b"\0" * 40,
        version=2,
        entries=(
            ("nested.zip", b"PK\x03\x04" + b"\0" * 40, 0, False),
            ("sound.bnk", build_bank([(17, build_wem(b"\x01\x00\x02\x00"))]), 4, True),
        ),
    )
    (root / "refusals_dir.vpk").write_bytes(archive)
    assert chunk is not None
    (root / "refusals_000.vpk").write_bytes(chunk)
    with make_queue() as queue:
        job = submit_scan(
            queue,
            namespace=ProvisionalNamespace("video-games", "known-originals"),
            root=root,
            check_original=originals,
            formats=audio_formats(stand_in_provider()),
        )
        assert queue.drain(10)
        scan = queue.snapshot(job).result
    assert isinstance(scan, ScanResult)
    assert {segment.id for segment in scan.segments} == {
        "vpk:refusals_dir.vpk::sound.bnk::17"
    }
    assert SourceAssetId("refusals_dir.vpk::nested.zip") in scan.failures
    assert SourceAssetId("refusals_000.vpk") not in scan.failures


def test_vpk_extensionless_chunked_bank_is_claimed_by_preload_content(
    tmp_path: Path,
) -> None:
    root = tmp_path / "install"
    root.mkdir()
    archive, chunk = build_vpk(
        "voice",
        fsb5(),
        version=2,
        preload_size=12,
        chunked=True,
    )
    assert chunk is not None
    (root / "voice_dir.vpk").write_bytes(archive)
    (root / "voice_000.vpk").write_bytes(chunk)
    with make_queue() as queue:
        job = submit_scan(
            queue,
            namespace=ProvisionalNamespace("video-games", "known-originals"),
            root=root,
            check_original=originals,
            formats=audio_formats(stand_in_provider()),
        )
        assert queue.drain(10)
        scan = queue.snapshot(job).result
    assert isinstance(scan, ScanResult)
    assert {segment.id for segment in scan.segments} == {
        "vpk:voice_dir.vpk::voice::0/1",
        "vpk:voice_dir.vpk::voice::0/2",
    }


def test_vpk_chunked_banks_depend_on_chunk_and_speech_detects_changes(
    tmp_path: Path,
) -> None:
    root = tmp_path / "install"
    root.mkdir()
    bnk = build_bank([(17, build_wem(b"\x01\x00\x02\x00"))])
    fsb = fsb5()
    directory, chunk = build_vpk(
        "unused",
        b"",
        version=2,
        entries=(("sound.bnk", bnk, 0, True), ("sound.fsb", fsb, 0, True)),
    )
    (root / "banks_dir.vpk").write_bytes(directory)
    assert chunk is not None
    chunk_path = root / "banks_000.vpk"
    chunk_path.write_bytes(chunk)
    expected = {
        "vpk:banks_dir.vpk::sound.bnk::17",
        "vpk:banks_dir.vpk::sound.fsb::0/1",
        "vpk:banks_dir.vpk::sound.fsb::0/2",
    }
    namespace = ProvisionalNamespace("video-games", "known-originals")
    formats = audio_formats(stand_in_provider())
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
        assert {segment.id for segment in scan.segments} == expected
        chunk_asset = SourceAssetId("banks_000.vpk")
        assert all(
            scan.dependencies[segment_id] >= {chunk_asset} for segment_id in expected
        )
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
        assert set(speech.assessments) == expected
        assert all(
            assessment.kind
            not in {SpeechAssessmentKind.FAILED, SpeechAssessmentKind.STALE_SOURCE}
            for assessment in speech.assessments.values()
        )
        chunk_path.write_bytes(chunk[:-1] + bytes([chunk[-1] ^ 1]))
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
        assert queue.drain(10)
        stale = queue.snapshot(stale_job).result
    assert isinstance(stale, SpeechScanResult)
    assert all(
        stale.assessments[segment_id].kind == SpeechAssessmentKind.STALE_SOURCE
        for segment_id in expected
    )


def test_vpk_crc_mismatch_fails_only_one_bank_entry(tmp_path: Path) -> None:
    root = tmp_path / "install"
    root.mkdir()
    good_bank = build_bank([(17, build_wem(b"\x01\x00\x02\x00"))])
    bad_bank = build_bank([(18, build_wem(b"\x03\x00\x04\x00"))])
    wav = write_wav(tmp_path / "plain.wav")
    archive, _ = build_vpk(
        "unused",
        b"",
        entries=(
            ("bad.bnk", bad_bank, 0, False),
            ("good.bnk", good_bank, 0, False),
            ("plain.wav", wav, 0, False),
        ),
    )
    damaged = bytearray(archive)
    offset = damaged.find(bad_bank)
    assert offset >= 0
    damaged[offset + len(bad_bank) // 2] ^= 1
    (root / "banks.vpk").write_bytes(damaged)
    with make_queue() as queue:
        job = submit_scan(
            queue,
            namespace=ProvisionalNamespace("video-games", "known-originals"),
            root=root,
            check_original=originals,
            formats=audio_formats(stand_in_provider()),
        )
        assert queue.drain(10)
        scan = queue.snapshot(job).result
    assert isinstance(scan, ScanResult)
    assert {segment.id for segment in scan.segments} == {
        "vpk:banks.vpk::good.bnk::17",
        "vpk:banks.vpk::plain.wav",
    }
    assert SourceAssetId("banks.vpk::bad.bnk") in scan.failures


def test_vpk_corrupt_bank_entry_fails_alone_beside_good_sounds(tmp_path: Path) -> None:
    root = tmp_path / "install"
    root.mkdir()
    wav = write_wav(tmp_path / "plain.wav")
    good_bank = build_bank([(17, build_wem(b"\x01\x00\x02\x00"))])
    archive, _ = build_vpk(
        "unused",
        b"",
        entries=(
            ("bad.bnk", b"not a parseable sound bank", 0, False),
            ("good.bnk", good_bank, 0, False),
            ("plain.wav", wav, 0, False),
        ),
    )
    (root / "partial.vpk").write_bytes(archive)
    with make_queue() as queue:
        job = submit_scan(
            queue,
            namespace=ProvisionalNamespace("video-games", "known-originals"),
            root=root,
            check_original=originals,
            formats=audio_formats(stand_in_provider()),
        )
        assert queue.drain(10)
        scan = queue.snapshot(job).result
    assert isinstance(scan, ScanResult)
    assert {segment.id for segment in scan.segments} == {
        "vpk:partial.vpk::good.bnk::17",
        "vpk:partial.vpk::plain.wav",
    }
    assert SourceAssetId("partial.vpk::bad.bnk") in scan.failures


def test_vpk_refuses_entry_identity_conflict_with_embedded_bank(
    tmp_path: Path,
) -> None:
    root = tmp_path / "install"
    root.mkdir()
    bank = build_bank([(17, build_wem(b"\x01\x00\x02\x00"))])
    conflict_wav = write_wav(tmp_path / "conflict.wav")
    archive, _ = build_vpk(
        "sound.bnk",
        bank,
        entries=(
            ("sound.bnk", bank, 0, False),
            ("sound.bnk::something.wav", conflict_wav, 0, False),
        ),
    )
    (root / "identities.vpk").write_bytes(archive)
    with make_queue() as queue:
        job = submit_scan(
            queue,
            namespace=ProvisionalNamespace("video-games", "known-originals"),
            root=root,
            check_original=originals,
            formats=audio_formats(stand_in_provider()),
        )
        assert queue.drain(10)
        scan = queue.snapshot(job).result
    assert isinstance(scan, ScanResult)
    assert {segment.id for segment in scan.segments} == {
        "vpk:identities.vpk::sound.bnk::17"
    }
    conflict = SourceAssetId("identities.vpk::sound.bnk::something.wav")
    assert scan.failures[conflict].kind == ScanFailureKind.UNSUPPORTED


@pytest.mark.parametrize("compression", [0, 2, 1])
def test_vpk_reads_extensionless_unity_bundle_scan_and_speech(
    tmp_path: Path, compression: int
) -> None:
    root = tmp_path / "install"
    root.mkdir()
    bank = fsb5()
    bundle = unity_bundle(
        [
            (
                "assets/main.assets",
                serialized_file([(71, audio_clip("voice.resource", len(bank)))]),
                4,
            ),
            ("voice.resource", bank, 0),
        ],
        block_size=29,
        flags=0x200,
        compression=compression,
    )
    archive, _ = build_vpk(
        "unused",
        b"",
        entries=(("extensionless", bundle, 0, False),),
    )
    (root / "unity_dir.vpk").write_bytes(archive)
    namespace = ProvisionalNamespace("video-games", "known-originals")
    formats = audio_formats(stand_in_provider())
    pipeline = _pipeline(FakeRecognizer(), FakeAligner())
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
        segment_ids = {
            "vpk:unity_dir.vpk::extensionless::assets/main.assets/71/1",
            "vpk:unity_dir.vpk::extensionless::assets/main.assets/71/2",
        }
        assert {segment.id for segment in scan.segments} == segment_ids
        speech_job = submit_speech_analysis(
            queue,
            namespace=namespace,
            scan=scan,
            root=root,
            check_original=originals,
            plan=SpeechPlan(engine="parakeet", models=(), signature=pipeline.signature),
            performance=PerformanceSettings(RecommendedSettings(1, 2, 1)),
            logical_cpu_count=4,
            max_in_flight_seconds=120,
            pipeline_factory=lambda _plan: pipeline,
            formats=formats,
        )
        assert queue.drain(10)
        speech = queue.snapshot(speech_job).result
    assert isinstance(speech, SpeechScanResult)
    assert all(
        speech.assessments[segment_id].kind == SpeechAssessmentKind.SPEECH_RECOGNIZED
        for segment_id in segment_ids
    )


def test_corrupt_extensionless_vpk_bundle_reports_its_entry(tmp_path: Path) -> None:
    root = tmp_path / "install"
    root.mkdir()
    archive, _ = build_vpk("extensionless", b"UnityFS\0corrupt")
    (root / "broken_dir.vpk").write_bytes(archive)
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
    failure = scan.failures[SourceAssetId("broken_dir.vpk::extensionless")]
    assert failure.kind == ScanFailureKind.MALFORMED


def test_vpk_bank_listing_propagates_unstable_copy(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    archive, _ = build_vpk("bank.fsb", fsb5())

    def unstable(*_args: object, **_kwargs: object) -> None:
        raise UnstableSourceError("synthetic source changed")

    monkeypatch.setattr(vpk_module, "_copy_crc_checked", unstable)
    vpk_fmt = next(fmt for fmt in audio_formats() if fmt.id == "vpk")
    assert vpk_fmt.sounds is not None
    with pytest.raises(UnstableSourceError):
        vpk_fmt.sounds(io.BytesIO(archive), len(archive))
