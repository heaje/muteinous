"""Verified, sequential original-audio provider for diagnostic previews."""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from pathlib import Path

from muteinous.core.audio.scratch import Scratch, audio_scratch
from muteinous.core.audio.wav import WaveStorage
from muteinous.core.preview import OpenOriginal, StalePreviewError
from muteinous.core.scan import ScanResult
from muteinous.infrastructure.sources.validity import StaleSourceEvidenceError
from muteinous.models.segment import SegmentKey
from muteinous.models.source import SourceAssetId, SourceFingerprint
from muteinous.plugins.video_games.formats.audio.base import AudioFormat
from muteinous.plugins.video_games.scanning.reopen import SourceSession


class _Audio:
    def __init__(
        self,
        storage: WaveStorage,
        path: Path,
        fingerprints: dict[SourceAssetId, SourceFingerprint],
    ):
        self._storage, self._path, self.fingerprints = storage, path, fingerprints
        with storage.open(path) as reader:
            self.info = reader.info

    def blocks(self) -> Iterator[bytes]:
        with self._storage.open(self._path) as reader:
            yield from reader.blocks()

    def read_frames(self, start: int, count: int) -> bytes:
        with self._storage.open(self._path) as reader:
            return reader.read_frames(start, count)


class SourceOriginals:
    """Decode requested segments into owned canonical WAVE scratch."""

    def __init__(
        self,
        scan: ScanResult,
        root: Path,
        formats: Sequence[AudioFormat],
        scratch_root: Path,
        app_root: Path | None = None,
    ) -> None:
        self.scan, self.root, self.scratch_root = scan, root, scratch_root
        self.app_root = app_root
        self.formats = {item.id: item for item in formats}

    def _decode(
        self, session: SourceSession, scratch: Scratch, key: SegmentKey
    ) -> tuple[Path, dict[SourceAssetId, SourceFingerprint]]:
        if (
            key.content_id != self.scan.content_id
            or key.segment_id not in self.scan.audio
        ):
            raise StalePreviewError("unknown scanned audio segment")
        with session.sound(self.scan, key.segment_id) as opened:
            pcm_path = scratch.write_source(opened.reader.info, opened.reader.blocks())
            return pcm_path, opened.fingerprints

    @contextmanager
    def open(self, key: SegmentKey) -> Iterator[_Audio]:
        try:
            with audio_scratch(self.scratch_root, WaveStorage()) as scratch:
                with SourceSession(
                    self.root, self.app_root, tuple(self.formats.values())
                ) as session:
                    path, fingerprints = self._decode(session, scratch, key)
                yield _Audio(WaveStorage(), path, fingerprints)
        except StaleSourceEvidenceError as error:
            raise StalePreviewError(str(error)) from error

    @contextmanager
    def shared(self) -> Iterator[OpenOriginal]:
        session = SourceSession(self.root, self.app_root, tuple(self.formats.values()))
        try:
            with session:
                yield lambda key: self._shared_open(session, key)
        except StaleSourceEvidenceError as error:
            raise StalePreviewError(str(error)) from error

    @contextmanager
    def _shared_open(self, session: SourceSession, key: SegmentKey) -> Iterator[_Audio]:
        try:
            with audio_scratch(self.scratch_root, WaveStorage()) as scratch:
                path, fingerprints = self._decode(session, scratch, key)
                yield _Audio(WaveStorage(), path, fingerprints)
        except StaleSourceEvidenceError as error:
            raise StalePreviewError(str(error)) from error
