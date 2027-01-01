import io
from collections.abc import Callable
from pathlib import Path

from muteinous.core.scan import ScanResult
from muteinous.core.speech.analysis import SpeechAssessmentKind
from muteinous.core.speech.results import SpeechScanResult
from muteinous.infrastructure.inference.pipeline import SpeechPlan
from muteinous.infrastructure.persistence.performance_settings import (
    PerformanceSettings,
    RecommendedSettings,
)
from muteinous.infrastructure.storage.scan_persistence import ProvisionalNamespace
from muteinous.models.source import SourceAssetId
from muteinous.plugins.video_games.formats.audio.base import AudioFormat
from muteinous.plugins.video_games.formats.audio.supported import audio_formats
from muteinous.plugins.video_games.scanning.job import submit_scan
from muteinous.plugins.video_games.scanning.speech import submit_speech_analysis
from tests.support.scanning import make_queue, originals
from tests.support.speech import FakeAligner, FakeRecognizer, speech_pipeline
from tests.support.upk import (
    audio_less_wave,
    build_standin_isact_blob,
    build_upk,
    build_upk_exports,
    make_upk_format,
    synthetic_ogg,
    wave_with_isact,
    wwise_export,
)
from tests.support.wwise import stand_in_provider


def _scan(
    root: Path,
    *,
    formats: tuple[AudioFormat, ...] | None = None,
    previous: ScanResult | None = None,
    on_read: Callable[[str, object], None] | None = None,
    namespace: ProvisionalNamespace | None = None,
) -> ScanResult:
    if namespace is None:
        namespace = ProvisionalNamespace("video-games", "known-originals")
    with make_queue() as queue:
        job = submit_scan(
            queue,
            namespace=namespace,
            root=root,
            check_original=originals,
            formats=formats or audio_formats(),
            previous=previous,
            on_read=on_read,
        )
        assert queue.drain(10)
        result = queue.snapshot(job).result
    assert isinstance(result, ScanResult)
    return result


def _write_pointer(root: Path, size: int, offset: int) -> None:
    (root / "pointer.upk").write_bytes(
        build_upk(
            synthetic_ogg(12000),
            include_sound=True,
            inline_name="Own",
            external_sounds=1,
            external_name="Wave",
            external_size=size,
            external_offset=offset,
            outer_chain=("Owner",),
        )
    )


def _write_target(path: Path, audio: bytes) -> tuple[int, int]:
    data = build_upk(audio)
    path.write_bytes(data)
    sound_format = make_upk_format()
    assert sound_format.sounds is not None
    listing = sound_format.sounds(io.BytesIO(data), len(data))
    sound = listing.sounds[0]
    assert sound.data_location is not None
    return sound.data_location


def test_cross_reference_named_package_and_variant_are_satisfied(
    tmp_path: Path,
) -> None:
    for target_name in ("Owner.upk", "Owner_xxx.upk"):
        root = tmp_path / target_name.replace(".", "_")
        root.mkdir()
        location = _write_target(root / target_name, synthetic_ogg(12000))
        _write_pointer(root, *location)
        result = _scan(root)
        assert result.complete
        assert not result.failures


def test_cross_reference_mismatch_missing_and_unreadable_targets_are_reported(
    tmp_path: Path,
) -> None:
    for case in ("mismatch", "absent", "unreadable"):
        root = tmp_path / case
        root.mkdir()
        if case == "mismatch":
            size, offset = _write_target(root / "Owner.upk", synthetic_ogg(12000))
            _write_pointer(root, size + 1, offset)
        elif case == "unreadable":
            (root / "Owner.upk").write_bytes(b"not a package")
            _write_pointer(root, 20, 30)
        else:
            _write_pointer(root, 20, 30)
        result = _scan(root)
        failure = result.failures[SourceAssetId("pointer.upk::")]
        assert failure.detail.startswith("1 sounds")


def test_same_named_packages_require_every_file_and_rescan_reuses_audio(
    tmp_path: Path,
) -> None:
    root = tmp_path / "duplicates"
    (root / "a").mkdir(parents=True)
    (root / "b").mkdir()
    location = _write_target(root / "a" / "Owner.upk", synthetic_ogg(12000))
    (root / "b" / "Owner.upk").write_bytes(build_upk(include_sound=False))
    _write_pointer(root, *location)
    namespace = ProvisionalNamespace("video-games", "known-originals")
    reads: list[tuple[str, object]] = []
    first = _scan(
        root,
        namespace=namespace,
        on_read=lambda fmt, asset: reads.append((fmt, asset)),
    )
    assert SourceAssetId("pointer.upk::") in first.failures
    reads.clear()
    second = _scan(
        root,
        previous=first,
        namespace=namespace,
        on_read=lambda fmt, asset: reads.append((fmt, asset)),
    )
    assert SourceAssetId("pointer.upk::") in second.failures
    assert not any(fmt == "upk" for fmt, _asset in reads)
    (root / "a" / "Owner.upk").unlink()
    third = _scan(root, previous=second, namespace=namespace)
    assert SourceAssetId("pointer.upk::") in third.failures


def test_rescan_reports_reference_after_target_is_removed(tmp_path: Path) -> None:
    root = tmp_path / "removed"
    root.mkdir()
    location = _write_target(root / "Owner.upk", synthetic_ogg(12000))
    _write_pointer(root, *location)
    namespace = ProvisionalNamespace("video-games", "known-originals")
    first = _scan(root, namespace=namespace)
    assert first.complete, first.failures
    assert SourceAssetId("pointer.upk::") not in first.failures
    (root / "Owner.upk").unlink()
    second = _scan(root, previous=first, namespace=namespace)
    assert SourceAssetId("pointer.upk::") in second.failures


def test_upk_package_sound_is_scanned(tmp_path: Path) -> None:
    root = tmp_path / "install"
    root.mkdir()
    (root / "sounds.upk").write_bytes(build_upk(synthetic_ogg(), compression="zlib"))
    namespace = ProvisionalNamespace("video-games", "known-originals")
    formats = audio_formats()
    pipeline = speech_pipeline(FakeRecognizer(), FakeAligner())
    with make_queue() as queue:
        job = submit_scan(
            queue,
            namespace=namespace,
            root=root,
            check_original=originals,
            formats=formats,
        )
        assert queue.drain(10)
        result = queue.snapshot(job).result
        assert isinstance(result, ScanResult)
        rescan_job = submit_scan(
            queue,
            namespace=namespace,
            root=root,
            check_original=originals,
            formats=formats,
            previous=result,
        )
        assert queue.drain(10)
        rescan = queue.snapshot(rescan_job).result
        speech_job = submit_speech_analysis(
            queue,
            namespace=namespace,
            scan=result,
            root=root,
            check_original=originals,
            plan=SpeechPlan(engine="parakeet", models=(), signature=pipeline.signature),
            performance=PerformanceSettings(RecommendedSettings(1, 2, 1)),
            pipeline_factory=lambda _plan: pipeline,
            formats=formats,
        )
        assert queue.drain(10)
        speech = queue.snapshot(speech_job).result
    assert isinstance(result, ScanResult)
    assert isinstance(rescan, ScanResult)
    assert len(result.segments) == 1
    assert {segment.id for segment in result.segments} == {
        segment.id for segment in rescan.segments
    }
    assert isinstance(speech, SpeechScanResult)
    assert all(
        assessment.kind == SpeechAssessmentKind.SPEECH_RECOGNIZED
        for assessment in speech.assessments.values()
    )


def test_embedded_bank_reference_scans_rescans_and_reopens(
    tmp_path: Path,
) -> None:
    for case in ("nested-export-path", "package-stem-path"):
        root = tmp_path / case
        root.mkdir()
        bank_exports: tuple[tuple[str, str, int, tuple[int, ...], bytes], ...]
        if case == "nested-export-path":
            bank_exports = (
                ("GenericOuter", "Pkg", 0, (), b""),
                ("GenericOuter", "Group", 1, (), b""),
                ("WwiseBank", "Bank", 2, (), wwise_export()[4]),
            )
            bank_path = root / "banks.upk"
        else:
            bank_exports = (
                ("GenericOuter", "Group", 0, (), b""),
                ("WwiseBank", "Bank", 1, (), wwise_export()[4]),
            )
            bank_path = root / "Pkg.upk"
        bank_path.write_bytes(build_upk_exports(bank_exports))
        reference = build_upk_exports(
            (audio_less_wave(objects=(-4,)),),
            imports=(("Pkg", 0), ("Group", -2), ("Bank", -3)),
        )
        (root / "reference.upk").write_bytes(reference)

        namespace = ProvisionalNamespace("video-games", "known-originals")
        formats = audio_formats(stand_in_provider())
        first = _scan(root, formats=formats, namespace=namespace)
        assert first.complete, first.failures
        expected_path = (
            "Pkg.Group.Bank" if case == "nested-export-path" else "Group.Bank"
        )
        assert {segment.id for segment in first.segments} == {
            f"upk:{bank_path.name}::{expected_path}::7"
        }
        rescan = _scan(root, formats=formats, previous=first, namespace=namespace)
        assert {segment.id for segment in rescan.segments} == {
            segment.id for segment in first.segments
        }

        pipeline = speech_pipeline(FakeRecognizer(), FakeAligner())
        with make_queue() as queue:
            job = submit_speech_analysis(
                queue,
                namespace=namespace,
                scan=first,
                root=root,
                check_original=originals,
                plan=SpeechPlan(
                    engine="parakeet", models=(), signature=pipeline.signature
                ),
                performance=PerformanceSettings(RecommendedSettings(1, 2, 1)),
                pipeline_factory=lambda _plan: pipeline,
                formats=formats,
            )
            assert queue.drain(10)
            speech = queue.snapshot(job).result
        assert isinstance(speech, SpeechScanResult)
        assert all(
            assessment.kind == SpeechAssessmentKind.SPEECH_RECOGNIZED
            for assessment in speech.assessments.values()
        )

        missing = tmp_path / f"{case}-missing"
        missing.mkdir()
        (missing / "reference.upk").write_bytes(reference)
        absent = _scan(missing)
        failure = absent.failures[SourceAssetId("reference.upk::")]
        assert "audio data in another file" in failure.detail


def test_inline_isact_bank_scans_rescans_and_reopens(tmp_path: Path) -> None:
    root = tmp_path / "isact"
    root.mkdir()
    (root / "embedded.upk").write_bytes(
        build_upk_exports((wave_with_isact(build_standin_isact_blob()),))
    )
    namespace = ProvisionalNamespace("video-games", "known-originals")
    formats = audio_formats(stand_in_provider())
    first = _scan(root, formats=formats, namespace=namespace)
    assert first.complete, first.failures
    assert {segment.id for segment in first.segments} == {"upk:embedded.upk::Wave::0/1"}

    rescan = _scan(root, formats=formats, previous=first, namespace=namespace)
    assert {segment.id for segment in rescan.segments} == {
        segment.id for segment in first.segments
    }

    pipeline = speech_pipeline(FakeRecognizer(), FakeAligner())
    with make_queue() as queue:
        job = submit_speech_analysis(
            queue,
            namespace=namespace,
            scan=first,
            root=root,
            check_original=originals,
            plan=SpeechPlan(engine="parakeet", models=(), signature=pipeline.signature),
            performance=PerformanceSettings(RecommendedSettings(1, 2, 1)),
            pipeline_factory=lambda _plan: pipeline,
            formats=formats,
        )
        assert queue.drain(10)
        speech = queue.snapshot(job).result
    assert isinstance(speech, SpeechScanResult)
    assert all(
        assessment.kind == SpeechAssessmentKind.SPEECH_RECOGNIZED
        for assessment in speech.assessments.values()
    )
