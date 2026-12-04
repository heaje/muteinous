"""Follow-up right-padding experiment; raw data stays in runs/batch/padded."""
from __future__ import annotations

import concurrent.futures
import argparse
import json
import math
import random
import statistics
import time
from pathlib import Path

import numpy as np

import batch_eval as old
import evalcore
from gpu_memory import GpuMemorySampler
from run import peak_working_set

ROOT = old.ROOT
TARGETS = ("phi4mini", "smollm3-3b")


padded_matrix = old.padded_matrix
gather_last = old.gather_last


def pad_id_for(adapter):
    config = json.loads((adapter.base / "tokenizer_config.json").read_text(encoding="utf-8"))
    token = config.get("pad_token") or config.get("eos_token")
    if isinstance(token, dict):
        token = token.get("content")
    if isinstance(token, str):
        value = adapter.tok.token_to_id(token)
        if value is not None:
            return value
    raise RuntimeError(f"tokenizer_config.json has no resolvable pad/eos token: {token!r}")


def formatted_prompts(adapter, items, corpus):
    return [(adapter.format(evalcore.build_messages(item, corpus)) if hasattr(adapter, "format")
             else evalcore.phi_aion_text(evalcore.build_messages(item, corpus))) for item in items]


def predict_padded(adapter, items, corpus, batch_size, *, sorted_by_length=True):
    prompts = formatted_prompts(adapter, items, corpus)
    encoded = [adapter.tok.encode(x, add_special_tokens=False).ids for x in prompts]
    order = sorted(range(len(items)), key=lambda i: len(encoded[i])) if sorted_by_length else list(range(len(items)))
    output = {}
    compositions = []
    real_tokens = sum(map(len, encoded))
    padded_tokens = 0
    for start in range(0, len(order), batch_size):
        indices = order[start:start + batch_size]
        matrix, mask, lengths = padded_matrix([encoded[i] for i in indices], pad_id_for(adapter))
        padded_tokens += matrix.size - sum(lengths)
        logits = old.make_feeds(adapter, matrix, mask)
        if logits.shape[1] != matrix.shape[1]:
            raise RuntimeError(f"model did not return all padded positions: logits {logits.shape}, input {matrix.shape}")
        selected = gather_last(logits, lengths)
        for row, index in enumerate(indices):
            values = evalcore.analyze(selected[row], adapter.yes, adapter.no,
                                      lambda token: adapter.tok.decode([token], skip_special_tokens=False))
            values["n_prompt_tokens"] = lengths[row]
            values["p_censor"] = 1.0 / (1.0 + math.exp(max(-700, min(700, values["logit_no"] - values["logit_yes"]))))
            output[items[index]["id"]] = values
        compositions.append({"item_ids": [items[i]["id"] for i in indices], "real_lengths": lengths,
                             "batch": len(indices), "width": matrix.shape[1]})
    return output, compositions, padded_tokens, real_tokens


def memory_for_config(adapter, operation):
    sampler = GpuMemorySampler().start().begin_process()
    working = None
    try:
        operation()
    finally:
        try:
            working = peak_working_set()
        except Exception as exc:
            working = {"error": f"{type(exc).__name__}: {exc}"}
        gpu = sampler.finish()
    return working, gpu


def accuracy(rowset, values, model):
    correct = [((values[row["id"]]["p_censor"] >= old.THRESHOLDS[model]) == (row["label"] == "censor"))
               for row in rowset]
    cats = {}
    for row, result in zip(rowset, correct):
        cats.setdefault(row["category"], []).append(result)
    return {"accuracy": sum(correct) / len(correct),
            "macro_accuracy": statistics.mean(statistics.mean(v) for v in cats.values())}


def compare(items, lhs, rhs, model):
    result = old.compare(items, lhs, rhs, model)
    result["accuracy_batched"] = accuracy(items, lhs, model)
    result["accuracy_reference"] = accuracy(items, rhs, model)
    return result


def run_padded(model, do_correctness=True):
    arm = old.ARMS[model]
    out = ROOT / "runs" / "batch" / "padded" / arm
    out.mkdir(parents=True, exist_ok=True)
    corpus = evalcore.load_corpus()
    dev = [r for r in corpus if r["split"] == "dev" and r["id"] not in old.FEW]
    test = [r for r in corpus if r["split"] == "test"]
    evalcore.configure_execution_provider("webgpu")
    adapter = evalcore.make_adapter(model, "onnxruntime")
    (out / "graph.json").write_text(json.dumps(old.details(adapter), indent=2), encoding="utf-8")
    base_dev = old.predictions(ROOT / "runs" / f"dev-{arm}" / "results.jsonl")
    base_test = old.predictions(ROOT / "runs" / f"test-{arm}" / "results.jsonl")
    rng = random.Random(20261203)
    sample = rng.sample(dev, 20)
    previous_summary_path = out / "summary.json"
    previous_summary = (json.loads(previous_summary_path.read_text(encoding="utf-8"))
                        if previous_summary_path.exists() else {})
    correctness = dict(previous_summary.get("correctness", {}))
    for size in ((4, 16) if do_correctness else ()):
        try:
            check_adapter = evalcore.make_adapter(model, "onnxruntime")
            scored, _, pad, real = predict_padded(check_adapter, sample, corpus, size)
            correctness[str(size)] = {
                "max_abs_logit_delta": max(max(abs(scored[r["id"]][k] - base_dev[r["id"]][k])
                                                for k in ("logit_yes", "logit_no")) for r in sample),
                "flips": sum((scored[r["id"]]["p_censor"] >= old.THRESHOLDS[model]) !=
                             (base_dev[r["id"]]["p_censor"] >= old.THRESHOLDS[model]) for r in sample),
                "padding_overhead_ratio": pad / real}
        except Exception as exc:
            correctness[str(size)] = {"error": f"{type(exc).__name__}: {exc}"}
    prompts = formatted_prompts(adapter, dev, corpus)
    encoded_lengths = [len(adapter.tok.encode(text, add_special_tokens=False).ids) for text in prompts]
    logits_meta = next(x for x in old.details(adapter)[0]["outputs"] if x["name"] == "logits")
    vocab_size = logits_meta["shape"][-1]
    logits_bytes = 2 if logits_meta["type"] == "tensor(float16)" else 4
    # A correctness attempt can lose the WebGPU device. Recreate the session
    # before the independently sampled scaling configurations.
    evalcore.configure_execution_provider("webgpu")
    adapter = evalcore.make_adapter(model, "onnxruntime")
    scaling = []
    previous = None
    best = None
    for size in (1, 2, 4, 8, 16, 32, 64, 128):
        timings = []
        error = None
        pad_count = real_count = 0
        def pass_once():
            return predict_padded(adapter, dev, corpus, size)
        sampler = GpuMemorySampler().start().begin_process()
        working = None
        try:
            for run in range(4):
                started = time.perf_counter()
                _, _, padded, real = pass_once()
                elapsed = time.perf_counter() - started
                if run:
                    timings.append(elapsed)
                    pad_count, real_count = padded, real
                if elapsed > 300:
                    raise TimeoutError(f"pass exceeded 300 seconds ({elapsed:.6f}s)")
        except Exception as exc:
            error = f"{type(exc).__name__}: {exc}"
        finally:
            try:
                working = peak_working_set()
            except Exception as exc:
                working = {"error": f"{type(exc).__name__}: {exc}"}
            gpu = sampler.finish()
        mean_time = statistics.mean(timings) if timings else None
        batches = math.ceil(len(dev) / size)
        rate = len(dev) / mean_time if mean_time else None
        sorted_indices = sorted(range(len(encoded_lengths)), key=lambda i: encoded_lengths[i])
        estimated_logits_bytes = max(
            len(group) * max(encoded_lengths[i] for i in group) * vocab_size * logits_bytes
            for start in range(0, len(sorted_indices), size)
            for group in [sorted_indices[start:start + size]])
        row = {"batch_size": size, "pass_wall_s": timings, "items_per_second": rate,
               "speedup_vs_batch1": None, "mean_batch_latency_s": mean_time / batches if mean_time else None,
               "padding_overhead_tokens": pad_count, "real_tokens": real_count,
               "padding_overhead_ratio": pad_count / real_count if real_count else None,
               "working_set": working, "gpu_memory": gpu, "error": error,
               "all_position_logits_estimated_bytes": estimated_logits_bytes}
        if error:
            scaling.append(row)
            break
        if best is None or rate > next(x["items_per_second"] for x in scaling if x["batch_size"] == best):
            best = size
        scaling.append(row)
        if previous and rate < previous * 1.05:
            break
        previous = rate
    if scaling and scaling[0]["items_per_second"]:
        base_rate = scaling[0]["items_per_second"]
        for row in scaling:
            if row["items_per_second"] is not None:
                row["speedup_vs_batch1"] = row["items_per_second"] / base_rate
    results = {"model": model, "strategy": "right-pad with EOS and attention mask; gather logits at length-1",
               "pad_token_id": pad_id_for(adapter), "correctness": correctness, "scaling": scaling,
               "best_batch_size": best, "equivalence": {}, "order": {}, "determinism": {},
               "errors": [x["error"] for x in scaling if x["error"]]}
    if best:
        dev_out, comp, _, _ = predict_padded(adapter, dev, corpus, best)
        original_allow_test = __import__("os").environ.get("CONTEXT_EVAL_ALLOW_TEST")
        __import__("os").environ["CONTEXT_EVAL_ALLOW_TEST"] = "1"
        try:
            test_out, _, _, _ = predict_padded(adapter, test, corpus, best)
        finally:
            if original_allow_test is None:
                __import__("os").environ.pop("CONTEXT_EVAL_ALLOW_TEST", None)
            else:
                __import__("os").environ["CONTEXT_EVAL_ALLOW_TEST"] = original_allow_test
        results["equivalence"] = {
            "dev": compare(dev, dev_out, base_dev, model),
            "test": compare(test, test_out, base_test, model)}
        shuffled = list(dev)
        random.Random(20261203).shuffle(shuffled)
        shuffled_out, _, _, _ = predict_padded(adapter, shuffled, corpus, best)
        repeated, _, _, _ = predict_padded(adapter, dev, corpus, best)
        results["order"] = old.compare(dev, dev_out, shuffled_out, model)
        results["determinism"] = old.compare(dev, dev_out, repeated, model)
        (out / "best_composition.json").write_text(json.dumps(comp, indent=2), encoding="utf-8")
        for split, rows, values in (("dev", dev, dev_out), ("test", test, test_out)):
            with (out / f"{split}.jsonl").open("w", encoding="utf-8") as f:
                for row in rows:
                    f.write(json.dumps({"item_id": row["id"], **values[row["id"]]}) + "\n")
    (out / "summary.json").write_text(json.dumps(results, indent=2), encoding="utf-8")
    return results


def latency_diagnostic(model):
    corpus = evalcore.load_corpus()
    rows = [r for r in corpus if r["split"] == "dev" and r["id"] not in old.FEW]
    evalcore.configure_execution_provider("webgpu")
    adapter = evalcore.make_adapter(model, "onnxruntime")
    text = (adapter.format(evalcore.build_messages(rows[-1], corpus)) if hasattr(adapter, "format")
            else evalcore.phi_aion_text(evalcore.build_messages(rows[-1], corpus)))
    full = adapter.tok.encode(text, add_special_tokens=False).ids
    timings = []
    for length in (100, 200, 300, len(full)):
        ids = np.asarray([full[:length]], dtype=np.int64)
        if length > len(full):
            ids = np.asarray([full], dtype=np.int64)
        for _ in range(2):
            old.make_feeds(adapter, ids)
        elapsed = []
        for _ in range(5):
            start = time.perf_counter()
            old.make_feeds(adapter, ids)
            elapsed.append(time.perf_counter() - start)
        timings.append({"tokens": ids.shape[1], "latency_s": statistics.mean(elapsed)})
    slope, intercept = np.polyfit([r["tokens"] for r in timings], [r["latency_s"] for r in timings], 1)
    return {"model": model, "measurements": timings, "slope_ms_per_token": float(slope * 1000),
            "intercept_ms": float(intercept * 1000)}


def aion_diagnostics():
    import onnx
    model = onnx.load(str(ROOT / "models" / "aion-2.3b" / "model.onnx"), load_external_data=False)
    graph = model.graph
    constants = {}
    for initializer in graph.initializer:
        try:
            constants[initializer.name] = onnx.numpy_helper.to_array(initializer).tolist()
        except Exception:
            pass
    hardcoded = []
    for node in graph.node:
        if node.op_type in ("Reshape", "Expand", "ConstantOfShape"):
            for name in node.input:
                if name in constants and 1 in np.asarray(constants[name]).reshape(-1).tolist():
                    hardcoded.append({"node": node.name, "op": node.op_type, "constant": constants[name]})
    return {"inputs": [{"name": x.name, "shape": [d.dim_param or d.dim_value for d in x.type.tensor_type.shape.dim]}
                       for x in graph.input],
            "outputs": [{"name": x.name, "shape": [d.dim_param or d.dim_value for d in x.type.tensor_type.shape.dim]}
                        for x in graph.output],
            "candidate_batch1_shape_constants": hardcoded[:100]}


def concurrent_aion():
    results = []
    corpus = evalcore.load_corpus()
    items = [r for r in corpus if r["split"] == "dev" and r["id"] not in old.FEW]
    for workers in (2, 4):
        evalcore.configure_execution_provider("webgpu")
        adapters = [evalcore.make_adapter("aion-2.3b", "onnxruntime") for _ in range(workers)]
        tasks = [(i, item) for i, item in enumerate(items)]
        def process(pair):
            i, item = pair
            return adapters[i % workers].score(evalcore.build_messages(item, corpus))
        try:
            for adapter in adapters:
                adapter.score(evalcore.build_messages(items[0], corpus))
            started = time.perf_counter()
            with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
                list(pool.map(process, tasks))
            elapsed = time.perf_counter() - started
            results.append({"sessions": workers, "items": len(tasks), "wall_s": elapsed,
                            "items_per_second": len(tasks) / elapsed, "error": None})
        except Exception as exc:
            results.append({"sessions": workers, "error": f"{type(exc).__name__}: {exc}"})
    return results


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--workspace")
    parser.add_argument("--models", nargs="+", choices=TARGETS, default=list(TARGETS))
    parser.add_argument("--skip-diagnostics", action="store_true")
    parser.add_argument("--unsorted-only", choices=TARGETS)
    parser.add_argument("--latency-only", choices=("phi4mini", "smollm3-3b", "aion-2.3b"))
    parser.add_argument("--aion-concurrency-only", action="store_true")
    parser.add_argument("--aion-graph-only", action="store_true")
    parser.add_argument("--scale-only", choices=TARGETS)
    args = parser.parse_args()
    global ROOT
    ROOT = configure_workspace(args.workspace)
    old.ROOT = ROOT
    out = ROOT / "runs" / "batch" / "padded"
    out.mkdir(parents=True, exist_ok=True)
    prior_path = out / "followup.json"
    result = (json.loads(prior_path.read_text(encoding="utf-8")) if prior_path.exists()
              else {"models": [], "latency_diagnostic": [], "aion_graph_diagnostic": None, "aion_concurrency": []})
    if args.unsorted_only:
        model = args.unsorted_only
        arm = old.ARMS[model]
        summary_path = out / arm / "summary.json"
        if not summary_path.is_file():
            raise RuntimeError(f"missing padded summary: {summary_path}")
        best = json.loads(summary_path.read_text(encoding="utf-8"))["best_batch_size"]
        corpus = evalcore.load_corpus()
        dev = [r for r in corpus if r["split"] == "dev" and r["id"] not in old.FEW]
        evalcore.configure_execution_provider("webgpu")
        adapter = evalcore.make_adapter(model, "onnxruntime")
        run_times = []
        last = None
        for index in range(4):
            start = time.perf_counter()
            last = predict_padded(adapter, dev, corpus, best, sorted_by_length=False)
            elapsed = time.perf_counter() - start
            if index:
                run_times.append(elapsed)
        unsorted = {"model": model, "batch_size": best, "pass_wall_s": run_times,
                    "items_per_second": len(dev) / statistics.mean(run_times),
                    "mean_batch_latency_s": statistics.mean(run_times) / math.ceil(len(dev) / best),
                    "padding_overhead_tokens": last[2], "real_tokens": last[3],
                    "padding_overhead_ratio": last[2] / last[3]}
        result["unsorted_variant"] = unsorted
        (out / "unsorted.json").write_text(json.dumps(unsorted, indent=2), encoding="utf-8")
        prior_path.write_text(json.dumps(result, indent=2), encoding="utf-8")
        report = ROOT / "docgen" / "batch_report.json"
        json_report = json.loads(report.read_text(encoding="utf-8"))
        json_report["padded_followup"] = result
        report.write_text(json.dumps(json_report, indent=2), encoding="utf-8")
        with (ROOT / "docgen" / "batch_report.md").open("a", encoding="utf-8") as f:
            f.write(f"\nUnsorted variant at B={best}: `{json.dumps(unsorted)}`\n")
        return
    if args.latency_only:
        diagnostic = latency_diagnostic(args.latency_only)
        result.setdefault("latency_diagnostic", [])
        result["latency_diagnostic"] = [x for x in result["latency_diagnostic"]
                                        if x.get("model") != args.latency_only] + [diagnostic]
        prior_path.write_text(json.dumps(result, indent=2), encoding="utf-8")
        report = ROOT / "docgen" / "batch_report.json"
        json_report = json.loads(report.read_text(encoding="utf-8"))
        json_report["padded_followup"] = result
        report.write_text(json.dumps(json_report, indent=2), encoding="utf-8")
        with (ROOT / "docgen" / "batch_report.md").open("a", encoding="utf-8") as f:
            f.write(f"\nToken latency `{args.latency_only}`: `{json.dumps(diagnostic)}`\n")
        return
    if args.aion_concurrency_only:
        value = concurrent_aion()
        result["aion_concurrency"] = value
        prior_path.write_text(json.dumps(result, indent=2), encoding="utf-8")
        report = ROOT / "docgen" / "batch_report.json"
        json_report = json.loads(report.read_text(encoding="utf-8"))
        json_report["padded_followup"] = result
        report.write_text(json.dumps(json_report, indent=2), encoding="utf-8")
        with (ROOT / "docgen" / "batch_report.md").open("a", encoding="utf-8") as f:
            f.write(f"\nAion concurrent sessions: `{json.dumps(value)}`\n")
        return
    if args.aion_graph_only:
        value = aion_diagnostics()
        result["aion_graph_diagnostic"] = value
        prior_path.write_text(json.dumps(result, indent=2), encoding="utf-8")
        report = ROOT / "docgen" / "batch_report.json"
        json_report = json.loads(report.read_text(encoding="utf-8"))
        json_report["padded_followup"] = result
        report.write_text(json.dumps(json_report, indent=2), encoding="utf-8")
        with (ROOT / "docgen" / "batch_report.md").open("a", encoding="utf-8") as f:
            f.write(f"\nAion graph diagnostic: `{json.dumps(value)}`\n")
        return
    if args.scale_only:
        model = args.scale_only
        summary = run_padded(model, do_correctness=False)
        model_results = {row.get("model"): row for row in result.get("models", [])}
        model_results[model] = summary
        result["models"] = [model_results[m] for m in TARGETS if m in model_results]
        prior_path.write_text(json.dumps(result, indent=2), encoding="utf-8")
        report = ROOT / "docgen" / "batch_report.json"
        json_report = json.loads(report.read_text(encoding="utf-8"))
        json_report["padded_followup"] = result
        report.write_text(json.dumps(json_report, indent=2), encoding="utf-8")
        with (ROOT / "docgen" / "batch_report.md").open("a", encoding="utf-8") as f:
            f.write(f"\nIndependent padded scaling rerun `{model}`: `{json.dumps(summary['scaling'])}`\n")
        return
    model_results = {row.get("model"): row for row in result.get("models", [])}
    for model in args.models:
        try:
            model_results[model] = run_padded(model)
        except Exception as exc:
            failure = {"model": model, "fatal_error": f"{type(exc).__name__}: {exc}"}
            model_results[model] = failure
            (out / old.ARMS[model] / "fatal_error.json").write_text(
                json.dumps(failure, indent=2), encoding="utf-8")
    result["models"] = [model_results[m] for m in TARGETS if m in model_results]
    if not args.skip_diagnostics:
        result["latency_diagnostic"] = []
        for model in ("phi4mini", "smollm3-3b", "aion-2.3b"):
            try:
                result["latency_diagnostic"].append(latency_diagnostic(model))
            except Exception as exc:
                result["latency_diagnostic"].append({"model": model, "error": f"{type(exc).__name__}: {exc}"})
        try:
            result["aion_graph_diagnostic"] = aion_diagnostics()
        except Exception as exc:
            result["aion_graph_diagnostic"] = {"error": f"{type(exc).__name__}: {exc}"}
        try:
            result["aion_concurrency"] = concurrent_aion()
        except Exception as exc:
            result["aion_concurrency"] = [{"error": f"{type(exc).__name__}: {exc}"}]
    (out / "followup.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    report_path = ROOT / "docgen" / "batch_report.json"
    old_report = json.loads(report_path.read_text(encoding="utf-8")) if report_path.exists() else {}
    old_report["padded_followup"] = result
    report_path.write_text(json.dumps(old_report, indent=2), encoding="utf-8")
    report_md = ROOT / "docgen" / "batch_report.md"
    with report_md.open("a", encoding="utf-8") as f:
        f.write("\n\n## Follow-up: right-padded batching\n\n")
        for model in result["models"]:
            if "scaling" not in model:
                f.write(f"### {model.get('model')}\n\nFollow-up failed: `{model.get('fatal_error')}`\n")
                continue
            f.write(f"### {model['model']}\n\n")
            f.write("| B | items/s | speedup | padding / real tokens | GPU dedicated/shared MB | error |\n|---:|---:|---:|---:|---:|---|\n")
            for row in model["scaling"]:
                memory = row["gpu_memory"]
                f.write(f"| {row['batch_size']} | {row['items_per_second']} | {row['speedup_vs_batch1']} | "
                        f"{row['padding_overhead_tokens']}/{row['real_tokens']} | "
                        f"{memory.get('peak_gpu_dedicated_mb')}/{memory.get('peak_gpu_shared_mb')} | {row['error']} |\n")
            f.write(f"\nCorrectness: `{json.dumps(model['correctness'])}`\n\nEquivalence: `{json.dumps(model['equivalence'])}`\n")
            f.write(f"\nOrder: `{json.dumps(model['order'])}`\n\nDeterminism: `{json.dumps(model['determinism'])}`\n")
        f.write(f"\n### Token-latency diagnostic\n\n`{json.dumps(result['latency_diagnostic'])}`\n")
        f.write(f"\n### Aion graph and concurrent-session diagnostic\n\n`{json.dumps(result['aion_graph_diagnostic'])}`\n\n`{json.dumps(result['aion_concurrency'])}`\n")


if __name__ == "__main__":
    main()
