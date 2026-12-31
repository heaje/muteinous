"""Verified reopening of scan-bound audio sources."""

from __future__ import annotations

import os
from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import AbstractContextManager, contextmanager, nullcontext
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO, cast

from muteinous.core.scan import ScanResult
from muteinous.core.temporary_space import require_temporary_space
from muteinous.infrastructure.installation.originals import OriginalView
from muteinous.infrastructure.sources.fingerprints import (
    SourceHasher,
    open_stable_source,
)
from muteinous.infrastructure.sources.validity import StaleSourceEvidenceError
from muteinous.models.source import SourceAssetId, SourceFingerprint
from muteinous.plugins.video_games.formats.audio.base import (
    AudioFormat,
    AudioReader,
    Sound,
    StagedBank,
)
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
from muteinous.plugins.video_games.formats.errors import ReadCancelled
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


class ContainerProof:
    def __init__(
        self,
        fingerprint: SourceFingerprint | None,
        sounds: dict[str, Sound],
        block_digests: tuple[bytes, ...],
        stat_identity: tuple[int, int],
        release: Callable[[], None] | None,
        space_problems: dict[str, Exception],
    ) -> None:
        self.fingerprint = fingerprint
        self.sounds = sounds
        self.block_digests = block_digests
        self.stat_identity = stat_identity
        self.release = release
        self.space_problems = space_problems


@dataclass(frozen=True, slots=True)
class VolumeProof:
    fingerprint: SourceFingerprint | None
    block_digests: tuple[bytes, ...]
    stat_identity: tuple[int, int]


def prove_volume(
    root: Path,
    relative: Path,
    expected: SourceFingerprint,
    cancelled: Callable[[], bool],
    view: OriginalView | None = None,
) -> VolumeProof:
    with open_volume_asset(root, relative, view) as (stream, size):
        evidence = fingerprint_container(stream, size, cancelled=cancelled)
        info = os.fstat(stream.fileno())
    return VolumeProof(
        evidence.fingerprint if evidence.fingerprint == expected else None,
        evidence.block_digests,
        (info.st_size, info.st_mtime_ns),
    )


def prove_container(
    path: Path,
    fmt: AudioFormat,
    expected: SourceFingerprint,
    cancelled: Callable[[], bool],
    volumes: Callable[[int], AbstractContextManager[tuple[BinaryIO, int]]]
    | None = None,
) -> ContainerProof:
    assert fmt.sounds is not None
    with open_stable_source(path) as (stream, size):
        evidence = fingerprint_container(stream, size, cancelled=cancelled)
        args = (
            cast(
                BinaryIO,
                VerifiedSlice(stream, 0, size, evidence.block_digests, size),
            ),
            size,
        )
        listing = (
            fmt.sounds(*args, cancelled=cancelled, volumes=volumes)
            if fmt.volume_name is not None
            else fmt.sounds(*args, cancelled=cancelled)
        )
        identity = (
            os.fstat(stream.fileno()).st_size,
            os.fstat(stream.fileno()).st_mtime_ns,
        )
    return ContainerProof(
        evidence.fingerprint if evidence.fingerprint == expected else None,
        {sound.key: sound for sound in listing.sounds},
        evidence.block_digests,
        identity,
        listing.release,
        {problem.key: problem.error for problem in listing.problems},
    )


def stat_identity(info: os.stat_result) -> tuple[int, int, int, int, int]:
    return (
        info.st_size,
        info.st_mtime_ns,
        info.st_ctime_ns,
        info.st_dev,
        info.st_ino,
    )


@dataclass(slots=True)
class _SourceProof:
    expected: SourceFingerprint
    block_digests: tuple[bytes, ...]
    identity: tuple[int, int, int, int, int]
    uses: int = 0


@dataclass(slots=True)
class _ListingProof:
    sounds: dict[str, Sound]
    problems: dict[str, Exception]
    release: Callable[[], None] | None
    active: int = 0


@dataclass(frozen=True, slots=True)
class OpenedSound:
    reader: AudioReader
    sound: Sound | None
    container: BinaryIO | None
    container_size: int
    fingerprints: dict[SourceAssetId, SourceFingerprint]


def find_sound(
    fmt: AudioFormat, sounds: Mapping[str, Sound], sound_key: str
) -> tuple[Sound | None, str]:
    bank_key = index_text = ""
    if fmt.stage is not None:
        bank_key, index_text = sound_key.rsplit("/", 1)
        return sounds.get(bank_key), index_text
    sound = sounds.get(sound_key)
    if sound is not None and "/" in sound_key:
        shortened = sounds.get(sound_key.rsplit("/", 1)[0])
        if isinstance(shortened, EmbeddedSound) and shortened.format.stage is not None:
            sound = shortened
    if sound is None and "/" in sound_key:
        sound = sounds.get(sound_key.rsplit("/", 1)[0])
    return sound, index_text


def find_problem(problems: Mapping[str, Exception], sound_key: str) -> Exception | None:
    return next(
        (
            error
            for key, error in problems.items()
            if sound_key == key or sound_key.startswith(f"{key}::")
        ),
        None,
    )


def select_reader(
    fmt: AudioFormat,
    sound: Sound,
    sound_key: str,
    *,
    view: Callable[[], BinaryIO],
    bank: Callable[[], StagedBank],
    copy: Callable[[BinaryIO], EmbeddedEntryCopy],
    inner_bank: Callable[[EmbeddedEntryCopy], StagedBank],
    cancelled: Callable[[], bool],
) -> AbstractContextManager[AudioReader]:
    if fmt.stage is not None:
        index = int(sound_key.rsplit("/", 1)[1])
        return read_bank_sound(bank(), index, cancelled=cancelled)
    if isinstance(sound, EmbeddedSound):
        copied = copy(view())
        if sound.format.stage is not None:
            index = int(sound_key.rsplit("/", 1)[1])
            return read_bank_sound(inner_bank(copied), index, cancelled=cancelled)
        return read_inner_sound(copied, sound, cancelled=cancelled)
    return read_listed_sound(fmt, view(), sound, cancelled=cancelled)


class SourceSession:
    """One shared, finalizable verification block for scanned sources."""

    def __init__(
        self,
        root: Path,
        app_root: Path | None,
        formats: Sequence[AudioFormat],
        cancelled: Callable[[], bool] = lambda: False,
    ) -> None:
        self.root = root
        self.app_root = app_root
        self.formats = {item.id: item for item in formats}
        self.cancelled = cancelled
        self._sources: dict[SourceAssetId, _SourceProof] = {}
        self._listings: dict[tuple[str, SourceAssetId], _ListingProof] = {}
        self._closed = False

    @contextmanager
    def sound(self, scan: ScanResult, segment_id: str) -> Iterator[OpenedSound]:
        if segment_id not in scan.audio:
            raise StaleSourceEvidenceError("unknown scanned audio segment")
        try:
            format_id, relative_and_key = segment_id.split(":", 1)
        except ValueError as error:
            raise StaleSourceEvidenceError(
                "scanned audio format is unavailable"
            ) from error
        relative_text, separator, sound_key = relative_and_key.partition("::")
        fmt = self.formats.get(format_id)
        if fmt is None:
            raise StaleSourceEvidenceError("scanned audio format is unavailable")
        asset = SourceAssetId(relative_text)
        expected_assets = scan.dependencies.get(segment_id, frozenset())
        fingerprints = {
            source: scan.fingerprints[source]
            for source in expected_assets
            if source in scan.fingerprints
        }
        if asset not in expected_assets or set(fingerprints) != set(expected_assets):
            raise StaleSourceEvidenceError("scan lacks complete source fingerprints")
        view = OriginalView(self.root, self.app_root)
        relative = Path(str(asset))
        path = view.path(relative)
        staged = None
        copied: EmbeddedEntryCopy | None = None
        listing_key: tuple[str, SourceAssetId] | None = None
        reader_context: AbstractContextManager[AudioReader]
        try:
            for dependency in expected_assets - {asset}:
                self._evidence(dependency, fingerprints.get(dependency), view)
            with open_stable_source(path) as (stream, size):
                if fmt.sounds is None:
                    hasher = SourceHasher()
                    reader_context = read_file(
                        fmt,
                        stream,
                        size,
                        observe=hasher.update,
                        cancelled=self.cancelled,
                    )
                    metadata = scan.audio[segment_id]
                    if fmt.decoder is not None or is_vgmstream_native_encoding(
                        metadata.native_encoding
                    ):
                        require_temporary_space(
                            metadata.pcm.frames * metadata.pcm.frame_bytes
                        )
                    with reader_context as reader:
                        if reader.info != metadata.pcm:
                            raise StaleSourceEvidenceError("decoded PCM format changed")
                        yield OpenedSound(reader, None, None, size, fingerprints)
                    if (
                        hasher.bytes_read != size
                        or hasher.fingerprint() != fingerprints[asset]
                    ):
                        raise StaleSourceEvidenceError("source fingerprint changed")
                    return

                proof = self._evidence(asset, fingerprints.get(asset), view)
                sounds, problems, block_digests = self._listing(fmt, asset, proof, view)
                listing_key = (fmt.id, asset)
                sound, _index_text = find_sound(
                    fmt, sounds, sound_key if separator else ""
                )
                if sound is None:
                    problem = find_problem(problems, sound_key)
                    if problem is not None:
                        raise problem
                    raise StaleSourceEvidenceError(
                        "sound no longer appears in container"
                    )
                volume_context: AbstractContextManager[tuple[BinaryIO, int] | None] = (
                    nullcontext(None)
                )
                volume_asset: SourceAssetId | None = None
                volume_proof: _SourceProof | None = None
                if sound.extents and any(
                    extent.volume is not None for extent in sound.extents
                ):
                    if fmt.volume_name is None:
                        raise StaleSourceEvidenceError(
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
                        raise StaleSourceEvidenceError("scan lacks volume fingerprint")
                    volume_proof = self._evidence(
                        volume_asset, fingerprints.get(volume_asset), view
                    )
                    volume_context = open_volume_asset(
                        self.root, Path(str(volume_asset)), view
                    )
                with volume_context as opened_volume:
                    chunk = None
                    if opened_volume is not None:
                        chunk_stream, chunk_size = opened_volume
                        assert volume_proof is not None
                        chunk = (chunk_stream, chunk_size, volume_proof.block_digests)

                    def container_view() -> BinaryIO:
                        return verified_sound_view(
                            stream, size, sound, block_digests, volume=chunk
                        )

                    def open_bank() -> StagedBank:
                        nonlocal staged
                        staged = stage_bank(
                            fmt,
                            stream,
                            size,
                            sound,
                            block_digests,
                            cancelled=self.cancelled,
                        )
                        return staged

                    def copy_entry(source: BinaryIO) -> EmbeddedEntryCopy:
                        if fmt.copy_entry is None or not isinstance(
                            sound, EmbeddedSound
                        ):
                            raise StaleSourceEvidenceError(
                                "embedded entry copying is unavailable"
                            )
                        nonlocal copied
                        copied = copy_bank_entry(
                            fmt.copy_entry,
                            source,
                            sound,
                            cancelled=self.cancelled,
                        )
                        return copied

                    def open_inner_bank(entry: EmbeddedEntryCopy) -> StagedBank:
                        nonlocal staged
                        assert isinstance(sound, EmbeddedSound)
                        staged = stage_inner_bank(
                            entry, sound, cancelled=self.cancelled
                        )
                        return staged

                    reader_context = select_reader(
                        fmt,
                        sound,
                        sound_key,
                        view=container_view,
                        bank=open_bank,
                        copy=copy_entry,
                        inner_bank=open_inner_bank,
                        cancelled=self.cancelled,
                    )
                    metadata = scan.audio[segment_id]
                    decoder_backed = fmt.decoder is not None or (
                        isinstance(sound, EmbeddedSound)
                        and sound.format.decoder is not None
                    )
                    if decoder_backed:
                        require_temporary_space(
                            metadata.pcm.frames * metadata.pcm.frame_bytes
                        )
                    with reader_context as reader:
                        if reader.info != metadata.pcm:
                            raise StaleSourceEvidenceError("decoded PCM format changed")
                        yield OpenedSound(
                            reader,
                            sound,
                            cast(
                                BinaryIO,
                                VerifiedSlice(
                                    stream, 0, size, proof.block_digests, size
                                ),
                            ),
                            size,
                            fingerprints,
                        )
        except VerifiedBlockMismatch as error:
            raise StaleSourceEvidenceError("source block changed") from error
        finally:
            if staged is not None:
                staged.close()
            if copied is not None:
                copied.close()
            if listing_key is not None:
                self._release_listing(*listing_key)

    def _evidence(
        self,
        asset: SourceAssetId,
        expected: SourceFingerprint | None,
        view: OriginalView,
    ) -> _SourceProof:
        if expected is None:
            raise StaleSourceEvidenceError("scan lacks complete source fingerprints")
        path = view.path(Path(str(asset)))
        try:
            with open_stable_source(path) as (stream, size):
                info = os.fstat(stream.fileno())
                identity = stat_identity(info)
                previous = self._sources.get(asset)
                if previous is not None and identity == previous.identity:
                    previous.uses += 1
                    return previous
                evidence = fingerprint_container(stream, size, cancelled=self.cancelled)
                if evidence.fingerprint != expected:
                    raise StaleSourceEvidenceError("source fingerprint changed")
                proof = _SourceProof(
                    expected,
                    evidence.block_digests,
                    identity,
                    1 if previous is None else previous.uses + 1,
                )
                self._sources[asset] = proof
                return proof
        except VerifiedBlockMismatch as error:
            raise StaleSourceEvidenceError("source block changed") from error

    def _listing(
        self,
        fmt: AudioFormat,
        asset: SourceAssetId,
        proof: _SourceProof,
        view: OriginalView,
    ) -> tuple[dict[str, Sound], dict[str, Exception], tuple[bytes, ...]]:
        """Return a cached verified listing for one format/source pair."""
        if fmt.sounds is None:
            raise StaleSourceEvidenceError("scanned audio format is unavailable")
        key = (fmt.id, asset)
        cached = self._listings.get(key)
        if cached is None:
            self._release_idle()
            path = view.path(Path(str(asset)))
            listing = None
            try:
                with open_stable_source(path) as (stream, size):
                    verified = cast(
                        BinaryIO,
                        VerifiedSlice(stream, 0, size, proof.block_digests, size),
                    )
                    listing = (
                        fmt.sounds(
                            verified,
                            size,
                            cancelled=self.cancelled,
                            volumes=volume_provider(
                                view.root, Path(str(asset)), fmt, view
                            ),
                        )
                        if fmt.volume_name is not None
                        else fmt.sounds(verified, size, cancelled=self.cancelled)
                    )
                cached = _ListingProof(
                    {sound.key: sound for sound in listing.sounds},
                    {problem.key: problem.error for problem in listing.problems},
                    listing.release,
                )
                self._listings[key] = cached
            except BaseException as error:
                if listing is not None and listing.release is not None:
                    listing.release()
                if isinstance(error, VerifiedBlockMismatch):
                    raise StaleSourceEvidenceError("source block changed") from error
                raise
        cached.active += 1
        return cached.sounds, cached.problems, proof.block_digests

    def _release_listing(self, format_id: str, asset: SourceAssetId) -> None:
        cached = self._listings.get((format_id, asset))
        if cached is None:
            return
        cached.active -= 1

    def _release_idle(self) -> None:
        for key, item in tuple(self._listings.items()):
            if item.release is None or item.active != 0:
                continue
            item.release()
            item.release = None
            del self._listings[key]

    def close(self, *, successful: bool = True) -> None:
        if self._closed:
            return
        self._closed = True
        failure: BaseException | None = None
        try:
            if successful:
                for asset, proof in self._sources.items():
                    if proof.uses < 2:
                        continue
                    current = OriginalView(self.root, self.app_root).path(
                        Path(str(asset))
                    )
                    with open_stable_source(current) as (stream, size):
                        evidence = fingerprint_container(
                            stream, size, cancelled=self.cancelled
                        )
                    if evidence.fingerprint != proof.expected:
                        raise StaleSourceEvidenceError(
                            "source fingerprint changed before shared block closed"
                        )
        except ReadCancelled:
            raise
        except Exception as error:
            failure = error
        finally:
            for item in self._listings.values():
                if item.release is not None:
                    try:
                        item.release()
                    except Exception as error:
                        if failure is None:
                            failure = error
                    item.release = None
            self._listings.clear()
        if failure is not None:
            if isinstance(failure, StaleSourceEvidenceError):
                raise failure
            raise StaleSourceEvidenceError(
                "source evidence could not be verified"
            ) from failure

    def __enter__(self) -> SourceSession:
        return self

    def __exit__(self, exc_type: object, *_args: object) -> None:
        self.close(successful=exc_type is None)
