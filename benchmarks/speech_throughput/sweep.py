"""Run fresh-process speech throughput configurations."""

from __future__ import annotations

import argparse
import concurrent.futures
import hashlib
import json
import multiprocessing
import os
import queue
import sqlite3
import subprocess
import sys
import threading
import time
from collections import Counter
from pathlib import Path
from typing import Any

import psutil
from cold_cache import purge_evidence, standby_cache_bytes
from common import (
    ResourceSampler,
    _canonical_clip,
    analyze_occurrence,
    available_memory_bytes,
    bounded_utilisation,
    build_pipeline,
    clip_digest,
    cpu_time_delta,
    current_process_cpu_times,
    environment,
    memory_projection,
    process_metrics,
    sampled,
    scan_root,
)

PRESETS = {
    "threads-sweep": [
        {"mode": "sequential", "workers": 1, "intra_threads": t}
        for t in (1, 2, 4, 8, 16)
    ],
    "concurrency-sweep": [
        {"mode": mode, "workers": n, "intra_threads": t}
        for mode in ("threads", "processes")
        for n in (1, 2, 3, 4, 6, 8)
        for t in (1, 2, 4)
        if n * t <= 32
    ],
    "shared-sweep": [
        {"mode": "shared", "workers": n, "intra_threads": t}
        for n in (2, 4, 8)
        for t in (1, 2, 4)
    ],
    "candidate-threads-sweep": [
        {
            "mode": "sequential",
            "workers": 1,
            "intra_threads": threads,
            "prepare": "candidate",
        }
        for threads in (1, 2, 4, 8)
    ],
    "candidate-concurrency-sweep": [
        {
            "mode": mode,
            "workers": workers,
            "intra_threads": threads,
            "prepare": "candidate",
        }
        for mode in ("processes", "shared")
        for workers in (1, 2, 3, 4, 6, 8, 10, 12)
        for threads in (1, 2, 4)
        if workers * threads <= 32
    ],
    "shared-wide": [
        {"mode": "shared", "workers": workers, "intra_threads": threads}
        for workers in (8, 10, 12, 16, 24)
        for threads in (1, 2, 3, 4)
        if workers * threads <= 64
    ],
}


def preparation_function(name: str) -> Any:
    if name == "production":
        from muteinous.core.audio.resample import prepare_analysis_audio

        return prepare_analysis_audio
    if name == "candidate":
        from resample_candidate import prepare_candidate

        return prepare_candidate
    raise ValueError(f"Unsupported preparation mode: {name}")


class ClipSink:
    """Write clip rows as they complete and digest canonical results on disk."""

    def __init__(self, clips_path: Path) -> None:
        clips_path.parent.mkdir(parents=True, exist_ok=True)
        self.stream = clips_path.open("w", encoding="utf-8", newline="\n")
        self.db = sqlite3.connect("", check_same_thread=False)
        self.db.execute("CREATE TABLE clips (idx INTEGER PRIMARY KEY, canonical BLOB)")
        self.lock = threading.Lock()
        self.count = 0
        self.stages: Counter[str] = Counter()
        self.assessments: Counter[str] = Counter()
        self.failed_count = 0
        self.reference_checked = 0
        self.reference_mismatches = 0

    def add(self, row: dict[str, Any]) -> None:
        row["clip_digest"] = clip_digest(row)
        with self.lock:
            self.stream.write(
                json.dumps(row, ensure_ascii=False, allow_nan=False) + "\n"
            )
            self.db.execute(
                "INSERT INTO clips VALUES (?, ?)",
                (row["index"], _canonical_clip(row)),
            )
            self.count += 1
            self.stages.update(row["stages"])
            self.assessments[row["assessment_kind"]] += 1
            self.reference_checked += row.get("reference_checked", 0)
            self.reference_mismatches += row.get("reference_mismatches", 0)
            if self.count % 500 == 0:
                print(f"completed {self.count} clips", file=sys.stderr, flush=True)

    def finish(self) -> tuple[str, dict[str, float], dict[str, int]]:
        self.stream.flush()
        self.stream.close()
        digest = hashlib.sha256()
        first = True
        for index, canonical in self.db.execute(
            "SELECT idx, canonical FROM clips ORDER BY idx"
        ):
            if not first:
                digest.update(b"\n")
            digest.update(str(index).encode() + b":" + canonical)
            first = False
        self.db.close()
        return digest.hexdigest(), dict(self.stages), dict(self.assessments)

    def close(self) -> None:
        if not self.stream.closed:
            self.stream.close()
        self.db.close()


def _process_worker(
    worker_id: int,
    work_queue: Any,
    result_queue: Any,
    barrier: Any,
    items: list[Any],
    models_root: str,
    threads: int,
    scratch: str,
    prepare: str,
    verify_reference_all: bool,
) -> None:
    prepare_audio = preparation_function(prepare)
    started = time.perf_counter()
    pipeline, plan = build_pipeline(Path(models_root), threads, Path(scratch))
    setup_seconds = time.perf_counter() - started
    for item in items[:3]:
        analyze_occurrence(item, pipeline, prepare_audio=prepare_audio)
    result_queue.put(("setup", worker_id, setup_seconds, plan.signature.sha256))
    barrier.wait()
    cpu_before = current_process_cpu_times()
    stage_sums = Counter()
    busy_seconds = 0.0
    while True:
        index = work_queue.get()
        if index is None:
            break
        busy_started = time.perf_counter()
        row = analyze_occurrence(
            items[index],
            pipeline,
            verify_reference=verify_reference_all,
            prepare_audio=prepare_audio,
        )
        busy_seconds += time.perf_counter() - busy_started
        result_queue.put(("clip", row))
        stage_sums.update(row["stages"])
    cpu_after = current_process_cpu_times()
    result_queue.put(
        (
            "done",
            worker_id,
            dict(stage_sums),
            cpu_time_delta(cpu_before, cpu_after),
            busy_seconds,
            process_metrics(),
        )
    )


def aborted_record(
    config_id: str, config: dict[str, Any], status: str, error: str
) -> dict[str, Any]:
    if status not in {"timeout", "aborted-memory", "error"}:
        raise ValueError("Unsupported aborted-result status")
    return {
        "config_id": config_id,
        "config": config,
        "status": status,
        "aborted": True,
        "partial": {"clip_count": 0, "completed_clips": 0},
        "cause": error,
        "errors": [error],
    }


def load_configs(config: str | None, preset: str | None) -> list[dict[str, Any]]:
    if config:
        config_path = Path(config)
        config_value = (
            config_path.read_text(encoding="utf-8") if config_path.is_file() else config
        )
        value = json.loads(config_value)
        if not isinstance(value, dict):
            raise ValueError("--config must contain a JSON object")
        return [value]
    return PRESETS[preset or "threads-sweep"]


def select_preparation(
    configs: list[dict[str, Any]], prepare: str
) -> list[dict[str, Any]]:
    """Apply the CLI preparation choice without replacing preset-specific axes."""
    return [{**config, "prepare": config.get("prepare", prepare)} for config in configs]


def _clip_output_path(
    raw: Path,
    clips_out: Path | None,
    config_id: str,
    repeat_index: int,
    config_count: int,
    child: bool,
) -> Path:
    suffix = f".repeat-{repeat_index}" if repeat_index > 1 else ""
    if clips_out is None:
        return raw.with_name(f"{raw.stem}.{config_id}{suffix}.clips.jsonl")
    if config_count == 1:
        if child or repeat_index == 1:
            return clips_out
        return clips_out.with_name(
            f"{clips_out.stem}.repeat-{repeat_index}{clips_out.suffix}"
        )
    return clips_out.with_name(
        f"{clips_out.stem}.{config_id}{suffix}{clips_out.suffix}"
    )


def run_configuration(
    args: argparse.Namespace, config: dict[str, Any]
) -> dict[str, Any]:
    items, _ = scan_root(args.root)
    items = sampled(items, args.sample, args.seed)
    selected_audio_bytes = sum(os.stat(item.path).st_size for item in items)
    purge_result = purge_evidence() if args.purge_after_scan else None
    purge_record = (
        purge_result
        if purge_result is not None
        else {
            "before_standby_cache_bytes": None,
            "after_standby_cache_bytes": None,
            "success": None,
        }
    )
    if purge_result is not None and not purge_result["success"]:
        error = purge_result.get("error", "Standby cache purge failed")
        return {
            "config_id": hashlib.sha256(
                json.dumps(config, sort_keys=True).encode()
            ).hexdigest()[:12],
            "config": config,
            "status": "error",
            "errors": [error],
            "cause": error,
            "aborted": True,
            "partial": {"clip_count": 0, "completed_clips": 0},
            "clips_file": str(args.clips_out),
            "purge_after_scan": True,
            "purge_evidence": purge_record,
            "selected_audio_bytes": selected_audio_bytes,
        }
    config["prepare"] = config.get("prepare", "production")
    prepare_audio = preparation_function(config["prepare"])
    workers = config["workers"] if config["mode"] != "sequential" else 1
    config["workers"] = workers
    sink = ClipSink(args.clips_out)
    sampler: ResourceSampler
    cpu_before: tuple[float, float]
    setup_times: list[float] = []
    signature = ""
    worker_cpu_seconds = 0.0
    worker_peak = 0
    worker_cpu: list[float] = []
    worker_busy: list[float] = []
    if config["mode"] == "processes":
        ctx = multiprocessing.get_context("spawn")
        work_queue, result_queue = ctx.Queue(), ctx.Queue()
        barrier = ctx.Barrier(workers + 1)
        processes = [
            ctx.Process(
                target=_process_worker,
                args=(
                    worker_id,
                    work_queue,
                    result_queue,
                    barrier,
                    items,
                    str(args.models_root),
                    config["intra_threads"],
                    str(args.out),
                    config["prepare"],
                    args.verify_reference_all,
                ),
            )
            for worker_id in range(workers)
        ]
        for process in processes:
            process.start()
        for _ in processes:
            kind, worker_id, setup_seconds, worker_signature = result_queue.get()
            if kind != "setup":
                raise RuntimeError("Worker failed before warm-up barrier")
            setup_times.append(setup_seconds)
            signature = worker_signature
        sampler = ResourceSampler()
        sampler.start()
        barrier.wait()
        try:
            standby_at_start = standby_cache_bytes()
        except OSError, RuntimeError, ValueError, subprocess.SubprocessError:
            standby_at_start = None
        started = time.perf_counter()
        sampler.mark_started()
        cpu_before = current_process_cpu_times()
        for position in range(len(items)):
            work_queue.put(position)
        for _ in processes:
            work_queue.put(None)
        done = 0
        while done < workers:
            message = result_queue.get()
            if message[0] == "clip":
                message[1]["prepare"] = config["prepare"]
                sink.add(message[1])
            elif message[0] == "done":
                _, _, stage_sums, cpu_seconds, busy_seconds, metrics = message
                worker_cpu_seconds += cpu_seconds
                worker_peak += int(metrics["peak_working_set_bytes"])
                worker_cpu.append(cpu_seconds)
                worker_busy.append(busy_seconds)
                done += 1
        for process in processes:
            process.join()
            if process.exitcode:
                raise RuntimeError(f"Worker exited with status {process.exitcode}")
        wall = time.perf_counter() - started
    else:
        shared_pipeline = None
        if config["mode"] == "shared":
            setup_start = time.perf_counter()
            shared_pipeline, plan = build_pipeline(
                args.models_root, config["intra_threads"], args.out
            )
            pipelines = [shared_pipeline] * workers
            setup_times = [time.perf_counter() - setup_start]
        else:
            pipelines = []
            setup_times = []
            for _ in range(workers):
                setup_start = time.perf_counter()
                pipeline, plan = build_pipeline(
                    args.models_root, config["intra_threads"], args.out
                )
                pipelines.append(pipeline)
                setup_times.append(time.perf_counter() - setup_start)
        signature = plan.signature.sha256
        for pipeline in pipelines:
            for item in items[:3]:
                analyze_occurrence(item, pipeline, prepare_audio=prepare_audio)
        barrier = threading.Barrier(workers + 1)
        tasks: queue.Queue[Any] = queue.Queue()
        worker_times = [0.0] * workers

        def thread_worker(worker_id: int) -> None:
            barrier.wait()
            busy_seconds = 0.0
            while True:
                index = tasks.get()
                if index is None:
                    break
                busy_started = time.perf_counter()
                row = analyze_occurrence(
                    items[index],
                    pipelines[worker_id],
                    verify_reference=args.verify_reference_all,
                    prepare_audio=prepare_audio,
                )
                row["prepare"] = config["prepare"]
                sink.add(row)
                busy_seconds += time.perf_counter() - busy_started
            worker_times[worker_id] = busy_seconds

        with concurrent.futures.ThreadPoolExecutor(workers) as pool:
            futures = [
                pool.submit(thread_worker, worker_id) for worker_id in range(workers)
            ]
            sampler = ResourceSampler()
            cpu_before = current_process_cpu_times()
            sampler.start()
            barrier.wait()
            try:
                standby_at_start = standby_cache_bytes()
            except OSError, RuntimeError, ValueError, subprocess.SubprocessError:
                standby_at_start = None
            started = time.perf_counter()
            sampler.mark_started()
            cpu_before = current_process_cpu_times()
            for position in range(len(items)):
                tasks.put(position)
            for _ in range(workers):
                tasks.put(None)
            for future in futures:
                future.result()
        worker_busy = worker_times
        wall = time.perf_counter() - started
    resource = sampler.finish()
    cpu_after = current_process_cpu_times()
    cpu_seconds = cpu_time_delta(cpu_before, cpu_after) + worker_cpu_seconds
    run_hash, stage_totals, raw_assessments = sink.finish()
    audio = sum(item.duration for item in items)
    stages = {
        name: stage_totals.get(name, 0.0)
        for name in ("read_verify", "prepare", "recognize", "align", "other")
    }
    assessment_counts = dict(sorted(raw_assessments.items()))
    failed_count = assessment_counts.get("failed", 0)
    logical_cpus = psutil.cpu_count() or 1
    result = {
        "config_id": hashlib.sha256(
            json.dumps(config, sort_keys=True).encode()
        ).hexdigest()[:12],
        "config": config,
        "signature_sha256": signature,
        "clip_count": sink.count,
        "reference_checked": sink.reference_checked,
        "reference_mismatches": sink.reference_mismatches,
        "audio_seconds": audio,
        "standby_cache_bytes_at_start": standby_at_start,
        "cache_state_label": args.cache_state_label,
        "purge_after_scan": args.purge_after_scan,
        "purge_evidence": purge_record,
        "selected_audio_bytes": selected_audio_bytes,
        "setup_seconds": max(setup_times, default=0.0),
        "worker_setup_seconds": setup_times,
        "wall_seconds": wall,
        "rtf": wall / audio if audio else None,
        "throughput_audio_seconds_per_second": audio / wall if wall else None,
        "stage_busy_seconds": stages,
        "per_worker_busy_seconds": worker_busy,
        "per_worker_utilisation": [
            bounded_utilisation(value, wall) for value in worker_busy
        ],
        "per_worker_cpu_seconds": worker_cpu,
        "window_cpu_seconds": cpu_seconds,
        "window_cpu_utilisation_of_machine": (
            cpu_seconds / (wall * logical_cpus) if wall else None
        ),
        "sequential_effective_cores": (
            cpu_seconds / wall if wall and config["mode"] == "sequential" else None
        ),
        "process_cpu_seconds": cpu_seconds,
        "process_cpu_utilisation": cpu_seconds / wall if wall else None,
        "machine_cpu_seconds": resource["machine_cpu_seconds"],
        "machine_cpu_utilisation": resource["machine_cpu_utilisation"],
        "peak_working_set_bytes": (
            worker_peak + int(process_metrics()["peak_working_set_bytes"])
            if config["mode"] == "processes"
            else resource["peak_working_set_bytes"]
        ),
        "run_digest": run_hash,
        "clips_file": str(args.clips_out),
        "assessment_kind_counts": assessment_counts,
        "environment": environment(),
        "errors": [],
        "failures": failed_count > 0,
        "aborted": False,
    }
    return result


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", required=True, type=Path)
    parser.add_argument("--models-root", required=True, type=Path)
    parser.add_argument("--raw", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--clips-out", type=Path)
    parser.add_argument("--sample", type=int)
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--timeout-s", type=float, default=3600)
    parser.add_argument("--max-memory-gb", type=float, default=24)
    parser.add_argument("--preset", choices=PRESETS)
    parser.add_argument(
        "--prepare", choices=("production", "candidate"), default="production"
    )
    parser.add_argument("--config")
    parser.add_argument("--_child", action="store_true")
    parser.add_argument("--verify-reference-all", action="store_true")
    parser.add_argument("--cache-state-label", choices=("warm", "cold"))
    parser.add_argument("--purge-after-scan", action="store_true")
    args = parser.parse_args()
    configs = load_configs(args.config, args.preset)
    if not args.config:
        configs = select_preparation(configs, args.prepare)
    args.raw.parent.mkdir(parents=True, exist_ok=True)
    repeat_numbers: Counter[str] = Counter()
    if args.raw.exists():
        repeat_numbers.update(
            row.get("config_id")
            for row in (
                json.loads(line)
                for line in args.raw.read_text(encoding="utf-8").splitlines()
                if line.strip()
            )
            if row.get("config_id") is not None
        )
    for config in configs:
        config["prepare"] = config.get("prepare", "production")
        key = hashlib.sha256(json.dumps(config, sort_keys=True).encode()).hexdigest()[
            :12
        ]
        repeat_numbers[key] += 1
        repeat_index = repeat_numbers[key]
        clips_path = _clip_output_path(
            args.raw,
            args.clips_out,
            key,
            repeat_index,
            len(configs),
            args._child,
        )
        try:
            memory_projection(
                config["workers"],
                args.max_memory_gb,
                mode=config["mode"],
                intra_threads=config["intra_threads"],
            )
        except ValueError as error:
            row = aborted_record(key, config, "aborted-memory", str(error))
            with args.raw.open("a", encoding="utf-8", newline="\n") as stream:
                stream.write(
                    json.dumps(row, ensure_ascii=False, allow_nan=False) + "\n"
                )
            continue
        if not args._child:
            temp = args.out / f"{key}.json"
            temp.parent.mkdir(parents=True, exist_ok=True)
            command = [
                sys.executable,
                str(Path(__file__).resolve()),
                "--root",
                str(args.root),
                "--models-root",
                str(args.models_root),
                "--raw",
                str(args.raw),
                "--out",
                str(args.out),
                "--clips-out",
                str(clips_path),
                "--seed",
                str(args.seed),
                "--max-memory-gb",
                str(args.max_memory_gb),
                "--config",
                json.dumps(config),
                "--_child",
            ]
            if args.verify_reference_all:
                command.append("--verify-reference-all")
            if args.cache_state_label is not None:
                command.extend(("--cache-state-label", args.cache_state_label))
            if args.purge_after_scan:
                command.append("--purge-after-scan")
            if args.sample is not None:
                sample_position = command.index("--seed")
                command[sample_position:sample_position] = [
                    "--sample",
                    str(args.sample),
                ]
            process = subprocess.Popen(command)
            started = time.monotonic()
            status = None
            while process.poll() is None:
                if time.monotonic() - started >= args.timeout_s:
                    status = "timeout"
                    break
                if available_memory_bytes() < 3 * 1024**3:
                    status = "aborted-memory"
                    break
                time.sleep(0.2)
            if status is not None:
                try:
                    root = psutil.Process(process.pid)
                    for child in root.children(recursive=True):
                        child.kill()
                    root.kill()
                except psutil.Error:
                    pass
                process.wait()
                row = aborted_record(key, config, status, status)
            elif process.returncode and temp.exists():
                row = json.loads(temp.read_text(encoding="utf-8"))
            elif process.returncode:
                row = aborted_record(
                    key, config, "error", f"child exited {process.returncode}"
                )
            elif temp.exists():
                row = json.loads(temp.read_text(encoding="utf-8"))
            else:
                row = aborted_record(key, config, "error", "child result missing")
            with args.raw.open("a", encoding="utf-8", newline="\n") as stream:
                stream.write(
                    json.dumps(row, ensure_ascii=False, allow_nan=False) + "\n"
                )
            continue
        try:
            args.clips_out = clips_path
            row = run_configuration(args, config)
        except Exception as error:
            row = {
                "config_id": key,
                "config": config,
                "status": "error",
                "errors": [f"{type(error).__name__}: {error}"],
                "aborted": True,
                "partial": {"clip_count": 0, "completed_clips": 0},
                "clips_file": str(clips_path),
            }
        else:
            if not row.get("aborted"):
                row["status"] = "completed"
        args.out.mkdir(parents=True, exist_ok=True)
        (args.out / f"{key}.json").write_text(
            json.dumps(row, ensure_ascii=False, allow_nan=False) + "\n",
            encoding="utf-8",
        )
        if args._child:
            if row.get("aborted"):
                return 1
            continue
        with args.raw.open("a", encoding="utf-8", newline="\n") as stream:
            stream.write(json.dumps(row, ensure_ascii=False, allow_nan=False) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
