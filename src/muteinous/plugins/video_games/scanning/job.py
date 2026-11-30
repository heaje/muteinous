"""Scheduled AST scan job and provisional namespace coordination."""

import json
import time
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
from muteinous.plugins.video_games.formats.audio.ast import (
    AST_PCM16_ENCODING,
    AST_SIGNATURE,
    AST_SUFFIX,
    ASTReader,
    MalformedAST,
    UnstableAST,
    UnsupportedAST,
)
from muteinous.plugins.video_games.scanning.inventory import (
    ScanCancelled,
    enumerate_candidates,
    source_path,
)

AST_BACKEND = "native-ast"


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


def validate_ast_scan_plan(plan: JobPlan, check_original: OriginalCheck) -> str | None:
    """Route AST plans here from the shared queue's lightweight validator."""
    if plan.backend != AST_BACKEND or plan.resources != SOURCE_RESOURCES:
        return "AST scan execution context is unavailable"
    data = json.loads(plan.input_json)
    source_id = data.get("source_id")
    content_id = data.get("content_id")
    root = data.get("root")
    if (
        not isinstance(source_id, str)
        or not source_id
        or not isinstance(content_id, str)
        or not content_id
        or not isinstance(root, str)
    ):
        return "AST scan context is invalid"
    path = Path(root)
    if not path.is_absolute() or not path.is_dir():
        return "Original source location is unavailable"
    return check_original(plan.provider, source_id, path)


def submit_ast_scan(
    queue: JobQueue,
    *,
    namespace: ProvisionalNamespace,
    root: Path,
    check_original: OriginalCheck,
) -> str:
    """Inventory and scan standalone AST originals in the selected installation.

    Retain the plugin-issued namespace for the same verified original context.
    The caller must establish original provenance; the scan never infers it
    from a path. No cross-installation equivalence, backup resolution, speech
    assessment or persistence runs here. Cancellation publishes no result.
    """
    root = root.absolute()
    plan = JobPlan(
        namespace.provider,
        AST_BACKEND,
        SOURCE_RESOURCES,
        json.dumps(
            {
                "source_id": namespace.source_id,
                "content_id": namespace.content_id,
                "root": str(root),
            }
        ),
    )

    def run(submitted: JobPlan, context: JobContext) -> ScanResult:
        reason = validate_ast_scan_plan(submitted, check_original)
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
            suffixes=frozenset({AST_SUFFIX}),
            signature=AST_SIGNATURE,
        )
        total = len(selected)
        for index, relative in enumerate(selected):
            if context.cancelled:
                raise ScanCancelled("Scan cancelled")
            asset = SourceAssetId(relative.as_posix())
            hasher = SourceHasher()
            last_report = time.monotonic()

            def report(count: int, *, done: bool = False) -> None:
                context.report(
                    Progress(
                        stage="Scanning AST",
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
                    reader = ASTReader(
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
            except UnsupportedAST as error:
                failures[asset] = ScanFailure(ScanFailureKind.UNSUPPORTED, str(error))
            except MalformedAST as error:
                failures[asset] = ScanFailure(ScanFailureKind.MALFORMED, str(error))
            except (UnstableAST, UnstableSourceError) as error:
                failures[asset] = ScanFailure(ScanFailureKind.UNSTABLE, str(error))
            except OSError as error:
                failures[asset] = ScanFailure(ScanFailureKind.INACCESSIBLE, str(error))
            else:
                segment = Segment(f"ast:{asset}")
                segments.append(segment)
                audio[segment.id] = AudioMetadata(
                    AST_PCM16_ENCODING, reader.info, reader.metadata.loop
                )
                dependencies[segment.id] = frozenset({asset})
                fingerprints[asset] = hasher.fingerprint()
            report(hasher.bytes_read, done=True)
        if context.cancelled:
            raise ScanCancelled("Scan cancelled")
        reason = validate_ast_scan_plan(submitted, check_original)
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
