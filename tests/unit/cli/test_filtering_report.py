from collections.abc import Iterator, Mapping
from contextlib import AbstractContextManager, contextmanager
from dataclasses import replace
from pathlib import Path

import pytest

from muteinous.cli.filtering_report import (
    check_preview_folder,
    report_filtering,
    write_previews,
)
from muteinous.core.audio.pcm import PCMFormat
from muteinous.core.audio.wav import WaveStorage
from muteinous.core.filtering.coverage import filtering_coverage
from muteinous.core.filtering.effective import resolve
from muteinous.core.filtering.judgment import (
    ClassifiedOccurrence,
    Unconditional,
    Unresolved,
    speech_segment,
)
from muteinous.core.filtering.matching import Matcher
from muteinous.core.filtering.settings import GlobalSettings
from muteinous.core.filtering.word_catalog import load_word_catalog
from muteinous.core.preview import OpenOriginal, PreviewService
from muteinous.core.speech.results import SpeechScanResult
from muteinous.models.segment import SegmentKey
from muteinous.models.source import SourceAssetId, SourceFingerprint
from muteinous.workflow.service import Review
from tests.unit.core.test_preview import _setup


class _Original:
    def __init__(
        self, pcm: PCMFormat, dependencies: Mapping[SourceAssetId, SourceFingerprint]
    ):
        self.info = pcm
        self.fingerprints = dependencies
        self._bytes = b"\x10\x00" * pcm.frames

    def blocks(self) -> Iterator[bytes]:
        yield self._bytes

    def read_frames(self, start: int, count: int) -> bytes:
        return self._bytes[
            start * self.info.frame_bytes : (start + count) * self.info.frame_bytes
        ]


def _provider(service: PreviewService) -> AbstractContextManager[OpenOriginal]:
    @contextmanager
    def open_original(key: SegmentKey) -> Iterator[_Original]:
        assets = service.scan.dependencies[key.segment_id]
        yield _Original(
            service.scan.audio[key.segment_id].pcm,
            {asset: service.scan.fingerprints[asset] for asset in assets},
        )

    @contextmanager
    def shared() -> Iterator[OpenOriginal]:
        yield open_original

    return shared()


def _review(
    service: PreviewService,
    speech: SpeechScanResult | None,
    matcher: Matcher,
    classified: tuple[ClassifiedOccurrence, ...] | None,
    excluded_by_language: int,
) -> Review:
    coverage = filtering_coverage(
        service.scan,
        config=matcher.config,
        language=service.language,
        speech=speech,
        model=classified,
        effective=classified,
        audio_plans=(
            (
                line.audio
                for segment in service.scan.segments
                if (line := service.line(segment.id)).audio is not None
                and line.speech is not None
            )
            if classified is not None
            else ()
        ),
    )
    return Review(
        content_id=service.scan.content_id,
        scan=service.scan,
        speech=speech,
        language=service.language,
        matcher=matcher,
        evaluation=None,
        application=None,
        classified=classified,
        model_classified=classified,
        excluded_by_language=excluded_by_language,
        preview=service,
        coverage=coverage,
        edit_report=None,
        choices_readable=True,
        judge_available=True,
        filtering_failure=None,
        saved=(),
        problems=(),
    )


def test_preview_folder_refuses_equal_or_nested_destination(tmp_path: Path) -> None:
    source = tmp_path / "source"
    source.mkdir()
    nested = source / "previews"

    assert check_preview_folder(source, source) is not None
    assert check_preview_folder(nested, source) is not None
    assert not nested.exists()


def test_preview_folder_allows_external_folder_and_refuses_file(tmp_path: Path) -> None:
    source = tmp_path / "source"
    source.mkdir()
    outside = tmp_path / "preview"
    file = tmp_path / "file"
    file.write_text("marker")

    assert check_preview_folder(outside, source) is None
    assert not outside.exists()
    assert check_preview_folder(file, source) is not None


def test_suggested_preview_has_original_and_censored_audio(tmp_path: Path) -> None:
    service, _, _, _, _ = _setup()
    assert write_previews(service, _provider(service), tmp_path / "previews")
    original_path = tmp_path / "previews" / "preview-01-original.wav"
    censored_path = tmp_path / "previews" / "preview-01-censored.wav"
    storage = WaveStorage()
    with (
        storage.open(original_path) as original,
        storage.open(censored_path) as censored,
    ):
        before = original.read_frames(100, 20)
        after = censored.read_frames(100, 20)
        silenced = censored.read_frames(1050, 20)
    assert after == before
    assert silenced == bytes(len(silenced))


def test_unaligned_and_unresolved_lines_get_original_only(tmp_path: Path) -> None:
    base, speech, result, matcher, _ = _setup()
    result = result.__class__(
        result.segment_key,
        result.transcript,
        (result.words[0].__class__("damn", None, None),),
        2.0,
    )
    occurrence = speech_segment(matcher, result).occurrences[0]
    unaligned = PreviewService(
        base.scan,
        base.language,
        matcher,
        speech=replace(speech, analyses={"line": result}),
        classified=(ClassifiedOccurrence(occurrence, Unconditional(), None),),
    )
    assert write_previews(unaligned, _provider(unaligned), tmp_path / "unaligned")
    files = tuple((tmp_path / "unaligned").iterdir())
    assert len(files) == 1 and files[0].name.endswith("-original.wav")

    unresolved = PreviewService(
        base.scan,
        base.language,
        matcher,
        speech=speech,
        classified=(ClassifiedOccurrence(occurrence, Unresolved("unknown"), None),),
    )
    assert write_previews(unresolved, _provider(unresolved), tmp_path / "unresolved")
    files = tuple((tmp_path / "unresolved").iterdir())
    assert len(files) == 1 and files[0].name.endswith("-original.wav")


def test_failing_provider_leaves_no_partial_files(tmp_path: Path) -> None:
    service, _, _, _, _ = _setup()

    @contextmanager
    def broken() -> Iterator[OpenOriginal]:
        @contextmanager
        def open_broken(_key: SegmentKey) -> Iterator[_Original]:
            raise RuntimeError("source failed")
            yield

        yield open_broken

    destination = tmp_path / "broken"
    assert not write_previews(service, broken(), destination)
    assert not tuple(destination.iterdir())


def test_final_source_failure_removes_all_previews_from_this_block(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    service, _, _, _, _ = _setup()
    destination = tmp_path / "previews"

    @contextmanager
    def stale_after_block() -> Iterator[OpenOriginal]:
        with _provider(service) as provider:
            yield provider
        raise ValueError("final source check failed")

    assert not write_previews(service, stale_after_block(), destination)
    assert not tuple(destination.iterdir())
    message = capsys.readouterr().out
    assert "source changed or could not be verified" in message
    assert "all previews from this run were removed" in message


def test_interrupted_preview_block_removes_files_and_reraises(
    tmp_path: Path,
) -> None:
    service, _, _, _, _ = _setup()
    destination = tmp_path / "interrupted"

    @contextmanager
    def interrupted() -> Iterator[OpenOriginal]:
        with _provider(service) as provider:
            yield provider
        raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        write_previews(service, interrupted(), destination)
    assert not tuple(destination.iterdir())


def test_existing_files_are_not_overwritten(tmp_path: Path) -> None:
    service, _, _, _, _ = _setup()
    destination = tmp_path / "previews"
    destination.mkdir()
    marker = destination / "preview-01-original.wav"
    marker.write_bytes(b"keep")

    assert write_previews(service, _provider(service), destination)
    assert marker.read_bytes() == b"keep"
    assert (destination / "preview-02-original.wav").exists()


def test_uncreatable_preview_folder_returns_false_without_raising(
    tmp_path: Path,
) -> None:
    service, _, _, _, _ = _setup()
    blocker = tmp_path / "not-a-directory"
    blocker.write_text("keep")

    assert not write_previews(service, _provider(service), blocker / "previews")
    assert blocker.read_text() == "keep"


def test_no_qualifying_previews_creates_no_folder(
    tmp_path: Path, capsys: object
) -> None:
    service, _, _, _, _ = _setup(
        matcher=Matcher(
            (catalog := load_word_catalog()),
            resolve(catalog.as_catalog(), GlobalSettings(audio_enabled=False)),
        )
    )
    destination = tmp_path / "none"
    assert write_previews(service, _provider(service), destination)
    assert not destination.exists()


def test_coverage_reports_separate_dimensions_and_not_run(
    capsys: object,
) -> None:
    service, speech, _, matcher, _ = _setup()
    report_filtering(_review(service, speech, matcher, None, 0))
    output = capsys.readouterr().out  # type: ignore[attr-defined]
    assert "Inspection" in output
    assert "Speech coverage" in output
    assert "Language coverage" in output
    assert "Classification: not run" in output
    assert "Audio edits" in output


def test_classification_report_labels_word_counts_and_speech_denominator(
    capsys: object,
) -> None:
    service, speech, _, matcher, classified = _setup()
    report_filtering(_review(service, speech, matcher, classified, 3))
    output = capsys.readouterr().out  # type: ignore[attr-defined]
    assert "Inspection: sounds inspected" in output
    assert "failed assets" in output
    assert "Classification: current speech analysis 1 of 2 sounds" in output
    assert "matched 1 words" in output
    assert "excluded by language before judging 3 words" in output
