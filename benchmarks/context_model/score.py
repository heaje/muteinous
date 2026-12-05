#!/usr/bin/env python3
"""Score context-model evaluation JSONL results using only stdlib and numpy."""
import argparse
import json
import math
import random
import re
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np
import evalcore
from workspace import configure_workspace

GRID = [round(x / 100, 2) for x in range(5, 100, 5)]
SEED = 20261203
BOOTSTRAPS = 10_000
CATEGORIES = ("deity", "profanity-mild", "profanity-strong", "slur-ambiguous")


def wilson(successes, total, z=1.96):
    if total == 0:
        return {
            "low": None,
            "high": None,
            "label": "two-sided 95% Wilson score CI",
        }
    p = successes / total
    den = 1 + z*z/total
    mid = (p + z*z/(2*total)) / den
    half = z * math.sqrt(p*(1-p)/total + z*z/(4*total*total)) / den
    return {
        "low": mid-half,
        "high": mid+half,
        "label": "two-sided 95% Wilson score CI",
    }


def exact_mcnemar(b, c):
    n = b + c
    if n == 0:
        return 1.0
    k = min(b, c)
    tail = sum(math.comb(n, i) for i in range(k+1)) / (2**n)
    return min(1.0, 2*tail)


def load_jsonl(path):
    rows = []
    with open(path, encoding="utf-8") as f:
        for n, line in enumerate(f, 1):
            if line.strip():
                try:
                    rows.append(json.loads(line))
                except json.JSONDecodeError as e:
                    raise ValueError(f"{path}:{n}: invalid JSON: {e}") from e
    return rows


def read_corpus(path):
    return {x["id"]: x for x in load_jsonl(path)}


def normalize(rows, corpus):
    out=[]
    for r in rows:
        if r.get("item_id") not in corpus:
            raise ValueError(f"item_id missing from corpus: {r.get('item_id')}")
        c=corpus[r["item_id"]]
        q=dict(r)
        q["category"] = c["category"]
        q["subtype"] = c["subtype"]
        q["difficulty"] = c.get("difficulty")
        q["label"] = c["label"]
        q["underdetermined"] = bool(c.get("underdetermined", False))
        p=q.get("p_censor")
        if p is not None and (not isinstance(p, (int,float)) or not 0 <= p <= 1):
            raise ValueError(f"invalid p_censor for {q['item_id']}")
        q["unresolved"] = q.get("error") is not None or p is None or float(q.get("mass_yn", 0)) < .5
        out.append(q)
    return out


def pred(row, threshold):
    return "censor" if row["p_censor"] >= threshold else "keep"


def decision_confidence(row, threshold):
    p_censor = row["p_censor"]
    return p_censor if pred(row, threshold) == "censor" else 1 - p_censor


def rate(num, den):
    return {"count": num, "denominator": den, "rate": num/den if den else None,
            "wilson95": wilson(num, den)}


def aucs(rows):
    valid=[r for r in rows if r["p_censor"] is not None]
    labels=np.array([r["label"] == "censor" for r in valid], dtype=bool)
    scores=np.array([r["p_censor"] for r in valid], dtype=float)
    pos=int(labels.sum()); neg=len(labels)-pos
    if not pos or not neg:
        return {"roc_auc": None, "pr_auc": None}
    order=np.argsort(scores, kind="mergesort")
    ranks=np.empty(len(scores), dtype=float)
    i=0
    while i<len(order):
        j=i+1
        while j<len(order) and scores[order[j]] == scores[order[i]]: j+=1
        ranks[order[i:j]]=(i+1+j)/2
        i=j
    roc=(ranks[labels].sum()-pos*(pos+1)/2)/(pos*neg)
    # Average precision, the step-wise area under the empirical precision-recall curve.
    sorted_idx=np.argsort(-scores, kind="mergesort")
    tp=fp=0; ap=0.0; last_score=None
    groups=[]
    for idx in sorted_idx:
        s=scores[idx]
        if last_score is not None and s != last_score:
            groups.append((tp,fp))
        if labels[idx]: tp+=1
        else: fp+=1
        last_score=s
    if len(scores): groups.append((tp,fp))
    prev_recall=0.0
    for t,f in groups:
        recall=t/pos
        ap += (recall-prev_recall)*(t/(t+f))
        prev_recall=recall
    return {"roc_auc": float(roc), "pr_auc": float(ap)}


def score(rows, threshold):
    n=len(rows)
    correct=[(not r["unresolved"] and pred(r,threshold)==r["label"]) for r in rows]
    acc=sum(correct)/n if n else None
    categories={}
    for cat in CATEGORIES:
        ix=[i for i,r in enumerate(rows) if r["category"]==cat]
        categories[cat]={"correct":sum(correct[i] for i in ix),
                         "accuracy":sum(correct[i] for i in ix)/len(ix) if ix else None,
                         "n":len(ix)}
    macro_vals=[v["accuracy"] for v in categories.values() if v["accuracy"] is not None]
    by_sub=defaultdict(list)
    for i,r in enumerate(rows): by_sub[r["subtype"]].append(i)
    subtype={k:{"correct":sum(correct[i] for i in ix),
                "accuracy":sum(correct[i] for i in ix)/len(ix),"n":len(ix)}
             for k,ix in sorted(by_sub.items())}
    pos=[i for i,r in enumerate(rows) if r["label"]=="censor"]
    neg=[i for i,r in enumerate(rows) if r["label"]=="keep"]
    fp=[i for i in neg if not rows[i]["unresolved"] and pred(rows[i],threshold)=="censor"]
    fn=[i for i in pos if not rows[i]["unresolved"] and pred(rows[i],threshold)=="keep"]
    tp=[i for i in pos if not rows[i]["unresolved"] and pred(rows[i],threshold)=="censor"]
    valid=[r for r in rows if not r["unresolved"]]
    low=[i for i,r in enumerate(rows) if not r["unresolved"] and decision_confidence(r,threshold) < .7]
    # ECE bins confidence on valid decisions; correctness includes the predicted label comparison.
    bins=[]; ece=0.0
    for b in range(10):
        selected=[r for r in valid if (decision_confidence(r,threshold) >= b/10 and (decision_confidence(r,threshold) < (b+1)/10 or b==9))]
        conf=[decision_confidence(r,threshold) for r in selected]
        cor=[pred(r,threshold)==r["label"] for r in selected]
        bins.append({"n":len(selected),"mean_confidence":sum(conf)/len(conf) if conf else None,"accuracy":sum(cor)/len(cor) if cor else None})
        if selected: ece += len(selected)/len(valid)*abs(sum(conf)/len(conf)-sum(cor)/len(cor))
    bs=[(r["p_censor"]-(r["label"]=="censor"))**2 for r in rows if r["p_censor"] is not None]
    under=[i for i,r in enumerate(rows) if r["underdetermined"]]
    pairs=defaultdict(dict)
    for i,r in enumerate(rows):
        m=re.search(r"-p(\d+)-([ab])$",r["item_id"])
        if m: pairs[(r["item_id"][:m.start()]+"-p"+m.group(1))][m.group(2)]=correct[i]
    paired=[all(v.values()) for v in pairs.values() if set(v)=={"a","b"}]
    return {"n":n,"correct":sum(correct),
      "accuracy":{"value":acc,"wilson95":wilson(sum(correct),n)},
      "macro_accuracy":sum(macro_vals)/len(macro_vals) if macro_vals else None,
      "categories":categories,"subtypes":subtype,
      "censor_precision":rate(len(tp),len(tp)+len(fp)),"censor_recall":rate(len(tp),len(pos)-sum(rows[i]["unresolved"] for i in pos)),
      "false_keep":rate(len(fn),len(pos)-sum(rows[i]["unresolved"] for i in pos)),
      "false_censor":rate(len(fp),len(neg)-sum(rows[i]["unresolved"] for i in neg)),
      "unresolved":{"count":sum(r["unresolved"] for r in rows),"rate":sum(r["unresolved"] for r in rows)/n if n else None},
      "underdetermined_accuracy":{"value":sum(correct[i] for i in under)/len(under) if under else None,"n":len(under)},
      "calibration":{"ece_10_bin":ece if valid else None,"bins":bins,"brier":sum(bs)/len(bs) if bs else None},
      "low_confidence":{"accuracy":sum(correct[i] for i in low)/len(low) if low else None,"n":len(low),"flagged_fraction":len(low)/n if n else None},
       "auc":aucs(rows),"pair_accuracy":{"correct_pairs":sum(paired),
         "accuracy":sum(paired)/len(paired) if paired else None,"pairs":len(paired)}}


def choose(rows):
    best=None
    for t in GRID:
        s=score(rows,t)
        key=(s["macro_accuracy"] if s["macro_accuracy"] is not None else -1, -abs(t-.5))
        if best is None or key>best[0]: best=(key,t)
    return best[1]


def bootstrap_interval(values, estimate, seed=SEED, nboot=BOOTSTRAPS):
    if not values:
        return {
            "estimate": None,
            "two_sided_95_ci": {
                "low": None,
                "high": None,
                "label": "two-sided 95% paired bootstrap percentile CI",
            },
            "one_sided_95_lower_bound": {
                "value": None,
                "label": "one-sided 95% lower bound (5th percentile)",
            },
            "one_sided_95_upper_bound": {
                "value": None,
                "label": "one-sided 95% upper bound (95th percentile)",
            },
            "method": "paired bootstrap, category-stratified item resampling",
            "seed": seed,
            "resamples": nboot,
        }
    return {
        "estimate": float(estimate),
        "two_sided_95_ci": {
            "low": float(np.quantile(values, .025)),
            "high": float(np.quantile(values, .975)),
            "label": "two-sided 95% paired bootstrap percentile CI",
        },
        "one_sided_95_lower_bound": {
            "value": float(np.quantile(values, .05)),
            "label": "one-sided 95% lower bound (5th percentile)",
        },
        "one_sided_95_upper_bound": {
            "value": float(np.quantile(values, .95)),
            "label": "one-sided 95% upper bound (95th percentile)",
        },
        "method": "paired bootstrap, category-stratified item resampling",
        "seed": seed,
        "resamples": len(values),
    }


def correct(row, threshold):
    return not row["unresolved"] and pred(row, threshold) == row["label"]


FALSE_KEEP_CATEGORIES = ("deity", "profanity-mild", "profanity-strong")


def false_keep_statistics(rows, threshold):
    scoped = [r for r in rows if r["category"] in FALSE_KEEP_CATEGORIES]
    censor_items = [r for r in scoped if r["label"] == "censor"]
    false_keeps = sum(
        not r["unresolved"] and pred(r, threshold) == "keep"
        for r in censor_items
    )
    return {
        "scope": list(FALSE_KEEP_CATEGORIES),
        "false_keeps": false_keeps,
        "censor_items_in_scope": len(censor_items),
        "rate": false_keeps / len(censor_items) if censor_items else None,
        "wilson95": wilson(false_keeps, len(censor_items)),
    }


def comparisons(model_rows, baseline_rows, perf, threshold, baseline_threshold):
    bm={r["item_id"]:r for r in baseline_rows}; mm={r["item_id"]:r for r in model_rows}
    common=sorted(set(mm)&set(bm))
    aligned=[(mm[i],bm[i]) for i in common]
    groups={
        category:[pair for pair in aligned if pair[0]["category"]==category]
        for category in CATEGORIES
    }
    if any(not group for group in groups.values()):
        raise ValueError("paired macro comparison requires every category")
    a=[pair[0] for pair in aligned]; b=[pair[1] for pair in aligned]
    ac=[correct(x,threshold) for x in a]
    bc=[correct(x,baseline_threshold) for x in b]
    both={"b_model_correct_baseline_wrong":sum(x and not y for x,y in zip(ac,bc)),"c_model_wrong_baseline_correct":sum(not x and y for x,y in zip(ac,bc))}
    category_pairs={
        category:[pair for pair in aligned if pair[0]["category"]==category]
        for category in CATEGORIES
    }

    def micro_difference(sampled):
        candidate=[correct(x,threshold) for x,y in sampled]
        baseline=[correct(y,baseline_threshold) for x,y in sampled]
        return sum(candidate)/len(candidate)-sum(baseline)/len(baseline)

    def macro_difference(sampled_groups):
        differences=[]
        for category in CATEGORIES:
            pairs=sampled_groups[category]
            candidate=sum(correct(x,threshold) for x,y in pairs)/len(pairs)
            baseline=sum(correct(y,baseline_threshold) for x,y in pairs)/len(pairs)
            differences.append(candidate-baseline)
        return sum(differences)/len(differences)

    def false_keep_rate(sampled):
        censor_pairs=[
            (x,y) for x,y in sampled
            if x["category"] in FALSE_KEEP_CATEGORIES and x["label"]=="censor"
        ]
        if not censor_pairs:
            return 0.0, 0.0
        candidate=sum(
            not x["unresolved"] and pred(x,threshold)=="keep"
            for x,y in censor_pairs
        )/len(censor_pairs)
        baseline=sum(
            not y["unresolved"] and pred(y,baseline_threshold)=="keep"
            for x,y in censor_pairs
        )/len(censor_pairs)
        return candidate, baseline

    observed_micro=micro_difference(aligned)
    observed_macro=macro_difference(category_pairs)
    candidate_fk=false_keep_statistics(a,threshold)
    baseline_fk=false_keep_statistics(b,baseline_threshold)
    observed_fk_difference=candidate_fk["rate"]-baseline_fk["rate"]

    rng=random.Random(SEED)
    micro_samples=[]; macro_samples=[]; false_keep_samples=[]
    for _ in range(BOOTSTRAPS):
        sampled_groups={}
        for category, pairs in category_pairs.items():
            sampled_groups[category]=[
                pairs[rng.randrange(len(pairs))] for _ in range(len(pairs))
            ]
        sampled=[pair for category in CATEGORIES for pair in sampled_groups[category]]
        micro_samples.append(micro_difference(sampled))
        macro_samples.append(macro_difference(sampled_groups))
        candidate_rate, baseline_rate=false_keep_rate(sampled)
        false_keep_samples.append(candidate_rate-baseline_rate)

    micro_diff=bootstrap_interval(micro_samples,observed_micro)
    macro_diff=bootstrap_interval(macro_samples,observed_macro)
    false_keep_diff=bootstrap_interval(false_keep_samples,observed_fk_difference)
    performance=perf or {}
    latency=performance.get("p95_latency_s")
    memory=performance.get("peak_working_set_gb")
    lower=macro_diff["one_sided_95_lower_bound"]["value"]
    upper=false_keep_diff["one_sided_95_upper_bound"]["value"]
    return {
        "n_identical_test_items":len(common),
        "mcnemar":{
            **both,
            "p_two_sided":exact_mcnemar(
                both["b_model_correct_baseline_wrong"],
                both["c_model_wrong_baseline_correct"],
            ),
        },
        "bootstrap":{
            "seed":SEED,
            "resamples":BOOTSTRAPS,
            "method":"paired item bootstrap, stratified by TEST category",
        },
        "macro_accuracy_difference_model_minus_baseline":macro_diff,
        "micro_accuracy_difference_model_minus_baseline":micro_diff,
        "false_keep_scope":{
            "categories":list(FALSE_KEEP_CATEGORIES),
            "denominator":"all TEST censor items in scope",
            "baseline":baseline_fk,
            "candidate":candidate_fk,
            "difference_candidate_minus_baseline":false_keep_diff,
        },
        "decision_gates":{
            "macro_accuracy_not_worse_by_3pp":lower is not None and lower>=-.03,
            "false_keep_not_worse_by_3pp":upper is not None and upper<=.03,
            "p95_latency_le_1s":latency is not None and latency<=1,
            "peak_working_set_le_6gb":memory is not None and memory<=6,
            "p95_latency_s":latency,
            "peak_working_set_gb":memory,
        },
    }


def performance_summary(perf):
    fields = {
        "p50_latency_s": "p50_latency_s",
        "p95_latency_s": "p95_latency_s",
        "p99_latency_s": "p99_latency_s",
        "max_latency_s": "max_latency_s",
        "cold_load_time_s": "load_time_s",
        "peak_working_set_gb": "peak_working_set_gb",
        "peak_pagefile_mb": "peak_pagefile_mb",
    }
    output = {}
    for name, model_perf in perf.items():
        repeats = model_perf.get("repeats", [])
        model = {}
        unavailable = []
        for output_field, repeat_field in fields.items():
            values = [
                repeat[repeat_field]
                for repeat in repeats
                if repeat.get(repeat_field) is not None
            ]
            if values:
                model[output_field] = {
                    "min": min(values),
                    "median": float(np.median(values)),
                    "max": max(values),
                }
            else:
                model[output_field] = {
                    "min": None,
                    "median": None,
                    "max": None,
                }
                unavailable.append(output_field)
        model["unavailable_fields"] = unavailable
        output[name] = model
    return output


def markdown(report):
    lines = [
        "# Context-model scoring report",
        "",
        f"Baseline: `{report['baseline']}`",
        "",
        "All accuracy Wilson intervals below are **two-sided 95% Wilson score CIs**.",
        "",
    ]
    for name, data in report["models"].items():
        lines += [
            f"## {name}",
            "",
            "| Threshold | Correct / n | Accuracy | Macro accuracy | Deity correct / n | Mild correct / n | Strong correct / n | Slur correct / n | False keep | False censor | Pairs fully correct / n |",
            "|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
        ]
        for threshold, scored in data["scores"].items():
            display_threshold = "0.5 (fixed)" if threshold == "0.5" else threshold
            cats = scored["categories"]
            pairs = scored["pair_accuracy"]
            lines.append(
                f"| {display_threshold} | {scored['correct']} / {scored['n']} | "
                f"{scored['accuracy']['value']:.6f} "
                f"([{scored['accuracy']['wilson95']['low']:.6f}, "
                f"{scored['accuracy']['wilson95']['high']:.6f}]) | "
                f"{scored['macro_accuracy']:.6f} | "
                f"{cats['deity']['correct']} / {cats['deity']['n']} | "
                f"{cats['profanity-mild']['correct']} / {cats['profanity-mild']['n']} | "
                f"{cats['profanity-strong']['correct']} / {cats['profanity-strong']['n']} | "
                f"{cats['slur-ambiguous']['correct']} / {cats['slur-ambiguous']['n']} | "
                f"{scored['false_keep']['count']} | {scored['false_censor']['count']} | "
                f"{pairs['correct_pairs']} / {pairs['pairs']} |"
            )
        comparison = data.get("comparison")
        if comparison:
            gates = comparison["decision_gates"]
            macro = comparison["macro_accuracy_difference_model_minus_baseline"]
            micro = comparison["micro_accuracy_difference_model_minus_baseline"]
            fk = comparison["false_keep_scope"]
            fkdiff = fk["difference_candidate_minus_baseline"]
            ci = macro["two_sided_95_ci"]
            micro_ci = micro["two_sided_95_ci"]
            fk_ci = fkdiff["two_sided_95_ci"]
            lines += [
                "",
                "### Paired comparison and decision gates",
                "",
                f"Identical TEST items: {comparison['n_identical_test_items']}; "
                f"exact McNemar b={comparison['mcnemar']['b_model_correct_baseline_wrong']}, "
                f"c={comparison['mcnemar']['c_model_wrong_baseline_correct']}, "
                f"two-sided p={comparison['mcnemar']['p_two_sided']:.6f}.",
                f"Bootstrap: paired item resampling, stratified by TEST category; "
                f"seed {SEED}, {BOOTSTRAPS:,} resamples.",
                f"Macro accuracy difference (candidate − baseline): "
                f"{macro['estimate']:.6f}; two-sided 95% CI "
                f"[{ci['low']:.6f}, {ci['high']:.6f}]; one-sided 95% lower bound "
                f"{macro['one_sided_95_lower_bound']['value']:.6f}.",
                f"Micro accuracy difference (candidate − baseline; extra estimand): "
                f"{micro['estimate']:.6f}; two-sided 95% CI "
                f"[{micro_ci['low']:.6f}, {micro_ci['high']:.6f}].",
                f"False-keep scope: {', '.join(fk['categories'])}; "
                "slur-ambiguous excluded. Counts use all TEST censor items in scope.",
                f"False keeps: baseline {fk['baseline']['false_keeps']} / "
                f"{fk['baseline']['censor_items_in_scope']} "
                f"(rate {fk['baseline']['rate']:.6f}, two-sided 95% Wilson CI "
                f"[{fk['baseline']['wilson95']['low']:.6f}, "
                f"{fk['baseline']['wilson95']['high']:.6f}]); candidate "
                f"{fk['candidate']['false_keeps']} / "
                f"{fk['candidate']['censor_items_in_scope']} "
                f"(rate {fk['candidate']['rate']:.6f}, two-sided 95% Wilson CI "
                f"[{fk['candidate']['wilson95']['low']:.6f}, "
                f"{fk['candidate']['wilson95']['high']:.6f}]).",
                f"False-keep rate difference (candidate − baseline): "
                f"{fkdiff['estimate']:.6f}; two-sided 95% CI "
                f"[{fk_ci['low']:.6f}, {fk_ci['high']:.6f}]; one-sided 95% upper "
                f"bound {fkdiff['one_sided_95_upper_bound']['value']:.6f}.",
                "",
                "| Decision gate | Result | Measurement |",
                "|---|---:|---:|",
                f"| Macro accuracy not worse by >3 pp | {gates['macro_accuracy_not_worse_by_3pp']} "
                f"| one-sided 95% lower bound "
                f"{macro['one_sided_95_lower_bound']['value']:.6f} ≥ -0.03 |",
                f"| False-keep rate not worse by >3 pp | {gates['false_keep_not_worse_by_3pp']} "
                f"| one-sided 95% upper bound "
                f"{fkdiff['one_sided_95_upper_bound']['value']:.6f} ≤ 0.03 |",
                f"| p95 latency ≤1 s | {gates['p95_latency_le_1s']} "
                f"| {gates['p95_latency_s']} s |",
                f"| Peak working set ≤6 GB | {gates['peak_working_set_le_6gb']} "
                f"| {gates['peak_working_set_gb']} GB |",
            ]
        lines += [
            "",
            "### Per-threshold detail",
            "",
            "```json",
            json.dumps(data["scores"], indent=2),
            "```",
            "",
        ]

    lines += [
        "## Performance",
        "",
        "DEV CPU timing; each cell is min / median / max across the available fresh-process repeats.",
        "",
        "| Model | p50 latency (s) | p95 latency (s) | p99 latency (s) | Max latency (s) | Cold load (s) | Peak working set (GB) | Peak pagefile (MB) |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for name, measurements in report.get("performance", {}).items():
        def triplet(key):
            values = measurements[key]
            if values["median"] is None:
                return "unavailable"
            return (
                f"{values['min']:.4f} / {values['median']:.4f} / "
                f"{values['max']:.4f}"
            )

        lines.append(
            f"| {name} | {triplet('p50_latency_s')} | {triplet('p95_latency_s')} | "
            f"{triplet('p99_latency_s')} | {triplet('max_latency_s')} | "
            f"{triplet('cold_load_time_s')} | {triplet('peak_working_set_gb')} | "
            f"{triplet('peak_pagefile_mb')} |"
        )
        if measurements["unavailable_fields"]:
            lines.append(
                f"| _{name} unavailable fields_ | "
                f"{', '.join(measurements['unavailable_fields'])} |"
            )
    return "\n".join(lines)


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--results",action="append",default=[],metavar="MODEL=JSONL")
    p.add_argument("--corpus",default=str(evalcore.CORPUS))
    p.add_argument("--split",choices=("dev","test"),default="test")
    p.add_argument("--choose-threshold",action="store_true")
    p.add_argument("--threshold-file")
    p.add_argument("--baseline",default="phi4mini")
    p.add_argument("--perf",help="optional JSON keyed by model; fields p95_latency_s, peak_working_set_gb")
    p.add_argument("--out")
    p.add_argument("--json-out")
    p.add_argument("--workspace")
    args=p.parse_args(argv)
    try:
        workspace=configure_workspace(args.workspace)
        if args.out is None:
            args.out=str(workspace/"report.md")
        elif not Path(args.out).is_absolute():
            args.out=str(workspace/args.out)
        if args.json_out and not Path(args.json_out).is_absolute():
            args.json_out=str(workspace/args.json_out)
        if args.threshold_file and not Path(args.threshold_file).is_absolute():
            args.threshold_file=str(workspace/args.threshold_file)
        if args.perf and not Path(args.perf).is_absolute():
            args.perf=str(workspace/args.perf)
        if not args.results: raise ValueError("provide at least one --results MODEL=JSONL")
        corpus=read_corpus(args.corpus); allrows={}
        for spec in args.results:
            if "=" not in spec: raise ValueError("--results must be MODEL=JSONL")
            name,path=spec.split("=",1)
            if not Path(path).is_absolute():
                path=str(workspace/path)
            rows=normalize(load_jsonl(path),corpus)
            rows=[r for r in rows if r["split"]==args.split]
            allrows[name]=rows
        if args.choose_threshold:
            if args.split!="dev": raise ValueError("--choose-threshold reads DEV results only")
            thresholds={name:choose(rows) for name,rows in allrows.items()}
            if not args.threshold_file: raise ValueError("--threshold-file required with --choose-threshold")
            Path(args.threshold_file).write_text(json.dumps(thresholds,indent=2)+"\n",encoding="utf-8")
            return 0
        if args.split=="test":
            if not args.threshold_file or not Path(args.threshold_file).is_file(): raise ValueError("TEST scoring refused: supply an existing --threshold-file")
        thresholds=json.loads(Path(args.threshold_file).read_text(encoding="utf-8")) if args.threshold_file else {}
        if args.split=="test":
            missing=sorted(set(allrows)-set(thresholds))
            if args.baseline in allrows and args.baseline not in thresholds:
                missing=sorted(set(missing)|{args.baseline})
            if missing:
                raise ValueError(
                    "TEST scoring refused: threshold file has no threshold for "
                    + ", ".join(missing)
                )
        perf=json.loads(Path(args.perf).read_text(encoding="utf-8")) if args.perf else {}
        output={
            "split":args.split,
            "baseline":args.baseline,
            "models":{},
            "performance":performance_summary(perf),
        }
        for name,rows in allrows.items():
            t=thresholds.get(name)
            scores={"0.5":score(rows,.5)}
            if t is not None: scores[str(t)]=score(rows,float(t))
            data={"chosen_threshold":t,"scores":scores}
            if name!=args.baseline and args.baseline in allrows and args.split=="test":
                data["comparison"]=comparisons(rows,allrows[args.baseline],perf.get(name),
                                                float(t),
                                                float(thresholds[args.baseline]))
            output["models"][name]=data
        Path(args.out).write_text(markdown(output),encoding="utf-8")
        jsonpath=args.json_out or str(Path(args.out).with_suffix(".json"))
        Path(jsonpath).write_text(json.dumps(output,indent=2,allow_nan=False)+"\n",encoding="utf-8")
        return 0
    except (ValueError, OSError, KeyError, json.JSONDecodeError) as e:
        print(f"error: {e}",file=sys.stderr)
        return 2

if __name__=="__main__":
    raise SystemExit(main())
