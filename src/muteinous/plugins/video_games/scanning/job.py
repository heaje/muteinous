"""Scheduled installation scan job and provisional namespace coordination."""

import json
import time
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from uuid import uuid4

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
    open_stable_source,
)
from muteinous.infrastructure.sources.scheduled import SOURCE_RESOURCES, OriginalCheck
from muteinous.models.segment import Segment
from muteinous.models.source import SourceAssetId, SourceFingerprint
from muteinous.plugins.video_games.formats.audio.base import AudioFormat
from muteinous.plugins.video_games.formats.audio.supported import AUDIO_FORMATS
from muteinous.plugins.video_games.formats.errors import (
    MalformedFormat,
    UnsupportedFormat,
)
from muteinous.plugins.video_games.scanning.inventory import (
    ScanCancelled,
    enumerate_candidates,
    source_path,
)

SCAN_BACKEND = "installation-scan"


@dataclass(frozen=True, slots=True)
class ProvisionalNamespace:
    """Plugin-issued provisional namespace for one verified original context.

    The caller retains this allocation across rescans of that context. No
    automatic cross-context equivalence is established by this token.
    """

    provider: str
    source_id: str
    content_id: str = field(
        default_factory=lambda: f"provisional:{uuid4()}", init=False
    )


def validate_scan_plan(plan: JobPlan, check_original: OriginalCheck) -> str | None:
    """Route scan plans from the shared queue's lightweight validator."""
    if plan.backend != SCAN_BACKEND or plan.resources != SOURCE_RESOURCES:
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
) -> str:
    """Inventory and scan supported standalone audio originals in one job.

    Retain the plugin-issued namespace for the same verified original context.
    The caller must establish original provenance; the scan never infers it
    from a path. No cross-installation equivalence, backup resolution, speech
    assessment or persistence runs here. Cancellation publishes no result.
    """
    root = root.absolute()
    formats = tuple(formats)
    plan = JobPlan(
        namespace.provider,
        SCAN_BACKEND,
        SOURCE_RESOURCES,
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
        for index, (relative, fmt) in enumerate(selected):
            if context.cancelled:
                raise ScanCancelled("Scan cancelled")
            asset = SourceAssetId(relative.as_posix())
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

            report(0)
            try:
                path = source_path(root, relative)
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
            except UnstableSourceError as error:
                failures[asset] = ScanFailure(ScanFailureKind.UNSTABLE, str(error))
            except OSError as error:
                failures[asset] = ScanFailure(ScanFailureKind.INACCESSIBLE, str(error))
            else:
                segment = Segment(f"{fmt.id}:{asset}")
                segments.append(segment)
                audio[segment.id] = AudioMetadata(
                    reader.native_encoding, reader.info, reader.loop
                )
                dependencies[segment.id] = frozenset({asset})
                fingerprints[asset] = hasher.fingerprint()
            report(hasher.bytes_read, done=True)
        if context.cancelled:
            raise ScanCancelled("Scan cancelled")
        reason = validate_scan_plan(submitted, check_original)
        if reason is not None:
            raise ValueError(reason)
        return ScanResult(
            namespace.content_id,
            namespace.source_id,
            tuple(segments),
            audio,
            dependencies,
            fingerprints,
            failures,
            enumeration_failures,
        )

    return queue.submit(plan, run)
