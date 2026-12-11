"""Aggregate-only metrics for the frozen synthetic probe protocol."""

from __future__ import annotations

import math
from collections import defaultdict
from typing import Any

from matcher import find
from model import Catalog
from test_execution import VerifiedTestExecution

_REPORTABLE_N = 40


def wilson(successes: int, total: int, z: float = 1.96) -> dict[str, float | None]:
    if total == 0:
        return {"low": None, "high": None}
    p = successes / total
    denominator = 1 + z * z / total
    middle = (p + z * z / (2 * total)) / denominator
    half = (
        z * math.sqrt(p * (1 - p) / total + z * z / (4 * total * total)) / denominator
    )
    return {"low": middle - half, "high": middle + half}


def target_for_row(row: dict[str, Any], content: str) -> list[int] | None:
    """Return the detection target for non-T3 rows."""
    if row.get("family") == "T3":
        return None
    return row.get("span") or [0, len(content)]


def _reported_proportion(
    hits: int, total: int
) -> tuple[float | None, dict[str, float | None]]:
    if total < _REPORTABLE_N:
        return None, {"low": None, "high": None}
    return hits / total, wilson(hits, total)


def _preset(entry: Any, preset: str) -> bool | None:
    if entry.tier is None:
        return None
    strong = entry.tier in ("strong", "severe") or (entry.category or "").startswith(
        "slur"
    )
    moderate = entry.tier == "moderate"
    mild = entry.tier == "mild"
    return (
        strong
        or preset in ("moderate", "strict")
        and moderate
        or preset == "strict"
        and mild
    )


def score_catalog(
    catalog: Catalog,
    corpus: list[dict[str, Any]],
    split: str = "dev",
    *,
    test_context: VerifiedTestExecution | None = None,
) -> dict[str, Any]:
    if split not in ("dev", "test"):
        raise ValueError("split must be dev or test")
    if split == "test":
        if test_context is None:
            raise ValueError("TEST scoring requires verified claimed execution context")
        test_context.require(corpus)
    rows = [row for row in corpus if row.get("split") == split]
    output: dict[str, Any] = {"split": split, "catalog": catalog.name, "families": {}}
    entries = {entry.id: entry for entry in catalog.entries}
    detect: dict[str, list[Any]] = {}
    for row in rows:
        content = row.get("text") or row.get("term") or ""
        matches = find(catalog, content)
        if row.get("family") == "T3":
            full = matches
        else:
            target = target_for_row(row, content)
            full = [
                m
                for m in matches
                if target and m.start <= target[0] and m.end >= target[1]
            ]
        detect[row["id"]] = full
    for family in ("T1", "T2", "T3", "T4", "T5", "T8"):
        selected = [r for r in rows if r.get("family") == family]
        if not selected:
            output["families"][family] = {"n": 0}
            continue
        metrics: dict[str, Any] = {"n": len(selected)}
        if family == "T1":
            positives = [r for r in selected if r.get("expected") == "match"]
            groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
            for row in positives:
                groups[str(row.get("tier"))].append(row)
                groups[str(row.get("category"))].append(row)
                if str(row.get("category", "")).startswith("slur"):
                    groups["slur"].append(row)
            metrics["recall"] = {}
            for key, group in sorted(groups.items()):
                hits = sum(bool(detect[r["id"]]) for r in group)
                rate, interval = _reported_proportion(hits, len(group))
                gate_threshold = {
                    "severe": 0.95,
                    "strong": 0.90,
                    "moderate": 0.85,
                    "mild": 0.75,
                    "deity": 0.75,
                    "slur": 0.95,
                }.get(key)
                metrics["recall"][key] = {
                    "hits": hits,
                    "n": len(group),
                    "rate": rate,
                    "wilson95": interval,
                    "gate_judged": len(group) >= 40,
                    "gate_threshold": gate_threshold,
                    "gate_pass": (
                        interval["low"] >= gate_threshold
                        if len(group) >= 40 and gate_threshold is not None
                        else None
                    ),
                }
        if family == "T3":
            words = [r for r in selected if r.get("subtype") != "benign-sentence"]
            sentences = [r for r in selected if r.get("subtype") == "benign-sentence"]
            hits = sum(bool(detect[r["id"]]) for r in words)
            sentence_tokens = sum(len((r.get("text") or "").split()) for r in sentences)
            matches_in_sentences = sum(len(detect[r["id"]]) for r in sentences)
            scunthorpe = [r for r in selected if r.get("subtype") == "scunthorpe"]
            scunthorpe_hits = sum(bool(detect[r["id"]]) for r in scunthorpe)
            metrics["word_false_positive"] = {
                "hits": hits,
                "n": len(words),
                "rate": _reported_proportion(hits, len(words))[0],
            }
            metrics["sentence_false_positives_per_1000_tokens"] = (
                1000 * matches_in_sentences / sentence_tokens
                if sentence_tokens
                else None
            )
            metrics["scunthorpe"] = {
                "hits": scunthorpe_hits,
                "n": len(scunthorpe),
            }
            metrics["scunthorpe_zero_rule"] = {
                "hits": scunthorpe_hits,
                "catalog_declares_exclusion": bool(catalog.global_exclusions),
                "pass": scunthorpe_hits == 0 if scunthorpe else None,
                "status": "not-judged" if not scunthorpe else "judged",
            }
            metrics["matches_in_sentences"] = matches_in_sentences
            metrics["sentence_tokens"] = sentence_tokens
        if family == "T4":
            present = [e for e in catalog.entries if e.contextual is not None]
            metrics["contextual_flag_absent"] = len(present) == 0
            tp = fp = fn = 0
            for row in selected:
                flags = [
                    entries[m.entry_id].contextual
                    for m in detect[row["id"]]
                    if m.entry_id in entries
                    and entries[m.entry_id].contextual is not None
                ]
                if not flags:
                    predicted = False
                else:
                    predicted = any(flags)
                actual = row.get("expected") == "contextual"
                tp += predicted and actual
                fp += predicted and not actual
                fn += not predicted and actual
            recall, _ = _reported_proportion(tp, tp + fn)
            precision, _ = _reported_proportion(tp, tp + fp)
            metrics["contextual_recall"] = recall if present else None
            metrics["contextual_recall_n"] = tp + fn
            metrics["contextual_precision"] = precision if present else None
            metrics["contextual_precision_n"] = tp + fp
        if family == "T5":
            # target-type (word vs phrase) not measured: evidence-only coverage
            metrics["phrase_target_report"] = {
                "evidence_covered": sum(bool(detect[r["id"]]) for r in selected),
                "n": len(selected),
                "target_type_reported": False,
            }
        if family == "T2":
            pos = [r for r in selected if r.get("expected") == "match"]
            matched = sum(bool(detect[r["id"]]) for r in pos)
            based = [
                r for r in pos if r.get("base_id") in detect and detect[r["base_id"]]
            ]
            conditional = sum(bool(detect[r["id"]]) for r in based)
            metrics["variants"] = {
                "matched": matched,
                "n": len(pos),
                "rate": _reported_proportion(matched, len(pos))[0],
                "conditional_on_base_detected": {
                    "matched": conditional,
                    "n": len(based),
                    "rate": conditional / len(based) if based else None,
                },
            }
        if family == "T8":
            metrics["matched"] = sum(bool(detect[r["id"]]) for r in selected)
            metrics["n"] = len(selected)
        output["families"][family] = metrics

    tier_order = {"mild": 0, "moderate": 1, "strong": 2, "severe": 3}
    matched_rows = [
        r
        for r in rows
        if r.get("family") == "T1" and r.get("expected") == "match" and detect[r["id"]]
    ]
    compared = exact = within = 0
    absent = 0
    for row in matched_rows:
        expected = row.get("tier")
        observed = [
            entries[m.entry_id].tier for m in detect[row["id"]] if m.entry_id in entries
        ]
        if expected is None or not any(value is not None for value in observed):
            absent += 1
            continue
        compared += 1
        distances = [
            abs(tier_order.get(value, -99) - tier_order.get(expected, 99))
            for value in observed
            if value is not None
        ]
        exact += min(distances) == 0
        within += min(distances) <= 1
    output["severity"] = {
        "exact": exact / compared if compared else None,
        "within_one": within / compared if compared else None,
        "compared": compared,
        "absent": absent,
        "tier_absent_matches": absent,
    }
    over = {}
    for region in ("us", "uk"):
        for preset in ("light", "moderate", "strict"):
            denominator = numerator = absent_tier = 0
            counted: set[str] = set()
            for row in rows:
                if row.get("family") not in ("T1", "T8") or not detect[row["id"]]:
                    continue
                content = row.get("term") or row.get("text") or ""
                if content in counted:
                    continue
                members = [
                    _preset(entries[m.entry_id], preset)
                    for m in detect[row["id"]]
                    if m.entry_id in entries
                ]
                if all(value is None for value in members):
                    absent_tier += 1
                    continue
                if not any(value is True for value in members):
                    continue
                counted.add(content)
                denominator += 1
                if region not in (row.get("objectionable_in_regions") or []):
                    numerator += 1
            over[f"{region}:{preset}"] = {
                "over_censored": numerator,
                "matched_union": denominator,
                "share": _reported_proportion(numerator, denominator)[0],
                "wilson95": _reported_proportion(numerator, denominator)[1],
                "reportable": denominator >= _REPORTABLE_N,
                "over_5_percent_callout": (
                    numerator / denominator > 0.05
                    if denominator >= _REPORTABLE_N
                    else None
                ),
                "absent_tier": absent_tier,
            }
    output["over_censoring"] = over
    return output
