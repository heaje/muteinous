"""Adversarial, aggregate-only checks of concurrent calls on a shared pipeline."""

from __future__ import annotations

import argparse
import concurrent.futures
import json
import random
import subprocess
import sys
import threading
import time
from collections import Counter
from pathlib import Path
from typing import Any, Callable

from common import (
    _canonical_clip,
    analyze_occurrence,
    build_pipeline,
    environment,
    sampled,
    scan_root,
)

THREADS = (2, 4, 8, 12, 16, 24)
SAME_THREADS = (8, 24)
_CHILD_FLAG = "--_scenario-child"


def plan_scenarios(items: list[Any], seed: int, repeats: int) -> list[dict[str, Any]]:
    """Make deterministic per-repetition work orders, excluding private clip data."""
    if not items:
        raise ValueError("At least one selected clip is required")
    by_duration = sorted(items, key=lambda item: (item.duration, item.index))
    short, long = by_duration[0], by_duration[-1]
    scenarios: list[dict[str, Any]] = []
    for repetition in range(repeats):
        rng = random.Random(seed + repetition)
        distinct_order = [item.index for item in items]
        rng.shuffle(distinct_order)
        for workers in THREADS:
            scenarios.append(
                {
                    "kind": "all-different",
                    "workers": workers,
                    "intra_threads": 2,
                    "repetition": repetition + 1,
                    "seed": seed + repetition,
                    "order": distinct_order,
                }
            )
        representatives = {
            item.index: item for item in (short, by_duration[len(items) // 2], long)
        }
        for item in representatives.values():
            for workers in SAME_THREADS:
                scenarios.append(
                    {
                        "kind": "same-clip",
                        "workers": workers,
                        "intra_threads": 2,
                        "repetition": repetition + 1,
                        "seed": seed + repetition,
                        "order": [item.index],
                    }
                )
        mixed = [short.index, long.index] * max(1, (len(items) + 1) // 2)
        rng.shuffle(mixed)
        scenarios.append(
            {
                "kind": "mixed-durations",
                "workers": 8,
                "intra_threads": 2,
                "repetition": repetition + 1,
                "seed": seed + repetition,
                "order": mixed,
            }
        )
        for intra_threads in (1, 2):
            scenarios.append(
                {
                    "kind": "intra-threads",
                    "workers": 8,
                    "intra_threads": intra_threads,
                    "repetition": repetition + 1,
                    "seed": seed + repetition,
                    "order": distinct_order,
                }
            )
    return scenarios


def compare_records(
    reference: dict[int, bytes],
    observed: list[tuple[int, dict[str, Any]]],
    expected_indices: list[int] | None = None,
) -> int:
    """Count missing, extra, or non-identical per-clip canonical results."""
    mismatches = 0
    seen: Counter[int] = Counter()
    for index, record in observed:
        seen[index] += 1
        canonical = _canonical_clip(record)
        if index not in reference or canonical != reference[index]:
            mismatches += 1
    expected = Counter(
        expected_indices if expected_indices is not None else reference.keys()
    )
    mismatches += sum(
        abs(expected_count - seen[index]) for index, expected_count in expected.items()
    )
    mismatches += sum(count for index, count in seen.items() if index not in expected)
    return mismatches


class MutableBufferFake:
    """Intentionally unsafe stage used only by the negative self-check."""

    def __init__(self) -> None:
        self.buffer = [""]

    def run(self, text: str, barrier: threading.Barrier) -> str:
        barrier.wait()
        self.buffer[0] = text
        time.sleep(0.01)
        return self.buffer[0]


def self_check() -> dict[str, Any]:
    canonical = {
        "assessment_kind": "speech-recognized",
        "detail": None,
        "bounded_output": False,
        "transcript": "expected",
        "words": [],
    }
    reference = {0: _canonical_clip(canonical)}
    perturbed = dict(canonical, transcript="perturbed")
    perturbed_mismatches = compare_records(reference, [(0, perturbed)])

    fake = MutableBufferFake()
    barrier = threading.Barrier(2)
    with concurrent.futures.ThreadPoolExecutor(2) as pool:
        futures = [pool.submit(fake.run, text, barrier) for text in ("alpha", "beta")]
        returned = [future.result() for future in futures]
    fake_reference = {
        index: _canonical_clip(dict(canonical, transcript=text))
        for index, text in enumerate(("alpha", "beta"))
    }
    fake_observed = [
        (index, dict(canonical, transcript=result))
        for index, result in enumerate(returned)
    ]
    fake_mismatches = compare_records(fake_reference, fake_observed)
    return {
        "perturbed_mismatches": perturbed_mismatches,
        "mutable_buffer_mismatches": fake_mismatches,
        "passed": perturbed_mismatches > 0 and fake_mismatches > 0,
    }


def _scenario_child(
    root: Path,
    models_root: Path,
    scratch: Path,
    scenario: dict[str, Any],
    selected: list[Any],
    reference: dict[int, bytes],
) -> dict[str, Any]:
    by_index = {item.index: item for item in selected}
    pipeline, _plan = build_pipeline(models_root, scenario["intra_threads"], scratch)
    order = scenario["order"]
    workers = scenario["workers"]
    start_barrier = threading.Barrier(workers)
    jobs: list[list[int]] = [[] for _ in range(workers)]
    if scenario["kind"] == "same-clip":
        clip_index = order[0]
        jobs = [[clip_index] for _ in range(workers)]
    elif scenario["kind"] == "mixed-durations":
        for position, index in enumerate(order):
            jobs[position % workers].append(index)
    else:
        for position, index in enumerate(order):
            jobs[position % workers].append(index)
    observed: list[tuple[int, dict[str, Any]]] = []
    exception_counts: Counter[str] = Counter()
    lock = threading.Lock()
    started = time.perf_counter()

    def worker(indices: list[int]) -> None:
        try:
            start_barrier.wait()
            for index in indices:
                try:
                    record = analyze_occurrence(by_index[index], pipeline)
                    with lock:
                        observed.append((index, record))
                        if record["assessment_kind"] == "failed":
                            detail = record.get("detail") or ""
                            exception_name = detail.split(":", 1)[0]
                            exception_counts[exception_name or "analysis-failed"] += 1
                except BaseException as error:
                    with lock:
                        exception_counts[type(error).__name__] += 1
        except BaseException as error:
            with lock:
                exception_counts[type(error).__name__] += 1

    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
        futures = [pool.submit(worker, indices) for indices in jobs]
        for future in futures:
            future.result()
    wall = time.perf_counter() - started
    return {
        "mismatches": compare_records(
            reference, observed, [index for job in jobs for index in job]
        ),
        "exception_counts": dict(sorted(exception_counts.items())),
        "wall_seconds": wall,
        "completed_calls": len(observed),
        "expected_calls": sum(map(len, jobs)),
        "passed": len(observed) == sum(map(len, jobs))
        and not exception_counts
        and compare_records(
            reference, observed, [index for job in jobs for index in job]
        )
        == 0,
    }


def run_isolated(
    root: Path,
    models_root: Path,
    scratch: Path,
    scenario: dict[str, Any],
    selected: list[Any],
    reference: dict[int, bytes],
    timeout: float,
    process_runner: Callable[..., Any] = subprocess.run,
) -> dict[str, Any]:
    """Isolate each native stage-call scenario so crashes and hangs are observable."""
    # The child re-scans the same authorized corpus to avoid serializing source paths
    # or identifiers through process arguments; only the parent retains clip records.
    del selected, reference
    started = time.perf_counter()
    command = [
        sys.executable,
        str(Path(__file__).resolve()),
        _CHILD_FLAG,
        "--root",
        str(root),
        "--models-root",
        str(models_root),
        "--scratch",
        str(scratch),
        "--scenario",
        json.dumps(scenario),
    ]
    try:
        process = process_runner(
            command, capture_output=True, text=True, timeout=timeout, check=False
        )
    except subprocess.TimeoutExpired:
        return {
            "status": "timeout",
            "exit_code": None,
            "wall_seconds": time.perf_counter() - started,
            "mismatches": 0,
            "exception_counts": {},
        }
    if process.returncode:
        return {
            "status": "crash",
            "exit_code": process.returncode,
            "wall_seconds": time.perf_counter() - started,
            "mismatches": 0,
            "exception_counts": {},
        }
    try:
        result = json.loads(process.stdout)
    except json.JSONDecodeError:
        return {
            "status": "invalid-child-output",
            "exit_code": process.returncode,
            "wall_seconds": time.perf_counter() - started,
            "mismatches": 0,
            "exception_counts": {},
        }
    result["exit_code"] = process.returncode
    result["status"] = "completed"
    return result


def aggregate_scenario(
    scenario: dict[str, Any], outcome: dict[str, Any]
) -> dict[str, Any]:
    allowed = ("kind", "workers", "intra_threads", "repetition", "seed")
    row = {key: scenario[key] for key in allowed}
    row.update(
        {
            "wall_seconds": outcome.get("wall_seconds"),
            "status": outcome["status"],
            "passed": outcome.get("passed", False),
            "mismatches": outcome.get("mismatches", 0),
            "exception_counts": outcome.get("exception_counts", {}),
            "exit_code": outcome.get("exit_code"),
        }
    )
    return row


def _child_main(args: argparse.Namespace) -> None:
    scenario = json.loads(args.scenario)
    items, _ = scan_root(args.root)
    selected = sampled(items, None)
    # Reference is passed through a private child-only local pickle-free JSON file.
    ref_path = args.scratch / "concurrency-reference.json"
    reference_rows = json.loads(ref_path.read_text(encoding="utf-8"))
    reference = {
        int(row["index"]): bytes.fromhex(row["canonical"]) for row in reference_rows
    }
    print(
        json.dumps(
            _scenario_child(
                args.root,
                args.models_root,
                args.scratch,
                scenario,
                selected,
                reference,
            )
        )
    )


def run(
    root: Path,
    models_root: Path,
    scratch: Path,
    output: Path,
    *,
    sample_count: int | None,
    seed: int,
    repeats: int,
    timeout: float,
) -> dict[str, Any]:
    started = time.perf_counter()
    items, _ = scan_root(root)
    items = sampled(items, sample_count, seed)
    pipeline, _ = build_pipeline(models_root, 2, scratch)
    reference: dict[int, bytes] = {}
    for item in items:
        record = analyze_occurrence(item, pipeline)
        reference[item.index] = _canonical_clip(record)
    scratch.mkdir(parents=True, exist_ok=True)
    (scratch / "concurrency-reference.json").write_text(
        json.dumps(
            [
                {"index": index, "canonical": value.hex()}
                for index, value in reference.items()
            ]
        ),
        encoding="utf-8",
    )
    planned = plan_scenarios(items, seed, repeats)
    outcomes = []
    for scenario in planned:
        outcome = run_isolated(
            root, models_root, scratch, scenario, items, reference, timeout
        )
        outcomes.append(aggregate_scenario(scenario, outcome))
    elapsed = time.perf_counter() - started
    result = {
        "schema_version": 1,
        "clip_count": len(items),
        "repeat_count": repeats,
        "scenario_count": len(outcomes),
        "wall_seconds": elapsed,
        "localisation_possible": False,
        "localisation_note": "The production pipeline factory constructs recognizer and aligner together; stage-isolated sharing is not available through build_pipeline.",
        "scenarios": outcomes,
        "environment": environment(),
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        json.dumps(result, indent=2, allow_nan=False) + "\n", encoding="utf-8"
    )
    return result


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path)
    parser.add_argument("--models-root", type=Path)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--scratch", type=Path)
    parser.add_argument("--sample", type=int)
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--repeats", type=int, default=5)
    parser.add_argument("--timeout-s", type=float, default=300)
    parser.add_argument("--self-check", action="store_true")
    parser.add_argument(_CHILD_FLAG, action="store_true")
    parser.add_argument("--scenario")
    args = parser.parse_args()
    if args.self_check:
        result = self_check()
        print(json.dumps(result))
        raise SystemExit(0 if result["passed"] else 1)
    if getattr(args, "_scenario_child"):
        if not all((args.root, args.models_root, args.scratch, args.scenario)):
            parser.error("scenario child arguments are incomplete")
        _child_main(args)
        return
    if not all((args.root, args.models_root, args.out)):
        parser.error("--root, --models-root, and --out are required")
    run(
        args.root,
        args.models_root,
        args.scratch or args.out.parent,
        args.out,
        sample_count=args.sample,
        seed=args.seed,
        repeats=args.repeats,
        timeout=args.timeout_s,
    )


if __name__ == "__main__":
    main()
