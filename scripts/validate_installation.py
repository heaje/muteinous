"""Maintainer-run, local-only validation of one caller-confirmed installation.

The caller asserts that ``--root`` is an unmodified original; this script never
infers provenance. Output must stay outside the repository and installation.
Models resolve offline from an existing models root: this script never
downloads models and never passes download or activation approvals.
The required ``--tools-root`` supplies an already-installed Windows x64
vgmstream decoder; this script never downloads the decoder.

``occurrences.jsonl`` contains installation paths and transcripts. It is local
only and must never be committed.

Reported working-set peaks are process-lifetime peaks and include earlier
phases.
"""

from __future__ import annotations

import argparse
import ctypes
import json
import os
import platform
import stat
import sys
import time
from collections import Counter
from pathlib import Path
from statistics import median
from typing import Any

from muteinous.core.scan import ScanFailure, ScanResult
from muteinous.core.speech.analysis import SpeechAssessmentKind
from muteinous.core.speech.results import SpeechScanResult, speech_coverage
from muteinous.infrastructure.inference.models import ModelStore
from muteinous.infrastructure.inference.pipeline import (
    build_speech_pipeline,
    plan_speech_analysis,
)
from muteinous.infrastructure.jobs.queue import JobPlan, JobQueue, JobState
from muteinous.infrastructure.persistence.performance_settings import (
    PerformanceSettings,
    recommend_settings,
    resolve_workers,
)
from muteinous.infrastructure.platform.hardware import detect_hardware
from muteinous.infrastructure.storage.scan_persistence import ProvisionalNamespace
from muteinous.infrastructure.tools import ToolUnavailable
from muteinous.infrastructure.tools.vgmstream import managed_decoder
from muteinous.infrastructure.tools.vgmstream_store import VgmstreamStore
from muteinous.plugins.video_games.discovery.service import (
    discover_installations,
    select_folder,
)
from muteinous.plugins.video_games.formats.audio.supported import audio_formats
from muteinous.plugins.video_games.scanning.inventory import enumerate_candidates
from muteinous.plugins.video_games.scanning.job import (
    submit_scan,
    validate_scan_plan,
)
from muteinous.plugins.video_games.scanning.speech import (
    submit_speech_analysis,
    validate_speech_plan,
)


def _arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--tools-root", required=True, type=Path)
    parser.add_argument("--models-root", type=Path)
    parser.add_argument("--scan-only", action="store_true")
    parser.add_argument("--threads", type=int)
    parser.add_argument("--workers", type=int)
    parser.add_argument("--label", default="")
    args = parser.parse_args()
    if args.threads is not None and args.threads <= 0:
        parser.error("--threads must be positive")
    if args.workers is not None and args.workers <= 0:
        parser.error("--workers must be positive")
    if not args.scan_only and args.models_root is None:
        parser.error("--models-root is required unless --scan-only")
    return args


def _validate_paths(root_path: Path, output_path: Path) -> tuple[Path, Path]:
    if not root_path.is_dir():
        raise ValueError("--root must be an existing directory")
    root = root_path.resolve()
    output = output_path.resolve()
    for boundary, message in (
        (root, "--out must resolve outside --root"),
        (
            Path(__file__).resolve().parents[1],
            "--out must resolve outside the repository root",
        ),
    ):
        try:
            output.relative_to(boundary)
        except ValueError:
            continue
        raise ValueError(message)
    return root, output


def _memory_peak_bytes() -> int | None:
    if os.name != "nt":
        return None
    from ctypes import wintypes

    class Counters(ctypes.Structure):
        _fields_ = [
            ("cb", wintypes.DWORD),
            ("PageFaultCount", wintypes.DWORD),
            ("PeakWorkingSetSize", ctypes.c_size_t),
            ("WorkingSetSize", ctypes.c_size_t),
            ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
            ("QuotaPagedPoolUsage", ctypes.c_size_t),
            ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
            ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
            ("PagefileUsage", ctypes.c_size_t),
            ("PeakPagefileUsage", ctypes.c_size_t),
        ]

    psapi, kernel = ctypes.WinDLL("Psapi.dll"), ctypes.WinDLL("Kernel32.dll")
    kernel.GetCurrentProcess.restype = wintypes.HANDLE
    kernel.GetCurrentProcess.argtypes = []
    psapi.GetProcessMemoryInfo.argtypes = [
        wintypes.HANDLE,
        ctypes.POINTER(Counters),
        wintypes.DWORD,
    ]
    psapi.GetProcessMemoryInfo.restype = wintypes.BOOL
    counters = Counters()
    counters.cb = ctypes.sizeof(counters)
    if not psapi.GetProcessMemoryInfo(
        kernel.GetCurrentProcess(), ctypes.byref(counters), counters.cb
    ):
        return None
    return int(counters.PeakWorkingSetSize)


def _short_reason(error: Exception) -> str:
    text = str(error).replace("\r", " ").replace("\n", " ").strip()
    return text[:240] or type(error).__name__


def _counts(failures: Any) -> dict[str, int]:
    return dict(sorted(Counter(item.kind.value for item in failures.values()).items()))


def _stat_walk(root: Path, formats: tuple[Any, ...]) -> dict[str, Any]:
    directories = regular = suffix_claimed = 0
    suffixes = {suffix.casefold() for fmt in formats for suffix in fmt.suffixes}
    pending = [root]
    while pending:
        directory = pending.pop()
        try:
            with os.scandir(directory) as entries:
                for entry in entries:
                    try:
                        info = entry.stat(follow_symlinks=False)
                        if (
                            getattr(info, "st_file_attributes", 0)
                            & stat.FILE_ATTRIBUTE_REPARSE_POINT
                        ):
                            continue
                        if stat.S_ISDIR(info.st_mode):
                            directories += 1
                            pending.append(Path(entry.path))
                        elif stat.S_ISREG(info.st_mode):
                            regular += 1
                            if Path(entry.name).suffix.casefold() in suffixes:
                                suffix_claimed += 1
                    except OSError:
                        continue
        except OSError:
            continue
    return {
        "regular_files": regular,
        "directories": directories,
        "suffix_claimed_regular_files": suffix_claimed,
        "head_reads_derived": regular,
        "note": "Content-first inventory opens each ordinary regular file once for a head; suffix claims are fallback classification.",
    }


def _wait(queue: JobQueue, job_id: str, operation: str) -> Any:
    if not queue.drain(24 * 60 * 60):
        raise RuntimeError(f"{operation} timed out: {queue.snapshot(job_id)}")
    snapshot = queue.snapshot(job_id)
    if snapshot.state != JobState.COMPLETED:
        raise RuntimeError(
            f"{operation} did not complete: {snapshot.state}: {snapshot.detail}"
        )
    return snapshot.result


def _run(args: argparse.Namespace) -> int:
    decoder_store = VgmstreamStore(args.tools_root)
    try:
        decoder_store.resolve()
    except ToolUnavailable as error:
        raise ToolUnavailable(
            "Decoder unavailable. Expected tools/vgmstream/r2168/vgmstream-cli.exe "
            "under --tools-root; this script never downloads it. Cause: "
            f"{error}"
        ) from error
    formats = audio_formats(managed_decoder(decoder_store.resolve))
    root, out = _validate_paths(args.root, args.out)
    out.mkdir(parents=True, exist_ok=True)
    discovery_start = time.perf_counter()
    discovery = discover_installations()
    discovery_elapsed = time.perf_counter() - discovery_start
    matching = None
    for candidate in discovery.candidates:
        try:
            if os.path.samefile(candidate.path, root):
                matching = candidate
                break
        except OSError:
            continue
    manual_used = matching is None
    if manual_used:
        select_folder(root)

    def original(_provider: str, _source: str, path: Path) -> str | None:
        return None if path.is_dir() else "original directory is unavailable"

    def validate(plan: JobPlan) -> str | None:
        if plan.backend == "installation-scan":
            return validate_scan_plan(plan, original)
        if plan.backend == "speech-analysis":
            return validate_speech_plan(plan, original, lambda _p: None)
        if plan.backend == "validation-enumeration":
            data = json.loads(plan.input_json)
            return original(plan.provider, data["source_id"], Path(data["root"]))
        return "Unknown validation backend"

    queue = JobQueue(validate)
    summary: dict[str, Any] = {
        "environment": {
            "python": platform.python_version(),
            "platform": platform.platform(),
            "cpu_count": os.cpu_count(),
            "performance_overrides": {
                "threads": args.threads,
                "workers": args.workers,
            },
            "label": args.label,
        },
        "local_only_files": {
            "occurrences.jsonl": "Contains game paths and transcripts; local only and must never be committed."
        },
        "discovery": {
            "wall_seconds": discovery_elapsed,
            "candidate_count": len(discovery.candidates),
            "issue_count": len(discovery.issues),
            "truncated": discovery.truncated,
            "root_matched": matching is not None,
            "matched_sources": None if matching is None else list(matching.sources),
            "manual_intake_used": manual_used,
        },
    }
    try:
        enumeration_failures: dict[str, ScanFailure] = {}
        enumeration_result: list[tuple[Path, Any]] = []

        def enumerate_worker(_plan: JobPlan, context: Any) -> object:
            nonlocal enumeration_result
            enumeration_result = enumerate_candidates(
                root, context, enumeration_failures, kinds=formats
            )
            return enumeration_result, enumeration_failures

        enum_plan = JobPlan(
            "video-games",
            "validation-enumeration",
            json.dumps({"root": str(root), "source_id": "local-validation"}),
        )
        enum_started = time.perf_counter()
        enum_id = queue.submit(enum_plan, enumerate_worker)
        _wait(queue, enum_id, "Standalone enumeration")
        enum_snapshot = queue.snapshot(enum_id)
        by_format: dict[str, dict[str, int]] = {}
        for relative, fmt in enumeration_result:
            counts = by_format.setdefault(fmt.id, {"by_suffix": 0, "by_head": 0})
            counts[
                "by_suffix" if relative.suffix.casefold() in fmt.suffixes else "by_head"
            ] += 1
        summary["enumeration"] = {
            "wall_seconds": time.perf_counter() - enum_started,
            "entries_examined": None
            if enum_snapshot.progress.stage_count is None
            else enum_snapshot.progress.stage_count.completed,
            "candidates_by_format": by_format,
            "failures_by_kind": _counts(enumeration_failures),
            "stat_only_walk": _stat_walk(root, formats),
        }

        namespace = ProvisionalNamespace("video-games", "local-validation")
        scan_started = time.perf_counter()
        scan_id = submit_scan(
            queue,
            namespace=namespace,
            root=root,
            check_original=original,
            formats=formats,
        )
        scan_value = _wait(queue, scan_id, "Scan")
        if not isinstance(scan_value, ScanResult):
            raise RuntimeError("Scan job returned no result")
        scan = scan_value
        scan_wall = time.perf_counter() - scan_started
        durations = [metadata.duration for metadata in scan.audio.values()]
        format_counts = Counter(
            segment.id.split(":", 1)[0] for segment in scan.segments
        )
        encodings = Counter(
            metadata.native_encoding for metadata in scan.audio.values()
        )
        audio_specs = Counter(
            (metadata.pcm.rate, metadata.pcm.channels, metadata.pcm.representation)
            for metadata in scan.audio.values()
        )
        reader_reasons = Counter(
            f"{failure.kind.value}: {failure.detail}"
            for failure in [
                *scan.failures.values(),
                *scan.enumeration_failures.values(),
            ]
            if failure.kind.value in {"unsupported", "malformed"}
        )
        summary["scan"] = {
            "wall_seconds": scan_wall,
            "process_peak_working_set_bytes": _memory_peak_bytes(),
            "memory_note": "Process-lifetime peak working set at the end of this phase (includes earlier phases); run with --scan-only in a separate process for a scan-only peak.",
            "segment_count_by_format": dict(sorted(format_counts.items())),
            "complete": scan.complete,
            "asset_failures_by_kind": _counts(scan.failures),
            "enumeration_failures_by_kind": _counts(scan.enumeration_failures),
            "reader_failure_reasons": dict(sorted(reader_reasons.items())),
            "occurrences_by_native_encoding": dict(sorted(encodings.items())),
            "occurrences_by_rate_channels_representation": {
                f"{rate}/{channels}/{representation}": count
                for (rate, channels, representation), count in sorted(
                    audio_specs.items()
                )
            },
            "decoded_duration_seconds": {
                "total": sum(durations),
                "median": median(durations) if durations else None,
                "max": max(durations) if durations else None,
            },
            "verified_source_bytes": sum(
                os.stat(root / str(asset)).st_size for asset in scan.fingerprints
            ),
            "verified_source_bytes_note": "Sum of stat sizes for scanned assets with verified fingerprints.",
        }
        speech_result: SpeechScanResult | None = None
        if not args.scan_only:
            assert args.models_root is not None
            store = ModelStore(args.models_root)
            plan = plan_speech_analysis(store)
            hardware = detect_hardware()
            performance = PerformanceSettings(
                recommend_settings(hardware),
                worker_override=args.workers,
                threads_override=args.threads,
            )
            occurrence_count = sum(
                len(scan.dependencies[segment.id]) for segment in scan.segments
            )
            resolved = resolve_workers(
                performance, occurrence_count, hardware.logical_cpu_count
            )
            model_started = time.perf_counter()
            pipeline = build_speech_pipeline(
                plan,
                store,
                threads=resolved.threads_per_worker,
            )
            model_wall = time.perf_counter() - model_started
            speech_started = time.perf_counter()
            speech_id = submit_speech_analysis(
                queue,
                namespace=namespace,
                scan=scan,
                root=root,
                check_original=original,
                plan=plan,
                performance=performance,
                logical_cpu_count=hardware.logical_cpu_count,
                pipeline_factory=lambda _plan: pipeline,
                models_available=lambda _p: None,
                formats=formats,
            )
            speech_value = _wait(queue, speech_id, "Speech analysis")
            if not isinstance(speech_value, SpeechScanResult):
                raise RuntimeError("Speech job returned no result")
            speech_result = speech_value
            speech_wall = time.perf_counter() - speech_started
            coverage = dict(speech_coverage(scan, speech_result))
            assessment_durations: dict[str, float] = {}
            for segment_id, assessment in speech_result.assessments.items():
                kind = assessment.kind.value
                assessment_durations[kind] = (
                    assessment_durations.get(kind, 0.0)
                    + scan.audio[segment_id].duration
                )
            recognized = assessment_durations.get(
                SpeechAssessmentKind.SPEECH_RECOGNIZED.value, 0.0
            ) + assessment_durations.get(
                SpeechAssessmentKind.NO_SPEECH_RECOGNIZED.value, 0.0
            )
            word_count = sum(
                len(result.words) for result in speech_result.analyses.values()
            )
            unaligned = sum(
                word.start is None or word.end is None
                for result in speech_result.analyses.values()
                for word in result.words
            )
            details = Counter(
                (
                    assessment.detail.partition(":")[0]
                    if assessment.detail
                    else "unknown"
                )
                for assessment in speech_result.assessments.values()
                if assessment.kind == SpeechAssessmentKind.FAILED
            )
            summary["speech"] = {
                "model_load_wall_seconds": model_wall,
                "wall_seconds": speech_wall,
                "workers": resolved.workers,
                "threads": resolved.threads_per_worker,
                "process_peak_working_set_bytes": _memory_peak_bytes(),
                "memory_note": "Process-lifetime peak working set at the end of this phase (includes earlier phases); run with --scan-only in a separate process for a scan-only peak.",
                "coverage": coverage,
                "assessment_counts_by_kind": dict(
                    sorted(
                        Counter(
                            item.kind.value
                            for item in speech_result.assessments.values()
                        ).items()
                    )
                ),
                "decoded_duration_seconds_by_assessment_kind": dict(
                    sorted(assessment_durations.items())
                ),
                "recognized_duration_seconds": recognized,
                "rtf": speech_wall / recognized if recognized else None,
                "rtf_definition": "Speech job wall time divided by total duration of speech-recognized and no-speech-recognized clips.",
                "bounded_outputs": sum(
                    item.bounded_output for item in speech_result.assessments.values()
                ),
                "words_total": word_count,
                "unaligned_words_total": unaligned,
                "failed_assessments_by_error_type": dict(sorted(details.items())),
            }
        else:
            summary["speech"] = None
        rows: list[dict[str, Any]] = []
        for segment in scan.segments:
            metadata = scan.audio[segment.id]
            analysis = (
                None
                if speech_result is None
                else speech_result.analyses.get(segment.id)
            )
            row_assessment = (
                None
                if speech_result is None
                else speech_result.assessments.get(segment.id)
            )
            words = () if analysis is None else analysis.words
            rows.append(
                {
                    "segment_id": segment.id,
                    "format": segment.id.split(":", 1)[0],
                    "native_encoding": metadata.native_encoding,
                    "rate": metadata.pcm.rate,
                    "channels": metadata.pcm.channels,
                    "representation": metadata.pcm.representation,
                    "duration": metadata.duration,
                    "assessment_kind": None
                    if row_assessment is None
                    else row_assessment.kind.value,
                    "detail": None if row_assessment is None else row_assessment.detail,
                    "transcript": None if analysis is None else analysis.transcript,
                    "word_count": len(words),
                    "unaligned_word_count": sum(
                        word.start is None or word.end is None for word in words
                    ),
                }
            )
        for asset, failure in scan.failures.items():
            rows.append(
                {
                    "failure_kind": failure.kind.value,
                    "reason": failure.detail,
                    "asset_id": str(asset),
                }
            )
        for asset_path, failure in scan.enumeration_failures.items():
            rows.append(
                {
                    "failure_kind": failure.kind.value,
                    "reason": failure.detail,
                    "asset_id": asset_path,
                }
            )
        with (out / "occurrences.jsonl").open(
            "w", encoding="utf-8", newline="\n"
        ) as handle:
            for row in rows:
                handle.write(
                    json.dumps(row, ensure_ascii=False, allow_nan=False) + "\n"
                )
        (out / "summary.json").write_text(
            json.dumps(summary, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
            encoding="utf-8",
        )
        print(json.dumps(summary, ensure_ascii=False, allow_nan=False))
        return 0
    finally:
        queue.close()


if __name__ == "__main__":
    try:
        sys.exit(_run(_arguments()))
    except Exception as error:
        print(_short_reason(error), file=sys.stderr)
        sys.exit(2)
