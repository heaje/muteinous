"""Scan one explicitly selected real M4B and emit sanitized JSON only."""

from __future__ import annotations

import argparse
import hashlib
import json
import time
from fractions import Fraction
from importlib import import_module
from pathlib import Path
from typing import Callable, cast

from muteinous.infrastructure.jobs.queue import JobQueue, JobState
from muteinous.infrastructure.storage.scan_persistence import ProvisionalNamespace
from muteinous.models.source import SourceAssetId
from muteinous.plugins.audiobooks.scan import (
    SCAN_BACKEND,
    AudiobookScan,
    submit_audiobook_scan,
    validate_audiobook_scan_plan,
)
from muteinous.plugins.audiobooks.tools import ToolIdentity, identify_tool


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for block in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _peak_rss_bytes() -> int | None:
    try:
        psutil = import_module("psutil")
        process = psutil.Process()
        return int(process.memory_info().peak_wset)
    except ImportError, AttributeError:
        try:
            resource = import_module("resource")
            value = int(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
            return value if value > 10**10 else value * 1024
        except ImportError, AttributeError, OSError:
            return None


def _scan(tool: ToolIdentity, source: Path) -> tuple[AudiobookScan, int | None]:
    def original(provider: str, source_id: str, root: Path) -> str | None:
        return (
            None
            if provider == "audiobooks" and source_id == source.name
            else "not original"
        )

    queue = JobQueue(
        lambda plan: (
            validate_audiobook_scan_plan(plan, original)
            if plan.backend == SCAN_BACKEND
            else None
        )
    )
    decoded: list[int] = []

    def decoder(*args: object, **kwargs: object) -> int:
        from muteinous.plugins.audiobooks.decode import count_decoded_frames

        frames = cast(Callable[..., int], count_decoded_frames)(*args, **kwargs)
        decoded.append(frames)
        return frames

    try:
        job = submit_audiobook_scan(
            queue,
            namespace=ProvisionalNamespace("audiobooks", source.name),
            path=source,
            check_original=original,
            ffmpeg=tool,
            decoder=decoder,
        )
        if not queue.drain(120):
            raise RuntimeError("scan timed out")
        snapshot = queue.snapshot(job)
        if snapshot.state != JobState.COMPLETED:
            raise RuntimeError("scan job did not complete")
        scan = cast(AudiobookScan, snapshot.result)
        return scan, decoded[0] if decoded else None
    finally:
        queue.close()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ffmpeg", type=Path)
    parser.add_argument("book", type=Path)
    args = parser.parse_args()
    if not args.ffmpeg.is_absolute() or not args.book.is_absolute():
        print(
            json.dumps({"error": "relative paths are not accepted"}, ensure_ascii=True)
        )
        return 2
    source = args.book
    try:
        tool = identify_tool(args.ffmpeg)
        before_stat = source.stat()
        before = {
            "sha256": _sha256(source),
            "size": before_stat.st_size,
            "mtime_ns": before_stat.st_mtime_ns,
        }
        started = time.perf_counter()
        scan, decoded_frames = _scan(tool, source)
        elapsed = time.perf_counter() - started
        after_stat = source.stat()
        after = {
            "sha256": _sha256(source),
            "size": after_stat.st_size,
            "mtime_ns": after_stat.st_mtime_ns,
        }
        changed = before != after
        output: dict[str, object] = {"source_before": before, "source_after": after}
        if changed:
            output["error"] = "source changed during scan"
            print(json.dumps(output, ensure_ascii=True))
            return 1
        failure = scan.result.failures.get(SourceAssetId(source.name))
        if failure is not None:
            output["refusal"] = {"kind": failure.kind.value, "reason": failure.detail}
            print(json.dumps(output, ensure_ascii=True))
            return 2
        profile = scan.profile
        if profile is None:
            output["error"] = "scan completed without a qualified profile"
            print(json.dumps(output, ensure_ascii=True))
            return 1
        output["profile"] = {
            "sample_rate": profile.rate,
            "channels": profile.channels,
            "presentation_frames": profile.presentation_frames,
            "decoded_frames": decoded_frames,
            "duration_seconds": float(
                Fraction(profile.presentation_frames, profile.rate)
            ),
            "chapter_count": len(scan.metadata.chapters),
            "chapter_start_seconds": [
                float(chapter.start) for chapter in scan.metadata.chapters
            ],
            "artwork_present": bool(scan.metadata.artwork),
            "artwork_type_flags": [
                artwork.type_flag for artwork in scan.metadata.artwork
            ],
            "metadata_fields": {
                field.native_key: len(field.text) for field in scan.metadata.fields
            },
        }
        output["scan_elapsed_seconds"] = elapsed
        output["peak_rss_bytes"] = _peak_rss_bytes()
        print(json.dumps(output, ensure_ascii=True))
        return 0
    except OSError, RuntimeError, ValueError:
        print(json.dumps({"error": "scan could not be completed"}, ensure_ascii=True))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
