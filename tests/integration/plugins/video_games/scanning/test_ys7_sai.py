from __future__ import annotations

from pathlib import Path

from muteinous.core.scan import ScanResult
from muteinous.infrastructure.storage._filesystem import canonical_json
from muteinous.infrastructure.storage.scan_payloads import decode_scan, scan_value
from muteinous.infrastructure.storage.scan_persistence import ProvisionalNamespace
from muteinous.models.source import SourceAssetId
from muteinous.plugins.video_games.formats.audio.supported import audio_formats
from muteinous.plugins.video_games.scanning.job import submit_scan
from tests.support.scanning import make_queue, originals


def _table(version: int = 1, header_size: int = 36, count: int = 0) -> bytes:
    record_size = 1024 if version == 1 else 1216
    return (
        b"YS7_SAI\0"
        + version.to_bytes(4, "big")
        + bytes(header_size - 12 + count * record_size)
    )


def test_ys7_sai_tables_are_skipped_and_persisted(tmp_path: Path) -> None:
    root = tmp_path / "install"
    root.mkdir()
    (root / "fitting.sab").write_bytes(_table(5, 72, 1))
    misfit = _table(1, 40, 2)[:-1]
    (root / "misfit.sab").write_bytes(misfit)
    namespace = ProvisionalNamespace("video-games", "known-originals")
    with make_queue() as queue:
        job = submit_scan(
            queue,
            namespace=namespace,
            root=root,
            check_original=originals,
            formats=audio_formats(),
        )
        assert queue.drain(10)
        scan = queue.snapshot(job).result
        assert isinstance(scan, ScanResult)
        fitting_id = SourceAssetId("fitting.sab")
        misfit_id = SourceAssetId("misfit.sab")
        assert scan.skipped[fitting_id] == "YS7_SAI table, not a SEAD bank"
        assert fitting_id not in scan.failures
        assert misfit_id in scan.failures
        restored = decode_scan(canonical_json(scan_value(scan)))
        assert restored.skipped[fitting_id] == "YS7_SAI table, not a SEAD bank"

        (root / "misfit.sab").unlink()
        next_job = submit_scan(
            queue,
            namespace=namespace,
            root=root,
            check_original=originals,
            formats=audio_formats(),
            previous=restored,
        )
        assert queue.drain(10)
        only_skips = queue.snapshot(next_job).result
        assert isinstance(only_skips, ScanResult)
        assert only_skips.complete
        assert only_skips.skipped[fitting_id] == "YS7_SAI table, not a SEAD bank"
