from __future__ import annotations

import os
from collections.abc import Callable, Iterator
from dataclasses import replace
from pathlib import Path
from typing import BinaryIO, cast

import pytest

from muteinous.core.audio.pcm import PCMFormat
from muteinous.core.preview import StalePreviewError
from muteinous.core.scan import AudioMetadata, ScanResult
from muteinous.infrastructure.sources.fingerprints import fingerprint_file
from muteinous.models.segment import Segment, SegmentKey
from muteinous.models.source import SourceAssetId
from muteinous.plugins.video_games.formats.audio.base import (
    AudioFormat,
    Extent,
    Sound,
    SoundListing,
)
from muteinous.plugins.video_games.formats.audio.bif import bif_format
from muteinous.plugins.video_games.formats.audio.supported import audio_formats
from muteinous.plugins.video_games.originals import SourceOriginals
from muteinous.plugins.video_games.scanning import reopen as reopen_module
from muteinous.plugins.video_games.scanning.reopen import SourceSession
from tests.support.bif import build_compressed_bif

PCM = PCMFormat(1000, 1, "s16", 4)
SAMPLES = b"\x01\x00\x02\x00\x03\x00\x04\x00"


class Reader:
    def __init__(
        self,
        stream: BinaryIO,
        size: int,
        observe: object = None,
    ) -> None:
        self.stream = stream
        self.size = size
        self.observe = observe
        self.info = PCMFormat(1000, 1, "s16", size // 2)

    def blocks(self) -> Iterator[bytes]:
        data = self.stream.read(self.size)
        if self.observe is not None:
            self.observe(data)  # type: ignore[operator]
        yield data

    @property
    def loop(self) -> None:
        return None

    @property
    def native_encoding(self) -> str:
        return "synthetic"

    def close(self) -> None:
        pass


def _open(
    stream: BinaryIO,
    size: int,
    *,
    observe: Callable[[bytes], None] | None = None,
    cancelled: Callable[[], bool] | None = None,
) -> Reader:
    del cancelled
    return Reader(stream, size, observe)


def _scan(
    root: Path,
    segment_id: str,
    dependencies: tuple[str, ...],
) -> ScanResult:
    assets = {SourceAssetId(value) for value in dependencies}
    return ScanResult(
        "content",
        "source",
        (Segment(segment_id),),
        {segment_id: AudioMetadata("synthetic", PCM, None)},
        {segment_id: frozenset(assets)},
        {asset: fingerprint_file(root / str(asset)) for asset in assets},
        {},
        {},
    )


def test_loose_original_is_decoded_and_fingerprinted(tmp_path: Path) -> None:
    source = tmp_path / "loose.raw"
    source.write_bytes(SAMPLES)
    fmt = AudioFormat("fake", frozenset({".raw"}), 0, lambda _head: True, _open)
    scan = _scan(tmp_path, "fake:loose.raw", ("loose.raw",))
    provider = SourceOriginals(scan, tmp_path, (fmt,), tmp_path / "scratch")
    with provider.open(SegmentKey("content", "fake:loose.raw")) as original:
        assert b"".join(original.blocks()) == SAMPLES
        assert original.fingerprints == scan.fingerprints
    assert not tuple((tmp_path / "scratch").iterdir())


def test_changed_loose_source_is_stale_and_cleans_scratch(tmp_path: Path) -> None:
    source = tmp_path / "loose.raw"
    source.write_bytes(SAMPLES)
    fmt = AudioFormat("fake", frozenset({".raw"}), 0, lambda _head: True, _open)
    scan = _scan(tmp_path, "fake:loose.raw", ("loose.raw",))
    source.write_bytes(b"\x05\x00" * 4)
    provider = SourceOriginals(scan, tmp_path, (fmt,), tmp_path / "scratch")
    with pytest.raises(StalePreviewError):
        with provider.open(SegmentKey("content", "fake:loose.raw")):
            pytest.fail("unverified audio was yielded")
    assert not tuple((tmp_path / "scratch").iterdir())


def test_consumer_oserror_is_not_reported_as_stale(tmp_path: Path) -> None:
    source = tmp_path / "loose.raw"
    source.write_bytes(SAMPLES)
    fmt = AudioFormat("fake", frozenset({".raw"}), 0, lambda _head: True, _open)
    scan = _scan(tmp_path, "fake:loose.raw", ("loose.raw",))
    provider = SourceOriginals(scan, tmp_path, (fmt,), tmp_path / "scratch")
    with pytest.raises(OSError, match="scratch write failed"):
        with provider.open(SegmentKey("content", "fake:loose.raw")):
            raise OSError("scratch write failed")


def test_listed_sound_and_numbered_volume_are_verified(tmp_path: Path) -> None:
    container = tmp_path / "container.bin"
    container.write_bytes(b"HEAD")
    volume = tmp_path / "container.1"
    volume.write_bytes(SAMPLES)
    sound = Sound("voice", 0, len(SAMPLES), extents=(Extent(1, 0, len(SAMPLES)),))

    def listing(_stream: BinaryIO, _size: int, **_kwargs: object) -> SoundListing:
        return SoundListing((sound,))

    fmt = AudioFormat(
        "fake",
        frozenset({".bin"}),
        0,
        lambda _head: True,
        _open,
        sounds=listing,
        volume_name=lambda _name, index: f"container.{index}",
    )
    segment_id = "fake:container.bin::voice"
    scan = _scan(tmp_path, segment_id, ("container.bin", "container.1"))
    provider = SourceOriginals(scan, tmp_path, (fmt,), tmp_path / "scratch")
    with pytest.raises(StalePreviewError):
        with provider.shared() as shared:
            with shared(SegmentKey("content", segment_id)) as original:
                assert b"".join(original.blocks()) == SAMPLES
                assert original.fingerprints == scan.fingerprints
            volume.write_bytes(b"\x05\x00" * 4)
            with shared(SegmentKey("content", segment_id)):
                pytest.fail("changed volume was yielded")
    assert not tuple((tmp_path / "scratch").iterdir())


def test_shared_block_lists_archive_once_and_releases_once(tmp_path: Path) -> None:
    container = tmp_path / "container.bin"
    container.write_bytes(SAMPLES)
    sounds = (Sound("one", 0, len(SAMPLES)), Sound("two", 0, len(SAMPLES)))
    calls = 0
    releases = 0

    def listing(_stream: BinaryIO, _size: int, **_kwargs: object) -> SoundListing:
        nonlocal calls, releases
        calls += 1

        def release() -> None:
            nonlocal releases
            releases += 1

        return SoundListing(sounds, release=release)

    fmt = AudioFormat(
        "fake", frozenset({".bin"}), 0, lambda _head: True, _open, sounds=listing
    )
    first_id, second_id = "fake:container.bin::one", "fake:container.bin::two"
    first_scan = _scan(tmp_path, first_id, ("container.bin",))
    second_audio = AudioMetadata("synthetic", PCM, None)
    scan = replace(
        first_scan,
        segments=(Segment(first_id), Segment(second_id)),
        audio={first_id: second_audio, second_id: second_audio},
        dependencies={
            first_id: first_scan.dependencies[first_id],
            second_id: first_scan.dependencies[first_id],
        },
    )
    provider = SourceOriginals(scan, tmp_path, (fmt,), tmp_path / "scratch")
    with provider.shared() as shared:
        for segment_id in (first_id, second_id):
            with shared(SegmentKey("content", segment_id)) as original:
                assert b"".join(original.blocks()) == SAMPLES
    assert calls == 1
    assert releases == 1


def test_one_shot_container_does_not_repeat_fingerprint_at_close(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    container = tmp_path / "container.bin"
    container.write_bytes(SAMPLES)
    sound = Sound("one", 0, len(SAMPLES))
    fmt = AudioFormat(
        "fake",
        frozenset({".bin"}),
        0,
        lambda _head: True,
        _open,
        sounds=lambda *_args, **_kwargs: SoundListing((sound,)),
    )
    segment_id = "fake:container.bin::one"
    scan = _scan(tmp_path, segment_id, ("container.bin",))
    provider = SourceOriginals(scan, tmp_path, (fmt,), tmp_path / "scratch")
    original_fingerprint = getattr(reopen_module, "fingerprint_container")
    calls = 0

    def counting_fingerprint(*args: object, **kwargs: object) -> object:
        nonlocal calls
        calls += 1
        return original_fingerprint(*args, **kwargs)

    monkeypatch.setattr(reopen_module, "fingerprint_container", counting_fingerprint)
    with provider.open(SegmentKey("content", segment_id)) as original:
        assert b"".join(original.blocks()) == SAMPLES
    assert calls == 1


def test_session_sound_exposes_container_and_pcm_for_preparation(
    tmp_path: Path,
) -> None:
    source = tmp_path / "container.bin"
    source.write_bytes(SAMPLES)
    sound = Sound("voice", 0, len(SAMPLES))
    fmt = AudioFormat(
        "fake",
        frozenset({".bin"}),
        0,
        lambda _head: True,
        _open,
        sounds=lambda *_args, **_kwargs: SoundListing((sound,)),
    )
    segment_id = "fake:container.bin::voice"
    scan = _scan(tmp_path, segment_id, ("container.bin",))
    with SourceSession(tmp_path, None, (fmt,)) as session:
        with session.sound(scan, segment_id) as opened:
            assert opened.container is not None
            assert opened.container.read() == SAMPLES
            opened.container.seek(0)
            assert b"".join(opened.reader.blocks()) == SAMPLES
            assert opened.reader.info == PCM


def test_shared_original_catches_metadata_change_on_next_use(tmp_path: Path) -> None:
    path = tmp_path / "source.bin"
    path.write_bytes(SAMPLES)
    sound = Sound("source", 0, len(SAMPLES))
    fmt = AudioFormat(
        "fake",
        frozenset({".bin"}),
        0,
        lambda _head: True,
        _open,
        sounds=lambda *_args, **_kwargs: SoundListing((sound,)),
    )
    segment_id = "fake:source.bin::source"
    scan = _scan(tmp_path, segment_id, ("source.bin",))
    provider = SourceOriginals(scan, tmp_path, (fmt,), tmp_path / "scratch")
    with provider.shared() as shared:
        with shared(SegmentKey("content", segment_id)) as original:
            assert b"".join(original.blocks()) == SAMPLES
        path.write_bytes(b"\x05\x00" * 4)
        with pytest.raises(StalePreviewError):
            with shared(SegmentKey("content", segment_id)):
                pytest.fail("changed source was yielded")


def test_shared_original_final_check_catches_changed_unused_bytes(
    tmp_path: Path,
) -> None:
    path = tmp_path / "source.bin"
    path.write_bytes(SAMPLES + bytes(70_000))
    sound = Sound("source", 0, len(SAMPLES))
    fmt = AudioFormat(
        "fake",
        frozenset({".bin"}),
        0,
        lambda _head: True,
        _open,
        sounds=lambda *_args, **_kwargs: SoundListing((sound,)),
    )
    segment_id = "fake:source.bin::source"
    scan = _scan(tmp_path, segment_id, ("source.bin",))
    original_stat = path.stat()
    provider = SourceOriginals(scan, tmp_path, (fmt,), tmp_path / "scratch")
    with pytest.raises(StalePreviewError):
        with provider.shared() as shared:
            with shared(SegmentKey("content", segment_id)) as original:
                assert b"".join(original.blocks()) == SAMPLES
            with shared(SegmentKey("content", segment_id)) as original:
                assert b"".join(original.blocks()) == SAMPLES
            with path.open("r+b") as stream:
                stream.seek(65_000)
                stream.write(b"x")
            os.utime(path, ns=(original_stat.st_atime_ns, original_stat.st_mtime_ns))


def test_shared_original_catches_same_stat_change_to_consumed_bytes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "source.bin"
    path.write_bytes(SAMPLES + bytes(70_000))
    sound = Sound("source", 0, len(SAMPLES))
    fmt = AudioFormat(
        "fake",
        frozenset({".bin"}),
        0,
        lambda _head: True,
        _open,
        sounds=lambda *_args, **_kwargs: SoundListing((sound,)),
    )
    segment_id = "fake:source.bin::source"
    scan = _scan(tmp_path, segment_id, ("source.bin",))
    before = path.stat()
    real_stat_identity = cast(
        Callable[[os.stat_result], tuple[int, int, int, int, int]],
        getattr(reopen_module, "stat_identity"),
    )
    stable_identity = real_stat_identity(before)

    def stat_identity(info: os.stat_result) -> tuple[int, int, int, int, int]:
        if info.st_dev == before.st_dev and info.st_ino == before.st_ino:
            return stable_identity
        return real_stat_identity(info)

    monkeypatch.setattr(reopen_module, "stat_identity", stat_identity)
    provider = SourceOriginals(scan, tmp_path, (fmt,), tmp_path / "scratch")
    with pytest.raises(
        StalePreviewError, match="source fingerprint changed before shared block closed"
    ):
        with provider.shared() as shared:
            with shared(SegmentKey("content", segment_id)) as original:
                assert b"".join(original.blocks()) == SAMPLES
            with path.open("r+b") as stream:
                stream.seek(1)
                stream.write(b"x")
            os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns))
            with pytest.raises(
                StalePreviewError, match="source block changed"
            ) as block:
                with shared(SegmentKey("content", segment_id)):
                    pytest.fail("changed source was yielded")
            assert str(block.value.__cause__) == "source block changed"


def test_shared_originals_release_compressed_bif_listings_at_block_end(
    tmp_path: Path,
) -> None:
    import io
    import wave

    stream = io.BytesIO()
    with wave.open(stream, "wb") as output:
        output.setnchannels(1)
        output.setsampwidth(2)
        output.setframerate(8000)
        output.writeframes(bytes(40))
    wav = stream.getvalue()
    first = tmp_path / "one.bif"
    second = tmp_path / "two.bif"
    first.write_bytes(build_compressed_bif([(1, wav, 99), (2, wav, 99)]))
    second.write_bytes(build_compressed_bif([(3, wav, 99)]))
    base_fmt = bif_format(audio_formats())
    base_listing = base_fmt.sounds
    assert base_listing is not None
    events: list[tuple[str, str]] = []
    listing_count = 0

    def listing(stream: BinaryIO, size: int, **kwargs: object) -> SoundListing:
        nonlocal listing_count
        result = base_listing(stream, size, **kwargs)
        listing_count += 1
        archive = ("one", "two", "one")[listing_count - 1]
        events.append(("listed", archive))
        original_release = result.release
        if original_release is None:
            return result

        def release() -> None:
            events.append(("released", archive))
            original_release()

        return replace(result, release=release)

    fmt = replace(base_fmt, sounds=listing)
    ids = ("bif:one.bif::1", "bif:one.bif::2", "bif:two.bif::3")
    assets = ("one.bif", "two.bif")
    scan = ScanResult(
        "content",
        "source",
        tuple(Segment(item) for item in ids),
        {
            item: AudioMetadata("synthetic", PCMFormat(8000, 1, "s16", 20), None)
            for item in ids
        },
        {
            item: frozenset(
                SourceAssetId(asset)
                for asset in assets
                if item.split("::")[0].endswith(asset)
            )
            for item in ids
        },
        {SourceAssetId(asset): fingerprint_file(tmp_path / asset) for asset in assets},
        {},
        {},
    )
    provider = SourceOriginals(scan, tmp_path, (fmt,), tmp_path / "scratch")
    use_order = (ids[0], ids[1], ids[2], ids[0])
    with provider.shared() as shared:
        for segment_id in use_order:
            with shared(SegmentKey("content", segment_id)) as original:
                assert b"".join(original.blocks()) == bytes(40)
        assert events.count(("listed", "one")) == 2
        assert events.count(("listed", "two")) == 1
        assert events.index(("released", "one")) < events.index(("listed", "two"))
        assert events.index(("listed", "two")) < events.index(("listed", "one"), 1)
    assert events.count(("released", "one")) == 2
    assert events.count(("released", "two")) == 1
    assert events.count(("listed", "one")) == events.count(("released", "one"))

    listing_count = 0
    events.clear()
    with pytest.raises(RuntimeError, match="synthetic failure"):
        with provider.shared() as shared:
            with shared(SegmentKey("content", ids[0])):
                raise RuntimeError("synthetic failure")
    assert events == [("listed", "one"), ("released", "one")]
