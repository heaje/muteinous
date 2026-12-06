"""Sequential per-stage profile for the local throughput harness."""

from __future__ import annotations

import argparse
import json
import math
import time
from pathlib import Path
from statistics import median
from typing import Any

import numpy as np
from common import analyze_occurrence, build_pipeline, environment, sampled, scan_root

from muteinous.core.audio.pcm import checked_blocks
from muteinous.core.audio.resample import _decode, _resample, prepare_analysis_audio
from muteinous.infrastructure.inference.devices import Automatic
from muteinous.infrastructure.inference.models import ModelStore
from muteinous.infrastructure.inference.pipeline import (
    build_speech_pipeline,
    plan_speech_analysis,
)
from muteinous.infrastructure.jobs.queue import JobQueue, JobState
from muteinous.infrastructure.persistence.performance_settings import (
    PerformanceSettings,
    RecommendedSettings,
)
from muteinous.infrastructure.sources.fingerprints import open_stable_source
from muteinous.infrastructure.storage.scan_persistence import ProvisionalNamespace
from muteinous.plugins.video_games.formats.audio.supported import AUDIO_FORMATS
from muteinous.plugins.video_games.scanning.job import submit_scan
from muteinous.plugins.video_games.scanning.speech import (
    submit_speech_analysis,
    validate_speech_plan,
)


def percentile(values: list[float], p: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, math.ceil(p * len(ordered)) - 1)]


def linear_fit(rows: list[dict[str, object]], stage: str) -> dict[str, float] | None:
    pairs = [
        (float(row["duration"]), float(row["stages"][stage]))  # type: ignore[index]
        for row in rows
    ]
    if len(pairs) < 2:
        return None
    mean_x = sum(x for x, _ in pairs) / len(pairs)
    mean_y = sum(y for _, y in pairs) / len(pairs)
    variance = sum((x - mean_x) ** 2 for x, _ in pairs)
    if variance == 0:
        return None
    slope = sum((x - mean_x) * (y - mean_y) for x, y in pairs) / variance
    return {"fixed_seconds": mean_y - slope * mean_x, "seconds_per_audio_second": slope}


def preparation_breakdown(item: object) -> dict[str, float]:
    fmt = next(value for value in AUDIO_FORMATS if value.id == item.format_id)  # type: ignore[attr-defined]
    with open_stable_source(Path(item.path)) as (source, size):  # type: ignore[attr-defined]
        reader = fmt.open(
            source, size, observe=lambda _data: None, cancelled=lambda: False
        )
        blocks = tuple(reader.blocks())
    decoded_start = time.perf_counter()
    decoded = [
        _decode(block, reader.info.representation)
        for block in checked_blocks(reader.info, blocks)
    ]
    interleaved = np.concatenate(decoded) if decoded else np.empty(0, dtype=np.float64)
    decode_time = time.perf_counter() - decoded_start
    mono_start = time.perf_counter()
    mono = interleaved.reshape(-1, reader.info.channels).mean(axis=1)
    mono_time = time.perf_counter() - mono_start
    resample_start = time.perf_counter()
    converted = _resample(mono, reader.info.rate)
    resample_time = time.perf_counter() - resample_start
    if not np.array_equal(converted, prepare_analysis_audio(reader.info, blocks)):
        raise AssertionError("Finer preparation stages differ from production output")
    return {
        "decode_convert_float_seconds": decode_time,
        "mono_mix_seconds": mono_time,
        "resample_seconds": resample_time,
    }


def job_crosscheck(
    args: argparse.Namespace,
    selected: list[object],
    plan: object,
    stages: float,
    harness_wall: float,
) -> dict[str, object]:
    namespace = ProvisionalNamespace("speech-throughput", "local-corpus")
    root = args.root.resolve()

    def original(_provider: str, _source: str, path: Path) -> str | None:
        return None if path.is_dir() else "source root unavailable"

    scan_queue = JobQueue(lambda _job: None)
    try:
        scan_id = submit_scan(
            scan_queue,
            namespace=namespace,
            root=root,
            check_original=original,
            formats=AUDIO_FORMATS,
        )
        if (
            not scan_queue.drain(3600)
            or scan_queue.snapshot(scan_id).state != JobState.COMPLETED
        ):
            raise RuntimeError("Production scan for job cross-check failed")
        full_scan = scan_queue.snapshot(scan_id).result
    finally:
        scan_queue.close()
    keep = {item.segment_id for item in selected}  # type: ignore[attr-defined]
    segments = tuple(segment for segment in full_scan.segments if segment.id in keep)
    audio = {key: value for key, value in full_scan.audio.items() if key in keep}
    dependencies = {
        key: value for key, value in full_scan.dependencies.items() if key in keep
    }
    assets = set().union(*dependencies.values()) if dependencies else set()
    from dataclasses import replace

    subset = replace(
        full_scan,
        segments=segments,
        audio=audio,
        dependencies=dependencies,
        fingerprints={
            key: value for key, value in full_scan.fingerprints.items() if key in assets
        },
    )
    store = ModelStore(args.models_root)
    speech_plan = plan_speech_analysis(Automatic(), store, whisper_tool=None)

    validation_seconds = 0.0

    def validator(job_plan: Any) -> str | None:
        nonlocal validation_seconds
        started = time.perf_counter()
        result = validate_speech_plan(job_plan, original, lambda _plan: None)
        validation_seconds += time.perf_counter() - started
        return result

    queue = JobQueue(validator)
    factory_seconds = 0.0

    def pipeline_factory(selected_plan: Any) -> Any:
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
            plan=speech_plan,
            performance=PerformanceSettings(
                RecommendedSettings(1, args.threads, 1), worker_override=1
            ),
            pipeline_factory=pipeline_factory,
        )
        if not queue.drain(3600) or queue.snapshot(job_id).state != JobState.COMPLETED:
            raise RuntimeError("Production speech job cross-check failed")
        wall = time.perf_counter() - started
    finally:
        queue.close()
    adjusted = wall - factory_seconds
    remainder = wall - factory_seconds - stages
    clip_count = len(segments)
    return {
        "job_wall_seconds": wall,
        "pipeline_factory_seconds": factory_seconds,
        "validation_seconds": validation_seconds,
        "harness_stage_sum_seconds_including_read_verify": stages,
        "job_wall_minus_factory_minus_harness_stages_seconds": remainder,
        "job_wall_minus_factory_minus_harness_stages_per_clip_seconds": (
            remainder / clip_count if clip_count else None
        ),
        "job_wall_minus_factory_seconds": adjusted,
        "harness_wall_seconds_including_read_verify": harness_wall,
        "adjusted_job_vs_harness_wall_seconds": adjusted - harness_wall,
        "adjusted_job_vs_harness_wall_per_clip_seconds": (
            (adjusted - harness_wall) / clip_count if clip_count else None
        ),
        "adjusted_job_to_harness_wall_ratio": (
            adjusted / harness_wall if harness_wall else None
        ),
        "remainder_includes": [
            "plan/context validation",
            "context.report(Progress ...) and job scheduling",
            "occurrence/dictionary handling and other production-job work",
        ],
        "clip_count": len(segments),
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", required=True, type=Path)
    parser.add_argument("--models-root", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--sample", type=int)
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--threads", type=int, default=4)
    parser.add_argument("--job-crosscheck", action="store_true")
    parser.add_argument("--verify-reference-all", action="store_true")
    args = parser.parse_args()
    items, _ = scan_root(args.root)
    selected = sampled(items, args.sample, args.seed)
    pipeline, plan = build_pipeline(args.models_root, args.threads, args.out)
    args.out.mkdir(parents=True, exist_ok=True)
    raw = args.out / "profile-clips.jsonl"
    started = time.perf_counter()
    records = []
    with raw.open("w", encoding="utf-8", newline="\n") as stream:
        for index, item in enumerate(selected):
            record = analyze_occurrence(
                item, pipeline, verify_reference=args.verify_reference_all
            )
            record["path"] = item.path
            records.append(record)
            stream.write(json.dumps(record, ensure_ascii=False, allow_nan=False) + "\n")
    wall = time.perf_counter() - started
    preparation = []
    for item, record in zip(selected, records, strict=True):
        split = preparation_breakdown(item)
        preparation.append(
            {
                "source_rate": item.pcm["rate"],
                "duration_bucket": "under_1s"
                if item.duration < 1
                else "1_to_3s"
                if item.duration < 3
                else "3_to_10s"
                if item.duration < 10
                else "over_10s",
                **split,
            }
        )
    preparation_groups = {}
    for row in preparation:
        key = f"{row['source_rate']}Hz/{row['duration_bucket']}"
        aggregate = preparation_groups.setdefault(
            key,
            {
                "clips": 0,
                "decode_convert_float_seconds": 0.0,
                "mono_mix_seconds": 0.0,
                "resample_seconds": 0.0,
            },
        )
        aggregate["clips"] += 1
        for stage in (
            "decode_convert_float_seconds",
            "mono_mix_seconds",
            "resample_seconds",
        ):
            aggregate[stage] += row[stage]
    audio = sum(item.duration for item in selected)
    stage_summary = {}
    for stage in ("read_verify", "prepare", "recognize", "align", "other"):
        values = [record["stages"][stage] for record in records]
        total = sum(values)
        stage_summary[stage] = {
            "total_seconds": total,
            "share": total / sum(sum(row["stages"].values()) for row in records)
            if records
            else 0,
            "mean_seconds": total / len(values) if values else 0,
            "p50_seconds": median(values) if values else None,
            "p95_seconds": percentile(values, 0.95),
            "rtf": total / audio if audio else None,
        }
    buckets = {}
    for name, low, high in (
        ("under_1s", 0, 1),
        ("1_to_3s", 1, 3),
        ("3_to_10s", 3, 10),
        ("over_10s", 10, float("inf")),
    ):
        group = [record for record in records if low <= record["duration"] < high]
        buckets[name] = {
            "clip_count": len(group),
            "fixed_overhead_seconds": sum(
                sum(record["stages"][key] for key in ("read_verify", "other"))
                for record in group
            ),
            "per_second_cost_seconds": {
                stage: sum(record["stages"][stage] for record in group)
                / sum(record["duration"] for record in group)
                if group
                else None
                for stage in ("prepare", "recognize", "align")
            },
        }
    summary = {
        "signature_sha256": plan.signature.sha256,
        "clip_count": len(records),
        "reference_checked": sum(row["reference_checked"] for row in records),
        "reference_mismatches": sum(row["reference_mismatches"] for row in records),
        "audio_seconds": audio,
        "wall_seconds": wall,
        "stages": stage_summary,
        "duration_buckets": buckets,
        "linear_fits": {
            "recognize": linear_fit(records, "recognize"),
            "align": linear_fit(records, "align"),
        },
        "prepare_breakdown_by_rate_and_duration": preparation_groups,
        "prepare_threading_note": "Thread scaling is measured by prepare_scaling.py; no assumption is made about NumPy releasing the GIL.",
        "environment": environment(),
    }
    if args.job_crosscheck:
        summary["job_crosscheck"] = job_crosscheck(
            args,
            selected,
            plan,
            sum(sum(row["stages"].values()) for row in records),
            wall,
        )
    (args.out / "summary.json").write_text(
        json.dumps(summary, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
