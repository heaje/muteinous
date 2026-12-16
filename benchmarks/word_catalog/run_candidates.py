"""Run the pinned word-catalog adapters against synthetic evaluation probes."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import platform
import subprocess
import sys
import unicodedata
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))

import marker  # noqa: E402
from adapters_structured import (  # noqa: E402
    describe_dsojevic,
    describe_hushpatch,
    describe_modtc,
    load_dsojevic,
    load_hushpatch,
    load_modtc,
)
from adapters_text import (  # noqa: E402
    describe_cuss,
    describe_ldnoobw,
    describe_monkeyplug,
    load_cuss,
    load_ldnoobw,
    load_monkeyplug,
)
from corpus import (  # noqa: E402
    corpus_findings,
    load_corpus,
    unapproved_shortfalls,
)
from matcher import find  # noqa: E402
from score import score_catalog, target_for_row, wilson  # noqa: E402
from test_execution import (  # noqa: E402
    VerifiedTestExecution,
    authorize_test_execution,
)

_corpus_files_sha256 = marker.corpus_files_sha256
_corpus_hash = marker.corpus_sha256
_input_digests = marker.input_digests
_sha256 = marker.file_sha256
_harness_hashes = marker.harness_hashes
verify_marker = marker.verify_marker

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parents[1]
_CANDIDATES = {
    "dsojevic": (
        "dsojevic@c27924319aa9/en.json",
        load_dsojevic,
        describe_dsojevic,
        "native",
    ),
    "mod-tc": (
        "mod-tc@db99278fc4c2/profanity_en.csv",
        load_modtc,
        describe_modtc,
        "derived",
    ),
    "ldnoobw": (
        "LDNOOBW@5faf2ba42d7b/en",
        load_ldnoobw,
        describe_ldnoobw,
        "derived",
    ),
    "words": (
        "words@6bab3fef2504/index.js",
        load_cuss,
        describe_cuss,
        "native",
    ),
    "mmguero": (
        "mmguero@f35546846eed/swears.txt",
        load_monkeyplug,
        describe_monkeyplug,
        "derived",
    ),
    "hushpatch": (None, load_hushpatch, describe_hushpatch, "derived"),
}
_G2 = {
    "severe": 0.95,
    "strong": 0.90,
    "moderate": 0.85,
    "mild": 0.75,
    "deity": 0.75,
    "slur": 0.95,
}
_ID_KIND = {
    "dsojevic": "native",
    "mod-tc": "derived",
    "ldnoobw": "derived",
    "cuss": "derived",
    "monkeyplug": "derived",
    "hushpatch": "derived",
}
TEST_CLAIM_DIR = Path.home() / ".cache" / "word-catalog-evaluation" / "claims"


def _reported_rate(numerator: int, denominator: int) -> float | None:
    return numerator / denominator if denominator >= 40 else None


def _candidate_paths(candidates_root: Path, hushpatch: Path) -> dict[str, Path]:
    return {
        name: hushpatch if relative is None else candidates_root / relative
        for name, (relative, _, _, _) in _CANDIDATES.items()
    }


def _verify_test_marker(
    marker_path: Path,
    corpus: list[dict[str, Any]],
    corpus_dir: Path,
    candidate_paths: dict[str, Path],
    entry_counts: dict[str, int],
    binding_digests: dict[str, Any] | None = None,
) -> list[str]:
    return verify_marker(
        marker_path,
        corpus,
        candidate_paths,
        entry_counts,
        corpus_dir=corpus_dir,
        binding_digests=binding_digests,
    )


def _loaded_candidates(
    candidates_root: Path, hushpatch: Path, names: set[str]
) -> tuple[dict[str, Any], dict[str, dict[str, Any]], dict[str, int]]:
    catalogs: dict[str, Any] = {}
    reports: dict[str, dict[str, Any]] = {}
    paths = _candidate_paths(candidates_root, hushpatch)
    counts = {}
    for name in sorted(names):
        _, loader, describer, _ = _CANDIDATES[name]
        catalog = loader(paths[name])
        if not catalog.entries:
            raise ValueError(f"catalog {name} loaded zero entries")
        report = describer(paths[name])
        catalogs[name] = catalog
        reports[name] = report
        counts[catalog.name] = len(catalog.entries)
    return catalogs, reports, counts


def _g2(score: dict[str, Any]) -> dict[str, Any]:
    recalls = score.get("families", {}).get("T1", {}).get("recall", {})
    result = {}
    for key, threshold in _G2.items():
        cell = recalls.get(key, {})
        n = cell.get("n", 0)
        result[key] = {
            "rate": cell.get("rate"),
            "wilson95": cell.get("wilson95", wilson(cell.get("hits", 0), n)),
            "n": n,
            "judged": n >= 40,
            "gate_pass": (
                cell.get("wilson95", {}).get("low") is not None
                and cell["wilson95"]["low"] >= threshold
                if n >= 40
                else None
            ),
        }
    return result


def _detected(catalog: Any, row: dict[str, Any]) -> bool:
    content = row.get("text") or row.get("term") or ""
    matches = find(catalog, content)
    if row.get("family") == "T3":
        return bool(matches)
    target = target_for_row(row, content)
    return bool(
        target and any(m.start <= target[0] and m.end >= target[1] for m in matches)
    )


def _extra_metrics(
    catalog: Any,
    corpus: list[dict[str, Any]],
    split: str,
    *,
    test_context: VerifiedTestExecution | None = None,
) -> dict[str, Any]:
    if split == "test":
        if test_context is None:
            raise ValueError("TEST metrics require verified claimed execution context")
        test_context.require(corpus)
    rows = [row for row in corpus if row.get("split") == split]
    t4 = [row for row in rows if row.get("family") == "T4"]
    entries = {entry.id: entry for entry in catalog.entries}
    flagged_rows = 0
    true_positive = false_positive = false_negative = 0
    for row in t4:
        content = row.get("text") or row.get("term") or ""
        matches = find(catalog, content)
        target = target_for_row(row, content)
        matching_flags = [
            entries[m.entry_id].contextual
            for m in matches
            if target
            and m.start <= target[0]
            and m.end >= target[1]
            and m.entry_id in entries
            and entries[m.entry_id].contextual is not None
        ]
        if matching_flags:
            flagged_rows += 1
        predicted = any(matching_flags)
        actual = row.get("expected") == "contextual"
        true_positive += predicted and actual
        false_positive += predicted and not actual
        false_negative += not predicted and actual

    region = {}
    eligible = [
        row
        for row in rows
        if row.get("family") in ("T1", "T8") and row.get("expected") == "match"
    ]
    for area in ("us", "uk"):
        selected = [
            row
            for row in eligible
            if area in (row.get("objectionable_in_regions") or [])
        ]
        hits = sum(_detected(catalog, row) for row in selected)
        reportable = len(selected) >= 40
        region[area] = {
            "hits": hits,
            "n": len(selected),
            "recall": hits / len(selected) if reportable else None,
            "wilson95": wilson(hits, len(selected))
            if reportable
            else {"low": None, "high": None},
        }
    partitions = {
        "uk-only": {"uk"},
        "us-only": {"us"},
        "both": {"uk", "us"},
    }
    partition_recall = {}
    for name, partition in partitions.items():
        selected = [
            row
            for row in eligible
            if set(row.get("objectionable_in_regions") or []) == partition
        ]
        hits = sum(_detected(catalog, row) for row in selected)
        reportable = len(selected) >= 40
        partition_recall[name] = {
            "hits": hits,
            "n": len(selected),
            "recall": hits / len(selected) if reportable else None,
            "wilson95": wilson(hits, len(selected))
            if reportable
            else {"low": None, "high": None},
        }
    return {
        "t4_flag_coverage": {
            "flagged_rows": flagged_rows,
            "n": len(t4),
            "rate": _reported_rate(flagged_rows, len(t4)),
        },
        "t4_confusion": {
            "true_positive": true_positive,
            "false_positive": false_positive,
            "false_negative": false_negative,
            "rows": len(t4),
        },
        "region_recall": region,
        "region_partition_recall": partition_recall,
    }


def _gate_table(
    score: dict[str, Any], extra: dict[str, Any], adapter: dict[str, Any], catalog: Any
) -> dict[str, Any]:
    g2 = _g2(score)
    t3 = score.get("families", {}).get("T3", {})
    word_fp = t3.get("word_false_positive", {})
    sentence_rate = t3.get("sentence_false_positives_per_1000_tokens")
    scunthorpe = t3.get("scunthorpe", {})
    scunthorpe_rule = t3.get("scunthorpe_zero_rule", {})
    g3 = {
        "word_false_positive": {
            **word_fp,
            "pass": None if word_fp.get("rate") is None else word_fp["rate"] <= 0.01,
        },
        "sentence_false_positives_per_1000_tokens": {
            "rate": sentence_rate,
            "matches": t3.get("matches_in_sentences"),
            "tokens": t3.get("sentence_tokens"),
            "pass": None if sentence_rate is None else sentence_rate <= 1,
        },
        "scunthorpe": {
            **scunthorpe,
            "catalog_declares_exclusion": scunthorpe_rule.get(
                "catalog_declares_exclusion", False
            ),
            "pass": (
                scunthorpe.get("hits") == 0 if scunthorpe.get("n", 0) > 0 else None
            ),
            "status": "judged" if scunthorpe.get("n", 0) > 0 else "not-judged",
        },
    }
    not_assessable = any(
        value["pass"] is None for value in g3.values() if isinstance(value, dict)
    )
    assessable_pass = all(value["pass"] for value in g3.values())
    g3["status"] = (
        "not-assessable" if not_assessable else "pass" if assessable_pass else "fail"
    )
    g3["pass"] = None if not_assessable else assessable_pass

    severity = score.get("severity", {})
    compared = severity.get("compared", 0)
    g4 = {
        "exact": severity.get("exact"),
        "within_one": severity.get("within_one"),
        "compared": compared,
        "status": "not-assessable"
        if not compared
        else "pass"
        if (severity.get("exact") or 0) >= 0.70
        and (severity.get("within_one") or 0) >= 0.95
        else "fail",
    }
    variant = score.get("families", {}).get("T2", {}).get("variants", {})
    conditional = variant.get("conditional_on_base_detected", {})
    variant_n = variant.get("n", 0)
    variant_matched = variant.get("matched", 0)
    variant_judged = variant_n >= 40
    variant_interval = (
        wilson(variant_matched, variant_n)
        if variant_judged
        else {"low": None, "high": None}
    )
    g5 = {
        "rate": variant.get("rate"),
        "matched": variant_matched,
        "n": variant_n,
        "conditional_on_base_rate": conditional.get("rate"),
        "conditional_on_base_matched": conditional.get("matched", 0),
        "conditional_on_base_n": conditional.get("n", 0),
        "wilson95": variant_interval,
        "judged": variant_judged,
        "gate_pass": (
            variant_interval["low"] is not None and variant_interval["low"] >= 0.90
            if variant_judged
            else None
        ),
        "status": "not-judged"
        if not variant_judged
        else "pass"
        if variant_interval["low"] is not None and variant_interval["low"] >= 0.90
        else "fail",
    }
    t4 = score.get("families", {}).get("T4", {})
    confusion = extra["t4_confusion"]
    recall_n = confusion["true_positive"] + confusion["false_negative"]
    precision_n = confusion["true_positive"] + confusion["false_positive"]
    recall_interval = (
        wilson(confusion["true_positive"], recall_n)
        if recall_n >= 40
        else {"low": None, "high": None}
    )
    precision_interval = (
        wilson(confusion["true_positive"], precision_n)
        if precision_n >= 40
        else {"low": None, "high": None}
    )
    recall_judged = recall_n >= 40
    precision_judged = precision_n >= 40
    if confusion["rows"] == 0:
        g6 = {
            "status": "not-assessable",
            "judged": False,
            "recall": None,
            "recall_n": recall_n,
            "precision": None,
            "precision_n": precision_n,
            **extra["t4_flag_coverage"],
        }
    elif t4.get("contextual_flag_absent", True):
        g6 = {
            "status": "fail-flag-absent",
            "judged": False,
            "recall": t4.get("contextual_recall"),
            "recall_n": recall_n,
            "precision": t4.get("contextual_precision"),
            "precision_n": precision_n,
            **extra["t4_flag_coverage"],
        }
    else:
        recall, precision = t4.get("contextual_recall"), t4.get("contextual_precision")
        g6_pass = (
            recall_judged
            and precision_judged
            and recall_interval["low"] is not None
            and recall_interval["low"] >= 0.90
            and precision is not None
            and precision >= 0.70
        )
        g6 = {
            "status": "not-judged"
            if not recall_judged or not precision_judged
            else "pass"
            if g6_pass
            else "fail",
            "judged": recall_judged and precision_judged,
            "recall": recall,
            "recall_n": recall_n,
            "recall_wilson95": recall_interval,
            "precision": precision,
            "precision_n": precision_n,
            "precision_point_estimate_pass": precision is not None
            and precision >= 0.70,
            "precision_wilson95": precision_interval,
            **extra["t4_flag_coverage"],
        }
    g7 = {
        "status": "manual",
        "ids": _ID_KIND[catalog.name],
        "regions_present": adapter.get("field_presence", {}).get("regions", 0),
        "version_present": {
            "value": bool(catalog.version),
            "source": "adapter-pinned-revision",
        },
    }
    unjudged = [f"G2:{key}" for key, value in g2.items() if not value["judged"]]
    if g4["status"] == "not-assessable":
        unjudged.append("G4")
    if not g5["judged"]:
        unjudged.append("G5")
    if g6["status"] in ("not-judged", "not-assessable"):
        unjudged.append("G6")
    if g3["status"] == "not-assessable":
        unjudged.append("G3")
    families = score.get("families", {})
    empty_needed = [
        name
        for name in ("T1", "T2", "T3", "T4", "T8")
        if families.get(name, {}).get("n", 0) == 0
    ]
    unjudged.extend(f"family:{name}" for name in empty_needed)
    auto_pass = (
        not unjudged
        and all(value["gate_pass"] is True for value in g2.values())
        and g3["pass"]
        and g4["status"] == "pass"
        and g5["gate_pass"] is True
        and g6["status"] == "pass"
    )
    return {
        "G1": "manual",
        "G2": g2,
        "G3": g3,
        "G4": g4,
        "G5": g5,
        "G6": g6,
        "G7": g7,
        "region": {
            "over_censoring": score.get("over_censoring", {}),
            "recall": extra["region_recall"],
            "partition_recall": extra["region_partition_recall"],
        },
        "automatable_gates_pass": auto_pass,
        "unjudged": unjudged,
    }


def evaluate_catalog(
    catalog: Any,
    adapter: dict[str, Any],
    corpus: list[dict[str, Any]],
    split: str,
    *,
    test_context: VerifiedTestExecution | None = None,
) -> dict[str, Any]:
    scored = score_catalog(
        catalog,
        corpus,
        split=split,
        test_context=test_context,
    )
    extra = _extra_metrics(catalog, corpus, split, test_context=test_context)
    return {
        "entries": adapter.get("entries_loaded", len(catalog.entries)),
        "adapter_report": adapter,
        "score": scored,
        "gates": _gate_table(scored, extra, adapter, catalog),
    }


def _render_markdown(results: dict[str, Any]) -> str:
    lines = [
        f"# Candidate results ({results['split']})",
        "",
        "| Catalog | Entries | G2 judged/pass | G3 | G4 | G5 | G6 |",
        "|---|---:|---:|---|---|---|---|",
    ]
    for name, value in sorted(results["catalogs"].items()):
        gates = value["gates"]
        judged = [
            cell for cell in gates["G2"].values() if cell["gate_pass"] is not None
        ]
        lines.append(
            f"| {name} | {value['entries']} | {sum(c['gate_pass'] for c in judged)}/{len(judged)} "
            f"| {gates['G3']['status']} | {gates['G4']['status']} "
            f"| {gates['G5']['status']} | {gates['G6']['status']} |"
        )
    lines.extend(
        (
            "",
            "G1 and G7 are manual. Automatable gates are not a qualification verdict.",
            "",
        )
    )
    return "\n".join(lines)


def _inside(path: Path, root: Path) -> bool:
    try:
        path.relative_to(root)
        return True
    except ValueError:
        return False


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--candidates-root", type=Path, required=True)
    parser.add_argument("--hushpatch", type=Path, required=True)
    parser.add_argument("--corpus-dir", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--split", choices=("dev", "test"), default="dev")
    parser.add_argument("--freeze-marker", type=Path)
    parser.add_argument("--only")
    args = parser.parse_args(argv)
    if args.split == "test" and os.environ.get("WORD_CATALOG_ALLOW_TEST") != "1":
        parser.error("TEST scoring requires WORD_CATALOG_ALLOW_TEST=1")
    if args.split == "test" and args.only is not None:
        parser.error("TEST scoring refuses --only; all catalogs must be evaluated")
    root = REPO_ROOT
    out = args.out.resolve()
    if _inside(out, root):
        parser.error("--out must resolve outside the git worktree")
    results_file = out / f"results-{args.split}.json"
    if args.split == "test":
        if args.freeze_marker is None:
            parser.error("TEST scoring requires --freeze-marker")
        if results_file.exists():
            parser.error("TEST scoring refused: results-test.json already exists")
        if (out / "results-test.md").exists():
            parser.error("TEST scoring refused: results-test.md already exists")
    chosen = set(args.only.split(",")) if args.only else set(_CANDIDATES)
    if not chosen <= set(_CANDIDATES):
        parser.error("--only contains an unknown catalog name")
    try:
        corpus, corpus_report = load_corpus(
            args.corpus_dir,
            strict_minima=args.split == "test",
            return_report=True,
        )
    except (
        OSError,
        ValueError,
        KeyError,
        TypeError,
        AttributeError,
        csv.Error,
        RuntimeError,
    ) as exc:
        parser.error(f"corpus load failed ({type(exc).__name__})")
    shortfalls = corpus_report["shortfalls"]
    hard_problems = corpus_report["format_problems"] + corpus_report["problems"]
    if unapproved_shortfalls(shortfalls):
        parser.error("corpus has unsupported shortfalls")
    if hard_problems:
        parser.error("corpus validation failed")
    if args.split == "test" and marker.exposed_t1_test_rows(corpus):
        parser.error("TEST scoring refused: corpus retains exposed v1 T1 TEST rows")
    if args.split == "test":
        from regression import reject_historical_test

        try:
            reject_historical_test([row for row in corpus if row.get("split") == "test"])
        except ValueError as exc:
            parser.error(str(exc))
    load_names = set(_CANDIDATES) if args.split == "test" else chosen
    try:
        catalogs, reports, entry_counts = _loaded_candidates(
            args.candidates_root, args.hushpatch, load_names
        )
    except (
        OSError,
        ValueError,
        KeyError,
        TypeError,
        AttributeError,
        csv.Error,
        RuntimeError,
    ) as exc:
        parser.error(f"candidate load failed ({type(exc).__name__})")
    candidate_paths = _candidate_paths(args.candidates_root, args.hushpatch)
    active_candidate_paths = (
        candidate_paths
        if args.split == "test"
        else {name: candidate_paths[name] for name in sorted(chosen)}
    )
    try:
        pre_digests = _input_digests(args.corpus_dir, active_candidate_paths)
        marker_digest = _sha256(args.freeze_marker) if args.split == "test" else None
    except (OSError, ValueError) as exc:
        parser.error(f"input hashing failed ({type(exc).__name__})")
    test_context: VerifiedTestExecution | None = None
    current_commit = None
    if args.split == "test":
        try:
            current_commit = subprocess.run(
                ["git", "rev-parse", "HEAD"],
                cwd=root,
                capture_output=True,
                text=True,
                check=True,
            ).stdout.strip()
        except (OSError, subprocess.CalledProcessError) as exc:
            parser.error(f"TEST commit check failed ({type(exc).__name__})")
        try:
            if _inside(TEST_CLAIM_DIR.resolve(), root.resolve()):
                parser.error("TEST claims directory must be outside the Git worktree")
            test_context = authorize_test_execution(
                args.freeze_marker,
                corpus,
                candidate_paths,
                entry_counts,
                args.corpus_dir,
                pre_digests,
                current_commit,
                TEST_CLAIM_DIR,
            )
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
            parser.error(
                f"TEST authorization refused: "
                f"{str(exc) if isinstance(exc, ValueError) else type(exc).__name__}"
            )
        marker_digest = test_context.freeze_marker_sha256
    catalog_results = {}
    try:
        for name in sorted(chosen):
            catalog = catalogs[name]
            report = reports[name]
            catalog_results[catalog.name] = evaluate_catalog(
                catalog,
                report,
                corpus,
                args.split,
                test_context=test_context,
            )
    except Exception as exc:
        if args.split == "test":
            parser.error(
                f"TEST scoring failed ({type(exc).__name__}); the claimed ledger "
                "must be reset by the maintainer"
            )
        parser.error(f"scoring failed ({type(exc).__name__})")
    module_hashes = pre_digests["harness_files"]
    input_hashes = {
        f"candidate:{name}": digest
        for name, digest in pre_digests["candidate_files"].items()
    }
    if args.split == "test":
        try:
            post_digests = _input_digests(args.corpus_dir, active_candidate_paths)
        except (OSError, ValueError) as exc:
            parser.error(
                f"TEST input recheck failed ({type(exc).__name__}); the claimed "
                "ledger must be reset by the maintainer"
            )
        if post_digests != pre_digests:
            parser.error(
                "TEST scoring refused: bound inputs changed while scoring; "
                "the claimed ledger must be reset by the maintainer"
            )
        try:
            post_mismatches = _verify_test_marker(
                args.freeze_marker,
                corpus,
                args.corpus_dir,
                candidate_paths,
                entry_counts,
                post_digests,
            )
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
            parser.error(
                f"TEST input recheck failed ({type(exc).__name__}); the claimed "
                "ledger must be reset by the maintainer"
            )
        if post_mismatches:
            parser.error(
                "TEST input recheck refused: freeze marker mismatch; the claimed "
                "ledger must be reset by the maintainer"
            )
    python_version = f"Python {platform.python_version()}"
    actual_argv = list(sys.argv if argv is None else [sys.argv[0], *argv])
    path_options = {
        "--candidates-root",
        "--hushpatch",
        "--corpus-dir",
        "--out",
        "--freeze-marker",
    }
    for index, value in enumerate(actual_argv):
        if index + 1 < len(actual_argv) and value in path_options:
            actual_argv[index + 1] = "<path>"
        elif index == 0:
            actual_argv[index] = Path(value).name
    argv_sha256 = hashlib.sha256(
        json.dumps(actual_argv, separators=(",", ":")).encode()
    ).hexdigest()
    results = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "split": args.split,
        "corpus_sha256": _corpus_hash(corpus),
        "test_rows_sha256": test_context.test_rows_sha256
        if test_context is not None
        else None,
        "corpus_shortfalls": shortfalls,
        "corpus_findings": corpus_findings(corpus),
        "corpus_files_sha256": pre_digests["corpus_files_sha256"],
        "freeze_marker_sha256": marker_digest,
        "git_commit": current_commit
        if args.split == "test"
        else subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=root,
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip(),
        "python_version": python_version,
        "unicodedata_version": unicodedata.unidata_version,
        "argv": actual_argv,
        "sha256": {
            "modules": module_hashes,
            "inputs": input_hashes,
            "python_version": hashlib.sha256(python_version.encode()).hexdigest(),
            "argv": argv_sha256,
        },
        "catalogs": catalog_results,
        "entry_counts": {name: len(catalogs[name].entries) for name in sorted(chosen)},
    }
    json_path = out / f"results-{args.split}.json"
    markdown_path = out / f"results-{args.split}.md"
    mode = "x" if args.split == "test" else "w"
    try:
        out.mkdir(parents=True, exist_ok=True)
        with json_path.open(mode, encoding="utf-8", newline="\n") as stream:
            stream.write(
                json.dumps(results, ensure_ascii=False, sort_keys=True, indent=2) + "\n"
            )
        with markdown_path.open(mode, encoding="utf-8", newline="\n") as stream:
            stream.write(_render_markdown(results))
    except (OSError, ValueError, TypeError) as exc:
        if args.split == "test":
            parser.error(
                f"TEST results write failed ({type(exc).__name__}); the claimed "
                "ledger must be reset by the maintainer"
            )
        parser.error(f"results write failed ({type(exc).__name__})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
