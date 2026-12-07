"""Profile production speech-job overhead against the local harness loop."""

from __future__ import annotations

import argparse
import gc
import importlib
import json
import pstats
import sys
import threading
import time
from dataclasses import replace
from pathlib import Path
from typing import Any

from common import (
    analyze_occurrence,
    build_pipeline,
    sampled,
    scan_root,
)

from muteinous.infrastructure.inference.devices import Automatic
from muteinous.infrastructure.inference.models import ModelStore
from muteinous.infrastructure.inference.pipeline import (
    build_speech_pipeline,
    plan_speech_analysis,
)
from muteinous.infrastructure.jobs.queue import JobContext, JobQueue, JobState
from muteinous.infrastructure.persistence.performance_settings import (
    PerformanceSettings,
    RecommendedSettings,
)
from muteinous.infrastructure.storage.scan_persistence import ProvisionalNamespace
from muteinous.plugins.video_games.formats.audio.supported import AUDIO_FORMATS
from muteinous.plugins.video_games.scanning.job import submit_scan
from muteinous.plugins.video_games.scanning.speech import (
    submit_speech_analysis,
    validate_speech_plan,
)

_script_directory = str(Path(__file__).resolve().parent)


def load_cprofile() -> Any:
    path_position = sys.path.index(_script_directory)
    sys.path.pop(path_position)
    try:
        return importlib.import_module("cProfile")
    finally:
        sys.path.insert(path_position, _script_directory)


class TimedContext:
    def __init__(self, context: JobContext, stats: dict[str, Any]) -> None:
        self.context = context
        self.stats = stats

    @property
    def cancelled(self) -> bool:
        return self.context.cancelled

    def wait_cancelled(self, timeout: float | None = None) -> bool:
        return self.context.wait_cancelled(timeout)

    def report(self, *args: Any, **kwargs: Any) -> None:
        started = time.perf_counter()
        try:
            self.context.report(*args, **kwargs)
        finally:
            self.stats["progress_report_seconds"] += time.perf_counter() - started
            self.stats["progress_report_calls"] += 1

    def heartbeat(self) -> None:
        self.context.heartbeat()


class ProbeQueue(JobQueue):
    def __init__(self, *args: Any, profile_worker: bool, **kwargs: Any) -> None:
        self.profile_worker = profile_worker
        self.profiler = load_cprofile().Profile()
        self.worker_stats: dict[str, Any] = {
            "progress_report_seconds": 0.0,
            "progress_report_calls": 0,
            "worker_wall_seconds": 0.0,
        }
        super().__init__(*args, **kwargs)

    def submit(self, plan: Any, worker: Any) -> str:
        def measured(job_plan: Any, context: JobContext) -> Any:
            started = time.perf_counter()
            self.worker_stats["worker_ident"] = threading.get_ident()
            proxy = TimedContext(context, self.worker_stats)
            try:
                if self.profile_worker:
                    self.profiler.enable()
                return worker(job_plan, proxy)
            finally:
                if self.profile_worker:
                    self.profiler.disable()
                self.worker_stats["worker_wall_seconds"] = time.perf_counter() - started

        return super().submit(plan, measured)


def scan_snapshot(root: Path, selected: list[Any]) -> tuple[Any, ProvisionalNamespace]:
    namespace = ProvisionalNamespace("speech-throughput", "local-corpus")

    def original(_provider: str, _source: str, path: Path) -> str | None:
        return None if path.is_dir() else "source root unavailable"

    scan_queue = JobQueue(lambda _plan: None)
    try:
        job_id = submit_scan(
            scan_queue,
            namespace=namespace,
            root=root,
            check_original=original,
            formats=AUDIO_FORMATS,
        )
        if (
            not scan_queue.drain(3600)
            or scan_queue.snapshot(job_id).state != JobState.COMPLETED
        ):
            raise RuntimeError("Production scan for overhead profiling failed")
        full_scan = scan_queue.snapshot(job_id).result
    finally:
        scan_queue.close()

    keep = {item.segment_id for item in selected}
    segments = tuple(segment for segment in full_scan.segments if segment.id in keep)
    audio = {key: value for key, value in full_scan.audio.items() if key in keep}
    dependencies = {
        key: value for key, value in full_scan.dependencies.items() if key in keep
    }
    assets = set().union(*dependencies.values()) if dependencies else set()
    subset = replace(
        full_scan,
        segments=segments,
        audio=audio,
        dependencies=dependencies,
        fingerprints={
            key: value for key, value in full_scan.fingerprints.items() if key in assets
        },
    )
    return subset, namespace


def run_job(
    *,
    args: argparse.Namespace,
    subset: Any,
    namespace: ProvisionalNamespace,
    root: Path,
    profiled: bool,
) -> dict[str, Any]:
    def original(_provider: str, _source: str, path: Path) -> str | None:
        return None if path.is_dir() else "source root unavailable"

    store = ModelStore(args.models_root)
    plan = plan_speech_analysis(Automatic(), store, whisper_tool=None)
    validation_seconds = 0.0

    def validator(job_plan: Any) -> str | None:
        nonlocal validation_seconds
        started = time.perf_counter()
        result = validate_speech_plan(job_plan, original, lambda _plan: None)
        validation_seconds += time.perf_counter() - started
        return result

    queue = ProbeQueue(validator, profile_worker=profiled)
    gc_clock = threading.local()
    gc_total = [0.0]

    def gc_callback(phase: str, _info: dict[str, Any]) -> None:
        if threading.get_ident() != queue.worker_stats.get("worker_ident"):
            return
        if phase == "start":
            gc_clock.started = time.perf_counter()
        elif hasattr(gc_clock, "started"):
            gc_total[0] += time.perf_counter() - gc_clock.started
            del gc_clock.started

    gc.callbacks.append(gc_callback)
    factory_seconds = 0.0

    def factory(selected_plan: Any) -> Any:
        nonlocal factory_seconds
        started = time.perf_counter()
        result = build_speech_pipeline(
            selected_plan,
            store,
            whisper_tool=None,
            scratch_dir=args.out,
            threads=args.threads,
        )
        factory_seconds += time.perf_counter() - started
        return result

    try:
        started = time.perf_counter()
        job_id = submit_speech_analysis(
            queue,
            namespace=namespace,
            scan=subset,
            root=root,
            check_original=original,
            plan=plan,
            performance=PerformanceSettings(
                RecommendedSettings(1, args.threads, 1), worker_override=1
            ),
            pipeline_factory=factory,
        )
        drained = queue.drain(3600)
        job_wall = time.perf_counter() - started
        snapshot = queue.snapshot(job_id)
        if not drained or snapshot.state != JobState.COMPLETED:
            raise RuntimeError(f"Production speech job failed: {snapshot.state}")
    finally:
        queue.close()
        gc.callbacks.remove(gc_callback)
    worker_stats = dict(queue.worker_stats)
    worker_stats.pop("worker_ident", None)
    worker_stats["gc_pause_seconds"] = gc_total[0]
    if profiled:
        stats = pstats.Stats(queue.profiler)
        categories: dict[str, dict[str, float]] = {
            name: {
                "calls": 0.0,
                "self_seconds": 0.0,
                "cumulative_seconds": 0.0,
            }
            for name in (
                "source hashing / observe callbacks",
                "source path / file checks",
                "analyze_clip",
                "job progress calls",
            )
        }
        top = []
        for (filename, _line, name), (
            calls,
            _primitive,
            self_time,
            cum_time,
            _callers,
        ) in stats.stats.items():
            lower_name = name.lower()
            lower_file = filename.lower()
            selected_category = None
            if "sourcehasher" in lower_name or name == "update":
                if "fingerprint" in lower_file:
                    selected_category = "source hashing / observe callbacks"
            if name in {"source_path", "open_stable_source", "stat"}:
                selected_category = "source path / file checks"
            if name == "analyze_clip":
                selected_category = "analyze_clip"
            if name in {"report", "_report"}:
                selected_category = "job progress calls"
            if selected_category:
                categories[selected_category]["calls"] += calls
                categories[selected_category]["self_seconds"] += self_time
                categories[selected_category]["cumulative_seconds"] += cum_time
            top.append(
                {
                    "function": f"{Path(filename).name}:{name}",
                    "calls": calls,
                    "self_seconds": self_time,
                    "cumulative_seconds": cum_time,
                }
            )
        worker_stats["profile_categories"] = categories
        worker_stats["top_profiled_functions"] = sorted(
            top, key=lambda row: row["cumulative_seconds"], reverse=True
        )[:20]
    worker_stats.update(
        {
            "job_wall_seconds": job_wall,
            "pipeline_factory_seconds": factory_seconds,
            "validation_seconds": validation_seconds,
            "drain_wait_seconds": job_wall,
        }
    )
    return worker_stats


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", required=True, type=Path)
    parser.add_argument("--models-root", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--sample", type=int, default=120)
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--threads", type=int, default=4)
    args = parser.parse_args()

    inventory, _ = scan_root(args.root)
    selected = sampled(inventory, args.sample, args.seed)
    root = args.root.resolve()
    subset, namespace = scan_snapshot(root, selected)

    pipeline, plan = build_pipeline(args.models_root, args.threads, args.out)
    harness_started = time.perf_counter()
    harness_stages = {
        name: 0.0 for name in ("read_verify", "prepare", "recognize", "align", "other")
    }
    for item in selected:
        record = analyze_occurrence(item, pipeline)
        for name, seconds in record["stages"].items():
            harness_stages[name] += seconds
    harness_wall = time.perf_counter() - harness_started

    normal = run_job(
        args=args, subset=subset, namespace=namespace, root=root, profiled=False
    )
    profiled = run_job(
        args=args, subset=subset, namespace=namespace, root=root, profiled=True
    )
    normal["harness_stage_sum_seconds"] = sum(harness_stages.values())
    profiled["harness_stage_sum_seconds"] = sum(harness_stages.values())
    normal["job_minus_factory_minus_harness_stages_seconds"] = (
        normal["job_wall_seconds"]
        - normal["pipeline_factory_seconds"]
        - sum(harness_stages.values())
    )
    profiled["job_minus_factory_minus_harness_stages_seconds"] = (
        profiled["job_wall_seconds"]
        - profiled["pipeline_factory_seconds"]
        - sum(harness_stages.values())
    )
    per_clip_rows = []
    for name, seconds in harness_stages.items():
        per_clip_rows.append(
            {
                "cause": f"harness {name} stage",
                "total_seconds": seconds,
                "seconds_per_clip": seconds / len(selected) if selected else None,
            }
        )
    categories = profiled.get("profile_categories", {})
    for name, category in categories.items():
        total = category["self_seconds"]
        per_clip_rows.append(
            {
                "cause": name,
                "calls": int(category["calls"]),
                "self_seconds": total,
                "seconds_per_clip": total / len(selected) if selected else None,
                "cumulative_seconds": category["cumulative_seconds"],
                "cumulative_seconds_per_clip": category["cumulative_seconds"]
                / len(selected)
                if selected
                else None,
                "attribution_note": "cProfile self time; categories are diagnostic and are not additive to inclusive timings",
            }
        )
    report_seconds = profiled["progress_report_seconds"]
    per_clip_rows.append(
        {
            "cause": "context.report wrapper timing",
            "calls": profiled["progress_report_calls"],
            "total_seconds": report_seconds,
            "seconds_per_clip": report_seconds / len(selected) if selected else None,
        }
    )
    gc_seconds = profiled["gc_pause_seconds"]
    per_clip_rows.append(
        {
            "cause": "garbage collection pauses",
            "total_seconds": gc_seconds,
            "seconds_per_clip": gc_seconds / len(selected) if selected else None,
            "attribution_note": "measured with thread-local gc.callbacks",
        }
    )
    per_clip_rows.append(
        {
            "cause": "main-thread queue drain wait",
            "total_seconds": normal["drain_wait_seconds"],
            "seconds_per_clip": normal["drain_wait_seconds"] / len(selected)
            if selected
            else None,
            "attribution_note": "includes worker execution and is not additive",
        }
    )
    result = {
        "clip_count": len(selected),
        "audio_seconds": sum(item.duration for item in selected),
        "signature_sha256": plan.signature.sha256,
        "harness_wall_seconds": harness_wall,
        "harness_stage_sums_seconds": harness_stages,
        "normal_job": normal,
        "profiled_job": profiled,
        "per_clip_attribution": per_clip_rows,
        "interpretation": (
            "Profiler self-time categories overlap neither by summation guarantee nor "
            "with the harness stage measurements. Drain wait encloses worker execution. "
            "Residual job time includes scheduler/thread wakeups and job-specific "
            "occurrence handling; no residual is assigned to a cause without direct timing."
        ),
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
