"""Batch-scoring experiment for the three frozen GPU arms.

Prompts are bucketed by exact token length. This deliberately avoids padding
and the model-dependent position semantics of left/right padding; all rows in
a forward therefore have the same final real token.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import random
import statistics
import time
from collections import defaultdict
from pathlib import Path
from workspace import configure_workspace, workspace_root

import evalcore
from gpu_memory import GpuMemorySampler

ROOT = workspace_root()

ARMS = {"aion-2.3b": "aion-2.3b-gpu", "phi4mini": "phi4mini-gpu",
        "smollm3-3b": "smollm3-3b-gpu"}
THRESHOLDS = {"aion-2.3b": 0.40, "phi4mini": 0.15, "smollm3-3b": 0.75}
FEW = {"dev-deity-001", "dev-mild-001", "dev-slur-001", "dev-mild-002"}


def buckets(lengths):
    result = defaultdict(list)
    for index, length in enumerate(lengths):
        result[length].append(index)
    return result


def batch_composition(lengths, batch_size):
    groups = []
    for length, indices in sorted(buckets(lengths).items()):
        groups.extend((length, indices[start:start + batch_size])
                      for start in range(0, len(indices), batch_size))
    return groups


def last_logits(logits, batch, sequence):
    """Select final prompt position, including graphs returning only one logit."""
    import numpy as np
    value = np.asarray(logits)
    if value.ndim != 3 or value.shape[0] != batch:
        raise RuntimeError(f"unexpected logits shape {value.shape}; expected [batch, sequence, vocab]")
    if value.shape[1] == 1:
        return value[:, 0, :]
    if value.shape[1] != sequence:
        raise RuntimeError(f"logits sequence dimension {value.shape[1]} is neither 1 nor {sequence}")
    return value[:, -1, :]


def padded_matrix(sequences, pad_id):
    """Right-pad token rows and return IDs, attention mask, and real lengths."""
    import numpy as np
    lengths = [len(row) for row in sequences]
    if not lengths or any(length < 1 for length in lengths):
        raise ValueError("sequences must contain non-empty rows")
    width = max(lengths)
    ids = np.full((len(sequences), width), pad_id, dtype=np.int64)
    mask = np.zeros((len(sequences), width), dtype=np.int64)
    for index, row in enumerate(sequences):
        ids[index, :lengths[index]] = row
        mask[index, :lengths[index]] = 1
    return ids, mask, lengths


def gather_last(logits, lengths):
    """Select each padded row's logits at its final real prompt position."""
    import numpy as np
    value = np.asarray(logits)
    if value.ndim != 3 or value.shape[0] != len(lengths):
        raise RuntimeError(f"unexpected logits shape {value.shape}")
    if any(length < 1 or length > value.shape[1] for length in lengths):
        raise ValueError(f"invalid real sequence lengths {lengths} for logits {value.shape}")
    return value[np.arange(len(lengths)), np.asarray(lengths) - 1, :]


def _dtype(value_type, np):
    return evalcore._metadata_dtype(value_type, np)


def _shape_with_batch(shape, batch, seq, value_type, np, *, past=0):
    dimensions = []
    for i, dim in enumerate(shape):
        if isinstance(dim, int):
            dimensions.append(dim)
        elif dim in ("batch", "batch_size") or (dim is None and i == 0):
            dimensions.append(batch)
        elif dim in ("sequence_length", "total_sequence_length"):
            dimensions.append(seq)
        elif dim in ("past_sequence_length", "past_seq_len"):
            dimensions.append(past)
        elif dim in ("kv_cache_head_size", "head_size"):
            dimensions.append(128)
        else:
            raise RuntimeError(f"unresolved ONNX dimension {dim!r} in shape {shape}")
    return tuple(dimensions)


def _feed_position(inp, batch, seq, np):
    shape = _shape_with_batch(inp.shape, batch, seq, inp.type, np)
    values = np.arange(seq, dtype=np.int64)
    if len(shape) == 2:
        return np.broadcast_to(values[None, :], shape).copy()
    if len(shape) == 3 and shape[0] == 3:
        return np.broadcast_to(values.reshape(1, 1, seq), shape).copy()
    raise RuntimeError(f"unsupported position_ids shape {inp.shape}")


def make_feeds(adapter, encoded, attention_mask=None):
    """Build a real batched feed for an existing plain-ORT adapter."""
    import numpy as np
    x = np.asarray(encoded, dtype=np.int64)
    batch, seq = x.shape
    ones = (np.ones((batch, seq), dtype=np.int64) if attention_mask is None
            else np.asarray(attention_mask, dtype=np.int64))
    if isinstance(adapter, evalcore.PlainTextAdapter):
        feed = {"input_ids": x, "attention_mask": ones}
        for inp in adapter.sess.get_inputs():
            if inp.name in feed:
                continue
            if inp.name == "position_ids":
                feed[inp.name] = _feed_position(inp, batch, seq, np)
                continue
            dims = _shape_with_batch(inp.shape, batch, seq, inp.type, np)
            feed[inp.name] = np.zeros(dims, dtype=_dtype(inp.type, np))
        return adapter.sess.run(None, feed)[0]
    if isinstance(adapter, evalcore.SplitGraphAdapter):
        embedded = adapter.embed.run(None, {"input_ids": x})
        feed = {}
        embed_idx = 0
        for inp in adapter.decoder.get_inputs():
            if inp.name in ("inputs_embeds", "per_layer_inputs"):
                feed[inp.name] = embedded[embed_idx]
                embed_idx += 1
            elif inp.name == "attention_mask":
                dims = _shape_with_batch(inp.shape, batch, seq, inp.type, np)
                feed[inp.name] = (ones if attention_mask is not None and len(dims) == 2
                                  else np.ones(dims, dtype=_dtype(inp.type, np)))
            elif inp.name == "position_ids":
                feed[inp.name] = _feed_position(inp, batch, seq, np)
            elif inp.name == "num_logits_to_keep":
                feed[inp.name] = np.asarray(1, dtype=_dtype(inp.type, np))
            elif inp.name.startswith("past_"):
                dims = _shape_with_batch(inp.shape, batch, seq, inp.type, np, past=0)
                feed[inp.name] = np.zeros(dims, dtype=_dtype(inp.type, np))
            else:
                raise RuntimeError(f"unsupported decoder input {inp.name}")
        return adapter.decoder.run(["logits"], feed)[0]
    if isinstance(adapter, evalcore.SmolLM3Adapter):
        feed = {}
        for inp in adapter.session.get_inputs():
            if inp.name == "input_ids":
                feed[inp.name] = x
            elif inp.name == "attention_mask":
                dims = _shape_with_batch(inp.shape, batch, seq, inp.type, np)
                feed[inp.name] = (ones if attention_mask is not None and len(dims) == 2
                                  else np.ones(dims, dtype=_dtype(inp.type, np)))
            elif inp.name == "position_ids":
                feed[inp.name] = _feed_position(inp, batch, seq, np)
            elif inp.name.startswith("past_key_values."):
                dims = _shape_with_batch(inp.shape, batch, seq, inp.type, np, past=0)
                feed[inp.name] = np.zeros(dims, dtype=_dtype(inp.type, np))
            else:
                raise RuntimeError(f"unsupported SmolLM3 input {inp.name}")
        return adapter.session.run(["logits"], feed)[0]
    raise TypeError(f"unsupported adapter {type(adapter).__name__}")


def score_batch(adapter, items, corpus, batch_size):
    """Return item-id keyed predictions plus actual equal-length composition."""
    import numpy as np
    prompts = [adapter.format(evalcore.build_messages(item, corpus))
               if hasattr(adapter, "format")
               else evalcore.phi_aion_text(evalcore.build_messages(item, corpus))
               for item in items]
    tokenized = [adapter.tok.encode(prompt, add_special_tokens=False).ids for prompt in prompts]
    results = {}
    lengths = [len(ids) for ids in tokenized]
    groups = batch_composition(lengths, batch_size)
    for length, indices in groups:
        ids = np.asarray([tokenized[index] for index in indices], dtype=np.int64)
        output = make_feeds(adapter, ids)
        logits = last_logits(output, len(indices), length)
        for offset, index in enumerate(indices):
            row = items[index]
            res = evalcore.analyze(logits[offset], adapter.yes, adapter.no,
                                   lambda token: adapter.tok.decode([token], skip_special_tokens=False))
            res["n_prompt_tokens"] = length
            res["p_censor"] = 1.0 / (1.0 + math.exp(max(-700, min(700, res["logit_no"] - res["logit_yes"]))))
            results[row["id"]] = res
    return results, [{"length": length, "item_ids": [items[i]["id"] for i in indices]}
                     for length, indices in groups]


def predictions(path):
    return {r["item_id"]: r for r in (json.loads(line) for line in path.read_text(encoding="utf-8").splitlines())
            if not r.get("error")}


def details(adapter):
    sessions = [getattr(adapter, n, None) for n in ("sess", "session", "embed", "decoder")]
    return [{"inputs": [{"name": i.name, "shape": i.shape, "type": i.type} for i in s.get_inputs()],
             "outputs": [{"name": o.name, "shape": o.shape, "type": o.type} for o in s.get_outputs()]}
            for s in sessions if s is not None and hasattr(s, "get_inputs")]


def score_rows(adapter, items, corpus, size):
    # Each exact-length bucket is divided into batches. Returned composition is recorded.
    return score_batch(adapter, items, corpus, size)


def run_arm(model):
    arm = ARMS[model]
    out = ROOT / "runs" / "batch" / arm
    out.mkdir(parents=True, exist_ok=True)
    corpus = evalcore.load_corpus()
    dev = [r for r in corpus if r["split"] == "dev" and r["id"] not in FEW]
    test = [r for r in corpus if r["split"] == "test"]
    evalcore.configure_execution_provider("webgpu")
    adapter = evalcore.make_adapter(model, "onnxruntime")
    (out / "graph.json").write_text(json.dumps(details(adapter), indent=2), encoding="utf-8")
    sampler = GpuMemorySampler().start().begin_process()
    encoded_lengths = []
    for item in dev:
        prompt = (adapter.format(evalcore.build_messages(item, corpus)) if hasattr(adapter, "format")
                  else evalcore.phi_aion_text(evalcore.build_messages(item, corpus)))
        encoded_lengths.append(len(adapter.tok.encode(prompt, add_special_tokens=False).ids))
    excluded = {r["id"] for r in dev[:0]}
    # Fixed correctness sample excludes demonstrations by construction.
    baseline_dev = predictions(ROOT / "runs" / f"dev-{arm}" / "results.jsonl")
    baseline_test = predictions(ROOT / "runs" / f"test-{arm}" / "results.jsonl")
    rng = random.Random(20261203)
    sample = rng.sample(dev, min(20, len(dev)))
    results = {"model": model, "batch_strategy": "exact token-length buckets; no padding",
               "graph": json.loads((out / "graph.json").read_text(encoding="utf-8")),
               "correctness": {}, "scaling": [], "equivalence": {}, "order": {},
               "determinism": {}, "errors": [], "threshold": THRESHOLDS[model]}
    try:
        sample_scored, _ = score_rows(adapter, sample, corpus, 4)
        sample_delta = [max(abs(sample_scored[x["id"]][k] - baseline_dev[x["id"]][k])
                            for k in ("logit_yes", "logit_no")) for x in sample]
        results["correctness"] = {"item_ids": [x["id"] for x in sample],
                                  "max_abs_logit_delta": max(sample_delta),
                                  "all_decisions_match": all((sample_scored[x["id"]]["p_censor"] >= THRESHOLDS[model]) ==
                                                             (baseline_dev[x["id"]]["p_censor"] >= THRESHOLDS[model]) for x in sample)}
    except Exception as exc:
        results["correctness"] = {"batch_size": 4, "error": f"{type(exc).__name__}: {exc}"}
        results["errors"].append(results["correctness"]["error"])
    previous = None
    best = None
    for size in (1, 2, 4, 8, 16, 32, 64, 128):
        timing = []
        error = None
        try:
            score_rows(adapter, dev, corpus, size)
            for _ in range(3):
                start = time.perf_counter()
                score_rows(adapter, dev, corpus, size)
                timing.append(time.perf_counter() - start)
        except Exception as exc:
            error = f"{type(exc).__name__}: {exc}"
        elapsed = statistics.mean(timing) if timing else None
        row = {"batch_size": size, "pass_wall_s": timing, "items_per_second": len(dev) / elapsed if elapsed else None,
               "mean_batch_latency_s": elapsed / len(batch_composition(encoded_lengths, size)) if elapsed else None,
               "effective_batch_distribution": dict(sorted(__import__("collections").Counter(
                   len(ix) for _, ix in batch_composition(encoded_lengths, size)).items())),
               "padding_overhead_tokens": 0, "error": error}
        results["scaling"].append(row)
        if error:
            if error not in results["errors"]:
                results["errors"].append(error)
            break
        if best is None or row["items_per_second"] > next(
                entry["items_per_second"] for entry in results["scaling"]
                if entry["batch_size"] == best):
            best = size
        if previous and row["items_per_second"] < previous * 1.05:
            break
        previous = row["items_per_second"]
    if best is not None:
        dev_a, composition = score_rows(adapter, dev, corpus, best)
        test_a, _ = score_rows(adapter, test, corpus, best)
        results["equivalence"] = compare(dev + test, {**dev_a, **test_a}, {**baseline_dev, **baseline_test}, model)
        reversed_rows = list(reversed(dev))
        reversed_result, _ = score_rows(adapter, reversed_rows, corpus, best)
        results["order"] = compare(dev, dev_a, reversed_result, model)
        again, _ = score_rows(adapter, dev, corpus, best)
        results["determinism"] = compare(dev, dev_a, again, model)
        (out / "best_composition.json").write_text(json.dumps(composition, indent=2), encoding="utf-8")
        for split, scored in (("dev", dev_a), ("test", test_a)):
            with (out / f"{split}.jsonl").open("w", encoding="utf-8") as f:
                for row in (dev if split == "dev" else test):
                    f.write(json.dumps({"item_id": row["id"], **scored[row["id"]]}, allow_nan=False) + "\n")
    results["best_batch_size"] = best
    results["memory"] = sampler.finish()
    (out / "summary.json").write_text(json.dumps(results, indent=2, allow_nan=False), encoding="utf-8")
    return results


def compare(items, left, right, model):
    import math
    rows = [(row["id"], left[row["id"]], right[row["id"]]) for row in items]
    deltas = {key: [abs(a[key] - b[key]) for _, a, b in rows]
              for key in ("logit_yes", "logit_no", "p_censor")}
    flips = [a["p_censor"] >= THRESHOLDS[model] for _, a, _ in rows]
    other = [b["p_censor"] >= THRESHOLDS[model] for _, _, b in rows]
    b = sum(not x and y for x, y in zip(flips, other))
    c = sum(x and not y for x, y in zip(flips, other))
    # Exact two-sided McNemar via binomial tail.
    n = b + c
    p = min(1.0, 2 * sum(math.comb(n, k) for k in range(min(b, c) + 1)) / (2 ** n)) if n else 1.0
    def accuracy(values):
        correct = [((values[row["id"]]["p_censor"] >= THRESHOLDS[model]) == (row["label"] == "censor"))
                   for row in items]
        categories = defaultdict(list)
        for row, result in zip(items, correct):
            categories[row["category"]].append(result)
        return {"accuracy": sum(correct) / len(correct) if correct else None,
                "macro_accuracy": statistics.mean(statistics.mean(vals) for vals in categories.values())
                if categories else None}
    return {"count": len(rows), "max_mean_abs_delta": {
        key: {"max": max(vals, default=0.0), "mean": statistics.mean(vals) if vals else 0.0}
        for key, vals in deltas.items()}, "flips": {"censor_to_keep": b, "keep_to_censor": c,
        "mcnemar_b": b, "mcnemar_c": c, "mcnemar_exact_p": p},
        "accuracy_batched": accuracy(left), "accuracy_reference": accuracy(right),
        "item_errors": sum(1 for _, a, _ in rows if a is None)}


def write_report():
    results = []
    for model, arm in ARMS.items():
        path = ROOT / "runs" / "batch" / arm / "summary.json"
        if not path.is_file():
            continue
        result = json.loads(path.read_text(encoding="utf-8"))
        corpus_rows = [r for r in evalcore.load_corpus() if r["id"] not in FEW]
        current_all = {}
        baseline_all = {}
        for split in ("dev", "test"):
            current_path = ROOT / "runs" / "batch" / arm / f"{split}.jsonl"
            baseline_path = ROOT / "runs" / f"{split}-{arm}" / "results.jsonl"
            if current_path.is_file() and baseline_path.is_file():
                current_all.update(predictions(current_path))
                baseline_all.update(predictions(baseline_path))
        if current_all and baseline_all:
            result["equivalence"] = compare(corpus_rows, current_all, baseline_all, model)
        for split in ("dev", "test"):
            current = ROOT / "runs" / "batch" / arm / f"{split}.jsonl"
            baseline = ROOT / "runs" / f"{split}-{arm}" / "results.jsonl"
            if current.is_file() and baseline.is_file():
                current_rows = predictions(current)
                baseline_rows = predictions(baseline)
                split_items = [r for r in corpus_rows if r["split"] == split]
                result.setdefault("equivalence_by_split", {})[split] = compare(
                    split_items, current_rows, baseline_rows, model)
        base = next((row["items_per_second"] for row in result["scaling"]
                     if row.get("batch_size") == 1 and row.get("items_per_second") is not None), None)
        for row in result["scaling"]:
            row["speedup_vs_batch1"] = (row["items_per_second"] / base
                                         if base and row.get("items_per_second") is not None else None)
        result["implementation_lines"] = len(Path(__file__).read_text(encoding="utf-8").splitlines())
        smoke = ROOT / "runs" / "gpu-smoke" / f"{model}.json"
        if smoke.is_file():
            result["cpu_fallback"] = json.loads(smoke.read_text(encoding="utf-8")).get("cpu_fallback_ops")
        results.append(result)
    report = {"models": results}
    target = ROOT / "docgen"
    target.mkdir(exist_ok=True)
    (target / "batch_report.json").write_text(json.dumps(report, indent=2, allow_nan=False), encoding="utf-8")
    lines = ["# GPU batching experiment", "", "Generated from raw `runs/batch/*` output and existing GPU-smoke profiles.", ""]
    for r in results:
        outputs = r["graph"][0]["outputs"]
        logits = next((o["shape"] for o in outputs if o["name"] == "logits"), None)
        inputs = r["graph"][0]["inputs"]
        names = [item["name"] for item in inputs]
        batch_dim = inputs[0]["shape"][0] if inputs else None
        cache_count = sum(name.startswith("past_key_values.") and name.endswith(".key")
                          for name in names)
        logits_mode = ("last-position only" if logits and len(logits) == 3 and logits[1] == 1
                       else "all prompt positions")
        feasibility = (f"Input batch dimension {batch_dim}; attention mask "
                       f"{next((item['shape'] for item in inputs if item['name'] == 'attention_mask'), None)}; "
                       f"{'position_ids present' if 'position_ids' in names else 'no position_ids input'}; "
                       f"{cache_count} key-cache inputs; {logits_mode}. Exact-length buckets avoid padding "
                       "and use ordinary sequential position IDs.")
        if r["model"] == "aion-2.3b":
            feasibility += " Batch>1 failed in GroupQueryAttention with query/value batch-dimension mismatch; logits metadata is static batch 1."
        lines += [f"## {r['model']}", "",
                  f"Strategy: {r['batch_strategy']}; logits output shape {logits}; "
                  f"best tested batch {r['best_batch_size']}; implementation {r['implementation_lines']} lines.",
                  f"Feasibility: {feasibility}",
                  f"CPU fallback ops observed by the existing GPU-smoke profile: {r.get('cpu_fallback')}.", "",
                  "| Batch | items/s | speedup vs B=1 | mean batch latency (s) | GPU dedicated/shared MB | effective batch distribution | error |",
                  "|---:|---:|---:|---:|---:|---|---|"]
        for x in r["scaling"]:
            memory = r.get("memory", {})
            mem = (f"{memory.get('peak_gpu_dedicated_mb')}/{memory.get('peak_gpu_shared_mb')}"
                   if memory.get("status") == "measured" else "unavailable")
            lines.append(f"| {x['batch_size']} | {x['items_per_second']} | {x.get('speedup_vs_batch1')} | "
                         f"{x['mean_batch_latency_s']} | {mem} | {x['effective_batch_distribution']} | {x['error']} |")
        lines += ["", f"Correctness: `{json.dumps(r['correctness'], sort_keys=True)}`",
                  f"Equivalence: `{json.dumps(r['equivalence'], sort_keys=True)}`",
                  f"Order independence: `{json.dumps(r['order'], sort_keys=True)}`",
                  f"Determinism: `{json.dumps(r['determinism'], sort_keys=True)}`",
                  f"Errors: `{json.dumps(r['errors'])}`", ""]
    (target / "batch_report.md").write_text("\n".join(lines), encoding="utf-8")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--workspace")
    parser.add_argument("--model", choices=tuple(ARMS))
    parser.add_argument("--all", action="store_true")
    parser.add_argument("--report-only", action="store_true")
    args = parser.parse_args()
    global ROOT
    ROOT = configure_workspace(args.workspace)
    if not args.report_only:
        if not args.all and args.model is None:
            parser.error("choose --model, --all, or --report-only")
        models = tuple(ARMS) if args.all else (args.model,)
        for model in models:
            run_arm(model)
    write_report()


if __name__ == "__main__":
    main()
