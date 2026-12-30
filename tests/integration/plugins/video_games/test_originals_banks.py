from __future__ import annotations

import zipfile
from pathlib import Path

import pytest

from muteinous.core.preview import StalePreviewError
from muteinous.core.scan import ScanResult
from muteinous.infrastructure.storage.scan_persistence import ProvisionalNamespace
from muteinous.models.segment import SegmentKey
from muteinous.plugins.video_games.formats.audio.base import AudioFormat
from muteinous.plugins.video_games.formats.audio.fsb import fmod_format
from muteinous.plugins.video_games.formats.audio.supported import audio_formats
from muteinous.plugins.video_games.originals import SourceOriginals
from muteinous.plugins.video_games.scanning.job import submit_scan
from tests.integration.plugins.video_games.scanning.test_unity import (
    _lookup_bundle,
    _source,
)
from tests.support.audio_banks import fmod_container, fsb5, marker
from tests.support.scanning import make_queue, originals, write_wav
from tests.support.wwise import stand_in_provider


def _scan(root: Path, formats: tuple[AudioFormat, ...]) -> ScanResult:
    with make_queue() as queue:
        job = submit_scan(
            queue,
            namespace=ProvisionalNamespace("video-games", "known-originals"),
            root=root,
            check_original=originals,
            formats=formats,
        )
        assert queue.drain(30)
        result = queue.snapshot(job).result
    assert isinstance(result, ScanResult)
    return result


def _check_provider(scan: ScanResult, root: Path, scratch: Path) -> None:
    provider = SourceOriginals(scan, root, audio_formats(stand_in_provider()), scratch)
    for segment in scan.segments:
        with provider.open(SegmentKey(scan.content_id, segment.id)) as original:
            info = scan.audio[segment.id].pcm
            assert original.info == info
            assert len(b"".join(original.blocks())) == info.frames * info.frame_bytes
            assert original.fingerprints == {
                asset: scan.fingerprints[asset]
                for asset in scan.dependencies[segment.id]
            }
        assert not tuple(scratch.iterdir())


def test_originals_reads_staged_fmod_bank_from_real_scan(tmp_path: Path) -> None:
    root = tmp_path / "install"
    root.mkdir()
    bank = fmod_container([fsb5(marker(["01000200", "03000400"]), count=2)])
    (root / "voice.bank").write_bytes(bank)
    scan = _scan(root, (fmod_format(stand_in_provider()),))

    _check_provider(scan, root, tmp_path / "scratch")


def test_originals_reads_unity_bank_embedded_in_zip(tmp_path: Path) -> None:
    root = tmp_path / "install"
    root.mkdir()
    with zipfile.ZipFile(root / "voices.zip", "w") as archive:
        archive.writestr("extensionless", _source())
    scan = _scan(root, audio_formats(stand_in_provider()))

    _check_provider(scan, root, tmp_path / "scratch")


def test_originals_prefers_shortened_staged_embedded_key(tmp_path: Path) -> None:
    root = tmp_path / "install"
    root.mkdir()
    with zipfile.ZipFile(root / "voices.zip", "w") as archive:
        archive.writestr("extensionless", _lookup_bundle())
    scan = _scan(root, audio_formats(stand_in_provider()))
    short_id = "zip:voices.zip::extensionless::x/5/1"
    long_id = "zip:voices.zip::extensionless::x/5/1/1"

    assert scan.audio[short_id].pcm.frames < scan.audio[long_id].pcm.frames
    _check_provider(scan, root, tmp_path / "scratch")


def test_originals_reads_wav_embedded_in_zip_and_preserves_samples(
    tmp_path: Path,
) -> None:
    root = tmp_path / "install"
    root.mkdir()
    samples = bytes([9, 28, 51, 78, 111, 153, 196, 231])
    wav = tmp_path / "voice.wav"
    write_wav(wav, tag=1, data=samples)
    with zipfile.ZipFile(root / "voices.zip", "w") as archive:
        archive.write(wav, "voice.wav")
    scan = _scan(root, audio_formats(stand_in_provider()))

    segment = next(item for item in scan.segments if item.id.endswith("voice.wav"))
    provider = SourceOriginals(
        scan, root, audio_formats(stand_in_provider()), tmp_path / "scratch"
    )
    with provider.open(SegmentKey(scan.content_id, segment.id)) as original:
        assert original.info == scan.audio[segment.id].pcm
        assert b"".join(original.blocks()) == samples
        assert original.fingerprints == {
            asset: scan.fingerprints[asset] for asset in scan.dependencies[segment.id]
        }
    assert not tuple((tmp_path / "scratch").iterdir())


def test_originals_rejects_changed_archive_and_cleans_scratch(
    tmp_path: Path,
) -> None:
    root = tmp_path / "install"
    root.mkdir()
    archive_path = root / "voices.zip"
    with zipfile.ZipFile(archive_path, "w") as archive:
        archive.writestr("extensionless", _source())
    formats = audio_formats(stand_in_provider())
    scan = _scan(root, formats)
    archive_path.write_bytes(b"changed archive")
    provider = SourceOriginals(scan, root, formats, tmp_path / "scratch")
    segment = scan.segments[0]

    with pytest.raises(StalePreviewError):
        with provider.open(SegmentKey(scan.content_id, segment.id)):
            pytest.fail("changed source was yielded")
    assert not tuple((tmp_path / "scratch").iterdir())
