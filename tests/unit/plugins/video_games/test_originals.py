from __future__ import annotations

from collections.abc import Callable, Iterator
from pathlib import Path
from typing import BinaryIO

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
from muteinous.plugins.video_games.originals import SourceOriginals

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
    with provider.open(SegmentKey("content", segment_id)) as original:
        assert b"".join(original.blocks()) == SAMPLES
        assert original.fingerprints == scan.fingerprints

    volume.write_bytes(b"\x05\x00" * 4)
    with pytest.raises(StalePreviewError):
        with provider.open(SegmentKey("content", segment_id)):
            pytest.fail("changed volume was yielded")
    assert not tuple((tmp_path / "scratch").iterdir())
