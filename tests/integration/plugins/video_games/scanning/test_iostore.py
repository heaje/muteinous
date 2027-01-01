from __future__ import annotations

import io
import struct
import sys
import zlib
from contextlib import nullcontext
from pathlib import Path
from types import ModuleType

import pytest

from muteinous.core.archive_key import ArchiveKey
from muteinous.core.scan import ScanResult
from muteinous.core.speech.analysis import SpeechAssessmentKind
from muteinous.core.speech.results import SpeechScanResult
from muteinous.core.temporary_space import TemporarySpaceShortfall
from muteinous.infrastructure.inference.pipeline import SpeechPlan
from muteinous.infrastructure.persistence.performance_settings import (
    PerformanceSettings,
    RecommendedSettings,
)
from muteinous.infrastructure.storage.scan_persistence import ProvisionalNamespace
from muteinous.models.source import SourceAssetId
from muteinous.plugins.video_games.formats.audio.base import SoundListing
from muteinous.plugins.video_games.formats.audio.supported import audio_formats
from muteinous.plugins.video_games.formats.containers.cooked import parse_package
from muteinous.plugins.video_games.formats.errors import MalformedFormat
from muteinous.plugins.video_games.scanning.job import submit_scan
from muteinous.plugins.video_games.scanning.speech import submit_speech_analysis
from tests.support.audio_banks import sead_bank
from tests.support.iostore import (
    IoStoreFixtureEntry,
    build_cooked_soundwave,
    build_iostore,
)
from tests.support.scanning import make_queue, originals, write_wav
from tests.support.speech import FakeAligner, FakeRecognizer, speech_pipeline
from tests.support.wwise import build_wem, stand_in_provider
from tests.support.wwise_banks import build_bank


@pytest.mark.parametrize("encrypted", (False, True))
def test_iostore_scan_identity_volumes_reuse_and_speech(
    tmp_path: Path, encrypted: bool
) -> None:
    root = tmp_path / "install"
    root.mkdir()
    first = write_wav(tmp_path / "voice.wav", data=b"\x01\x02" * 3000)
    bank = build_bank([(17, build_wem(b"\x01\x00\x02\x00"))])
    key = ArchiveKey(bytes(range(32))) if encrypted else None
    toc, volumes = build_iostore(
        (
            IoStoreFixtureEntry("Sound/voice.wav", first),
            IoStoreFixtureEntry("Sound/bank.bnk", bank),
        ),
        block_size=1024,
        encrypted=encrypted,
        archive_key=key,
    )
    (root / "assets.utoc").write_bytes(toc)
    for index, data in volumes.items():
        name = "assets.ucas" if index == 0 else f"assets_s{index}.ucas"
        (root / name).write_bytes(data)
    namespace = ProvisionalNamespace("video-games", "known-originals")
    formats = audio_formats(stand_in_provider(), archive_key=key)
    events: list[str] = []
    with make_queue() as queue:
        scan_job = submit_scan(
            queue,
            namespace=namespace,
            root=root,
            check_original=originals,
            formats=formats,
            on_read=lambda fmt, asset: events.append(f"{fmt}:{asset}"),
        )
        assert queue.drain(10)
        scan = queue.snapshot(scan_job).result
        assert isinstance(scan, ScanResult)
        assert {segment.id for segment in scan.segments} == {
            "iostore:assets.utoc::Sound/voice.wav",
            "iostore:assets.utoc::Sound/bank.bnk::17",
        }, scan.failures
        assert all("assets.ucas" not in segment.id for segment in scan.segments)
        events.clear()
        again_job = submit_scan(
            queue,
            namespace=namespace,
            root=root,
            check_original=originals,
            formats=formats,
            previous=scan,
            on_read=lambda fmt, asset: events.append(f"{fmt}:{asset}"),
        )
        assert queue.drain(10)
        again = queue.snapshot(again_job).result
        assert isinstance(again, ScanResult)
        assert again.segments == scan.segments
        assert not events

        pipeline = speech_pipeline(FakeRecognizer(), FakeAligner())
        speech_job = submit_speech_analysis(
            queue,
            namespace=namespace,
            scan=again,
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
    assert speech.assessments["iostore:assets.utoc::Sound/voice.wav"].kind == (
        SpeechAssessmentKind.SPEECH_RECOGNIZED
    )

    assert "iostore:assets.utoc::Sound/bank.bnk::17" in speech.assessments
    volume = bytearray((root / "assets.ucas").read_bytes())
    volume[0] ^= 1
    (root / "assets.ucas").write_bytes(volume)
    changed_events: list[str] = []
    with make_queue() as queue:
        changed_job = submit_scan(
            queue,
            namespace=namespace,
            root=root,
            check_original=originals,
            formats=formats,
            previous=again,
            on_read=lambda fmt, asset: changed_events.append(f"{fmt}:{asset}"),
        )
        assert queue.drain(10)
        changed_scan = queue.snapshot(changed_job).result
    assert isinstance(changed_scan, ScanResult)
    assert {segment.id for segment in changed_scan.segments} == {
        "iostore:assets.utoc::Sound/bank.bnk::17"
    }
    assert changed_events
    failure = changed_scan.failures[SourceAssetId("assets.utoc::Sound/voice.wav")]
    assert failure.kind.name == "MALFORMED"
    assert "hash mismatch" in failure.detail


@pytest.mark.parametrize(
    ("layout", "padding", "seek", "method", "block_size"),
    (
        (44, False, False, "", 512),
        (52, False, True, "", 512),
        (52, True, True, "", 512),
        (52, False, True, "Zlib", 64),
    ),
)
def test_iostore_cooked_soundwave_scan_and_rescan(
    tmp_path: Path, layout: int, padding: bool, seek: bool, method: str, block_size: int
) -> None:
    root = tmp_path / "install"
    root.mkdir()
    package, bulk = build_cooked_soundwave(
        layout=layout, bulk_padding=padding, seek_block=seek
    )
    toc, volumes = build_iostore(
        (
            IoStoreFixtureEntry("Sound/voice.uasset", package),
            IoStoreFixtureEntry("Sound/voice.ubulk", bulk),
        ),
        block_size=block_size,
        method=method,
    )
    (root / "assets.utoc").write_bytes(toc)
    (root / "assets.ucas").write_bytes(volumes[0])
    namespace = ProvisionalNamespace("video-games", "known-originals")
    formats = audio_formats()
    events: list[str] = []
    with make_queue() as queue:
        job = submit_scan(
            queue,
            namespace=namespace,
            root=root,
            check_original=originals,
            formats=formats,
            on_read=lambda fmt, asset: events.append(f"{fmt}:{asset}"),
        )
        assert queue.drain(10)
        scan = queue.snapshot(job).result
        assert isinstance(scan, ScanResult)
        assert {segment.id for segment in scan.segments} == {
            "iostore:assets.utoc::Sound/voice.uasset"
        }, scan.failures
        assert not scan.failures
        events.clear()
        again_job = submit_scan(
            queue,
            namespace=namespace,
            root=root,
            check_original=originals,
            formats=formats,
            previous=scan,
            on_read=lambda fmt, asset: events.append(f"{fmt}:{asset}"),
        )
        assert queue.drain(10)
        again = queue.snapshot(again_job).result
    assert isinstance(again, ScanResult)
    assert again.segments == scan.segments
    assert not events


def test_iostore_cooked_listing_does_not_decode(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    package, bulk = build_cooked_soundwave()
    toc, volumes = build_iostore(
        (
            IoStoreFixtureEntry("Sound/voice.uasset", package),
            IoStoreFixtureEntry("Sound/voice.ubulk", bulk),
        )
    )
    formats = audio_formats()
    iostore = next(fmt for fmt in formats if fmt.id == "iostore")
    assert iostore.sounds is not None

    def forbidden_decode(*_args: object, **_kwargs: object) -> None:
        raise AssertionError("listing must not decode cooked audio")

    monkeypatch.setattr(
        "muteinous.plugins.video_games.formats.audio.iostore.BinkaReader",
        forbidden_decode,
    )
    listing = iostore.sounds(
        io.BytesIO(toc),
        len(toc),
        volumes=lambda index: nullcontext(
            (io.BytesIO(volumes[index]), len(volumes[index]))
        ),
    )
    assert [sound.key for sound in listing.sounds] == ["Sound/voice.uasset"]
    assert not listing.problems


@pytest.mark.parametrize("method", ("", "LZ4"))
def test_iostore_cooked_listing_skips_temporary_space_preflight(
    monkeypatch: pytest.MonkeyPatch, method: str
) -> None:
    package, bulk = build_cooked_soundwave()
    toc, volumes = build_iostore(
        (
            IoStoreFixtureEntry("Sound/voice.uasset", package),
            IoStoreFixtureEntry("Sound/voice.ubulk", bulk),
        ),
        block_size=64,
        method=method,
    )
    iostore = next(fmt for fmt in audio_formats() if fmt.id == "iostore")
    assert iostore.sounds is not None

    def no_temporary_space(_size: int) -> None:
        raise TemporarySpaceShortfall("synthetic no-space condition")

    monkeypatch.setattr(
        "muteinous.plugins.video_games.formats.audio.iostore.require_temporary_space",
        no_temporary_space,
    )
    listing = iostore.sounds(
        io.BytesIO(toc),
        len(toc),
        volumes=lambda index: nullcontext(
            (io.BytesIO(volumes[index]), len(volumes[index]))
        ),
    )
    assert [sound.key for sound in listing.sounds] == ["Sound/voice.uasset"]
    assert not listing.problems


def test_iostore_lz4_embedded_bank_listing_and_later_block_damage() -> None:
    embedded = b"asset-prefix" + sead_bank() + bytes(256)
    entries = (IoStoreFixtureEntry("Sound/embedded.uasset", embedded),)
    stored_toc, stored_volumes = build_iostore(entries, block_size=32)
    lz4_toc, lz4_volumes = build_iostore(entries, block_size=32, method="LZ4")
    iostore = next(fmt for fmt in audio_formats() if fmt.id == "iostore")
    sound_listing = iostore.sounds
    assert sound_listing is not None

    def listing(toc: bytes, volume: bytes) -> SoundListing:
        return sound_listing(
            io.BytesIO(toc),
            len(toc),
            volumes=lambda _index: nullcontext((io.BytesIO(volume), len(volume))),
        )

    stored = listing(stored_toc, stored_volumes[0])
    compressed = listing(lz4_toc, lz4_volumes[0])
    assert [sound.key for sound in compressed.sounds] == [
        sound.key for sound in stored.sounds
    ]
    assert not stored.problems
    assert not compressed.problems

    damaged = bytearray(lz4_volumes[0])
    damaged[-1] ^= 1
    damaged_listing = listing(lz4_toc, bytes(damaged))
    assert not damaged_listing.sounds
    assert [problem.key for problem in damaged_listing.problems] == [
        "Sound/embedded.uasset"
    ]


def test_iostore_embedded_bank_listing_skips_temporary_space_preflight(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    embedded = b"asset-prefix" + sead_bank() + bytes(256)
    toc, volumes = build_iostore(
        (IoStoreFixtureEntry("Sound/embedded.uasset", embedded),), block_size=32
    )
    iostore = next(fmt for fmt in audio_formats() if fmt.id == "iostore")
    assert iostore.sounds is not None

    def no_temporary_space(_size: int) -> None:
        raise TemporarySpaceShortfall("synthetic no-space condition")

    monkeypatch.setattr(
        "muteinous.plugins.video_games.formats.audio.iostore.require_temporary_space",
        no_temporary_space,
    )
    listing = iostore.sounds(
        io.BytesIO(toc),
        len(toc),
        volumes=lambda index: nullcontext(
            (io.BytesIO(volumes[index]), len(volumes[index]))
        ),
    )
    assert listing.sounds
    assert not listing.problems


@pytest.mark.parametrize("with_bulk_sibling", (False, True))
def test_iostore_uasset_head_is_claimed_before_cooked_probe(
    tmp_path: Path, with_bulk_sibling: bool
) -> None:
    wav = write_wav(tmp_path / "voice.wav", data=b"\x01\x02" * 3000)
    entries = [IoStoreFixtureEntry("Sound/voice.uasset", wav)]
    if with_bulk_sibling:
        entries.append(IoStoreFixtureEntry("Sound/voice.ubulk", b"not audio"))
    toc, volumes = build_iostore(tuple(entries))
    iostore = next(fmt for fmt in audio_formats() if fmt.id == "iostore")
    assert iostore.sounds is not None
    listing = iostore.sounds(
        io.BytesIO(toc),
        len(toc),
        volumes=lambda index: nullcontext(
            (io.BytesIO(volumes[index]), len(volumes[index]))
        ),
    )
    assert [sound.key for sound in listing.sounds] == ["Sound/voice.uasset"]
    assert not listing.problems


def test_iostore_empty_cooked_bulk_reports_and_continues(tmp_path: Path) -> None:
    package, _bulk = build_cooked_soundwave()
    wav = write_wav(tmp_path / "voice.wav", data=b"\x01\x02" * 3000)
    toc, volumes = build_iostore(
        (
            IoStoreFixtureEntry("Sound/voice.uasset", package),
            IoStoreFixtureEntry("Sound/voice.ubulk", b""),
            IoStoreFixtureEntry("Sound/other.wav", wav),
        )
    )
    iostore = next(fmt for fmt in audio_formats() if fmt.id == "iostore")
    assert iostore.sounds is not None
    listing = iostore.sounds(
        io.BytesIO(toc),
        len(toc),
        volumes=lambda index: nullcontext(
            (io.BytesIO(volumes[index]), len(volumes[index]))
        ),
    )
    assert [sound.key for sound in listing.sounds] == ["Sound/other.wav"]
    assert len(listing.problems) == 1
    assert listing.problems[0].key == "Sound/voice.uasset"
    assert isinstance(listing.problems[0].error, MalformedFormat)


def test_iostore_unrecognized_cooked_package_is_unlisted(tmp_path: Path) -> None:
    root = tmp_path / "install"
    root.mkdir()
    package, bulk = build_cooked_soundwave()
    unrecognized = bytearray(package)
    struct.pack_into(
        "<Q", unrecognized, struct.unpack_from("<i", unrecognized, 24)[0] + 32, 0
    )
    toc, volumes = build_iostore(
        (
            IoStoreFixtureEntry("Sound/other.uasset", bytes(unrecognized)),
            IoStoreFixtureEntry("Sound/other.ubulk", bulk),
        )
    )
    (root / "assets.utoc").write_bytes(toc)
    (root / "assets.ucas").write_bytes(volumes[0])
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
    assert not scan.segments
    assert not scan.failures


@pytest.mark.parametrize(
    ("case", "expected"),
    (
        ("unsupported", "UNSUPPORTED"),
        ("channels", "UNSUPPORTED"),
        ("corrupt", "MALFORMED"),
        ("truncated-bulk", "MALFORMED"),
        ("missing-bulk", "NONE"),
        ("different-partition", "UNSUPPORTED"),
        ("package-limit", "NONE"),
    ),
)
def test_iostore_cooked_soundwave_reports_recognized_failures(
    tmp_path: Path, case: str, expected: str
) -> None:
    root = tmp_path / "install"
    root.mkdir()
    package, bulk = build_cooked_soundwave(
        codec="OPUS" if case == "unsupported" else "BINKA",
        channels=3 if case == "channels" else 1,
    )
    if case == "package-limit":
        package += bytes(1024 * 1024)
    if case == "different-partition":
        package += bytes(max(0, 1024 - len(package)))
    if case == "corrupt":
        parsed = parse_package(package)
        assert parsed is not None
        body_start = parsed.header_size + (
            parsed.exports[0][0]
            if parsed.layout == 52
            else parsed.exports[0][0] - parsed.cooked_header_size
        )
        damaged = bytearray(package)
        struct.pack_into("<i", damaged, body_start, 0)
        package = bytes(damaged)
    entries = [IoStoreFixtureEntry("Sound/failure.uasset", package)]
    if case != "missing-bulk":
        entries.append(
            IoStoreFixtureEntry(
                "Sound/failure.ubulk",
                bulk[:-1] if case == "truncated-bulk" else bulk,
            )
        )
    toc, volumes = build_iostore(
        tuple(entries),
        block_size=1024 if case == "different-partition" else 512,
        partition_size=1024 if case == "different-partition" else 0,
    )
    (root / "assets.utoc").write_bytes(toc)
    (root / "assets.ucas").write_bytes(volumes[0])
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
    assert not scan.segments
    asset = SourceAssetId("assets.utoc::Sound/failure.uasset")
    if expected == "NONE":
        assert asset not in scan.failures
    else:
        failure = scan.failures[asset]
        assert failure.kind.name == expected


def test_iostore_scans_multiple_partitions(tmp_path: Path) -> None:
    root = tmp_path / "install"
    root.mkdir()
    wav = write_wav(tmp_path / "voice.wav")
    toc, volumes = build_iostore(
        (
            IoStoreFixtureEntry("bulk/non-audio.bin", b"x" * 2048),
            IoStoreFixtureEntry("Sound/voice.wav", wav),
        ),
        block_size=1024,
        partition_size=1024,
    )
    (root / "assets.utoc").write_bytes(toc)
    for index, data in volumes.items():
        name = "assets.ucas" if index == 0 else f"assets_s{index}.ucas"
        (root / name).write_bytes(data)
    assert len(volumes) > 1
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
        "iostore:assets.utoc::Sound/voice.wav"
    }


def test_iostore_oodle_optional_decode_is_retried_and_hash_checked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "install"
    root.mkdir()
    good = write_wav(tmp_path / "good.wav")
    oodle = write_wav(tmp_path / "oodle.wav", data=b"\x05\x06" * 3000)
    (root / "good.utoc").write_bytes(
        build_iostore((IoStoreFixtureEntry("Sound/good.wav", good),))[0]
    )
    good_volumes = build_iostore((IoStoreFixtureEntry("Sound/good.wav", good),))[1]
    (root / "good.ucas").write_bytes(good_volumes[0])
    oodle_toc, oodle_volumes = build_iostore(
        (IoStoreFixtureEntry("Sound/oodle.wav", oodle, "Oodle"),),
        method="Oodle",
        compressor=zlib.compress,
    )
    (root / "oodle.utoc").write_bytes(oodle_toc)
    (root / "oodle.ucas").write_bytes(oodle_volumes[0])
    namespace = ProvisionalNamespace("video-games", "known-originals")
    formats = audio_formats()
    monkeypatch.setitem(sys.modules, "muteinous_oozextract", None)
    module = ModuleType("muteinous_oozextract")
    setattr(
        module,
        "decompress",
        lambda data, output_size: zlib.decompress(data),
    )
    reads: list[str] = []
    with make_queue() as queue:
        first_job = submit_scan(
            queue,
            namespace=namespace,
            root=root,
            check_original=originals,
            formats=formats,
            on_read=lambda fmt, asset: reads.append(f"{fmt}:{asset}"),
        )
        assert queue.drain(10)
        first = queue.snapshot(first_job).result
        assert isinstance(first, ScanResult)
        assert {segment.id for segment in first.segments} == {
            "iostore:good.utoc::Sound/good.wav"
        }
        assert SourceAssetId("oodle.utoc::Sound/oodle.wav") in first.failures
        reads.clear()
        monkeypatch.setitem(sys.modules, "muteinous_oozextract", module)
        second_job = submit_scan(
            queue,
            namespace=namespace,
            root=root,
            check_original=originals,
            formats=formats,
            previous=first,
            on_read=lambda fmt, asset: reads.append(f"{fmt}:{asset}"),
        )
        assert queue.drain(10)
        second = queue.snapshot(second_job).result
        assert isinstance(second, ScanResult)
        assert {segment.id for segment in second.segments} == {
            "iostore:good.utoc::Sound/good.wav",
            "iostore:oodle.utoc::Sound/oodle.wav",
        }
        assert "iostore:oodle.utoc" in reads

    assert "iostore:oodle.utoc::Sound/oodle.wav" in {
        segment.id for segment in second.segments
    }


def test_iostore_cooked_uasset_sead_scan_and_rescan(tmp_path: Path) -> None:
    root = tmp_path / "install"
    root.mkdir()
    bank = sead_bank()
    asset = bytes(20 * 1024) + bank + bytes(48)
    toc, volumes = build_iostore(
        (
            IoStoreFixtureEntry("Cooked/voice.uasset", asset, "Zlib"),
            IoStoreFixtureEntry("Cooked/reference.uasset", b"sound reference"),
        ),
        block_size=64 * 1024,
        method="Zlib",
    )
    (root / "assets.utoc").write_bytes(toc)
    (root / "assets.ucas").write_bytes(volumes[0])
    namespace = ProvisionalNamespace("video-games", "known-originals")
    formats = audio_formats(stand_in_provider())
    reads: list[str] = []
    with make_queue() as queue:
        job = submit_scan(
            queue,
            namespace=namespace,
            root=root,
            check_original=originals,
            formats=formats,
            on_read=lambda fmt, sound: reads.append(f"{fmt}:{sound}"),
        )
        assert queue.drain(10)
        scan = queue.snapshot(job).result
        assert isinstance(scan, ScanResult)
        identity = "iostore:assets.utoc::Cooked/voice.uasset::0/1"
        assert {segment.id for segment in scan.segments} == {identity}
        assert scan.audio[identity].pcm.channels == 1
        assert scan.failures == {}
        reads.clear()
        again_job = submit_scan(
            queue,
            namespace=namespace,
            root=root,
            check_original=originals,
            formats=formats,
            previous=scan,
            on_read=lambda fmt, sound: reads.append(f"{fmt}:{sound}"),
        )
        assert queue.drain(10)
        again = queue.snapshot(again_job).result
    assert isinstance(again, ScanResult)
    assert again.segments == scan.segments
    assert not reads


def test_encrypted_iostore_key_failures_and_reuse(tmp_path: Path) -> None:
    root = tmp_path / "install"
    root.mkdir()
    wav = write_wav(tmp_path / "encrypted.wav")
    key = ArchiveKey(bytes(range(32)))
    toc, volumes = build_iostore(
        (IoStoreFixtureEntry("Sound/voice.wav", wav),),
        encrypted=True,
        archive_key=key,
    )
    (root / "assets.utoc").write_bytes(toc)
    (root / "assets.ucas").write_bytes(volumes[0])
    namespace = ProvisionalNamespace("video-games", "known-originals")

    def scan_with(
        archive_key: ArchiveKey | None, previous: ScanResult | None = None
    ) -> tuple[ScanResult, list[str]]:
        events: list[str] = []
        with make_queue() as queue:
            job = submit_scan(
                queue,
                namespace=namespace,
                root=root,
                check_original=originals,
                formats=audio_formats(archive_key=archive_key),
                previous=previous,
                on_read=lambda fmt, asset: events.append(f"{fmt}:{asset}"),
            )
            assert queue.drain(10)
            result = queue.snapshot(job).result
        assert isinstance(result, ScanResult)
        return result, events

    no_key, _ = scan_with(None)
    assert not no_key.segments
    assert {failure.kind.name for failure in no_key.failures.values()} == {
        "KEY_REQUIRED"
    }
    wrong_key, _ = scan_with(ArchiveKey(bytes(reversed(range(32)))))
    assert not wrong_key.segments
    assert {failure.kind.name for failure in wrong_key.failures.values()} == {
        "KEY_INCORRECT"
    }
    keyed, keyed_events = scan_with(key)
    assert len(keyed.segments) == 1
    assert keyed_events
    reused, events = scan_with(key, keyed)
    assert reused.segments == keyed.segments
    assert not events
    unkeyed_again, events = scan_with(None, keyed)
    assert not unkeyed_again.segments
    assert {failure.kind.name for failure in unkeyed_again.failures.values()} == {
        "KEY_REQUIRED"
    }
    wrong_again, events = scan_with(ArchiveKey(bytes(reversed(range(32)))), keyed)
    assert not wrong_again.segments
    assert {failure.kind.name for failure in wrong_again.failures.values()} == {
        "KEY_INCORRECT"
    }


def test_encrypted_iostore_cooked_and_embedded_sead(tmp_path: Path) -> None:
    root = tmp_path / "install"
    root.mkdir()
    package, bulk = build_cooked_soundwave()
    embedded = bytes(20 * 1024) + sead_bank() + bytes(48)
    key = ArchiveKey(bytes(range(32)))
    toc, volumes = build_iostore(
        (
            IoStoreFixtureEntry("Sound/cooked.uasset", package),
            IoStoreFixtureEntry("Sound/cooked.ubulk", bulk),
            IoStoreFixtureEntry("Sound/embedded.uasset", embedded, "Zlib"),
        ),
        block_size=64 * 1024,
        method="Zlib",
        encrypted=True,
        archive_key=key,
    )
    (root / "assets.utoc").write_bytes(toc)
    (root / "assets.ucas").write_bytes(volumes[0])
    with make_queue() as queue:
        job = submit_scan(
            queue,
            namespace=ProvisionalNamespace("video-games", "known-originals"),
            root=root,
            check_original=originals,
            formats=audio_formats(stand_in_provider(), archive_key=key),
        )
        assert queue.drain(10)
        result = queue.snapshot(job).result
    assert isinstance(result, ScanResult)
    assert "iostore:assets.utoc::Sound/cooked.uasset" in {
        item.id for item in result.segments
    }
    assert any("Sound/embedded.uasset::" in item.id for item in result.segments)
