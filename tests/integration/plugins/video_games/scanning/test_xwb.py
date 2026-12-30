"""End-to-end scan coverage for synthetic XACT wave banks."""

import zipfile
from pathlib import Path
from typing import cast

from muteinous.core.scan import ScanFailureKind, ScanResult
from muteinous.infrastructure.storage.scan_persistence import ProvisionalNamespace
from muteinous.models.source import SourceAssetId
from muteinous.plugins.video_games.scanning.job import submit_scan
from tests.support.scanning import make_queue, originals
from tests.support.xwb import make_xwb


def test_loose_and_zip_xwb_scan_and_unsupported_entry(tmp_path: Path) -> None:
    root = tmp_path / "install"
    root.mkdir()
    bank = make_xwb(b"\x01\x00\x02\x00")
    (root / "voice.xwb").write_bytes(bank)
    with zipfile.ZipFile(root / "voices.zip", "w") as archive:
        archive.writestr("nested.xwb", bank)
    (root / "unsupported.xwb").write_bytes(make_xwb(b"\x00\x00", codec_tag=1))
    with make_queue() as queue:
        job = submit_scan(
            queue,
            namespace=ProvisionalNamespace("video-games", "known-originals"),
            root=root,
            check_original=originals,
        )
        assert queue.drain(5)
        scan = queue.snapshot(job).result
    scan = cast(ScanResult, scan)
    assert {segment.id for segment in scan.segments} == {
        "xwb:voice.xwb::0",
        "zip:voices.zip::nested.xwb::0",
    }
    failure = scan.failures[SourceAssetId("unsupported.xwb::0")]
    assert failure.kind == ScanFailureKind.UNSUPPORTED
