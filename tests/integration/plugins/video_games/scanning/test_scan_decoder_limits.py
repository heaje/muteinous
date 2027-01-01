import sys
from pathlib import Path

from muteinous.core.scan import ScanFailureKind, ScanResult
from muteinous.infrastructure.jobs.queue import JobQueue
from muteinous.infrastructure.storage.scan_persistence import ProvisionalNamespace
from muteinous.infrastructure.tools.vgmstream import DecodeLimits, VgmstreamDecoder
from muteinous.models.source import SourceAssetId
from muteinous.plugins.video_games.formats.audio.supported import audio_formats
from muteinous.plugins.video_games.scanning.job import submit_scan, validate_scan_plan
from tests.support.audio_banks import fmod_container, fsb5
from tests.support.wwise import build_wem


def _decoder(tmp_path: Path, failing: bool) -> VgmstreamDecoder:
    if failing:
        script = tmp_path / "scan_decoder.py"
        script.write_text("raise SystemExit(4)\n", encoding="utf-8")
    else:
        script = Path(__file__).parents[4] / "support" / "vgmstream_stand_in.py"
    # Fakes need only the standard library; avoid Windows' venv launcher process.
    interpreter = getattr(sys, "_base_executable", sys.executable)
    return VgmstreamDecoder(
        (interpreter, "-I", str(script)),
        limits=DecodeLimits(max_output_bytes=44) if not failing else DecodeLimits(),
    )


def test_scan_reports_decoder_failures_as_unsupported(
    tmp_path: Path,
) -> None:
    root = tmp_path / "install"
    root.mkdir()
    (root / "voice.wem").write_bytes(build_wem())
    (root / "truncated.wem").write_bytes(build_wem()[:-1])
    (root / "music.bank").write_bytes(fmod_container([fsb5()]))

    def verified(_provider: object, _source: object, _root: object) -> None:
        return None

    queue = JobQueue(lambda plan: validate_scan_plan(plan, verified))
    try:
        namespace = ProvisionalNamespace("video-games", "known-originals")
        failed_job = submit_scan(
            queue,
            namespace=namespace,
            root=root,
            check_original=verified,
            formats=audio_formats(lambda: _decoder(tmp_path, True)),
        )
        assert queue.drain(10)
        failed = queue.snapshot(failed_job).result
        assert isinstance(failed, ScanResult)
        assert "voice.wem" in failed.failures
        assert any(key.startswith("music.bank") for key in failed.failures)
        assert (
            failed.failures[SourceAssetId("voice.wem")].kind
            == ScanFailureKind.UNSUPPORTED
        )
        assert (
            failed.failures[SourceAssetId("truncated.wem")].kind
            == ScanFailureKind.MALFORMED
        )

        limited_job = submit_scan(
            queue,
            namespace=namespace,
            root=root,
            check_original=verified,
            formats=audio_formats(lambda: _decoder(tmp_path, False)),
            previous=failed,
        )
        assert queue.drain(10)
        limited = queue.snapshot(limited_job).result
        assert isinstance(limited, ScanResult)
        assert "voice.wem" in limited.failures
        assert any(key.startswith("music.bank") for key in limited.failures)
        assert (
            limited.failures[SourceAssetId("voice.wem")].kind
            == ScanFailureKind.UNSUPPORTED
        )
        assert (
            "44 bytes output limit"
            in limited.failures[SourceAssetId("voice.wem")].detail
        )
        assert (
            limited.failures[SourceAssetId("truncated.wem")].kind
            == ScanFailureKind.MALFORMED
        )
    finally:
        queue.close()
