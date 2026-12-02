"""Read-only audiobook scan; PoC-only reuse tracked at https://github.com/heaje/muteinous/issues/86."""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path

from muteinous.core.audio.pcm import PCMFormat
from muteinous.core.scan import AudioMetadata, ScanFailure, ScanFailureKind, ScanResult
from muteinous.infrastructure.jobs.queue import (
    JobContext,
    JobPlan,
    JobQueue,
    Progress,
    WorkCount,
)
from muteinous.infrastructure.sources.fingerprints import (
    FingerprintCancelled,
    UnstableSourceError,
    fingerprint_file,
    open_stable_source,
)
from muteinous.infrastructure.sources.scheduled import SOURCE_RESOURCES, OriginalCheck
from muteinous.models.segment import Segment
from muteinous.models.source import (
    SourceAssetId,
    SourceFingerprint,
    SourceTexts,
)
from muteinous.plugins.audiobooks.container import (
    Metadata,
    Profile,
    extract_metadata,
    qualify,
)
from muteinous.plugins.audiobooks.decode import count_decoded_frames
from muteinous.plugins.audiobooks.tools import ToolIdentity, ToolUnavailable
from muteinous.plugins.video_games.formats.errors import (
    MalformedFormat,
    UnsupportedFormat,
)
from muteinous.plugins.video_games.scanning.inventory import (
    ScanCancelled,
    source_path,
)
from muteinous.plugins.video_games.scanning.job import ProvisionalNamespace

SCAN_BACKEND = "audiobook-scan"


@dataclass(frozen=True, slots=True)
class AudiobookScan:
    """One read-only scan; ``profile`` is absent when qualification is refused."""

    result: ScanResult
    texts: SourceTexts
    profile: Profile | None
    metadata: Metadata
    native_keys: Mapping[str, str]
    tool: ToolIdentity


def validate_audiobook_scan_plan(
    plan: JobPlan, check_original: OriginalCheck
) -> str | None:
    if plan.backend != SCAN_BACKEND or plan.resources != SOURCE_RESOURCES:
        return "Scan execution context is unavailable"
    data = json.loads(plan.input_json)
    source_id, content_id, root = (
        data.get("source_id"),
        data.get("content_id"),
        data.get("root"),
    )
    if not all(
        isinstance(item, str) and item for item in (source_id, content_id, root)
    ):
        return "Scan context is invalid"
    path = Path(root)
    if not path.is_absolute() or not path.is_dir():
        return "Original source location is unavailable"
    return check_original(plan.provider, source_id, path)


def submit_audiobook_scan(
    queue: JobQueue,
    *,
    namespace: ProvisionalNamespace,
    path: Path,
    check_original: OriginalCheck,
    ffmpeg: ToolIdentity,
    decoder: Callable[..., int] = count_decoded_frames,
) -> str:
    """Submit one explicitly selected M4B source using shared queue resources."""
    if not path.is_absolute():
        raise ValueError("Audiobook source path must be absolute")
    path = path.absolute()
    root = path.parent
    asset = SourceAssetId(path.name)
    relative = Path(path.name)
    plan = JobPlan(
        namespace.provider,
        SCAN_BACKEND,
        SOURCE_RESOURCES,
        json.dumps(
            {
                "source_id": namespace.source_id,
                "content_id": namespace.content_id,
                "root": str(root),
            }
        ),
    )

    def run(submitted: JobPlan, context: JobContext) -> AudiobookScan:
        reason = validate_audiobook_scan_plan(submitted, check_original)
        if reason is not None:
            raise ValueError(reason)
        segments: list[Segment] = []
        audio: dict[str, AudioMetadata] = {}
        dependencies: dict[str, frozenset[SourceAssetId]] = {}
        fingerprints: dict[SourceAssetId, SourceFingerprint] = {}
        failures: dict[SourceAssetId, ScanFailure] = {}
        profile: Profile | None = None
        metadata = Metadata((), (), ())
        texts: dict[str, str] = {}
        native_keys: dict[str, str] = {}

        def report(count: int, *, done: bool = False) -> None:
            context.report(
                Progress(
                    stage="Scanning audiobook",
                    activity=str(asset),
                    stage_count=WorkCount(count),
                    overall_count=WorkCount(int(done), 1, reliable=True),
                ),
                meaningful=done or count > 0,
            )

        try:
            report(0)
            if not ffmpeg.aac_decoder:
                raise ToolUnavailable("Selected tool has no AAC decoder")
            source_path(root, relative)
            before_fingerprint = path.stat()
            fingerprint = fingerprint_file(
                path,
                cancelled=lambda: context.cancelled,
                report_bytes=report,
            )
            with open_stable_source(path) as (stream, size):
                profile = qualify(stream, size)
                metadata = extract_metadata(stream, size, profile)
            decoded_frames = decoder(
                ffmpeg.path, path, profile, cancelled=lambda: context.cancelled
            )
            try:
                after_decode = path.stat()
            except OSError as error:
                raise UnstableSourceError("Source path changed during scan") from error
            if (
                before_fingerprint.st_size != after_decode.st_size
                or before_fingerprint.st_mtime_ns != after_decode.st_mtime_ns
                or (
                    before_fingerprint.st_ino
                    and after_decode.st_ino
                    and before_fingerprint.st_ino != after_decode.st_ino
                )
            ):
                raise UnstableSourceError("Source changed during scan")
            if not (
                profile.presentation_frames
                <= decoded_frames
                <= profile.presentation_frames + 1023
            ):
                raise MalformedFormat(
                    "Decoded AAC frame count differs from presentation timeline"
                )
            try:
                source_path(root, relative)
            except OSError as error:
                raise UnstableSourceError("Source path changed during scan") from error
            if context.cancelled:
                raise ScanCancelled("Scan cancelled")

            audio_segment = Segment("audio")
            segments.append(audio_segment)
            channel_mask = 4 if profile.channels == 1 else 3
            audio[audio_segment.id] = AudioMetadata(
                "aac-lc",
                PCMFormat(
                    profile.rate,
                    profile.channels,
                    "f32",
                    profile.presentation_frames,
                    channel_mask,
                ),
                None,
            )
            for field in metadata.fields:
                segment = Segment(f"field:{field.native_key}")
                segments.append(segment)
                texts[segment.id] = field.text
                native_keys[segment.id] = field.native_key
            for ordinal, chapter in enumerate(metadata.chapters):
                segment = Segment(f"chapter:{ordinal}")
                segments.append(segment)
                texts[segment.id] = chapter.title
                native_keys[segment.id] = f"chapter:{ordinal}"
            dependencies = {segment.id: frozenset({asset}) for segment in segments}
            fingerprints[asset] = fingerprint
        except FingerprintCancelled as error:
            raise ScanCancelled(str(error)) from error
        except (UnsupportedFormat, ToolUnavailable) as error:
            failures[asset] = ScanFailure(ScanFailureKind.UNSUPPORTED, str(error))
        except MalformedFormat as error:
            failures[asset] = ScanFailure(ScanFailureKind.MALFORMED, str(error))
        except UnstableSourceError as error:
            failures[asset] = ScanFailure(ScanFailureKind.UNSTABLE, str(error))
        except OSError as error:
            failures[asset] = ScanFailure(ScanFailureKind.INACCESSIBLE, str(error))

        if context.cancelled:
            raise ScanCancelled("Scan cancelled")
        reason = validate_audiobook_scan_plan(submitted, check_original)
        if reason is not None:
            raise ValueError(reason)
        report(0, done=True)
        result = ScanResult(
            namespace.content_id,
            namespace.source_id,
            tuple(segments),
            audio,
            dependencies,
            fingerprints,
            failures,
            {},
        )
        return AudiobookScan(result, texts, profile, metadata, native_keys, ffmpeg)

    return queue.submit(plan, run)
