"""Measure preparation scaling over the sampled local speech corpus."""

from __future__ import annotations

import argparse
import concurrent.futures
import hashlib
import json
import time
from pathlib import Path
from typing import Any

import numpy as np
import psutil
from common import WorkItem, sampled, scan_root

from muteinous.core.audio.resample import prepare_analysis_audio
from muteinous.infrastructure.sources.fingerprints import open_stable_source
from muteinous.infrastructure.sources.paths import source_path
from muteinous.plugins.video_games.formats.audio.supported import AUDIO_FORMATS


def _read_blocks(item: WorkItem) -> tuple[Any, tuple[bytes, ...]]:
    fmt = next(value for value in AUDIO_FORMATS if value.id == item.format_id)
    with open_stable_source(source_path(Path(item.root), Path(item.asset_id))) as (
        source,
        size,
    ):
        reader = fmt.open(source, size)
        return reader.info, tuple(reader.blocks())


def _prepare_process(item: WorkItem) -> tuple[int, np.ndarray]:
    info, blocks = _read_blocks(item)
    return item.index, prepare_analysis_audio(info, blocks)


def _tree_cpu_seconds() -> float:
    root = psutil.Process()
    processes = [root, *root.children(recursive=True)]
    total = 0.0
    for process in processes:
        try:
            times = process.cpu_times()
            total += times.user + times.system
        except psutil.Error:
            continue
    return total


def _same_outputs(
    expected: dict[int, np.ndarray], actual: list[tuple[int, np.ndarray]]
) -> bool:
    return len(expected) == len(actual) and all(
        index in expected and np.array_equal(expected[index], values)
        for index, values in actual
    )


def _measure(
    name: str,
    workers: int,
    items: list[WorkItem],
    decoded: dict[int, tuple[Any, tuple[bytes, ...]]],
    reference: dict[int, np.ndarray],
) -> dict[str, Any]:
    before_cpu = _tree_cpu_seconds()
    started = time.perf_counter()
    worker_cpu_seconds = 0.0
    if name == "sequential":
        outputs = [
            (item.index, prepare_analysis_audio(*decoded[item.index])) for item in items
        ]
    elif name == "threads":
        with concurrent.futures.ThreadPoolExecutor(workers) as pool:
            outputs = list(
                pool.map(
                    lambda item: (
                        item.index,
                        prepare_analysis_audio(*decoded[item.index]),
                    ),
                    items,
                )
            )
    else:
        with concurrent.futures.ProcessPoolExecutor(
            workers,
            mp_context=__import__("multiprocessing").get_context("spawn"),
        ) as pool:
            outputs = list(pool.map(_prepare_process, items))
            for process in pool._processes.values():
                try:
                    times = psutil.Process(process.pid).cpu_times()
                    worker_cpu_seconds += times.user + times.system
                except OSError, psutil.Error, AttributeError:
                    continue
            wall = time.perf_counter() - started
            after_cpu = _tree_cpu_seconds()
    if name != "processes":
        wall = time.perf_counter() - started
        after_cpu = _tree_cpu_seconds()
    cpu_seconds = max(0.0, after_cpu - before_cpu) + worker_cpu_seconds
    return {
        "mode": name,
        "workers": workers,
        "wall_seconds": wall,
        "speedup_vs_sequential": None,
        "cpu_seconds": cpu_seconds,
        "cpu_utilisation_of_machine": (
            cpu_seconds / (wall * (psutil.cpu_count() or 1)) if wall else None
        ),
        "outputs_bit_identical_to_sequential": _same_outputs(reference, outputs),
        "clips": len(outputs),
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--sample", type=int, default=40)
    parser.add_argument("--seed", type=int, default=1)
    args = parser.parse_args()
    inventory, _ = scan_root(args.root)
    items = sampled(inventory, args.sample, args.seed)
    decoded = {item.index: _read_blocks(item) for item in items}
    reference = {
        item.index: prepare_analysis_audio(*decoded[item.index]) for item in items
    }
    measurements = [_measure("sequential", 1, items, decoded, reference)]
    baseline = measurements[0]["wall_seconds"]
    for workers in (1, 2, 4, 8, 16):
        measurements.append(_measure("threads", workers, items, decoded, reference))
    for workers in (2, 4, 8):
        measurements.append(_measure("processes", workers, items, decoded, reference))
    for measurement in measurements:
        measurement["speedup_vs_sequential"] = (
            baseline / measurement["wall_seconds"]
            if measurement["wall_seconds"]
            else None
        )
    result = {
        "clip_count": len(items),
        "audio_seconds": sum(item.duration for item in items),
        "decoded_blocks_preloaded_for": ["sequential", "threads"],
        "process_pool_note": "Each spawned worker reads its own selected clip; process startup and output transfer are included in wall time.",
        "outputs_bit_identical": all(
            row["outputs_bit_identical_to_sequential"] for row in measurements
        ),
        "input_signature": hashlib.sha256(
            json.dumps(
                [(item.index, item.fingerprint) for item in items],
                separators=(",", ":"),
            ).encode()
        ).hexdigest(),
        "measurements": measurements,
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
