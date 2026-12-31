from __future__ import annotations

from pathlib import Path

from muteinous.core.scan import ScanResult
from muteinous.core.speech.analysis import SpeechAssessmentKind
from muteinous.core.speech.results import SpeechScanResult
from muteinous.infrastructure.inference.pipeline import SpeechPlan
from muteinous.infrastructure.persistence.performance_settings import (
    PerformanceSettings,
    RecommendedSettings,
)
from muteinous.infrastructure.storage._filesystem import canonical_json
from muteinous.infrastructure.storage.scan_payloads import decode_scan, scan_value
from muteinous.infrastructure.storage.scan_persistence import ProvisionalNamespace
from muteinous.models.source import SourceAssetId
from muteinous.plugins.video_games.formats.audio.supported import audio_formats
from muteinous.plugins.video_games.scanning.job import submit_scan
from muteinous.plugins.video_games.scanning.speech import submit_speech_analysis
from tests.support.audio_banks import sead_bank
from tests.support.iostore import IoStoreFixtureEntry, build_iostore
from tests.support.legacy_package import (
    build_package,
    encode_opus_packets,
    first_opus_packet_frames,
    ue4_opus_stream,
)
from tests.support.pak import PakFixtureEntry, build_pak, build_v11_pak
from tests.support.scanning import make_queue, originals, write_wav
from tests.support.speech import FakeAligner, FakeRecognizer, speech_pipeline
from tests.support.wwise import build_wem, stand_in_provider
from tests.support.wwise_banks import build_bank
from tests.unit.plugins.video_games.formats.audio.test_ogg import encoded_ogg


def test_archive_skips_persist_and_are_revisited(tmp_path: Path) -> None:
    root = tmp_path / "install"
    root.mkdir()
    wav = write_wav(tmp_path / "voice.wav")
    (root / "good.pak").write_bytes(
        build_pak((PakFixtureEntry("voice.wav", wav),), version=5)
    )
    (root / "foreign.pak").write_bytes(b"MZ" + b"\xff" * 64)
    unindexed, _ = build_iostore(
        (IoStoreFixtureEntry("unused.wav", b"x"),), indexed=False
    )
    (root / "global.utoc").write_bytes(unindexed)
    truncated = build_pak((PakFixtureEntry("x", b"payload"),), version=5)[:8]
    (root / "broken.pak").write_bytes(truncated)
    namespace = ProvisionalNamespace("video-games", "known-originals")
    formats = audio_formats()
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
        assert set(scan.skipped) == {
            SourceAssetId("foreign.pak"),
            SourceAssetId("global.utoc"),
        }
        assert set(scan.failures) == {SourceAssetId("broken.pak")}
        assert not scan.complete
        restored = decode_scan(canonical_json(scan_value(scan)))
        assert restored.skipped == scan.skipped

        (root / "good.pak").unlink()
        (root / "broken.pak").unlink()
        next_job = submit_scan(
            queue,
            namespace=namespace,
            root=root,
            check_original=originals,
            formats=formats,
            previous=restored,
        )
        assert queue.drain(10)
        only_skips = queue.snapshot(next_job).result
        assert isinstance(only_skips, ScanResult)
        assert only_skips.complete
        assert only_skips.skipped == restored.skipped


def test_pak_scan_reuse_changed_archive_and_speech(tmp_path: Path) -> None:
    root = tmp_path / "install"
    root.mkdir()
    first_wav = write_wav(tmp_path / "voice.wav")
    second_wav = write_wav(tmp_path / "changed.wav", data=b"\x05\x06" * 3000)
    # The archive is selected by footer content even though its filename has no
    # recognized archive suffix.
    archive = root / "opaque.data"
    archive.write_bytes(
        build_pak(
            (
                PakFixtureEntry("voice.wav", first_wav),
                PakFixtureEntry("compressed.wav", first_wav, "Zlib", 1024),
            ),
            version=5,
        )
    )
    namespace = ProvisionalNamespace("video-games", "known-originals")
    formats = audio_formats()
    read_events: list[str] = []
    with make_queue() as queue:
        first_job = submit_scan(
            queue,
            namespace=namespace,
            root=root,
            check_original=originals,
            formats=formats,
            on_read=lambda fmt, asset: read_events.append(f"{fmt}:{asset}"),
        )
        assert queue.drain(10)
        first = queue.snapshot(first_job).result
        assert isinstance(first, ScanResult)
        assert {segment.id for segment in first.segments} == {
            "pak:opaque.data::voice.wav",
            "pak:opaque.data::compressed.wav",
        }
        assert (
            first.unused_chunks is None
            or SourceAssetId("opaque.data") not in first.unused_chunks
        )

        read_events.clear()
        unchanged_job = submit_scan(
            queue,
            namespace=namespace,
            root=root,
            check_original=originals,
            formats=formats,
            previous=first,
            on_read=lambda fmt, asset: read_events.append(f"{fmt}:{asset}"),
        )
        assert queue.drain(10)
        unchanged = queue.snapshot(unchanged_job).result
        assert isinstance(unchanged, ScanResult)
        assert unchanged.segments == first.segments
        assert not read_events

        archive.write_bytes(
            build_pak((PakFixtureEntry("voice.wav", second_wav),), version=5)
        )
        changed_job = submit_scan(
            queue,
            namespace=namespace,
            root=root,
            check_original=originals,
            formats=formats,
            previous=unchanged,
            on_read=lambda fmt, asset: read_events.append(f"{fmt}:{asset}"),
        )
        assert queue.drain(10)
        changed = queue.snapshot(changed_job).result
        assert isinstance(changed, ScanResult)
        assert {segment.id for segment in changed.segments} == {
            "pak:opaque.data::voice.wav"
        }
        assert read_events

        pipeline = speech_pipeline(FakeRecognizer(), FakeAligner())
        speech_job = submit_speech_analysis(
            queue,
            namespace=namespace,
            scan=changed,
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
    assert speech.assessments["pak:opaque.data::voice.wav"].kind == (
        SpeechAssessmentKind.SPEECH_RECOGNIZED
    )


def test_legacy_cooked_pak_sound_scans_and_runs_speech(tmp_path: Path) -> None:
    root = tmp_path / "install"
    root.mkdir()
    cooked = build_package("OGG", encoded_ogg("vorbis", 4800))
    opus_packets = encode_opus_packets()
    opus_stream = ue4_opus_stream(opus_packets, 4800)
    split_one = len(opus_stream) // 3
    split_two = 2 * len(opus_stream) // 3
    opus = build_package(
        "OPUS",
        opus_stream[:split_one],
        external=(
            opus_stream[split_one:split_two],
            opus_stream[split_two:] + b"\x00\x00",
        ),
        audio_sizes=(
            split_one,
            split_two - split_one,
            len(opus_stream) - split_two,
        ),
    )
    ordinary = write_wav(tmp_path / "ordinary.wav")
    archive = root / "legacy.pak"
    archive.write_bytes(
        build_pak(
            (
                PakFixtureEntry("Cooked/voice.uasset", cooked.uasset),
                PakFixtureEntry("Cooked/voice.uexp", cooked.uexp),
                PakFixtureEntry("Cooked/streamed.uasset", opus.uasset),
                PakFixtureEntry("Cooked/streamed.uexp", opus.uexp),
                PakFixtureEntry("Cooked/streamed.ubulk", opus.ubulk or b""),
                PakFixtureEntry("Cooked/not-a-sound.uasset", b"not cooked"),
                PakFixtureEntry("ordinary.wav", ordinary),
            ),
            version=5,
        )
    )
    namespace = ProvisionalNamespace("video-games", "known-originals")
    pipeline = speech_pipeline(FakeRecognizer(), FakeAligner())
    with make_queue() as queue:
        scan_job = submit_scan(
            queue,
            namespace=namespace,
            root=root,
            check_original=originals,
            formats=audio_formats(),
        )
        assert queue.drain(10)
        scan = queue.snapshot(scan_job).result
        assert isinstance(scan, ScanResult)
        assert {segment.id for segment in scan.segments} == {
            "pak:legacy.pak::Cooked/voice.uasset",
            "pak:legacy.pak::Cooked/streamed.uasset",
            "pak:legacy.pak::ordinary.wav",
        }
        assert scan.audio["pak:legacy.pak::Cooked/voice.uasset"].pcm.channels == 2
        first_decoder_frames = first_opus_packet_frames(opus_packets[0])
        assert scan.audio["pak:legacy.pak::Cooked/streamed.uasset"].pcm.frames == (
            4800 - first_decoder_frames // 8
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
            formats=audio_formats(),
        )
        assert queue.drain(10)
        speech = queue.snapshot(speech_job).result
    assert isinstance(speech, SpeechScanResult)
    assert (
        speech.assessments["pak:legacy.pak::Cooked/voice.uasset"].kind
        == SpeechAssessmentKind.SPEECH_RECOGNIZED
    )


def test_unread_cooked_sound_makes_pak_scan_incomplete(tmp_path: Path) -> None:
    root = tmp_path / "install"
    root.mkdir()
    cooked = build_package("OGG", encoded_ogg("vorbis", 4800))
    archive = root / "unread.pak"
    archive.write_bytes(
        build_pak((PakFixtureEntry("Cooked/voice.uasset", cooked.uasset),), version=5)
    )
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
    assert not scan.complete
    assert SourceAssetId("unread.pak::Cooked/voice.uasset") in scan.failures


def test_unreadable_sibling_export_keeps_cooked_sound_scannable_and_reopenable(
    tmp_path: Path,
) -> None:
    root = tmp_path / "install"
    root.mkdir()
    cooked = build_package(
        "OGG",
        encoded_ogg("vorbis", 4800),
        extra_class_name="DerivedSoundWave",
        extra_export_valid_audio=False,
    )
    archive = root / "sibling.pak"
    archive.write_bytes(
        build_pak(
            (
                PakFixtureEntry("Cooked/voice.uasset", cooked.uasset),
                PakFixtureEntry("Cooked/voice.uexp", cooked.uexp),
            ),
            version=5,
        )
    )
    namespace = ProvisionalNamespace("video-games", "known-originals")
    formats = audio_formats()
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
        assert not scan.complete
        assert "pak:sibling.pak::Cooked/voice.uasset" in {
            segment.id for segment in scan.segments
        }
        assert (
            SourceAssetId("sibling.pak::Cooked/voice.uasset::DerivedSoundWave")
            in scan.failures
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
    assert speech.assessments["pak:sibling.pak::Cooked/voice.uasset"].kind == (
        SpeechAssessmentKind.SPEECH_RECOGNIZED
    )


def test_v11_pak_lists_and_reads_compressed_audio(tmp_path: Path) -> None:
    root = tmp_path / "install"
    root.mkdir()
    wav = write_wav(tmp_path / "voice.wav")
    for method, block_size in (
        ("Zlib", 1024),
        ("Gzip", 0),
        ("Zstd", 0),
        ("LZ4", 1024),
    ):
        (root / f"{method}.pak").write_bytes(
            build_v11_pak("voice.wav", wav, method=method, block_size=block_size)
        )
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
        f"pak:{method}.pak::voice.wav" for method in ("Zlib", "Gzip", "Zstd", "LZ4")
    }


def test_pak_embedded_bank_sound_has_composed_identity(tmp_path: Path) -> None:
    root = tmp_path / "install"
    root.mkdir()
    bank = build_bank([(17, build_wem(b"\x01\x00\x02\x00"))])
    (root / "banks.pak").write_bytes(
        build_pak((PakFixtureEntry("banks/voices.bnk", bank),), version=5)
    )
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
        "pak:banks.pak::banks/voices.bnk::17"
    }


def test_pak_cooked_uexp_sead_scan_and_rescan(tmp_path: Path) -> None:
    root = tmp_path / "install"
    root.mkdir()
    bank = sead_bank()
    uexp = b"synthetic properties" + bank + bytes.fromhex("c1832a9e")
    (root / "cooked.pak").write_bytes(
        build_pak(
            (
                PakFixtureEntry("Cooked/voice.uasset", bytes.fromhex("c1832a9e")),
                PakFixtureEntry("Cooked/voice.uexp", uexp),
                PakFixtureEntry(
                    "Cooked/no-sibling.uexp",
                    b"properties" + bank + bytes.fromhex("c1832a9e"),
                ),
                PakFixtureEntry("Cooked/bad.uasset", bytes.fromhex("c1832a9e")),
                PakFixtureEntry(
                    "Cooked/bad.uexp",
                    b"properties" + bank[:-1] + bytes.fromhex("c1832a9e"),
                ),
                PakFixtureEntry("Cooked/empty.uasset", bytes.fromhex("c1832a9e")),
                PakFixtureEntry(
                    "Cooked/empty.uexp",
                    b"properties" + sead_bank(codecs=[]) + bytes.fromhex("c1832a9e"),
                ),
            ),
            version=5,
        )
    )
    namespace = ProvisionalNamespace("video-games", "known-originals")
    formats = audio_formats(stand_in_provider())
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
        rescan_job = submit_scan(
            queue,
            namespace=namespace,
            root=root,
            check_original=originals,
            formats=formats,
            previous=scan,
        )
        assert queue.drain(10)
        rescan = queue.snapshot(rescan_job).result
    assert isinstance(rescan, ScanResult)
    identity = "pak:cooked.pak::Cooked/voice.uexp::0/1"
    assert {segment.id for segment in scan.segments} == {identity}
    assert scan.audio[identity].pcm.channels == 1
    assert scan.audio[identity].pcm.rate == 8000
    assert scan.failures == {}
    assert rescan.segments == scan.segments
    assert rescan.failures == {}


def test_pak_unsupported_and_damaged_entries_do_not_hide_good_entry(
    tmp_path: Path,
) -> None:
    root = tmp_path / "install"
    root.mkdir()
    good = write_wav(tmp_path / "good.wav")
    bad = write_wav(tmp_path / "bad.wav", data=b"\x07\x08" * 3000)
    archive = build_pak(
        (
            PakFixtureEntry("good.wav", good),
            PakFixtureEntry("bad.wav", bad),
            PakFixtureEntry("oodle.wav", good, "Oodle"),
            PakFixtureEntry("encrypted.wav", good, encrypted=True),
        ),
        version=8,
    )
    damaged = bytearray(archive)
    offset = damaged.find(bad)
    assert offset >= 0
    damaged[offset + 70] ^= 1
    (root / "partial.pak").write_bytes(damaged)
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
    assert "pak:partial.pak::good.wav" in {segment.id for segment in scan.segments}
    assert "pak:partial.pak::bad.wav" not in {segment.id for segment in scan.segments}
    assert SourceAssetId("partial.pak::bad.wav") in scan.failures
    assert SourceAssetId("partial.pak::oodle.wav") in scan.failures
    assert SourceAssetId("partial.pak::encrypted.wav") in scan.failures


def test_pak_encrypted_index_is_reported_as_archive_failure(tmp_path: Path) -> None:
    root = tmp_path / "install"
    root.mkdir()
    (root / "encrypted.pak").write_bytes(
        build_pak(
            (PakFixtureEntry("voice.wav", write_wav(tmp_path / "voice.wav")),),
            version=5,
            encrypted_index=True,
        )
    )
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
    failure = scan.failures[SourceAssetId("encrypted.pak")]
    assert failure.kind.name == "KEY_REQUIRED"
