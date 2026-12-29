"""Manually qualify the installed Phi-4-mini CPU context-judge adapter."""

from __future__ import annotations

import argparse
import importlib
import importlib.metadata
import json
import math
import os
import platform
import socket
import statistics
import sys
import time
from collections import defaultdict
from pathlib import Path
from typing import Any

from muteinous.core.filtering.judgment import JudgeRequest
from muteinous.core.filtering.matching import Match, Occurrence
from muteinous.infrastructure.inference.context_judge import ManagedJudgeProvider
from muteinous.infrastructure.inference.models import (
    ActivationApproval,
    DownloadApproval,
    ModelStore,
)
from muteinous.infrastructure.inference.phi4_mini import (
    DECISION_THRESHOLD,
    Phi4MiniJudge,
    phi4_mini_adapter,
)
from muteinous.infrastructure.platform.process_memory import peak_working_set_bytes
from muteinous.models.segment import SegmentKey

_FEW_SHOT = {"dev-deity-001", "dev-mild-001", "dev-slur-001", "dev-mild-002"}


def _request(row: dict[str, Any]) -> JudgeRequest:
    start, end = row["span"]
    occurrence = Occurrence(
        SegmentKey("qualification", row["id"]),
        "text",
        start,
        end,
        row["id"],
        row["id"],
        Match(
            row["id"],
            row["id"],
            start,
            end,
            start,
            end,
            (),
            True,
            False,
        ),
    )
    return JudgeRequest(
        occurrence,
        row["text"],
        start,
        end,
        (row["category"],),
        None,
        None,
        None,
    )


def _percentiles(samples: list[float]) -> dict[str, float | None]:
    ordered = sorted(samples)
    if not ordered:
        return {"p50": None, "p95": None, "max": None}

    def at(fraction: float) -> float:
        return ordered[min(len(ordered) - 1, math.ceil(fraction * len(ordered)) - 1)]

    return {"p50": at(0.5), "p95": at(0.95), "max": ordered[-1]}


def _accuracy(rows: list[dict[str, Any]], scores: dict[str, float]) -> dict[str, Any]:
    by_split: dict[str, list[bool]] = defaultdict(list)
    categories: dict[str, dict[str, list[bool]]] = defaultdict(
        lambda: defaultdict(list)
    )
    for row in rows:
        correct = (scores[row["id"]] >= DECISION_THRESHOLD) == (
            row["label"] == "censor"
        )
        by_split[row["split"]].append(correct)
        categories[row["split"]][row["category"]].append(correct)
    return {
        split: {
            "micro": statistics.mean(values),
            "macro_category": statistics.mean(
                statistics.mean(group) for group in categories[split].values()
            ),
        }
        for split, values in by_split.items()
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--models", type=Path, required=True)
    parser.add_argument("--download", action="store_true")
    parser.add_argument("--full-prompt", type=int, default=-1)
    args = parser.parse_args()
    store = ModelStore(args.models)
    # This low-confidence limit affects no reported qualification figure.
    adapter = phi4_mini_adapter(0.5)
    if args.download:
        approval = DownloadApproval(store.request(adapter.manifest).artifact_key)
        store.download(adapter.manifest, approval)
        store.activate(
            adapter.manifest,
            ActivationApproval(adapter.manifest.model_id, adapter.manifest.revision),
        )
    store = ModelStore(args.models)

    def blocked(*_args: Any, **_kwargs: Any) -> None:
        raise RuntimeError("network access blocked during offline qualification")

    setattr(socket.socket, "connect", blocked)
    setattr(socket.socket, "connect_ex", blocked)
    setattr(socket, "create_connection", blocked)
    verify_started = time.perf_counter()
    store.resolve_active(adapter.manifest)
    verify_seconds = time.perf_counter() - verify_started
    load_started = time.perf_counter()
    judge = ManagedJudgeProvider(store, adapter).require_judge()
    peak_after_load = peak_working_set_bytes()
    load_seconds = time.perf_counter() - load_started
    if not isinstance(judge, Phi4MiniJudge):
        raise RuntimeError("unexpected adapter judge")

    corpus_path = (
        Path(__file__).resolve().parents[1]
        / "tests"
        / "fixtures"
        / "context_eval"
        / "corpus.jsonl"
    )
    rows = [
        json.loads(line)
        for line in corpus_path.read_text(encoding="utf-8").splitlines()
        if line
    ]
    rows = [row for row in rows if row["id"] not in _FEW_SHOT]
    benchmark_dir = Path(__file__).resolve().parents[1] / "benchmarks" / "context_model"
    sys.path.insert(0, str(benchmark_dir))
    eval_module: Any | None = None
    try:
        eval_module = importlib.import_module("evalcore")
        eval_rows = eval_module.load_corpus()
        eval_by_id = {row["id"]: row for row in eval_rows}
    except (ImportError, OSError, RuntimeError, ValueError) as _exc:
        eval_rows = []
        eval_by_id = {}
    finally:
        sys.path.remove(str(benchmark_dir))
    prefix = judge.prompt_parts(_request(rows[0]))[0]
    boundaries = []
    prompt_matches = []
    scores: dict[str, float] = {}
    full_scores: dict[str, float] = {}
    prefix_times: list[float] = []
    full_times: list[float] = []
    max_delta = 0.0
    flips = 0
    full_count = len(rows) if args.full_prompt < 0 else min(args.full_prompt, len(rows))
    full_prefix_ids = judge.tokenizer.encode(prefix, add_special_tokens=False).ids
    for index, row in enumerate(rows):
        request = _request(row)
        suffix = judge.prompt_parts(request)[1]
        if eval_module is not None:
            reference = eval_module.phi_aion_text(
                eval_module.build_messages(eval_by_id[row["id"]], eval_rows)
            )
            prompt_matches.append(prefix + suffix == reference)
        boundaries.append(
            judge.tokenizer.encode(prefix, add_special_tokens=False).ids
            + judge.tokenizer.encode(suffix, add_special_tokens=False).ids
            == judge.tokenizer.encode(prefix + suffix, add_special_tokens=False).ids
        )
        started = time.perf_counter()
        score = judge.judge(request, lambda: False)
        elapsed = time.perf_counter() - started
        scores[row["id"]] = score
        if index >= 5:
            prefix_times.append(elapsed)
        if index < full_count:
            started = time.perf_counter()
            full_ids = (
                full_prefix_ids
                + judge.tokenizer.encode(suffix, add_special_tokens=False).ids
            )
            full_score = judge.probability(full_ids, None)
            elapsed = time.perf_counter() - started
            full_scores[row["id"]] = full_score
            if index >= 5:
                full_times.append(elapsed)
            max_delta = max(max_delta, abs(score - full_score))
            flips += (score >= DECISION_THRESHOLD) != (full_score >= DECISION_THRESHOLD)
    first_twenty = rows[:20]
    repeated = [
        [judge.judge(_request(row), lambda: False) for row in first_twenty]
        for _ in range(2)
    ]
    deterministic_delta = max(
        (
            abs(scores[row["id"]] - value)
            for run in repeated
            for row, value in zip(first_twenty, run, strict=True)
        ),
        default=0.0,
    )
    packages = {}
    for package in ("onnxruntime", "tokenizers", "numpy"):
        packages[package] = importlib.metadata.version(package)
    output = {
        "packages": packages,
        "providers": judge.session.get_providers(),
        "cpu": platform.processor(),
        "logical_cpus": os.cpu_count(),
        "cold_integrity_seconds": verify_seconds,
        "load_and_prefix_seconds": load_seconds,
        "items": len(rows),
        "prefix_boundary_all_exact": all(boundaries),
        "prompt_text_matches_evalcore": (
            all(prompt_matches) if eval_module is not None else None
        ),
        "full_prompt_items": len(full_scores),
        "max_probability_delta": max_delta,
        "decision_flips": flips,
        "determinism_max_delta": deterministic_delta,
        "accuracy": _accuracy(rows, scores),
        "latency_seconds": {
            "prefix": _percentiles(prefix_times),
            "full_prompt": _percentiles(full_times),
        },
        "peak_working_set_bytes": peak_working_set_bytes(),
        "peak_working_set_after_load_bytes": peak_after_load,
    }
    print(json.dumps(output, allow_nan=False, separators=(",", ":")))


if __name__ == "__main__":
    main()
