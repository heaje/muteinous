"""Explicit selected-original AST scans using the existing shared job queue."""

import json
import os
import stat
import time
from collections.abc import Iterable
from pathlib import Path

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

from .ast import ASTCancelled, ASTReader, MalformedAST, UnstableAST, UnsupportedAST

AST_BACKEND = "native-ast"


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


def _ordinary(path: Path, *, directory: bool) -> None:
    info = path.lstat()
    expected = stat.S_ISDIR if directory else stat.S_ISREG
    if not expected(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400:
        raise OSError("Not an ordinary source path")


def _source_path(root: Path, relative: Path) -> Path:
    if relative.is_absolute() or relative.anchor or not relative.parts:
        raise OSError("Asset path must be relative to the original root")
    if ".." in relative.parts or any("\x00" in part for part in relative.parts):
        raise OSError("Asset path traverses outside the original root")
    _ordinary(root, directory=True)
    path = root
    for index, part in enumerate(relative.parts):
        if os.name == "nt" and os.path.isreserved(part):
            raise OSError("Reserved source path")
        path = path / part
        _ordinary(path, directory=index < len(relative.parts) - 1)
    try:
        path.resolve(strict=True).relative_to(root.resolve(strict=True))
    except (ValueError, RuntimeError) as error:
        raise OSError("Invalid original source path") from error
    return path


def submit_ast_scan(
    queue: JobQueue,
    *,
    provider: str,
    source_id: str,
    content_id: str,
    root: Path,
    relative_paths: Iterable[Path],
    check_original: OriginalCheck,
) -> str:
    """Scan a frozen selection of candidate standalone AST originals.

    The caller must establish original provenance for the actual selection
    and a compatible occurrence namespace; neither is inferred from paths.
    Relative native paths identify occurrences within that namespace. No
    discovery, backup resolution, speech assessment or persistence runs here.
    A completed job may return an incomplete scan; cancelled jobs publish no
    result. Completeness covers only the selected candidates.
    """
    root = root.absolute()
    selected = tuple(dict.fromkeys(relative_paths))
    plan = JobPlan(
        provider,
        AST_BACKEND,
        SOURCE_RESOURCES,
        json.dumps(
            {"source_id": source_id, "content_id": content_id, "root": str(root)}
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
        total = len(selected)
        for index, relative in enumerate(selected):
            if context.cancelled:
                raise ASTCancelled("AST scan cancelled")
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
                            index + int(done), total, reliable=True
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
                path = _source_path(root, relative)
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
                    _source_path(root, relative)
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
                    "ast-pcm-s16be-planar", reader.info, reader.metadata.loop
                )
                dependencies[segment.id] = frozenset({asset})
                fingerprints[asset] = hasher.fingerprint()
            report(hasher.bytes_read, done=True)
        if context.cancelled:
            raise ASTCancelled("AST scan cancelled")
        reason = validate_ast_scan_plan(submitted, check_original)
        if reason is not None:
            raise ValueError(reason)
        return ScanResult(
            content_id,
            source_id,
            tuple(segments),
            audio,
            dependencies,
            fingerprints,
            failures,
        )

    return queue.submit(plan, run)
