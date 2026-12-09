from __future__ import annotations

import argparse
import datetime
import json
import math
import os
import subprocess
import sys
from itertools import combinations
from pathlib import Path
from workspace import configure_workspace, workspace_root

import evalcore

ROOT = workspace_root()

MODELS = list(evalcore.ARMS)
ROUTE = "onnxruntime"
ITEM_COUNT = 20
THREAD_ENV = "CONTEXT_EVAL_INTRA_OP_NUM_THREADS"
WORK = ROOT / "runs" / "determinism-work"
OUTPUT = ROOT / "determinism.json"


def max_pairwise_differences(runs):
    if len(runs) < 2:
        return {"yes": None, "no": None, "by_item": {}}
    item_ids = [row["item_id"] for row in runs[0]]
    maps = [{row["item_id"]: row for row in run} for run in runs]
    if any(set(mapping) != set(item_ids) for mapping in maps):
        raise ValueError("determinism runs do not contain identical item IDs")
    result = {"yes": None, "no": None, "by_item": {}}
    for item_id in item_ids:
        item = {"yes": 0.0, "no": 0.0}
        for left, right in combinations(maps, 2):
            for answer in ("yes", "no"):
                difference = abs(left[item_id][f"logit_{answer}"] - right[item_id][f"logit_{answer}"])
                item[answer] = max(item[answer], difference)
        result["by_item"][item_id] = item
        for answer in ("yes", "no"):
            result[answer] = max(result[answer] or 0.0, item[answer])
    return result


def worker(model, output_path, ep="cpu"):
    corpus = evalcore.load_corpus()
    rows = [row for row in corpus if row["split"] == "dev" and row["id"] not in evalcore.FEW_SHOT][:ITEM_COUNT]
    adapter = evalcore.make_adapter(model, ROUTE, ep)
    results = []
    for row in rows:
        scored = adapter.score(evalcore.build_messages(row, corpus))
        results.append({
            "item_id": row["id"],
            "logit_yes": scored["logit_yes"],
            "logit_no": scored["logit_no"],
            "yes_id": scored["yes_id"],
            "no_id": scored["no_id"],
            "n_prompt_tokens": scored["n_prompt_tokens"],
        })
    Path(output_path).write_text(json.dumps(results, allow_nan=False) + "\n", encoding="utf-8")


def run_trial(model, label, threads, ep="cpu", work=WORK):
    output_path = work / model / f"{label}.json"
    output_path.parent.mkdir(parents=True, exist_ok=True)
    env = os.environ.copy()
    env.pop(THREAD_ENV, None)
    env.pop("CONTEXT_EVAL_ALLOW_TEST", None)
    if threads is not None:
        env[THREAD_ENV] = str(threads)
    command = [
        sys.executable,
        str(Path(__file__).resolve()),
        "--worker",
        "--model",
        model,
        "--ep",
        ep,
        "--out",
        str(output_path),
        "--workspace",
        str(ROOT),
    ]
    result = subprocess.run(command, cwd=ROOT, env=env, capture_output=True, text=True, check=False)
    if result.returncode == 0 and output_path.is_file():
        return {"results": json.loads(output_path.read_text(encoding="utf-8")), "error": None}
    return {
        "results": None,
        "error": {
            "returncode": result.returncode,
            "stderr": result.stderr.strip(),
            "stdout": result.stdout.strip(),
        },
    }


def run_model(model, selected_ids, ep="cpu", work=WORK, threshold=None):
    defaults = [run_trial(model, f"default-{index}", None, ep, work) for index in range(1, 4)]
    single = run_trial(model, "intra-op-1", 1, ep, work)
    errors = []
    for label, result in [(f"default-{i}", value) for i, value in enumerate(defaults, 1)] + [("intra-op-1", single)]:
        if result["error"] is not None:
            errors.append({"trial": label, **result["error"]})
    default_results = [result["results"] for result in defaults]
    single_results = single["results"]
    default_differences = max_pairwise_differences(default_results) if all(default_results) else None
    thread_differences = max_pairwise_differences([default_results[0], single_results]) if default_results[0] and single_results else None
    all_results=[value["results"] for value in defaults]+[single["results"]]
    flips=[]
    if threshold is not None and all(all_results):
        for item_id in selected_ids:
            decisions=[]
            for run in all_results:
                row=next(row for row in run if row["item_id"]==item_id)
                p=1.0/(1.0+math.exp(max(-700,min(700,row["logit_no"]-row["logit_yes"]))))
                decisions.append(p>=threshold)
            if len(set(decisions))>1: flips.append(item_id)
    return {
        "route": ROUTE,
        "fixed_dev_item_ids": selected_ids,
        "default_processes": 3,
        "default_intra_op_num_threads": "runtime default",
        "intra_op_num_threads_1_processes": 1,
        "max_abs_logit_difference_across_default_runs": default_differences,
        "max_abs_logit_difference_intra_op_1_vs_default": thread_differences,
        "errors": errors,
        "frozen_threshold":threshold,
        "decision_flip_item_ids_across_runs":flips,
        "any_decision_flip_across_runs":bool(flips),
        "runs": {
            **{f"default-{i}": value["results"] for i, value in enumerate(defaults, 1)},
            "intra-op-1": single["results"],
        },
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--workspace")
    parser.add_argument("--worker", action="store_true")
    parser.add_argument("--model", choices=MODELS)
    parser.add_argument("--out")
    parser.add_argument("--ep", choices=("cpu","webgpu"), default="cpu")
    parser.add_argument("--models", help="comma-separated model IDs")
    parser.add_argument("--threshold", type=float)
    parser.add_argument("--work")
    args = parser.parse_args()
    ROOT = configure_workspace(args.workspace)
    WORK = ROOT / "runs" / "determinism-work"
    OUTPUT = ROOT / "determinism.json"
    if args.worker:
        if not args.model or not args.out:
            raise SystemExit("--worker requires --model and --out")
        worker(args.model, args.out, args.ep)
        return 0
    corpus = evalcore.load_corpus()
    rows = [row for row in corpus if row["split"] == "dev" and row["id"] not in evalcore.FEW_SHOT][:ITEM_COUNT]
    if len(rows) != ITEM_COUNT:
        raise RuntimeError(f"expected {ITEM_COUNT} fixed non-few-shot DEV items, got {len(rows)}")
    selected_ids = [row["id"] for row in rows]
    requested=args.models.split(",") if args.models else MODELS
    if any(model not in MODELS for model in requested): raise SystemExit("--models contains unsupported model")
    frozen=json.loads((Path(__file__).resolve().parent/"results"/"thresholds-gpu.json").read_text(encoding="utf-8")) if args.ep=="webgpu" else {}
    thresholds={model:(args.threshold if model=="phi4mini-ort" else frozen[f"{model}-gpu"] if args.ep=="webgpu" else None) for model in requested}
    results = {
        "split": "dev",
        "prompt_version": evalcore.PROMPT_VERSION,
        "corpus_sha256": evalcore.CORPUS_SHA256,
        "fixed_item_count": ITEM_COUNT,
        "default_vs_thread_1_method": "3 fresh default-thread processes compared pairwise; a fourth fresh process uses ONNX Runtime intra_op_num_threads=1 and is compared with default run 1.",
        "started_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "models": {},
        "execution_provider":args.ep,
    }
    work = Path(args.work) if args.work else (
        ROOT / "runs" / "determinism-gpu-work" if args.ep == "webgpu" else WORK
    )
    if not work.is_absolute():
        work = ROOT / work
    for model in requested:
        results["models"][f"{model}-gpu" if args.ep=="webgpu" else model] = run_model(model, selected_ids,args.ep,work,thresholds.get(model))
    results["ended_at"] = datetime.datetime.now(datetime.timezone.utc).isoformat()
    output = Path(args.out) if args.out else (
        ROOT / "determinism-gpu.json" if args.ep == "webgpu" else OUTPUT
    )
    if not output.is_absolute():
        output = ROOT / output
    output.write_text(json.dumps(results, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    return 0 if all(not row["errors"] for row in results["models"].values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
