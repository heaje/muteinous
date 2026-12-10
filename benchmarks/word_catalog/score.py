"""Aggregate-only metrics for the frozen synthetic probe protocol."""

from __future__ import annotations

import hashlib
import json
import math
import os
from collections import defaultdict
from pathlib import Path
from typing import Any

from matcher import find
from model import Catalog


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


def _corpus_hash(corpus: list[dict[str, Any]]) -> str:
    raw = b"".join(
        (json.dumps(row, ensure_ascii=False, separators=(",", ":")) + "\n").encode()
        for row in corpus
    )
    return hashlib.sha256(raw).hexdigest()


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
    freeze_marker: str | Path | None = None,
) -> dict[str, Any]:
    if split not in ("dev", "test"):
        raise ValueError("split must be dev or test")
    if split == "test":
        if os.environ.get("WORD_CATALOG_ALLOW_TEST") != "1" or freeze_marker is None:
            raise ValueError(
                "TEST scoring requires WORD_CATALOG_ALLOW_TEST=1 and freeze marker"
            )
        marker = json.loads(Path(freeze_marker).read_text(encoding="utf-8"))
        if marker.get("corpus_sha256") != _corpus_hash(corpus):
            raise ValueError(
                "TEST scoring refused: freeze marker corpus SHA-256 mismatch"
            )
    rows = [row for row in corpus if row.get("split") == split]
    output: dict[str, Any] = {"split": split, "catalog": catalog.name, "families": {}}
    entries = {entry.id: entry for entry in catalog.entries}
    detect: dict[str, list[Any]] = {}
    for row in rows:
        content = row.get("text") or row.get("term") or ""
        matches = find(catalog, content)
        span = row.get("span")
        if row.get("family") == "T3":
            full = matches
        else:
            target = span or ([0, len(content)] if row.get("term") else None)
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
                interval = wilson(hits, len(group))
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
                    "rate": hits / len(group) if group else None,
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
            words = [r for r in selected if r.get("subtype") == "word"]
            sentences = [r for r in selected if r.get("subtype") == "sentence"]
            hits = sum(bool(detect[r["id"]]) for r in words)
            token_count = sum(len((r.get("text") or "").split()) for r in sentences)
            sentence_hits = sum(bool(detect[r["id"]]) for r in sentences)
            metrics["word_false_positive"] = {
                "hits": hits,
                "n": len(words),
                "rate": hits / len(words) if words else None,
            }
            metrics["sentence_false_positives_per_1000_tokens"] = (
                1000 * sentence_hits / token_count if token_count else None
            )
            metrics["scunthorpe_zero_rule"] = {
                "hits": hits,
                "catalog_declares_exclusion": bool(catalog.global_exclusions),
            }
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
                    continue
                predicted = any(flags)
                actual = row.get("expected") == "contextual"
                tp += predicted and actual
                fp += predicted and not actual
                fn += not predicted and actual
            metrics["contextual_recall"] = tp / (tp + fn) if tp + fn else None
            metrics["contextual_precision"] = tp / (tp + fp) if tp + fp else None
        if family == "T5":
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
                "rate": matched / len(pos) if pos else None,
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
    matched_rows = [r for r in rows if r.get("family") == "T1" and detect[r["id"]]]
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
                "share": numerator / denominator if denominator else None,
                "wilson95": wilson(numerator, denominator),
                "absent_tier": absent_tier,
            }
    output["over_censoring"] = over
    return output
