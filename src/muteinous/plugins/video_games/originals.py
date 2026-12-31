"""Verified, sequential original-audio provider for diagnostic previews."""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from contextlib import AbstractContextManager, contextmanager, nullcontext
from pathlib import Path
from typing import BinaryIO, cast

from muteinous.core.audio.scratch import audio_scratch
from muteinous.core.audio.wav import WaveStorage
from muteinous.core.preview import StalePreviewError
from muteinous.core.scan import ScanResult
from muteinous.core.temporary_space import require_temporary_space
from muteinous.infrastructure.installation.originals import OriginalView
from muteinous.infrastructure.sources.fingerprints import (
    SourceHasher,
    open_stable_source,
)
from muteinous.models.segment import SegmentKey
from muteinous.models.source import SourceAssetId, SourceFingerprint
from muteinous.plugins.video_games.formats.audio.base import AudioFormat, Sound
from muteinous.plugins.video_games.formats.audio.containers import (
    VerifiedBlockMismatch,
    VerifiedSlice,
    fingerprint_container,
    verified_sound_view,
)
from muteinous.plugins.video_games.formats.audio.decoded import (
    is_vgmstream_native_encoding,
)
from muteinous.plugins.video_games.formats.audio.embedded import (
    EmbeddedEntryCopy,
    EmbeddedSound,
)
from muteinous.plugins.video_games.scanning.readers import (
    copy_bank_entry,
    read_bank_sound,
    read_file,
    read_inner_sound,
    read_listed_sound,
    stage_bank,
    stage_inner_bank,
)
from muteinous.plugins.video_games.scanning.volumes import (
    open_volume_asset,
    volume_provider,
)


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
    """Decode each requested segment once into owned canonical WAVE scratch."""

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

    @contextmanager
    def open(self, key: SegmentKey) -> Iterator[_Audio]:
        original_view = OriginalView(self.root, self.app_root)
        if (
            key.content_id != self.scan.content_id
            or key.segment_id not in self.scan.audio
        ):
            raise StalePreviewError("unknown scanned audio segment")
        format_id, relative_and_key = key.segment_id.split(":", 1)
        relative_text = relative_and_key.split("::", 1)[0]
        fmt = self.formats.get(format_id)
        if fmt is None:
            raise StalePreviewError("scanned audio format is unavailable")
        asset = SourceAssetId(relative_text)
        expected_assets = self.scan.dependencies.get(key.segment_id, frozenset())
        fingerprints = {
            source: self.scan.fingerprints[source]
            for source in expected_assets
            if source in self.scan.fingerprints
        }
        if set(fingerprints) != set(expected_assets):
            raise StalePreviewError("scan lacks complete source fingerprints")
        relative = Path(str(asset))
        path = original_view.path(relative)
        sound_key = (
            relative_and_key.split("::", 1)[1] if "::" in relative_and_key else ""
        )
        with audio_scratch(self.scratch_root, WaveStorage()) as scratch:
            for dependency in expected_assets - {asset}:
                dependency_path = original_view.path(Path(str(dependency)))
                with open_stable_source(dependency_path) as (
                    dependency_stream,
                    dependency_size,
                ):
                    dependency_evidence = fingerprint_container(
                        dependency_stream, dependency_size, cancelled=lambda: False
                    )
                if dependency_evidence.fingerprint != fingerprints[dependency]:
                    raise StalePreviewError("source dependency fingerprint changed")
            with open_stable_source(path) as (stream, size):
                if fmt.sounds is None:
                    hasher = SourceHasher()
                    reader_context = read_file(
                        fmt,
                        stream,
                        size,
                        observe=hasher.update,
                        cancelled=lambda: False,
                    )
                    expected_pcm = self.scan.audio[key.segment_id].pcm
                    if fmt.decoder is not None or is_vgmstream_native_encoding(
                        self.scan.audio[key.segment_id].native_encoding
                    ):
                        require_temporary_space(
                            expected_pcm.frames * expected_pcm.frame_bytes
                        )
                    with reader_context as reader:
                        if reader.info != expected_pcm:
                            raise StalePreviewError("decoded PCM format changed")
                        pcm_path = scratch.write_source(reader.info, reader.blocks())
                    if (
                        hasher.bytes_read != size
                        or hasher.fingerprint() != fingerprints[asset]
                    ):
                        raise StalePreviewError("source fingerprint changed")
                else:
                    evidence = fingerprint_container(
                        stream, size, cancelled=lambda: False
                    )
                    if evidence.fingerprint != fingerprints[asset]:
                        raise StalePreviewError("container fingerprint changed")
                    listing = fmt.sounds(
                        cast(
                            BinaryIO,
                            VerifiedSlice(
                                stream, 0, size, evidence.block_digests, size
                            ),
                        ),
                        size,
                        cancelled=lambda: False,
                        **(
                            {
                                "volumes": volume_provider(
                                    self.root, relative, fmt, original_view
                                )
                            }
                            if fmt.volume_name
                            else {}
                        ),
                    )
                    staged = None
                    copied: EmbeddedEntryCopy | None = None
                    try:
                        sound: Sound | None
                        bank_key = index_text = ""
                        if fmt.stage is not None:
                            bank_key, index_text = sound_key.rsplit("/", 1)
                            sound = next(
                                (
                                    item
                                    for item in listing.sounds
                                    if item.key == bank_key
                                ),
                                None,
                            )
                        else:
                            sound = next(
                                (
                                    item
                                    for item in listing.sounds
                                    if item.key == sound_key
                                ),
                                None,
                            )
                            if sound is not None and "/" in sound_key:
                                shortened = next(
                                    (
                                        item
                                        for item in listing.sounds
                                        if item.key == sound_key.rsplit("/", 1)[0]
                                    ),
                                    None,
                                )
                                if (
                                    isinstance(shortened, EmbeddedSound)
                                    and shortened.format.stage is not None
                                ):
                                    sound = shortened
                            if sound is None and "/" in sound_key:
                                sound = next(
                                    (
                                        item
                                        for item in listing.sounds
                                        if item.key == sound_key.rsplit("/", 1)[0]
                                    ),
                                    None,
                                )
                        if sound is None:
                            problem = next(
                                (
                                    item.error
                                    for item in listing.problems
                                    if sound_key == item.key
                                    or sound_key.startswith(f"{item.key}::")
                                ),
                                None,
                            )
                            if problem is not None:
                                raise problem
                            raise StalePreviewError(
                                "sound no longer appears in container"
                            )
                        volume_context: AbstractContextManager[
                            tuple[BinaryIO, int] | None
                        ] = nullcontext(None)
                        chunk = None
                        if sound.extents and any(
                            extent.volume is not None for extent in sound.extents
                        ):
                            if fmt.volume_name is None:
                                raise StalePreviewError(
                                    "scan format no longer supports volumes"
                                )
                            volume_index = next(
                                extent.volume
                                for extent in sound.extents
                                if extent.volume is not None
                            )
                            volume_asset = SourceAssetId(
                                relative.with_name(
                                    fmt.volume_name(relative.name, volume_index)
                                ).as_posix()
                            )
                            if volume_asset not in fingerprints:
                                raise StalePreviewError("scan lacks volume fingerprint")
                            volume_context = open_volume_asset(
                                self.root, Path(str(volume_asset)), original_view
                            )
                        with volume_context as opened:
                            if opened is not None:
                                chunk_stream, chunk_size = opened
                                chunk_evidence = fingerprint_container(
                                    chunk_stream, chunk_size, cancelled=lambda: False
                                )
                                if (
                                    chunk_evidence.fingerprint
                                    != fingerprints[volume_asset]
                                ):
                                    raise StalePreviewError(
                                        "volume fingerprint changed"
                                    )
                                chunk = (
                                    chunk_stream,
                                    chunk_size,
                                    chunk_evidence.block_digests,
                                )
                            if fmt.stage is not None:
                                staged = stage_bank(
                                    fmt,
                                    stream,
                                    size,
                                    sound,
                                    evidence.block_digests,
                                    cancelled=lambda: False,
                                )
                                reader_context = read_bank_sound(
                                    staged, int(index_text), cancelled=lambda: False
                                )
                            elif isinstance(sound, EmbeddedSound):
                                if fmt.copy_entry is None:
                                    raise StalePreviewError(
                                        "embedded entry copying is unavailable"
                                    )
                                view = verified_sound_view(
                                    stream,
                                    size,
                                    sound,
                                    evidence.block_digests,
                                    volume=chunk,
                                )
                                copied = copy_bank_entry(
                                    fmt.copy_entry, view, sound, cancelled=lambda: False
                                )
                                if sound.format.stage is not None:
                                    staged = stage_inner_bank(
                                        copied, sound, cancelled=lambda: False
                                    )
                                    reader_context = read_bank_sound(
                                        staged,
                                        int(sound_key.rsplit("/", 1)[1]),
                                        cancelled=lambda: False,
                                    )
                                else:
                                    reader_context = read_inner_sound(
                                        copied, sound, cancelled=lambda: False
                                    )
                            else:
                                view = verified_sound_view(
                                    stream,
                                    size,
                                    sound,
                                    evidence.block_digests,
                                    volume=chunk,
                                )
                                reader_context = read_listed_sound(
                                    fmt, view, sound, cancelled=lambda: False
                                )
                            expected_pcm = self.scan.audio[key.segment_id].pcm
                            decoder_backed = fmt.decoder is not None or (
                                isinstance(sound, EmbeddedSound)
                                and sound.format.decoder is not None
                            )
                            if decoder_backed:
                                require_temporary_space(
                                    expected_pcm.frames * expected_pcm.frame_bytes
                                )
                            with reader_context as reader:
                                if reader.info != expected_pcm:
                                    raise StalePreviewError(
                                        "decoded PCM format changed"
                                    )
                                try:
                                    pcm_path = scratch.write_source(
                                        reader.info, reader.blocks()
                                    )
                                except VerifiedBlockMismatch as error:
                                    raise StalePreviewError(
                                        "container source changed during decode"
                                    ) from error
                    finally:
                        if staged is not None:
                            staged.close()
                        if copied is not None:
                            copied.close()
                        if listing.release is not None:
                            listing.release()
            yield _Audio(WaveStorage(), pcm_path, fingerprints)
