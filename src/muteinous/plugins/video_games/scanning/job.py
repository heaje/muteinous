"""Scheduled installation scan job across supported formats."""

from __future__ import annotations

import json
import time
from collections.abc import Callable, Mapping, Sequence
from contextlib import ExitStack
from pathlib import Path
from typing import BinaryIO, cast

from muteinous.core.filtering.language import LanguagePortion, with_language_evidence
from muteinous.core.scan import AudioMetadata, ScanFailure, ScanFailureKind, ScanResult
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
from muteinous.infrastructure.sources.paths import ScanCancelled, source_path
from muteinous.infrastructure.sources.scheduled import OriginalCheck
from muteinous.infrastructure.storage.scan_persistence import ProvisionalNamespace
from muteinous.models.segment import Segment
from muteinous.models.source import SourceAssetId, SourceFingerprint
from muteinous.plugins.video_games.formats.audio.base import AudioFormat, Sound
from muteinous.plugins.video_games.formats.audio.containers import (
    VerifiedBlockMismatch,
    VerifiedSlice,
    fingerprint_container,
    verified_sound_view,
)
from muteinous.plugins.video_games.formats.audio.supported import AUDIO_FORMATS
from muteinous.plugins.video_games.formats.errors import (
    DecoderUnavailable,
    IncompleteMedia,
    MalformedFormat,
    ReadCancelled,
    UnsupportedFormat,
)
from muteinous.plugins.video_games.scanning.inventory import enumerate_candidates
from muteinous.plugins.video_games.scanning.volumes import (
    open_volume_asset,
    volume_provider,
)

SCAN_BACKEND = "installation-scan"


def _format_failure(error: UnsupportedFormat | MalformedFormat) -> ScanFailure:
    kind = (
        ScanFailureKind.UNSUPPORTED
        if isinstance(error, UnsupportedFormat)
        else ScanFailureKind.MALFORMED
    )
    return ScanFailure(kind, str(error))


def _scan_staged_bank(
    fmt: AudioFormat,
    stream: BinaryIO,
    sound: Sound,
    asset: SourceAssetId,
    cancelled: Callable[[], bool],
    report_sound: Callable[[], None],
    block_digests: tuple[bytes, ...],
    source_size: int,
) -> tuple[list[Segment], dict[str, AudioMetadata], dict[SourceAssetId, ScanFailure]]:
    assert fmt.stage is not None
    segments: list[Segment] = []
    audio: dict[str, AudioMetadata] = {}
    failures: dict[SourceAssetId, ScanFailure] = {}
    bank_asset = SourceAssetId(f"{asset}::{sound.key}")
    staged = None
    try:
        try:
            staged = fmt.stage(
                cast(
                    BinaryIO,
                    VerifiedSlice(
                        stream, sound.offset, sound.size, block_digests, source_size
                    ),
                ),
                sound.size,
                cancelled=cancelled,
            )
            count = staged.count(cancelled=cancelled)
        except ReadCancelled as error:
            if cancelled():
                raise ScanCancelled("Scan cancelled") from error
            raise
        except DecoderUnavailable:
            raise
        except (UnsupportedFormat, MalformedFormat) as error:
            failures[bank_asset] = _format_failure(error)
            return segments, audio, failures
        for index in range(1, count + 1):
            if cancelled():
                raise ScanCancelled("Scan cancelled")
            report_sound()
            sound_asset = SourceAssetId(f"{bank_asset}/{index}")
            try:
                reader = staged.open(index, cancelled=cancelled)
                for _ in reader.blocks():
                    pass
            except DecoderUnavailable:
                raise
            except (UnsupportedFormat, MalformedFormat) as error:
                failures[sound_asset] = _format_failure(error)
                continue
            segment = Segment(f"{fmt.id}:{bank_asset}/{index}")
            segments.append(segment)
            audio[segment.id] = AudioMetadata(
                reader.native_encoding, reader.info, reader.loop
            )
        return segments, audio, failures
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
    check_original: OriginalCheck,
    formats: Sequence[AudioFormat] = AUDIO_FORMATS,
    previous: ScanResult | None = None,
    asset_hints: Mapping[SourceAssetId, str] | None = None,
    segment_hints: Mapping[str, str] | None = None,
    portions: Mapping[str, tuple[LanguagePortion, ...]] | None = None,
) -> str:
    """Inventory and scan supported standalone audio originals in one job.

    Retain the plugin-issued namespace for the same verified original context.
    The caller must establish original provenance; the scan never infers it
    from a path. A structurally validated previous scan is historical evidence;
    reuse requires a fresh inventory and actual content verification. No
    cross-installation equivalence or backup resolution is inferred.

    Language evidence is optional. Keys are asset IDs or occurrence IDs; see
    with_language_evidence for how it replaces or retains previous evidence.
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
        reason = validate_scan_plan(submitted, check_original)
        if reason is not None:
            raise ValueError(reason)
        segments: list[Segment] = []
        audio: dict[str, AudioMetadata] = {}
        dependencies: dict[str, frozenset[SourceAssetId]] = {}
        fingerprints: dict[SourceAssetId, SourceFingerprint] = {}
        failures: dict[SourceAssetId, ScanFailure] = {}
        enumeration_failures: dict[str, ScanFailure] = {}
        selected = enumerate_candidates(
            root,
            context,
            enumeration_failures,
            kinds=formats,
        )
        total = len(selected)
        buffer = new_fingerprint_buffer() if previous is not None else None
        previous_container_segments: dict[SourceAssetId, list[Segment]] = {}
        previous_container_failures: set[SourceAssetId] = set()
        if previous is not None:
            for old_segment in previous.segments:
                for dependency in previous.dependencies.get(old_segment.id, ()):
                    previous_container_segments.setdefault(dependency, []).append(
                        old_segment
                    )
            for failure_key in previous.failures:
                text = str(failure_key)
                if "::" in text:
                    previous_container_failures.add(
                        SourceAssetId(text.rsplit("::", 1)[0])
                    )
        for index, (relative, fmt) in enumerate(selected):
            if context.cancelled:
                raise ScanCancelled("Scan cancelled")
            asset = SourceAssetId(relative.as_posix())
            segment = Segment(f"{fmt.id}:{asset}")
            hasher = SourceHasher()
            last_report = time.monotonic()

            def report(count: int, *, done: bool = False) -> None:
                context.report(
                    Progress(
                        stage="Scanning candidates",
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
            try:
                path = source_path(root, relative)
                if fmt.sounds is not None:
                    container_segments: list[Segment] = []
                    container_audio: dict[str, AudioMetadata] = {}
                    container_failures: dict[SourceAssetId, ScanFailure] = {}
                    container_dependencies: dict[str, frozenset[SourceAssetId]] = {}
                    container_chunk_fingerprints: dict[
                        SourceAssetId, SourceFingerprint
                    ] = {}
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
                            previous is not None
                            and fingerprint == previous.fingerprints.get(asset)
                            and not previous_sound_failures
                        )
                        old_segments = (
                            previous_container_segments.get(asset, ())
                            if previous is not None
                            else ()
                        )
                        if (
                            reuse_container
                            and previous is not None
                            and fmt.volume_name is not None
                        ):
                            old_chunks = {
                                dependency
                                for old_segment in old_segments
                                for dependency in previous.dependencies.get(
                                    old_segment.id, ()
                                )
                                if dependency != asset
                            }
                            for chunk in old_chunks:
                                try:
                                    with open_volume_asset(root, Path(str(chunk))) as (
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
                                if chunk_fingerprint != previous.fingerprints.get(
                                    chunk
                                ):
                                    reuse_container = False
                                    break
                        if reuse_container and previous is not None:
                            for old_segment in old_segments:
                                old_dependencies = previous.dependencies.get(
                                    old_segment.id, frozenset()
                                )
                                container_segments.append(old_segment)
                                container_audio[old_segment.id] = previous.audio[
                                    old_segment.id
                                ]
                                container_dependencies[old_segment.id] = (
                                    old_dependencies
                                )
                                for chunk in old_dependencies - {asset}:
                                    container_chunk_fingerprints[chunk] = (
                                        previous.fingerprints[chunk]
                                    )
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
                                    volumes=volume_provider(root, relative, fmt),
                                )
                            else:
                                listing = fmt.sounds(
                                    *listing_args, cancelled=lambda: context.cancelled
                                )
                            for problem in listing.problems:
                                failure_key = SourceAssetId(f"{asset}::{problem.key}")
                                if isinstance(problem.error, UnsupportedFormat):
                                    container_failures[failure_key] = ScanFailure(
                                        ScanFailureKind.UNSUPPORTED, str(problem.error)
                                    )
                                else:
                                    container_failures[failure_key] = ScanFailure(
                                        ScanFailureKind.MALFORMED, str(problem.error)
                                    )
                            groups: dict[int | None, list[Sound]] = {}
                            for sound in listing.sounds:
                                volume_ids = {
                                    extent.volume
                                    for extent in sound.extents
                                    if extent.volume is not None
                                }
                                groups.setdefault(
                                    next(iter(volume_ids), None), []
                                ).append(sound)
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
                                                        root, relative, fmt
                                                    )(volume_id)
                                                )
                                            )
                                        except UnstableSourceError:
                                            raise
                                        except (OSError, MalformedFormat) as error:
                                            for sound in grouped_sounds:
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
                                        volume_data = (
                                            chunk_stream,
                                            chunk_size,
                                            chunk_evidence.block_digests,
                                        )
                                    for sound in grouped_sounds:
                                        report(size)
                                        sound_key = f"{asset}::{sound.key}"
                                        if fmt.stage is not None:
                                            bank_segments, bank_audio, bank_failures = (
                                                _scan_staged_bank(
                                                    fmt,
                                                    stream,
                                                    sound,
                                                    asset,
                                                    lambda: context.cancelled,
                                                    lambda: report(size),
                                                    evidence.block_digests,
                                                    size,
                                                )
                                            )
                                            container_segments.extend(bank_segments)
                                            container_audio.update(bank_audio)
                                            container_failures.update(bank_failures)
                                            continue
                                        try:
                                            sound_view = verified_sound_view(
                                                stream,
                                                size,
                                                sound,
                                                evidence.block_digests,
                                                volume=volume_data,
                                            )
                                            with fmt.read_sound(
                                                sound_view,
                                                sound,
                                                cancelled=lambda: context.cancelled,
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
                                            ] = ScanFailure(
                                                ScanFailureKind.UNSUPPORTED, str(error)
                                            )
                                        except MalformedFormat as error:
                                            container_failures[
                                                SourceAssetId(sound_key)
                                            ] = ScanFailure(
                                                ScanFailureKind.MALFORMED,
                                                str(error),
                                            )
                    try:
                        source_path(root, relative)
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
                    report(size, done=True)
                    continue
                if (
                    previous is not None
                    and segment.id in previous.audio
                    and previous.dependencies.get(segment.id) == frozenset({asset})
                    and asset in previous.fingerprints
                ):
                    fingerprint = fingerprint_file(
                        path,
                        buffer=buffer,
                        cancelled=lambda: context.cancelled,
                        report_bytes=report_hash,
                    )
                    source_path(root, relative)
                    if fingerprint == previous.fingerprints[asset]:
                        segments.append(segment)
                        audio[segment.id] = previous.audio[segment.id]
                        dependencies[segment.id] = frozenset({asset})
                        fingerprints[asset] = fingerprint
                        report(hashed_bytes, done=True)
                        continue
                with open_stable_source(path) as (stream, size):
                    reader = fmt.open(
                        stream,
                        size,
                        observe=observe,
                        cancelled=lambda: context.cancelled,
                    )
                    for _ in reader.blocks():
                        pass
                    if hasher.bytes_read != size:
                        raise UnstableSourceError("Incomplete source fingerprint")
                # Recheck the path boundary before accepting the result.
                try:
                    source_path(root, relative)
                except OSError as error:
                    raise UnstableSourceError(
                        "Source path changed during scan"
                    ) from error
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
            report(hasher.bytes_read if fmt.sounds is None else hashed_bytes, done=True)
        if context.cancelled:
            raise ScanCancelled("Scan cancelled")
        reason = validate_scan_plan(submitted, check_original)
        if reason is not None:
            raise ValueError(reason)
        scanned = ScanResult(
            namespace.content_id,
            namespace.source_id,
            tuple(segments),
            audio,
            dependencies,
            fingerprints,
            failures,
            enumeration_failures,
        )
        return with_language_evidence(
            scanned,
            previous,
            asset_hints=asset_hints,
            segment_hints=segment_hints,
            portions=portions,
        )

    return queue.submit(plan, run)
