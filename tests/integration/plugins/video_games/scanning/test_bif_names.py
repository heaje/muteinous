from pathlib import Path

from muteinous.core.scan import ScanFailureKind, ScanResult
from muteinous.infrastructure.storage.scan_persistence import ProvisionalNamespace
from muteinous.plugins.video_games.formats.audio.supported import audio_formats
from muteinous.plugins.video_games.scanning.job import submit_scan
from tests.support.bif import build_bif, build_block_compressed_bif
from tests.support.key import build_key
from tests.support.scanning import make_queue, originals, write_wav


def _scan(
    root: Path,
    previous: ScanResult | None = None,
    namespace: ProvisionalNamespace | None = None,
) -> ScanResult:
    with make_queue() as queue:
        job = submit_scan(
            queue,
            namespace=namespace
            or ProvisionalNamespace("video-games", "known-originals"),
            root=root,
            check_original=originals,
            formats=audio_formats(),
            previous=previous,
        )
        assert queue.drain(10)
        result = queue.snapshot(job).result
    assert isinstance(result, ScanResult), queue.snapshot(job).detail
    return result


def test_names_match_exact_and_suffix_paths_and_require_matching_types(
    tmp_path: Path,
) -> None:
    root = tmp_path / "install"
    (root / "localized" / "data").mkdir(parents=True)
    wav = write_wav(tmp_path / "sound.wav", data=b"\0\0" * 3000)
    archive = build_bif([(23, wav, 99), (24, wav, 99)])
    (root / "data").mkdir()
    (root / "data" / "voices.bif").write_bytes(archive)
    (root / "localized" / "data" / "voices.bif").write_bytes(archive)
    (root / "wrong-type.bif").write_bytes(build_bif([(5, wav, 99)]))
    (root / "unlisted.bif").write_bytes(archive)
    (root / "library.key").write_bytes(
        build_key(
            [b"data/voices.bif", b"wrong-type.bif"],
            [(0, 23, 99, b"VOICE"), (1, 5, 7, b"WRONG")],
        )
    )
    (root / "another.key").write_bytes(
        build_key([b"data/voices.bif"], [(0, 24, 99, b"OTHER")])
    )
    (root / "unrelated.key").write_bytes(b"not a KEY V1 file")
    (root / "directory.key").mkdir()
    (root / "damaged.key").write_bytes(b"KEY V1  " + b"\0" * 8)

    result = _scan(root)
    expected = {
        "bif:data/voices.bif::23": "VOICE",
        "bif:data/voices.bif::24": "OTHER",
        "bif:localized/data/voices.bif::23": "VOICE",
        "bif:localized/data/voices.bif::24": "OTHER",
    }
    assert result.resource_names == expected
    assert {segment.id for segment in result.segments} >= expected.keys()
    assert (
        next(
            failure
            for asset, failure in result.failures.items()
            if str(asset) == "damaged.key"
        ).kind
        == ScanFailureKind.MALFORMED
    )
    assert all(str(key) != "unrelated.key" for key in result.failures)


def test_rescan_recomputes_names_without_changing_segment_identity(
    tmp_path: Path,
) -> None:
    root = tmp_path / "install"
    root.mkdir()
    wav = write_wav(tmp_path / "sound.wav", data=b"\0\0" * 3000)
    (root / "voices.bif").write_bytes(build_bif([(23, wav, 99)]))
    key = root / "library.key"
    key.write_bytes(build_key([b"voices.bif"], [(0, 23, 99, b"FIRST")]))
    namespace = ProvisionalNamespace("video-games", "known-originals")
    previous = _scan(root, namespace=namespace)
    key.write_bytes(build_key([b"voices.bif"], [(0, 23, 99, b"SECOND")]))

    current = _scan(root, previous, namespace)
    assert [segment.id for segment in current.segments] == [
        segment.id for segment in previous.segments
    ]
    assert current.resource_names == {"bif:voices.bif::23": "SECOND"}


def test_compressed_cbf_matches_bif_name_from_key(tmp_path: Path) -> None:
    root = tmp_path / "install"
    root.mkdir()
    wav = write_wav(tmp_path / "sound.wav", data=b"\0\0" * 3000)
    (root / "voices.cbf").write_bytes(build_block_compressed_bif([(23, wav, 99)]))
    (root / "library.key").write_bytes(
        build_key([b"voices.bif"], [(0, 23, 99, b"VOICE")])
    )
    result = _scan(root)
    assert result.resource_names == {"bif:voices.cbf::23": "VOICE"}
