"""Scheduled installation scan job across supported formats."""

from __future__ import annotations

import json
import logging
import time
from collections.abc import Callable, Mapping, Sequence
from contextlib import ExitStack
from pathlib import Path, PurePosixPath
from typing import BinaryIO, cast

from muteinous.core.filtering.language import LanguagePortion, with_language_evidence
from muteinous.core.scan import AudioMetadata, ScanFailure, ScanFailureKind, ScanResult
from muteinous.core.temporary_space import (
    TemporarySpaceShortfall,
    format_bytes,
    temporary_space_shortfall,
)
from muteinous.infrastructure.installation.originals import OriginalView
from muteinous.infrastructure.jobs.queue import (
    JobContext,
    JobPlan,
    JobQueue,
    Progress,
    WorkCount,
)
from muteinous.infrastructure.sources.fingerprints import (
    SourceHasher,
    UnstableSourceError,
    fingerprint_file,
    new_fingerprint_buffer,
    open_stable_source,
)
from muteinous.infrastructure.sources.paths import ScanCancelled
from muteinous.infrastructure.sources.scheduled import OriginalCheck
from muteinous.infrastructure.storage.scan_persistence import ProvisionalNamespace
from muteinous.models.segment import Segment
from muteinous.models.source import SourceAssetId, SourceFingerprint
from muteinous.plugins.video_games.formats.audio.base import (
    AudioFormat,
    Sound,
    SoundReference,
    StagedBank,
)
from muteinous.plugins.video_games.formats.audio.containers import (
    VerifiedBlockMismatch,
    VerifiedSlice,
    fingerprint_container,
    verified_sound_view,
)
from muteinous.plugins.video_games.formats.audio.embedded import (
    EmbeddedEntryCopy,
    EmbeddedSound,
)
from muteinous.plugins.video_games.formats.audio.supported import (
    AUDIO_FORMATS,
    READER_REVISION,
)
from muteinous.plugins.video_games.formats.errors import (
    DecoderUnavailable,
    IncompleteMedia,
    IncorrectKey,
    KeyRequired,
    MalformedFormat,
    ReadCancelled,
    SkippedContent,
    UnsupportedFormat,
)
from muteinous.plugins.video_games.scanning.inventory import enumerate_candidates
from muteinous.plugins.video_games.scanning.names import read_resource_names
from muteinous.plugins.video_games.scanning.readers import (
    copy_bank_entry,
    read_bank_sound,
    read_file,
    read_inner_sound,
    read_listed_sound,
    stage_bank,
    stage_inner_bank,
)
from muteinous.plugins.video_games.scanning.references import resolve_references
from muteinous.plugins.video_games.scanning.reuse import ReusableSounds
from muteinous.plugins.video_games.scanning.volumes import (
    open_volume_asset,
    volume_provider,
)

_LOG = logging.getLogger(__name__)

SCAN_BACKEND = "installation-scan"


def _format_failure(error: Exception) -> ScanFailure:
    if isinstance(error, KeyRequired):
        kind = ScanFailureKind.KEY_REQUIRED
        detail = "Archive key is required"
    elif isinstance(error, IncorrectKey):
        kind = ScanFailureKind.KEY_INCORRECT
        detail = "Archive key is incorrect"
    elif isinstance(error, UnsupportedFormat):
        kind = ScanFailureKind.UNSUPPORTED
        detail = str(error)
    else:
        kind = ScanFailureKind.MALFORMED
        detail = str(error)
    return ScanFailure(kind, detail)


def _verify_soundless_entries(
    fmt: AudioFormat,
    asset: SourceAssetId,
    stream: BinaryIO,
    size: int,
    block_digests: tuple[bytes, ...],
    volume_data: tuple[BinaryIO, int, tuple[bytes, ...]],
    entries: Sequence[Sound],
    cancelled: Callable[[], bool],
) -> dict[SourceAssetId, ScanFailure]:
    assert fmt.copy_entry is not None
    failures: dict[SourceAssetId, ScanFailure] = {}
    for entry in entries:
        try:
            entry_view = verified_sound_view(
                stream,
                size,
                entry,
                block_digests,
                volume=volume_data,
            )
            fmt.copy_entry(
                entry_view,
                entry,
                lambda _block: None,
                cancelled=cancelled,
            )
        except UnstableSourceError:
            raise
        except OSError as error:
            failures[SourceAssetId(f"{asset}::{entry.key}")] = ScanFailure(
                ScanFailureKind.INACCESSIBLE, str(error)
            )
        except (MalformedFormat, UnsupportedFormat) as error:
            failures[SourceAssetId(f"{asset}::{entry.key}")] = _format_failure(error)
    return failures


def _scan_staged_bank(
    fmt: AudioFormat,
    stage: Callable[[], StagedBank],
    bank_asset: SourceAssetId,
    cancelled: Callable[[], bool],
    report_sound: Callable[[], None],
    note_read: Callable[[], None],
    note_empty: Callable[[], None] = lambda: None,
    *,
    dependencies: frozenset[SourceAssetId],
    segment_prefix: str | None = None,
    fatal_decoder: bool = True,
    reuse: ReusableSounds,
) -> tuple[
    list[Segment],
    dict[str, AudioMetadata],
    dict[SourceAssetId, ScanFailure],
    dict[str, frozenset[SourceAssetId]],
]:
    segments: list[Segment] = []
    audio: dict[str, AudioMetadata] = {}
    failures: dict[SourceAssetId, ScanFailure] = {}
    segment_dependencies: dict[str, frozenset[SourceAssetId]] = {}
    staged: StagedBank | None = None
    prefix = segment_prefix if segment_prefix is not None else f"{fmt.id}:{bank_asset}"
    try:
        try:
            staged = stage()
            first_needed = (
                reuse.find(
                    f"{prefix}/1",
                    SourceAssetId(f"{bank_asset}/1"),
                    dependencies,
                    staged=False,
                )
                is None
            )
            count = staged.count(cancelled=cancelled, first_needed=first_needed)
        except ReadCancelled as error:
            if cancelled():
                raise ScanCancelled("Scan cancelled") from error
            raise
        except UnstableSourceError:
            raise
        except TemporarySpaceShortfall as error:
            failures[bank_asset] = ScanFailure(ScanFailureKind.INACCESSIBLE, str(error))
            return segments, audio, failures, segment_dependencies
        except OSError as error:
            if fatal_decoder:
                raise
            failures[bank_asset] = ScanFailure(ScanFailureKind.INACCESSIBLE, str(error))
            return segments, audio, failures, segment_dependencies
        except DecoderUnavailable as error:
            if fatal_decoder:
                raise
            failures[bank_asset] = _format_failure(error)
            return segments, audio, failures, segment_dependencies
        except (UnsupportedFormat, MalformedFormat) as error:
            failures[bank_asset] = _format_failure(error)
            return segments, audio, failures, segment_dependencies
        for index in range(1, count + 1):
            if cancelled():
                raise ScanCancelled("Scan cancelled")
            report_sound()
            sound_asset = SourceAssetId(f"{bank_asset}/{index}")
            segment = Segment(f"{prefix}/{index}")
            reused = reuse.find(segment.id, sound_asset, dependencies, staged=False)
            if reused is not None:
                old_segment, metadata = reused[0]
                segments.append(old_segment)
                audio[segment.id] = metadata
                segment_dependencies[segment.id] = dependencies
                continue
            try:
                with read_bank_sound(
                    staged, index, cancelled=cancelled, on_read=note_read
                ) as reader:
                    for _ in reader.blocks():
                        pass
            except DecoderUnavailable as error:
                if fatal_decoder:
                    raise
                failures[sound_asset] = _format_failure(error)
                continue
            except UnstableSourceError:
                raise
            except TemporarySpaceShortfall as error:
                failures[sound_asset] = ScanFailure(
                    ScanFailureKind.INACCESSIBLE, str(error)
                )
                continue
            except OSError as error:
                if fatal_decoder:
                    raise
                failures[sound_asset] = ScanFailure(
                    ScanFailureKind.INACCESSIBLE, str(error)
                )
                continue
            except SkippedContent:
                note_empty()
                continue
            except (UnsupportedFormat, MalformedFormat) as error:
                failures[sound_asset] = _format_failure(error)
                continue
            segments.append(segment)
            audio[segment.id] = AudioMetadata(
                reader.native_encoding, reader.info, reader.loop
            )
            segment_dependencies[segment.id] = dependencies
        return segments, audio, failures, segment_dependencies
    finally:
        if staged is not None:
            staged.close()


def validate_scan_plan(plan: JobPlan, check_original: OriginalCheck) -> str | None:
    """Route scan plans from the shared queue's lightweight validator."""
    if plan.backend != SCAN_BACKEND:
        return "Scan execution context is unavailable"
    data = json.loads(plan.input_json)
    source_id = data.get("source_id")
    content_id = data.get("content_id")
    root = data.get("root")
    formats = data.get("formats")
    if (
        not isinstance(source_id, str)
        or not source_id
        or not isinstance(content_id, str)
        or not content_id
        or not isinstance(root, str)
        or not isinstance(formats, list)
        or not formats
        or not all(isinstance(format_id, str) and format_id for format_id in formats)
        or len(set(formats)) != len(formats)
    ):
        return "Scan context is invalid"
    path = Path(root)
    if not path.is_absolute() or not path.is_dir():
        return "Original source location is unavailable"
    return check_original(plan.provider, source_id, path)


def submit_scan(
    queue: JobQueue,
    *,
    namespace: ProvisionalNamespace,
    root: Path,
    app_root: Path | None = None,
    check_original: OriginalCheck,
    formats: Sequence[AudioFormat] = AUDIO_FORMATS,
    previous: ScanResult | None = None,
    asset_hints: Mapping[SourceAssetId, str] | None = None,
    segment_hints: Mapping[str, str] | None = None,
    portions: Mapping[str, tuple[LanguagePortion, ...]] | None = None,
    on_read: Callable[[str, SourceAssetId], None] | None = None,
) -> str:
    """Inventory and scan supported audio originals in one job.

    Retain the plugin-issued namespace for the same verified original context.
    The caller must establish original provenance; the scan never infers it
    from a path. Previous scan evidence is reused only for the current reader
    revision, after fresh inventory and actual content verification. No
    cross-installation equivalence or backup resolution is inferred.

    Language evidence is optional. Keys are asset IDs or occurrence IDs; see
    with_language_evidence for how it replaces or retains previous evidence.
    on_read is called on the job thread with the format and asset IDs each time
    a reader is opened: once per sound, and for a bank inside an archive with
    the archive's format and asset.
    """
    root = root.absolute()
    formats = tuple(formats)
    # Copy at submission: the caller may change its mappings while queued.
    asset_hints = None if asset_hints is None else dict(asset_hints)
    segment_hints = None if segment_hints is None else dict(segment_hints)
    portions = None if portions is None else dict(portions)
    if previous is not None and (
        previous.content_id != namespace.content_id
        or previous.source_id != namespace.source_id
    ):
        raise ValueError("Previous scan belongs to a different original context")
    plan = JobPlan(
        namespace.provider,
        SCAN_BACKEND,
        json.dumps(
            {
                "source_id": namespace.source_id,
                "content_id": namespace.content_id,
                "root": str(root),
                "formats": [audio_format.id for audio_format in formats],
            }
        ),
    )

    def run(submitted: JobPlan, context: JobContext) -> ScanResult:
        view = OriginalView(root, app_root)
        if view.has_managed_files:
            context.report(Progress(stage="Verifying saved originals"))
        view.verify(lambda: context.cancelled)
        reason = validate_scan_plan(submitted, check_original)
        if reason is not None:
            raise ValueError(reason)
        segments: list[Segment] = []
        audio: dict[str, AudioMetadata] = {}
        dependencies: dict[str, frozenset[SourceAssetId]] = {}
        fingerprints: dict[SourceAssetId, SourceFingerprint] = {}
        failures: dict[SourceAssetId, ScanFailure] = {}
        skipped: dict[SourceAssetId, str] = {}
        empty_containers: dict[SourceAssetId, SourceFingerprint] = {}
        unused_chunks: dict[SourceAssetId, dict[SourceAssetId, SourceFingerprint]] = {}
        enumeration_failures: dict[str, ScanFailure] = {}
        reference_map: dict[SourceAssetId, tuple[SoundReference, ...]] = {}
        listed_locations: dict[SourceAssetId, list[tuple[str, tuple[int, int]]]] = {}
        listed_banks: set[str] = set()
        history = (
            previous
            if previous is not None
            and previous.unused_chunks is not None
            and previous.reader_revision == READER_REVISION
            else None
        )
        selected = enumerate_candidates(
            root,
            context,
            enumeration_failures,
            kinds=formats,
            view=view,
        )
        reference_candidates: list[SourceAssetId] = [
            SourceAssetId(relative.as_posix())
            for relative, fmt in selected
            if fmt.cross_references
        ]
        previous_container_failures: set[SourceAssetId] = set()
        failed_banks: set[str] = set()
        if history is not None:
            for failure_key in history.failures:
                text = str(failure_key)
                failed_banks.add(text)
                if "/" in text:
                    failed_banks.add(text.rsplit("/", 1)[0])
                parts = text.split("::")
                if len(parts) == 1:
                    # A top-level archive failure has no child key, but still
                    # invalidates an otherwise matching empty prior result.
                    previous_container_failures.add(SourceAssetId(text))
                for index in range(1, len(parts)):
                    previous_container_failures.add(
                        SourceAssetId("::".join(parts[:index]))
                    )
        total = len(selected)
        minimum_temporary = 0
        minimum_checked = 0
        for relative, fmt in selected:
            if context.cancelled:
                raise ScanCancelled("Scan cancelled")
            asset = SourceAssetId(relative.as_posix())
            if (
                history is not None
                and (asset in history.fingerprints or asset in history.empty_containers)
                and asset not in previous_container_failures
            ):
                continue
            if fmt.minimum_temporary is not None:
                try:
                    with open_stable_source(view.path(relative)) as (
                        minimum_stream,
                        minimum_size,
                    ):
                        volumes = (
                            volume_provider(root, relative, fmt, view)
                            if fmt.volume_name is not None
                            else None
                        )
                        requirement = fmt.minimum_temporary(
                            minimum_stream,
                            minimum_size,
                            cancelled=lambda: context.cancelled,
                            volumes=volumes,
                        )
                    minimum_temporary = max(minimum_temporary, requirement)
                except ReadCancelled as error:
                    raise ScanCancelled("Scan cancelled") from error
                except (
                    OSError,
                    MalformedFormat,
                    UnsupportedFormat,
                    DecoderUnavailable,
                ):
                    pass
                minimum_checked += 1
                context.report(
                    Progress(
                        stage="Checking temporary disk space",
                        activity=str(asset),
                        stage_count=WorkCount(minimum_checked),
                    ),
                    meaningful=True,
                )
        scan_stage = "Scanning candidates"
        if minimum_temporary:
            scan_stage += f" (needs at least {format_bytes(minimum_temporary)} temporary disk space)"
            available = temporary_space_shortfall(minimum_temporary)
            if available is not None:
                scan_stage += f". {format_bytes(available)} free."
        buffer = new_fingerprint_buffer() if history is not None else None
        previous_container_segments: dict[SourceAssetId, list[Segment]] = {}
        if history is not None:
            for old_segment in history.segments:
                for dependency in history.dependencies.get(old_segment.id, ()):
                    previous_container_segments.setdefault(dependency, []).append(
                        old_segment
                    )
        for index, (relative, fmt) in enumerate(selected):
            if context.cancelled:
                raise ScanCancelled("Scan cancelled")
            asset = SourceAssetId(relative.as_posix())
            segment = Segment(f"{fmt.id}:{asset}")

            def note_read() -> None:
                if on_read is not None:
                    on_read(fmt.id, asset)

            hasher = SourceHasher()
            last_report = time.monotonic()

            def report(count: int, *, done: bool = False) -> None:
                context.report(
                    Progress(
                        stage=scan_stage,
                        activity=str(asset),
                        stage_count=WorkCount(count),
                        overall_count=WorkCount(
                            index + int(done), total, reliable=not enumeration_failures
                        ),
                    ),
                    meaningful=done or count > 0,
                )

            def observe(data: bytes) -> None:
                nonlocal last_report
                hasher.update(data)
                now = time.monotonic()
                if now - last_report >= 0.25:
                    report(hasher.bytes_read)
                    last_report = now

            hashed_bytes = 0

            def report_hash(count: int) -> None:
                nonlocal last_report, hashed_bytes
                hashed_bytes = count
                now = time.monotonic()
                if now - last_report >= 0.25:
                    report(count)
                    last_report = now

            report(0)
            release = None
            try:
                path = view.path(relative)
                if fmt.sounds is not None:
                    container_segments: list[Segment] = []
                    container_audio: dict[str, AudioMetadata] = {}
                    container_failures: dict[SourceAssetId, ScanFailure] = {}
                    container_dependencies: dict[str, frozenset[SourceAssetId]] = {}
                    container_chunk_fingerprints: dict[
                        SourceAssetId, SourceFingerprint
                    ] = {}
                    container_locations: list[tuple[str, tuple[int, int]]] = []
                    container_references: tuple[SoundReference, ...] = ()
                    empty_sound_count = 0

                    def note_empty() -> None:
                        nonlocal empty_sound_count
                        empty_sound_count += 1

                    with open_stable_source(path) as (stream, size):
                        evidence = fingerprint_container(
                            stream,
                            size,
                            cancelled=lambda: context.cancelled,
                            progress=report_hash,
                        )
                        fingerprint = evidence.fingerprint
                        previous_sound_failures = asset in previous_container_failures
                        reuse_container = (
                            history is not None
                            and fingerprint
                            == (
                                history.fingerprints.get(asset)
                                or history.empty_containers.get(asset)
                            )
                            and not previous_sound_failures
                            and not fmt.cross_references
                        )
                        reusable = getattr(fmt, "reusable", None)
                        if reuse_container and reusable is not None:
                            try:
                                reuse_container = (
                                    reusable(
                                        stream,
                                        size,
                                        cancelled=lambda: context.cancelled,
                                        volumes=(
                                            volume_provider(root, relative, fmt, view)
                                            if fmt.volume_name is not None
                                            else None
                                        ),
                                    )
                                    is True
                                )
                            except ReadCancelled as error:
                                if context.cancelled:
                                    raise ScanCancelled("Scan cancelled") from error
                                raise
                            except (
                                OSError,
                                MalformedFormat,
                                UnsupportedFormat,
                                DecoderUnavailable,
                            ):
                                reuse_container = False
                        old_segments = (
                            previous_container_segments.get(asset, ())
                            if history is not None
                            and fingerprint
                            == (
                                history.fingerprints.get(asset)
                                or history.empty_containers.get(asset)
                            )
                            else ()
                        )
                        current_fingerprints: dict[SourceAssetId, SourceFingerprint] = {
                            asset: fingerprint
                        }
                        reuse = ReusableSounds(
                            history,
                            old_segments,
                            failed_banks,
                            current_fingerprints,
                        )
                        if (
                            reuse_container
                            and history is not None
                            and fmt.volume_name is not None
                        ):
                            assert history.unused_chunks is not None
                            old_chunks = {
                                dependency
                                for old_segment in old_segments
                                for dependency in history.dependencies.get(
                                    old_segment.id, ()
                                )
                                if dependency != asset
                            }
                            expected_chunks = {
                                chunk: history.fingerprints.get(chunk)
                                for chunk in old_chunks
                            }
                            expected_chunks.update(history.unused_chunks.get(asset, {}))
                            for chunk, expected_fingerprint in expected_chunks.items():
                                try:
                                    with open_volume_asset(
                                        root, Path(str(chunk)), view
                                    ) as (
                                        chunk_stream,
                                        chunk_size,
                                    ):
                                        chunk_fingerprint = fingerprint_container(
                                            chunk_stream,
                                            chunk_size,
                                            cancelled=lambda: context.cancelled,
                                            progress=report_hash,
                                        ).fingerprint
                                except UnstableSourceError:
                                    raise
                                except OSError:
                                    reuse_container = False
                                    break
                                if chunk_fingerprint != expected_fingerprint:
                                    reuse_container = False
                                    break
                        if reuse_container and history is not None:
                            assert history.unused_chunks is not None
                            for old_segment in old_segments:
                                old_dependencies = history.dependencies.get(
                                    old_segment.id, frozenset()
                                )
                                container_segments.append(old_segment)
                                container_audio[old_segment.id] = history.audio[
                                    old_segment.id
                                ]
                                container_dependencies[old_segment.id] = (
                                    old_dependencies
                                )
                                for chunk in old_dependencies - {asset}:
                                    container_chunk_fingerprints[chunk] = (
                                        history.fingerprints[chunk]
                                    )
                            carried = history.unused_chunks.get(asset, {})
                            if carried:
                                unused_chunks[asset] = dict(carried)
                            if asset in history.empty_containers:
                                empty_containers[asset] = fingerprint
                        else:
                            listing_args = (
                                cast(
                                    BinaryIO,
                                    VerifiedSlice(
                                        stream, 0, size, evidence.block_digests, size
                                    ),
                                ),
                                size,
                            )
                            if fmt.volume_name is not None:
                                listing = fmt.sounds(
                                    *listing_args,
                                    cancelled=lambda: context.cancelled,
                                    volumes=volume_provider(root, relative, fmt, view),
                                )
                            else:
                                listing = fmt.sounds(
                                    *listing_args, cancelled=lambda: context.cancelled
                                )
                            release = listing.release
                            container_references = listing.references
                            stem = PurePosixPath(str(asset)).stem.casefold()
                            for bank_path in listing.banks:
                                listed_banks.add(bank_path.casefold())
                                listed_banks.add(f"{stem}.{bank_path.casefold()}")
                            for problem in listing.problems:
                                failure_key = SourceAssetId(f"{asset}::{problem.key}")
                                if isinstance(problem.error, OSError):
                                    container_failures[failure_key] = ScanFailure(
                                        ScanFailureKind.INACCESSIBLE, str(problem.error)
                                    )
                                else:
                                    container_failures[failure_key] = _format_failure(
                                        problem.error
                                    )
                            groups: dict[int | None, list[Sound]] = {}
                            soundless_groups: dict[int, list[Sound]] = {}
                            for sound in listing.sounds:
                                volume_id = next(
                                    (
                                        extent.volume
                                        for extent in sound.extents
                                        if extent.volume is not None
                                    ),
                                    None,
                                )
                                groups.setdefault(volume_id, []).append(sound)
                            for sound in listing.soundless:
                                volume_id = next(
                                    (
                                        extent.volume
                                        for extent in sound.extents
                                        if extent.volume is not None
                                    ),
                                    None,
                                )
                                if volume_id is not None:
                                    soundless_groups.setdefault(volume_id, []).append(
                                        sound
                                    )
                            for soundless_volume_id in soundless_groups:
                                groups.setdefault(soundless_volume_id, [])
                            for volume_id, grouped_sounds in groups.items():
                                with ExitStack() as stack:
                                    chunk_asset: SourceAssetId | None = None
                                    chunk_evidence = None
                                    volume_data = None
                                    if volume_id is not None:
                                        try:
                                            assert fmt.volume_name is not None
                                            chunk_relative = relative.with_name(
                                                fmt.volume_name(
                                                    relative.name, volume_id
                                                )
                                            )
                                            chunk_asset = SourceAssetId(
                                                chunk_relative.as_posix()
                                            )
                                            chunk_stream, chunk_size = (
                                                stack.enter_context(
                                                    volume_provider(
                                                        root, relative, fmt, view
                                                    )(volume_id)
                                                )
                                            )
                                        except UnstableSourceError:
                                            raise
                                        except (OSError, MalformedFormat) as error:
                                            for sound in (
                                                *grouped_sounds,
                                                *soundless_groups.get(volume_id, ()),
                                            ):
                                                container_failures[
                                                    SourceAssetId(
                                                        f"{asset}::{sound.key}"
                                                    )
                                                ] = ScanFailure(
                                                    ScanFailureKind.MALFORMED
                                                    if isinstance(
                                                        error, MalformedFormat
                                                    )
                                                    else ScanFailureKind.INACCESSIBLE,
                                                    str(error),
                                                )
                                            continue
                                        chunk_evidence = fingerprint_container(
                                            chunk_stream,
                                            chunk_size,
                                            cancelled=lambda: context.cancelled,
                                            progress=report_hash,
                                        )
                                        current_fingerprints[chunk_asset] = (
                                            chunk_evidence.fingerprint
                                        )
                                        volume_data = (
                                            chunk_stream,
                                            chunk_size,
                                            chunk_evidence.block_digests,
                                        )
                                        if soundless_groups.get(volume_id):
                                            container_failures.update(
                                                _verify_soundless_entries(
                                                    fmt,
                                                    asset,
                                                    stream,
                                                    size,
                                                    evidence.block_digests,
                                                    volume_data,
                                                    soundless_groups[volume_id],
                                                    lambda: context.cancelled,
                                                )
                                            )
                                    active_copy_key: str | None = None
                                    active_copy: EmbeddedEntryCopy | None = None
                                    active_copy_error: (
                                        MalformedFormat
                                        | OSError
                                        | UnsupportedFormat
                                        | None
                                    ) = None
                                    for sound in grouped_sounds:
                                        report(size)
                                        sound_key = f"{asset}::{sound.key}"
                                        deps = frozenset(
                                            {asset}
                                            | (
                                                {chunk_asset}
                                                if chunk_asset is not None
                                                else set()
                                            )
                                        )
                                        inner = (
                                            sound.format
                                            if isinstance(sound, EmbeddedSound)
                                            else fmt
                                        )
                                        reused = reuse.find(
                                            f"{fmt.id}:{asset}::{sound.key}",
                                            SourceAssetId(sound_key),
                                            deps,
                                            staged=inner.stage is not None,
                                        )
                                        if reused is not None:
                                            for old_segment, metadata in reused:
                                                container_segments.append(old_segment)
                                                container_audio[old_segment.id] = (
                                                    metadata
                                                )
                                                container_dependencies[
                                                    old_segment.id
                                                ] = deps
                                            if sound.data_location is not None:
                                                container_locations.append(
                                                    (sound.key, sound.data_location)
                                                )
                                            if chunk_asset is not None:
                                                assert chunk_evidence is not None
                                                container_chunk_fingerprints[
                                                    chunk_asset
                                                ] = chunk_evidence.fingerprint
                                            continue
                                        if (
                                            not isinstance(sound, EmbeddedSound)
                                            and active_copy is not None
                                        ):
                                            active_copy.close()
                                            active_copy = None
                                            active_copy_key = None
                                            active_copy_error = None
                                        if isinstance(sound, EmbeddedSound):
                                            inner_asset = SourceAssetId(sound_key)
                                            if fmt.copy_entry is None:
                                                container_failures[
                                                    SourceAssetId(sound_key)
                                                ] = ScanFailure(
                                                    ScanFailureKind.MALFORMED,
                                                    "Archive cannot copy embedded entries",
                                                )
                                                continue
                                            if active_copy_key != sound.entry.key:
                                                if active_copy is not None:
                                                    active_copy.close()
                                                active_copy_key = sound.entry.key
                                                active_copy = None
                                                active_copy_error = None
                                                try:
                                                    entry_view = verified_sound_view(
                                                        stream,
                                                        size,
                                                        sound.entry,
                                                        evidence.block_digests,
                                                        volume=volume_data,
                                                    )
                                                    active_copy = copy_bank_entry(
                                                        fmt.copy_entry,
                                                        entry_view,
                                                        sound,
                                                        cancelled=lambda: (
                                                            context.cancelled
                                                        ),
                                                    )
                                                    stack.callback(active_copy.close)
                                                except UnstableSourceError:
                                                    raise
                                                except OSError as error:
                                                    active_copy_error = error
                                                except (
                                                    MalformedFormat,
                                                    UnsupportedFormat,
                                                ) as error:
                                                    active_copy_error = error
                                            if active_copy_error is not None:
                                                if isinstance(
                                                    active_copy_error, OSError
                                                ):
                                                    container_failures[
                                                        SourceAssetId(sound_key)
                                                    ] = ScanFailure(
                                                        ScanFailureKind.INACCESSIBLE,
                                                        str(active_copy_error),
                                                    )
                                                else:
                                                    container_failures[
                                                        SourceAssetId(sound_key)
                                                    ] = _format_failure(
                                                        active_copy_error
                                                    )
                                                continue
                                            copied = active_copy
                                            assert copied is not None
                                            if inner.stage is not None:
                                                (
                                                    bank_segments,
                                                    bank_audio,
                                                    bank_failures,
                                                    bank_dependencies,
                                                ) = _scan_staged_bank(
                                                    inner,
                                                    lambda: stage_inner_bank(
                                                        copied,
                                                        sound,
                                                        cancelled=lambda: (
                                                            context.cancelled
                                                        ),
                                                    ),
                                                    inner_asset,
                                                    lambda: context.cancelled,
                                                    lambda: report(size),
                                                    note_read,
                                                    note_empty,
                                                    segment_prefix=(
                                                        f"{fmt.id}:{asset}::{sound.key}"
                                                    ),
                                                    fatal_decoder=False,
                                                    dependencies=deps,
                                                    reuse=reuse,
                                                )
                                                container_segments.extend(bank_segments)
                                                container_audio.update(bank_audio)
                                                container_failures.update(bank_failures)
                                                container_dependencies.update(
                                                    bank_dependencies
                                                )
                                                if chunk_asset is not None:
                                                    assert chunk_evidence is not None
                                                    container_chunk_fingerprints[
                                                        chunk_asset
                                                    ] = chunk_evidence.fingerprint
                                                continue
                                            try:
                                                with read_inner_sound(
                                                    copied,
                                                    sound,
                                                    cancelled=lambda: context.cancelled,
                                                    on_read=note_read,
                                                ) as reader:
                                                    for _ in reader.blocks():
                                                        pass
                                                embedded_segment = Segment(
                                                    f"{fmt.id}:{asset}::{sound.key}"
                                                )
                                                container_segments.append(
                                                    embedded_segment
                                                )
                                                container_audio[embedded_segment.id] = (
                                                    AudioMetadata(
                                                        reader.native_encoding,
                                                        reader.info,
                                                        reader.loop,
                                                    )
                                                )
                                                if chunk_asset is not None:
                                                    assert chunk_evidence is not None
                                                    container_chunk_fingerprints[
                                                        chunk_asset
                                                    ] = chunk_evidence.fingerprint
                                                container_dependencies[
                                                    embedded_segment.id
                                                ] = deps
                                            except IncompleteMedia:
                                                if not sound.prefetch:
                                                    container_failures[inner_asset] = (
                                                        ScanFailure(
                                                            ScanFailureKind.MALFORMED,
                                                            "Incomplete Wwise media",
                                                        )
                                                    )
                                            except UnstableSourceError:
                                                raise
                                            except OSError as error:
                                                container_failures[inner_asset] = (
                                                    ScanFailure(
                                                        ScanFailureKind.INACCESSIBLE,
                                                        str(error),
                                                    )
                                                )
                                            except DecoderUnavailable as error:
                                                container_failures[inner_asset] = (
                                                    ScanFailure(
                                                        ScanFailureKind.UNSUPPORTED,
                                                        str(error),
                                                    )
                                                )
                                            except UnsupportedFormat as error:
                                                container_failures[inner_asset] = (
                                                    _format_failure(error)
                                                )
                                            except MalformedFormat as error:
                                                container_failures[inner_asset] = (
                                                    _format_failure(error)
                                                )
                                            continue
                                        if fmt.stage is not None:
                                            (
                                                bank_segments,
                                                bank_audio,
                                                bank_failures,
                                                bank_dependencies,
                                            ) = _scan_staged_bank(
                                                fmt,
                                                lambda: stage_bank(
                                                    fmt,
                                                    stream,
                                                    size,
                                                    sound,
                                                    evidence.block_digests,
                                                    cancelled=lambda: context.cancelled,
                                                ),
                                                SourceAssetId(sound_key),
                                                lambda: context.cancelled,
                                                lambda: report(size),
                                                note_read,
                                                note_empty,
                                                dependencies=frozenset({asset}),
                                                reuse=reuse,
                                            )
                                            container_segments.extend(bank_segments)
                                            container_audio.update(bank_audio)
                                            container_failures.update(bank_failures)
                                            container_dependencies.update(
                                                bank_dependencies
                                            )
                                            continue
                                        try:
                                            sound_view = verified_sound_view(
                                                stream,
                                                size,
                                                sound,
                                                evidence.block_digests,
                                                volume=volume_data,
                                            )
                                            with read_listed_sound(
                                                fmt,
                                                sound_view,
                                                sound,
                                                cancelled=lambda: context.cancelled,
                                                on_read=note_read,
                                            ) as reader:
                                                for _ in reader.blocks():
                                                    pass
                                            segment = Segment(
                                                f"{fmt.id}:{asset}::{sound.key}"
                                            )
                                            container_segments.append(segment)
                                            container_audio[segment.id] = AudioMetadata(
                                                reader.native_encoding,
                                                reader.info,
                                                reader.loop,
                                            )
                                            if sound.data_location is not None:
                                                container_locations.append(
                                                    (sound.key, sound.data_location)
                                                )
                                            if chunk_asset is not None:
                                                container_dependencies[segment.id] = (
                                                    frozenset({asset, chunk_asset})
                                                )
                                                assert chunk_evidence is not None
                                                container_chunk_fingerprints[
                                                    chunk_asset
                                                ] = chunk_evidence.fingerprint
                                        except IncompleteMedia:
                                            if not sound.prefetch:
                                                container_failures[
                                                    SourceAssetId(sound_key)
                                                ] = ScanFailure(
                                                    ScanFailureKind.MALFORMED,
                                                    "Incomplete Wwise media",
                                                )
                                        except DecoderUnavailable:
                                            raise
                                        except UnsupportedFormat as error:
                                            container_failures[
                                                SourceAssetId(sound_key)
                                            ] = _format_failure(error)
                                        except MalformedFormat as error:
                                            container_failures[
                                                SourceAssetId(sound_key)
                                            ] = _format_failure(error)
                                        except TemporarySpaceShortfall as error:
                                            container_failures[
                                                SourceAssetId(sound_key)
                                            ] = ScanFailure(
                                                ScanFailureKind.INACCESSIBLE,
                                                str(error),
                                            )
                    try:
                        view.path(relative)
                    except OSError as error:
                        raise UnstableSourceError(
                            "Source path changed during scan"
                        ) from error
                    for container_segment in container_segments:
                        segments.append(container_segment)
                        audio[container_segment.id] = container_audio[
                            container_segment.id
                        ]
                        dependencies[container_segment.id] = container_dependencies.get(
                            container_segment.id,
                            frozenset({asset}),
                        )
                    failures.update(container_failures)
                    if empty_sound_count:
                        _LOG.debug(
                            "%s: %d empty sound%s",
                            asset,
                            empty_sound_count,
                            "" if empty_sound_count == 1 else "s",
                        )
                    if fmt.cross_references:
                        reference_map[asset] = container_references
                        listed_locations[asset] = container_locations
                    if container_segments:
                        fingerprints[asset] = fingerprint
                        used_chunks = {
                            dependency
                            for segment_id, segment_dependencies in container_dependencies.items()
                            if segment_id in container_audio
                            for dependency in segment_dependencies
                            if dependency != asset
                        }
                        fingerprints.update(
                            {
                                chunk: container_chunk_fingerprints[chunk]
                                for chunk in used_chunks
                            }
                        )
                        unused = {
                            chunk: chunk_fingerprint
                            for chunk, chunk_fingerprint in current_fingerprints.items()
                            if chunk != asset and chunk not in used_chunks
                        }
                        if unused:
                            unused_chunks[asset] = unused
                    elif (
                        not container_failures
                        and fmt.volume_name is None
                        and not fmt.cross_references
                    ):
                        empty_containers[asset] = fingerprint
                    report(size, done=True)
                    continue
                if (
                    history is not None
                    and segment.id in history.audio
                    and history.dependencies.get(segment.id) == frozenset({asset})
                    and asset in history.fingerprints
                ):
                    fingerprint = fingerprint_file(
                        path,
                        buffer=buffer,
                        cancelled=lambda: context.cancelled,
                        report_bytes=report_hash,
                    )
                    view.path(relative)
                    if fingerprint == history.fingerprints[asset]:
                        segments.append(segment)
                        audio[segment.id] = history.audio[segment.id]
                        dependencies[segment.id] = frozenset({asset})
                        fingerprints[asset] = fingerprint
                        report(hashed_bytes, done=True)
                        continue
                with open_stable_source(path) as (stream, size):
                    with read_file(
                        fmt,
                        stream,
                        size,
                        observe=observe,
                        cancelled=lambda: context.cancelled,
                        on_read=note_read,
                    ) as reader:
                        for _ in reader.blocks():
                            pass
                    if hasher.bytes_read != size:
                        raise UnstableSourceError("Incomplete source fingerprint")
                # Recheck the path boundary before accepting the result.
                try:
                    view.path(relative)
                except OSError as error:
                    raise UnstableSourceError(
                        "Source path changed during scan"
                    ) from error
            except SkippedContent as error:
                skipped[asset] = str(error)
            except KeyRequired as error:
                failures[asset] = _format_failure(error)
            except IncorrectKey as error:
                failures[asset] = _format_failure(error)
            except UnsupportedFormat as error:
                failures[asset] = ScanFailure(ScanFailureKind.UNSUPPORTED, str(error))
            except MalformedFormat as error:
                failures[asset] = ScanFailure(ScanFailureKind.MALFORMED, str(error))
            except ReadCancelled as error:
                if context.cancelled:
                    raise ScanCancelled("Scan cancelled") from error
                raise
            except (UnstableSourceError, VerifiedBlockMismatch) as error:
                failures[asset] = ScanFailure(ScanFailureKind.UNSTABLE, str(error))
            except OSError as error:
                failures[asset] = ScanFailure(ScanFailureKind.INACCESSIBLE, str(error))
            else:
                segments.append(segment)
                audio[segment.id] = AudioMetadata(
                    reader.native_encoding, reader.info, reader.loop
                )
                dependencies[segment.id] = frozenset({asset})
                fingerprints[asset] = hasher.fingerprint()
            finally:
                if release is not None:
                    release()
            report(hasher.bytes_read if fmt.sounds is None else hashed_bytes, done=True)
        if context.cancelled:
            raise ScanCancelled("Scan cancelled")
        failures.update(
            resolve_references(
                reference_candidates,
                listed_locations,
                reference_map,
                cancelled=lambda: context.cancelled,
                banks=listed_banks,
            )
        )
        reason = validate_scan_plan(submitted, check_original)
        if reason is not None:
            raise ValueError(reason)
        resource_names, name_failures = read_resource_names(
            root,
            [segment.id for segment in segments],
            cancelled=lambda: context.cancelled,
            view=view,
        )
        failures.update(name_failures)
        scanned = ScanResult(
            namespace.content_id,
            namespace.source_id,
            tuple(segments),
            audio,
            dependencies,
            fingerprints,
            failures,
            enumeration_failures,
            unused_chunks=unused_chunks,
            skipped=skipped,
            empty_containers=empty_containers,
            resource_names=resource_names,
            reader_revision=READER_REVISION,
        )
        result = with_language_evidence(
            scanned,
            previous,
            asset_hints=asset_hints,
            segment_hints=segment_hints,
            portions=portions,
        )
        view.require_unchanged()
        return result

    return queue.submit(plan, run)
