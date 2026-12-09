"""Prefix KV-cache experiment for the three frozen plain-ORT model arms."""
from __future__ import annotations

import json
import math
import os
import statistics
import time
from pathlib import Path
from workspace import configure_workspace, workspace_root

import evalcore

ROOT = workspace_root()

ARMS = {"aion-2.3b": 0.40, "phi4mini": 0.15, "smollm3-3b": 0.75}


def prefix_boundary(adapter, messages):
    """Return rendered prompt and its token boundary before the final user turn."""
    if hasattr(adapter, "format"):
        rendered = adapter.format(messages)
        marker = "<|im_start|>user\n" if isinstance(adapter, evalcore.SmolLM3Adapter) else {
            "qwen": "<|im_start|>user\n",
            "gemma": "<|turn>user\n",
            "ministral": "[INST]",
        }[adapter.family]
    else:
        rendered = evalcore.phi_aion_text(messages)
        marker = "<|user|>"
    # The opening token, rather than adjacent ordinary text, is the boundary.
    cut = rendered.rfind(marker)
    if cut < 0:
        raise ValueError(f"final user-turn marker not found: {marker}")
    prefix_text = rendered[:cut + len(marker)]
    full_ids = adapter.tok.encode(rendered, add_special_tokens=False).ids
    prefix_ids = adapter.tok.encode(prefix_text, add_special_tokens=False).ids
    exact = is_exact_prefix(full_ids, prefix_ids)
    return rendered, full_ids, prefix_ids, exact


def is_exact_prefix(full_ids, prefix_ids):
    return len(prefix_ids) <= len(full_ids) and full_ids[:len(prefix_ids)] == prefix_ids


def encode_suffix(adapter, messages, prefix_ids):
    """Format/tokenize only the decision-specific text after the known chat boundary."""
    if hasattr(adapter, "format"):
        rendered = adapter.format(messages)
        marker = "<|im_start|>user\n" if isinstance(adapter, evalcore.SmolLM3Adapter) else {
            "qwen": "<|im_start|>user\n", "gemma": "<|turn>user\n",
            "ministral": "[INST]",
        }[adapter.family]
    else:
        rendered = evalcore.phi_aion_text(messages)
        marker = "<|user|>"
    at = rendered.rfind(marker)
    if at < 0:
        raise ValueError(f"final user-turn marker not found: {marker}")
    suffix = adapter.tok.encode(rendered[at + len(marker):], add_special_tokens=False).ids
    return list(prefix_ids) + suffix


def split_ids(full_ids, prefix_ids):
    """Split only an exact leading token slice; otherwise signal full-prompt fallback."""
    if not is_exact_prefix(full_ids, prefix_ids):
        return None
    suffix = full_ids[len(prefix_ids):]
    if not suffix:
        raise ValueError("suffix must include at least one token")
    return suffix


class PrefixRunner:
    """Single-item prefix cache; cache feeds are never updated with suffix state."""
    def __init__(self, adapter, prefix_ids, *, iobinding=False):
        import numpy as np
        self.np = np
        self.adapter = adapter
        self.prefix_ids = list(prefix_ids)
        self.cache = None
        self.iobinding = iobinding
        self.compute_s = 0.0
        self._compute_prefix()

    def _compute_prefix(self):
        np, a = self.np, self.adapter
        start = time.perf_counter()
        self.cache = (_run_iobinding(a, self.prefix_ids, None, prefix=True)
                      if self.iobinding else _run(a, self.prefix_ids, None, prefix=True))
        self.compute_s = time.perf_counter() - start

    def score_ids(self, full_ids, *, fallback=False):
        np = self.np
        suffix = split_ids(full_ids, self.prefix_ids)
        if fallback or suffix is None:
            out = (_run_iobinding(self.adapter, full_ids, None, prefix=False)
                   if self.iobinding else _run(self.adapter, full_ids, None, prefix=False))
        else:
            out = (_run_iobinding(self.adapter, suffix, self.cache, prefix=False,
                                  prefix_len=len(self.prefix_ids)) if self.iobinding else
                   _run(self.adapter, suffix, self.cache, prefix=False,
                        prefix_len=len(self.prefix_ids)))
        if out.ndim == 3 and out.shape[1] == 1:
            logits = out[0, 0]
        else:
            logits = out[0, -1]
        a = self.adapter
        result = evalcore.analyze(logits, a.yes, a.no,
                                  lambda i: a.tok.decode([i], skip_special_tokens=False))
        result["n_prompt_tokens"] = len(full_ids)
        return result


def _run(a, ids, cache, *, prefix, prefix_len=0):
    import numpy as np
    x = np.asarray([ids], dtype=np.int64)
    seq = len(ids)
    if isinstance(a, evalcore.PlainTextAdapter):
        session = a.sess
        inp = session.get_inputs()
        outputs = session.get_outputs()
        feed = {"input_ids": x}
        for i in inp:
            if i.name == "attention_mask":
                feed[i.name] = np.ones((1, prefix_len + seq), dtype=np.int64)
            elif i.name == "position_ids":
                feed[i.name] = np.arange(prefix_len, prefix_len + seq, dtype=np.int64)[None, :]
            elif i.name.startswith("past"):
                feed[i.name] = np.zeros(_shape(i.shape, seq, 0),
                                        dtype=evalcore._metadata_dtype(i.type, np)) if cache is None else cache[_present(i.name)]
            elif i.name not in feed:
                feed[i.name] = np.zeros(_shape(i.shape, seq, 0),
                                        dtype=evalcore._metadata_dtype(i.type, np))
        names = [o.name for o in outputs]
        values = session.run(None, feed)
        if cache is None:
            return dict(zip(names, values)) if prefix else values[names.index("logits")]
        return values[names.index("logits")]
    if isinstance(a, evalcore.SmolLM3Adapter):
        session = a.session
        feed = {}
        for i in session.get_inputs():
            if i.name == "input_ids":
                feed[i.name] = x
            elif i.name == "attention_mask":
                feed[i.name] = np.ones((1, prefix_len + seq), dtype=np.int64)
            elif i.name == "position_ids":
                feed[i.name] = np.arange(prefix_len, prefix_len + seq, dtype=np.int64)[None, :]
            elif i.name.startswith("past_key_values."):
                feed[i.name] = np.zeros(_shape(i.shape, seq, 0),
                                        dtype=evalcore._metadata_dtype(i.type, np)) if cache is None else cache[_present(i.name)]
            else:
                raise RuntimeError(f"unsupported SmolLM3 input {i.name}")
        names = [o.name for o in session.get_outputs()]
        values = session.run(None, feed)
        if cache is None:
            return dict(zip(names, values)) if prefix else values[names.index("logits")]
        return values[names.index("logits")]
    # Aion/Phi use a single text decoder graph.
    if isinstance(a, evalcore.SplitGraphAdapter):
        raise RuntimeError("unexpected split graph adapter for this experiment")
    raise TypeError(f"unsupported adapter {type(a).__name__}")


def _present(name):
    return name.replace("past_key_values.", "present.", 1).replace("past.", "present.", 1)


def _run_iobinding(a, ids, cache, *, prefix, prefix_len=0):
    """Bind past/present KV on WebGPU; only logits are copied back to host."""
    import numpy as np
    if isinstance(a, evalcore.PlainTextAdapter):
        session = a.sess
        inputs = session.get_inputs()
    elif isinstance(a, evalcore.SmolLM3Adapter):
        session = a.session
        inputs = session.get_inputs()
    else:
        raise TypeError(f"IO binding unsupported for {type(a).__name__}")
    x = np.asarray([ids], dtype=np.int64)
    seq = len(ids)
    feed = {"input_ids": x}
    for inp in inputs:
        if inp.name == "input_ids":
            continue
        if inp.name == "attention_mask":
            feed[inp.name] = np.ones((1, prefix_len + seq), dtype=np.int64)
        elif inp.name == "position_ids":
            feed[inp.name] = np.arange(prefix_len, prefix_len + seq, dtype=np.int64)[None, :]
        elif inp.name.startswith("past"):
            if cache is not None:
                continue
            feed[inp.name] = np.zeros(_shape(inp.shape, seq, 0),
                                      dtype=evalcore._metadata_dtype(inp.type, np))
        else:
            feed[inp.name] = np.zeros(_shape(inp.shape, seq, 0),
                                      dtype=evalcore._metadata_dtype(inp.type, np))
    names = [o.name for o in session.get_outputs()]
    binding = session.io_binding()
    for name, value in feed.items():
        binding.bind_cpu_input(name, value)
    for inp in inputs:
        if inp.name.startswith("past") and cache is not None:
            binding.bind_ortvalue_input(inp.name, cache[_present(inp.name)])
    for name in names:
        if name == "logits":
            binding.bind_output(name, "cpu", 0)
        else:
            binding.bind_output(name, "webgpu", 0)
    session.run_with_iobinding(binding)
    values = binding.get_outputs()
    # get_outputs returns OrtValues; retain KV on device and copy logits only.
    result = {name: value for name, value in zip(names, values)}
    result["logits"] = result["logits"].numpy()
    if cache is None and not prefix:
        return result["logits"]
    if cache is not None:
        return result["logits"]
    return result


def _shape(shape, sequence, past):
    values = {"batch_size": 1, "batch": 1, "sequence_length": sequence,
              "total_sequence_length": sequence + past,
              "past_sequence_length": past, "past_seq_len": past,
              "kv_cache_head_size": 128, "head_size": 128}
    result = []
    for i, dim in enumerate(shape):
        if isinstance(dim, int):
            result.append(dim)
        elif dim in values:
            result.append(values[dim])
        elif dim is None and i == 0:
            result.append(1)
        else:
            raise RuntimeError(f"unresolved ONNX dimension {dim!r} in shape {shape}")
    return tuple(result)


def _p_censor(result):
    return 1.0 / (1.0 + math.exp(max(-700, min(700, result["logit_no"] - result["logit_yes"]))))


def _metrics(items, candidate, reference, threshold):
    from collections import defaultdict
    keys = ("logit_yes", "logit_no", "p_censor")
    deltas = {k: [abs(candidate[r["id"]][k] - reference[r["id"]][k]) for r in items]
              for k in keys}
    cand_dec = [candidate[r["id"]]["p_censor"] >= threshold for r in items]
    ref_dec = [reference[r["id"]]["p_censor"] >= threshold for r in items]
    b = sum(not x and y for x, y in zip(cand_dec, ref_dec))
    c = sum(x and not y for x, y in zip(cand_dec, ref_dec))
    n = b + c
    p = min(1.0, 2 * sum(math.comb(n, k) for k in range(min(b, c) + 1)) / (2 ** n)) if n else 1.0
    flip_items = []
    for row, candidate_decision, reference_decision in zip(items, cand_dec, ref_dec):
        if candidate_decision != reference_decision:
            item_id = row["id"]
            flip_items.append({
                "item_id": item_id,
                "logit_yes_delta": candidate[item_id]["logit_yes"] - reference[item_id]["logit_yes"],
                "logit_no_delta": candidate[item_id]["logit_no"] - reference[item_id]["logit_no"],
                "p_censor_delta": candidate[item_id]["p_censor"] - reference[item_id]["p_censor"],
            })
    def accuracy(scores):
        by_cat = defaultdict(list)
        correct = []
        for row in items:
            yes = scores[row["id"]]["p_censor"] >= threshold
            value = yes == (row["label"] == "censor")
            correct.append(value)
            by_cat[row["category"]].append(value)
        return {"accuracy": sum(correct) / len(correct) if correct else None,
                "macro_accuracy": statistics.mean(statistics.mean(v) for v in by_cat.values()) if by_cat else None}
    return {
        "count": len(items),
        "deltas": {k: {"max": max(v, default=0.0), "mean": statistics.mean(v) if v else 0.0}
                   for k, v in deltas.items()},
        "n_nonzero_delta": {
            k: sum(value != 0.0 for value in values) for k, values in deltas.items()
        },
        "n_items_nonzero_delta": sum(
            any(candidate[row["id"]][key] != reference[row["id"]][key] for key in keys)
            for row in items
        ),
        "flips": {"censor_to_keep": b, "keep_to_censor": c, "mcnemar_b": b,
                  "mcnemar_c": c, "mcnemar_exact_p": p, "items": flip_items},
        "accuracy_prefix": accuracy(candidate), "accuracy_reference": accuracy(reference),
    }


def _score_equivalence_rows(runner, rows, encoded, exact_by_id):
    """Score each row on the prefix path iff its own boundary is exact."""
    candidate = {}
    n_prefix_path = 0
    n_fallback = 0
    for row in rows:
        exact = exact_by_id[row["id"]]
        result = runner.score_ids(encoded[row["id"]], fallback=not exact)
        candidate[row["id"]] = result
        if exact:
            n_prefix_path += 1
        else:
            n_fallback += 1
    if n_fallback and all(exact_by_id[row["id"]] for row in rows):
        raise RuntimeError("prefix fallback occurred although all boundary checks passed")
    return candidate, {
        "n_items": len(rows),
        "n_prefix_path": n_prefix_path,
        "n_fallback": n_fallback,
    }


def run_equivalence(model, ep, *, iobinding=False, dev_only=False):
    corpus = evalcore.load_corpus()
    adapter = evalcore.make_adapter(model, "onnxruntime", ep)
    rows = [r for r in corpus if r["id"] not in evalcore.FEW_SHOT]
    encoded = {}
    boundaries = {}
    prefix = None
    for row in rows:
        _, ids, row_prefix, exact = prefix_boundary(adapter, evalcore.build_messages(row, corpus))
        encoded[row["id"]] = ids
        boundaries[row["id"]] = exact
        if exact:
            if prefix is None:
                prefix = row_prefix
            elif prefix != row_prefix:
                raise RuntimeError(f"exact prefix differs between items at {row['id']}")
    if prefix is None:
        raise RuntimeError("no exact prefix boundary found")
    runner = PrefixRunner(adapter, prefix, iobinding=iobinding)
    out = {}
    reference_out = {}
    by_split = {}
    for split in (("dev",) if dev_only else ("dev", "test")):
        prior_test_env = os.environ.get("CONTEXT_EVAL_ALLOW_TEST")
        if split == "test":
            os.environ["CONTEXT_EVAL_ALLOW_TEST"] = "1"
        selected = [r for r in rows if r["split"] == split]
        if ep == "webgpu":
            baseline_path = ROOT / "runs" / f"{split}-{model}-gpu" / "results.jsonl"
            ref = {j["item_id"]: j for j in map(json.loads, baseline_path.read_text(encoding="utf-8").splitlines())
                   if not j.get("error")}
        else:
            ref = {}
        candidate, path_counts = _score_equivalence_rows(
            runner, selected, encoded, boundaries)
        for row in selected:
            messages = evalcore.build_messages(row, corpus)
            if ep == "cpu":
                full = adapter.score(messages)
                full["p_censor"] = _p_censor(full)
                ref[row["id"]] = full
            result = candidate[row["id"]]
            result["p_censor"] = _p_censor(result)
        by_split[split] = {**path_counts, **_metrics(selected, candidate, ref, ARMS[model])}
        out[split] = {r["id"]: candidate[r["id"]] for r in selected}
        if ep == "cpu":
            reference_out[split] = {r["id"]: ref[r["id"]] for r in selected}
        if split == "test":
            if prior_test_env is None:
                os.environ.pop("CONTEXT_EVAL_ALLOW_TEST", None)
            else:
                os.environ["CONTEXT_EVAL_ALLOW_TEST"] = prior_test_env
    dest = ROOT / "runs" / "prefix-v2" / f"{model}-{ep}" / ("iobinding" if iobinding else "host")
    dest.mkdir(parents=True, exist_ok=True)
    for split in out:
        (dest / f"{split}.json").write_text(json.dumps(out[split], allow_nan=False), encoding="utf-8")
        if ep == "cpu":
            (dest / f"{split}-reference.json").write_text(
                json.dumps(reference_out[split], allow_nan=False), encoding="utf-8")
    result = {"model": model, "ep": ep, "path": "iobinding" if iobinding else "host",
              "prefix_tokens": len(prefix),
              "prefix_compute_s": runner.compute_s, "by_split": by_split}
    (dest / "equivalence.json").write_text(json.dumps(result, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    return result


def run_determinism(model, ep):
    import random
    import numpy as np
    seed = 20261203
    random.seed(seed)
    np.random.seed(seed)
    corpus = evalcore.load_corpus()
    rows = [r for r in corpus if r["split"] == "dev" and r["id"] not in evalcore.FEW_SHOT]
    adapter = evalcore.make_adapter(model, "onnxruntime", ep)
    encoded = {}
    prefix = None
    for row in rows:
        _, ids, current, exact = prefix_boundary(adapter, evalcore.build_messages(row, corpus))
        if not exact or (prefix is not None and prefix != current):
            raise RuntimeError("prefix token boundary changed between DEV items")
        prefix = current
        encoded[row["id"]] = ids
    runner = PrefixRunner(adapter, prefix)
    def evaluate(items):
        return {r["id"]: runner.score_ids(encoded[r["id"]]) for r in items}
    a = evaluate(rows)
    b = evaluate(rows)
    c = evaluate(list(reversed(rows)))
    def deltas(x, y):
        return max((abs(x[i][k] - y[i][k]) for i in x for k in ("logit_yes", "logit_no")), default=0.0)
    result = {"repeat_max_abs_logit_delta": deltas(a, b),
              "reversed_order_max_abs_logit_delta": deltas(a, c),
              "seed": seed}
    dest = ROOT / "runs" / "prefix-v2" / f"{model}-{ep}"
    dest.mkdir(parents=True, exist_ok=True)
    (dest / "determinism.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    return result


def _perf_worker(model, ep, variant, repeat):
    import perf
    corpus = evalcore.load_corpus()
    rows = [r for r in corpus if r["split"] == "dev" and r["id"] not in evalcore.FEW_SHOT]
    messages = {r["id"]: evalcore.build_messages(r, corpus) for r in rows}
    sampler = perf.GpuMemorySampler().start() if ep == "webgpu" else None
    started = time.perf_counter()
    adapter = evalcore.make_adapter(model, "onnxruntime", ep)
    load_s = time.perf_counter() - started
    if sampler:
        sampler.begin_process()
    ids = {}
    prefix = None
    for row in rows:
        _, full, pfx, exact = prefix_boundary(adapter, messages[row["id"]])
        if not exact:
            raise RuntimeError(f"non-leading prefix at {row['id']}")
        if prefix is None:
            prefix = pfx
        elif prefix != pfx:
            raise RuntimeError("fixed prefix differs across DEV items")
        ids[row["id"]] = full
    if variant in ("prefix", "iobinding"):
        runner = PrefixRunner(adapter, prefix, iobinding=variant == "iobinding")
        prefix_s = runner.compute_s
        score = lambda row: runner.score_ids(encode_suffix(adapter, messages[row["id"]], prefix))
    else:
        prefix_s = 0.0
        score = lambda row: adapter.score(messages[row["id"]])
    for i in range(20):
        score(rows[i % len(rows)])
    timings = []
    for i in range(200):
        row = rows[(20 + i) % len(rows)]
        t = time.perf_counter()
        score(row)
        timings.append(time.perf_counter() - t)
    summary = perf.percentile_summary(timings)
    rec = {
        "model": model, "ep": ep, "variant": variant, "repeat": repeat,
        "warmups": 20, "timed_decisions": 200, "latency": summary,
        "load_s": load_s, "prefix_compute_s": prefix_s,
        "memory": perf.process_peak_memory(),
        "gpu_memory": sampler.finish() if sampler else None,
    }
    dest = ROOT / "runs" / "prefix" / f"{model}-{ep}" / "perf" / variant
    dest.mkdir(parents=True, exist_ok=True)
    (dest / f"repeat-{repeat}.json").write_text(json.dumps(rec, indent=2) + "\n", encoding="utf-8")


def run_perf(model, ep, variant):
    import subprocess
    import sys
    dest = ROOT / "runs" / "prefix" / f"{model}-{ep}" / "perf" / variant
    dest.mkdir(parents=True, exist_ok=True)
    docs = []
    for repeat in range(1, 4):
        cmd = [sys.executable, str(Path(__file__).resolve()), "--worker", "--model", model,
               "--ep", ep, "--variant", variant, "--repeat", str(repeat),
               "--workspace", str(ROOT)]
        proc = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True)
        path = dest / f"repeat-{repeat}.json"
        if proc.returncode or not path.exists():
            raise RuntimeError(f"repeat {repeat}: {proc.stderr.strip() or proc.stdout.strip()}")
        docs.append(json.loads(path.read_text(encoding="utf-8")))
    return docs


def main():
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--workspace")
    parser.add_argument("--boundary-only", action="store_true")
    parser.add_argument("--report-only", action="store_true")
    parser.add_argument("--equivalence", action="store_true")
    parser.add_argument("--determinism", action="store_true")
    parser.add_argument("--all", action="store_true")
    parser.add_argument("--ep", choices=("cpu", "webgpu"), default="cpu")
    parser.add_argument("--perf", action="store_true")
    parser.add_argument("--iobinding", action="store_true")
    parser.add_argument("--dev-only", action="store_true")
    parser.add_argument("--worker", action="store_true")
    parser.add_argument("--variant", choices=("full", "prefix", "iobinding"), default="full")
    parser.add_argument("--repeat", type=int, choices=(1, 2, 3))
    parser.add_argument("--model", choices=tuple(ARMS))
    args = parser.parse_args()
    global ROOT
    ROOT = configure_workspace(args.workspace)
    if args.worker:
        if not args.model or not args.repeat:
            parser.error("worker requires --model and --repeat")
        _perf_worker(args.model, args.ep, args.variant, args.repeat)
        return
    if args.perf:
        models = tuple(ARMS) if args.all else (args.model,)
        if not models or models == (None,):
            parser.error("select --model or --all")
        for model in models:
            try:
                print(json.dumps({"model": model, "ep": args.ep, "variant": args.variant,
                                  "repeats": run_perf(model, args.ep, args.variant)}, separators=(",", ":")))
            except Exception as exc:
                text = f"{type(exc).__name__}: {exc}"
                dest = ROOT / "runs" / "prefix-v2" / f"{model}-{args.ep}"
                dest.mkdir(parents=True, exist_ok=True)
                (dest / f"error-perf-{args.variant}.txt").write_text(text + "\n", encoding="utf-8")
                print(f"{model} {args.ep} {args.variant}: {text}")
        return
    if args.equivalence or args.determinism:
        models = tuple(ARMS) if args.all else (args.model,)
        if not models or models == (None,):
            parser.error("select --model or --all")
        for model in models:
            try:
                result = run_equivalence(model, args.ep, iobinding=args.iobinding, dev_only=args.dev_only) if args.equivalence else run_determinism(model, args.ep)
                print(json.dumps(result, separators=(",", ":")))
            except Exception as exc:
                text = f"{type(exc).__name__}: {exc}"
                dest = ROOT / "runs" / "prefix" / f"{model}-{args.ep}"
                dest.mkdir(parents=True, exist_ok=True)
                (dest / f"error-{ 'equivalence' if args.equivalence else 'determinism' }{'-iobinding' if args.iobinding else ''}.txt").write_text(text + "\n", encoding="utf-8")
                print(f"{model} {args.ep}: {text}")
        return
    if args.report_only:
        docs = {}
        for model in ARMS:
            path = ROOT / "runs" / "prefix" / f"{model}-cpu" / "boundaries.json"
            raw = json.loads(path.read_text(encoding="utf-8"))
            by_split = {}
            for split in ("dev", "test"):
                subset = [r for r in raw["records"] if r["split"] == split]
                by_split[split] = {
                    "count": len(subset),
                    "prefix_tokens": subset[0]["prefix_tokens"] if subset else None,
                    "mean_suffix_tokens": statistics.mean(r["suffix_tokens"] for r in subset) if subset else None,
                    "failures": [r["item_id"] for r in subset if not r["exact_leading_slice"]],
                }
            docs[model] = by_split
        equivalence, determinism, speed, errors = {}, {}, {}, {}
        for model in ARMS:
            equivalence[model] = {}
            determinism[model] = {}
            speed[model] = {}
            for ep in ("cpu", "webgpu"):
                base = ROOT / "runs" / "prefix" / f"{model}-{ep}"
                for error_file in base.glob("error-*.txt") if base.exists() else ():
                    errors[f"{model}-{ep}-{error_file.stem}"] = error_file.read_text(encoding="utf-8").strip()
                for path_name, path in (
                    ("host", base / "equivalence.json"),
                    ("host-new", base / "host" / "equivalence.json"),
                    ("iobinding", base / "iobinding" / "equivalence.json"),
                ):
                    if path.is_file():
                        equivalence[model][f"{ep}-{path_name}"] = json.loads(path.read_text(encoding="utf-8"))
                det = base / "determinism.json"
                if det.is_file():
                    determinism[model][ep] = json.loads(det.read_text(encoding="utf-8"))
                for variant in ("full", "prefix", "iobinding"):
                    folder = base / "perf" / variant
                    rows = [json.loads(p.read_text(encoding="utf-8"))
                            for p in sorted(folder.glob("repeat-*.json"))] if folder.exists() else []
                    if rows:
                        speed[model][f"{ep}-{variant}"] = rows
        cpu_gates = {}
        for model in ARMS:
            rows = speed[model].get("cpu-prefix", [])
            if rows:
                p95 = max(r["latency"]["p95_s"] for r in rows)
                cpu_gates[model] = {"p95_s": p95, "meets_1s": p95 <= 1.0}
            else:
                cpu_gates[model] = {"p95_s": None, "meets_1s": None}
        io_vs_host = {}
        for model in ARMS:
            host = speed[model].get("webgpu-prefix", [])
            io = speed[model].get("webgpu-iobinding", [])
            if host and io:
                host_p95 = statistics.median(r["latency"]["p95_s"] for r in host)
                io_p95 = statistics.median(r["latency"]["p95_s"] for r in io)
                io_vs_host[model] = {"host_p95_s": host_p95, "iobinding_p95_s": io_p95,
                                     "iobinding_speedup_vs_host": host_p95 / io_p95}
            else:
                io_vs_host[model] = {"host_p95_s": None, "iobinding_p95_s": None,
                                     "iobinding_speedup_vs_host": None}
        doc = {"boundary_check": docs, "equivalence": equivalence,
               "determinism": determinism, "speed_raw": speed,
               "cpu_1s_p95_gate": cpu_gates,
               "iobinding_vs_host": io_vs_host,
               "implementation_notes": {
                   "aion-2.3b": "Single decoder; GroupQueryAttention KV tensors use declared float16 cache shapes; fused RoPE uses implicit cached positions; attention_mask spans prefix+suffix.",
                   "phi4mini": "Single decoder; declared float16 KV cache and prefix+suffix attention mask; no position_ids input.",
                   "smollm3-3b": "Single graph; float16 past/present KV cache and position_ids begin at prefix length; attention_mask spans prefix+suffix.",
                   "io_binding": "WebGPU outputs bind present.* to webgpu device 0; cache OrtValues are rebound directly as past inputs; logits alone bind/copy to CPU.",
                   "gpu_memory_sampler": "harness/gpu_memory.py Windows PDH process counters matched to PID and adapter LUID, 0.5-second polling; process dedicated/shared, not adapter-only peak."
               },
               "errors": errors,
               "io_binding": "measured when iobinding DEV equivalence/performance data is present"}
        out = ROOT / "docgen"
        out.mkdir(exist_ok=True)
        (out / "prefix_report.json").write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8")
        lines = ["# Prefix KV-cache experiment", "", "Generated from raw `runs/prefix/` outputs.", "",
                 "| Model | Split | Items | Prefix tokens | Mean suffix tokens | Boundary failures |",
                 "|---|---:|---:|---:|---:|---:|"]
        for model, splits in docs.items():
            for split, result in splits.items():
                lines.append(f"| {model} | {split} | {result['count']} | {result['prefix_tokens']} | "
                             f"{result['mean_suffix_tokens']:.3f} | {len(result['failures'])} |")
        lines += ["", "## Performance", "",
                  "| Model | EP | Variant | p50 s | p95 s | p99 s | max s | p95 speedup vs full | prefix compute s | peak WS GB | GPU dedicated/shared MB |",
                  "|---|---|---|---:|---:|---:|---:|---:|---:|---:|---|"]
        for model in ARMS:
            for ep in ("cpu", "webgpu"):
                base = ROOT / "runs" / "prefix" / f"{model}-{ep}" / "perf"
                full_path = base / "full"
                full_rows = [json.loads(p.read_text(encoding="utf-8")) for p in sorted(full_path.glob("repeat-*.json"))] if full_path.exists() else []
                base_p95 = statistics.median(r["latency"]["p95_s"] for r in full_rows) if full_rows else None
                for variant in ("full", "prefix", "iobinding"):
                    folder = base / variant
                    rows = [json.loads(p.read_text(encoding="utf-8")) for p in sorted(folder.glob("repeat-*.json"))] if folder.exists() else []
                    if not rows:
                        continue
                    stats = {k: statistics.median(r["latency"][k + "_s"] for r in rows)
                             for k in ("p50", "p95", "p99", "max")}
                    speedup = base_p95 / stats["p95"] if base_p95 and stats["p95"] else None
                    prefix_time = statistics.median(r["prefix_compute_s"] for r in rows)
                    ws = max(r["memory"]["peak_working_set_gb"] for r in rows)
                    gpu = "n/a"
                    if ep == "webgpu":
                        dedicated = [r.get("gpu_memory", {}).get("peak_gpu_dedicated_mb") for r in rows
                                     if r.get("gpu_memory", {}).get("peak_gpu_dedicated_mb") is not None]
                        shared = [r.get("gpu_memory", {}).get("peak_gpu_shared_mb") for r in rows
                                  if r.get("gpu_memory", {}).get("peak_gpu_shared_mb") is not None]
                        gpu = f"{max(dedicated) if dedicated else 'unavailable'}/{max(shared) if shared else 'unavailable'}"
                    speed_text = f"{speedup:.3f}" if speedup is not None else ""
                    lines.append(f"| {model} | {ep} | {variant} | {stats['p50']:.6f} | {stats['p95']:.6f} | "
                                 f"{stats['p99']:.6f} | {stats['max']:.6f} | "
                                 f"{speed_text} | {prefix_time:.6f} | {ws:.3f} | {gpu} |")
        lines += ["", "## Equivalence", "",
                  "| Model | Path | Split | N | max/mean ΔYes | max/mean ΔNo | max/mean Δp | flips b/c, exact p | accuracy prefix/reference | macro prefix/reference |",
                  "|---|---|---|---:|---|---|---|---|---|---|"]
        for model, methods in equivalence.items():
            for method, data in methods.items():
                for split, value in data.get("by_split", {}).items():
                    d = value["deltas"]
                    flip = value["flips"]
                    lines.append(f"| {model} | {method} | {split} | {value['count']} | "
                                 f"{d['logit_yes']['max']:.6g}/{d['logit_yes']['mean']:.6g} | "
                                 f"{d['logit_no']['max']:.6g}/{d['logit_no']['mean']:.6g} | "
                                 f"{d['p_censor']['max']:.6g}/{d['p_censor']['mean']:.6g} | "
                                 f"{flip['mcnemar_b']}/{flip['mcnemar_c']}, p={flip['mcnemar_exact_p']:.6g} | "
                                 f"{value['accuracy_prefix']['accuracy']:.6g}/{value['accuracy_reference']['accuracy']:.6g} | "
                                 f"{value['accuracy_prefix']['macro_accuracy']:.6g}/{value['accuracy_reference']['macro_accuracy']:.6g} |")
        lines += ["", "## Determinism", "",
                  "| Model | EP | repeat max | reversed-order max | seed |",
                  "|---|---|---:|---:|---:|"]
        for model, eps in determinism.items():
            for ep, value in eps.items():
                lines.append(f"| {model} | {ep} | {value['repeat_max_abs_logit_delta']:.6g} | "
                             f"{value['reversed_order_max_abs_logit_delta']:.6g} | {value['seed']} |")
        lines += ["", "CPU prefix p95 1-second gate: " +
                  "; ".join(f"{m}={'unverified' if v['p95_s'] is None else ('PASS' if v['meets_1s'] else 'FAIL')} "
                            f"({v['p95_s'] if v['p95_s'] is not None else 'n/a'} s)"
                            for m, v in cpu_gates.items()) + ".", ""]
        lines += ["", "## Equivalence, determinism, and speed raw data", "",
                  "Detailed raw metrics are in `prefix_report.json` and per-arm run files. "
                  "Missing entries indicate that run was not completed.", "",
                  "Implementation: Phi-4-mini and Aion use the shared text-decoder cache interface; "
                  "SmolLM3 uses declared past/present cache inputs and position IDs offset by prefix length. "
                  "Cache tensors are model dtype, and each decision receives the same immutable prefix cache. "
                  "Aion's fused RoPE uses token positions implicit in the cache; GroupQueryAttention uses the "
                  "declared KV tensor layout. Attention masks cover prefix plus suffix.", ""]
        lines.append("GPU memory method (when measured): `harness/gpu_memory.py` Windows PDH process counters matched by process PID and adapter LUID (dedicated/shared, 0.5-second polling); this is per-process, not adapter-only.")
        lines.append("GPU IO-binding status by arm: " + "; ".join(
            f"{m}={format(io_vs_host[m]['iobinding_speedup_vs_host'], '.3f') + 'x' if io_vs_host[m]['iobinding_speedup_vs_host'] is not None else 'unverified'}"
            for m in ARMS) + ".")
        lines += ["", "Errors:", ""]
        lines += [f"- `{name}`: `{message}`" for name, message in errors.items()] or ["- None recorded."]
        (out / "prefix_report.md").write_text("\n".join(lines), encoding="utf-8")
        return
    if not args.boundary_only or not args.model:
        parser.error("choose --boundary-only and --model")
    corpus = evalcore.load_corpus()
    rows = [r for r in corpus if r["id"] not in evalcore.FEW_SHOT]
    adapter = evalcore.make_adapter(args.model, "onnxruntime", "cpu")
    records = []
    for row in rows:
        _, full, prefix, exact = prefix_boundary(adapter, evalcore.build_messages(row, corpus))
        records.append({"item_id": row["id"], "split": row["split"],
                        "prefix_tokens": len(prefix), "suffix_tokens": len(full)-len(prefix),
                        "exact_leading_slice": exact})
    dest = ROOT / "runs" / "prefix" / f"{args.model}-cpu"
    dest.mkdir(parents=True, exist_ok=True)
    (dest / "boundaries.json").write_text(
        json.dumps({"model": args.model, "records": records}, indent=2) + "\n",
        encoding="utf-8")


if __name__ == "__main__":
    main()
