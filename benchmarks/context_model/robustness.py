from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import sys
from pathlib import Path
from workspace import configure_workspace, workspace_root

import evalcore

ROOT = workspace_root()

ROBUSTNESS = ROOT / "runs" / "robustness"
SEED = 20261203
EXCLUDED = evalcore.FEW_SHOT
ARMS = {
    "aion-2.3b-gpu": ("aion-2.3b", "onnxruntime"),
    "phi4mini-gpu": ("phi4mini", "onnxruntime"),
    "smollm3-3b-gpu": ("smollm3-3b", "onnxruntime"),
}
PARAPHRASES = [
    "Classify the single explicitly marked occurrence using only its bounded context and category. Apply the label guide to decide whether it should be censored. Strong profanity and slurs remain censorable when quoted, mentioned, or discussed, just as when used; keep a term only for a clearly different harmless meaning. Keep mild profanity and deity terms when mentioned, quoted, used as titles, or used literally; censor emotive, insulting, and oath uses. Do not assume anything not stated in context. Reply only `Yes` or `No`: `Yes` means censor and `No` means keep.",
    "Judge only the exact occurrence identified in the provided bounded context and category. Decide whether the label guide says to censor it. Censor strong profanity and slurs whether they are used, quoted, mentioned, or discussed; keep a word only when it has an unmistakably different harmless sense. Mild profanity and deity words are kept in mentions, quotations, titles, and literal uses, and censored in emotive, insulting, or oath uses. Infer no unstated facts. Answer using only `Yes` (censor) or `No` (keep).",
    "Using only the supplied category and bounded context, classify the specifically marked occurrence for censorship under the label guide. Quoted, mentioned, and discussed strong profanity or slurs are censored as are direct uses; a clearly distinct harmless sense is the only reason to keep such a word. Keep mild profanity and deity words in literal, title, quoted, or mentioned uses; censor them when emotive, insulting, or used as an oath. Do not infer missing context. Give exactly `Yes` for censor or `No` for keep.",
]


def eligible_items(rows: list[dict]) -> list[dict]:
    return [row for row in rows if row["split"] == "dev" and row["id"] not in EXCLUDED]


def marked(text: str, start: int, end: int) -> str:
    return text[:start] + "[[" + text[start:end] + "]]" + text[end:]


def marked_context(row: dict) -> str:
    start, end = row["span"]
    return marked(row["text"], start, end)


def truncate_marked(context: str, n: int) -> str:
    """Keep at most n whitespace-delimited words on each side of the whole marker."""
    if n < 0:
        raise ValueError("window size must be non-negative")
    pieces = context.split()
    target_indices = [i for i, piece in enumerate(pieces) if "[[" in piece or "]]" in piece]
    if not target_indices:
        raise ValueError("marked context has no target marker")
    first, last = min(target_indices), max(target_indices)
    if sum(piece.count("[[") for piece in pieces) != 1 or sum(piece.count("]]") for piece in pieces) != 1:
        raise ValueError("marked context must contain exactly one complete target")
    return " ".join(pieces[max(0, first - n):last + n + 1])


def replace_context_and_metadata(row: dict, context: str | None = None, metadata: str | None = None) -> dict:
    item = dict(row)
    if context is not None:
        item["text"] = context
        # Keep the marked text exactly as supplied; evalcore's message builder
        # normally inserts the marker from span, so the evaluator uses this
        # internal field when rendering a transformed item.
        item["_marked_context"] = context
    if metadata is not None:
        item["_metadata_text"] = metadata
    return item


def user_turn(row: dict) -> str:
    context = row.get("_marked_context", marked_context(row))
    metadata = row.get("_metadata_text", "none")
    metadata_line = metadata if metadata == "Speaker: unnamed character" else f"Optional speaker metadata: {metadata}"
    return (
        f"Category: {row['category']}\n"
        f"Context: {context}\n"
        f"Target occurrence: {row['matched']}\n"
        f"{metadata_line}\n"
        "Should this exact occurrence be censored? Answer Yes or No."
    )


def make_messages(row: dict, rows: list[dict], system: str | None = None) -> list[dict]:
    messages = evalcore.build_messages(row, rows)
    messages[-1]["content"] = user_turn(row)
    if system is not None:
        messages[0]["content"] = system
    return messages


def duplicate_line(row: dict) -> str:
    return marked_context(row) + " " + row["text"]


def repeated_pairs(rows: list[dict]) -> list[list[dict]]:
    by_text: dict[str, list[dict]] = {}
    for row in rows:
        by_text.setdefault(row["text"], []).append(row)
    pairs = []
    for same_text in by_text.values():
        distinct = [r for r in same_text if r["id"] not in EXCLUDED]
        for i, left in enumerate(distinct):
            for right in distinct[i + 1:]:
                if left["span"] != right["span"] and left["label"] != right["label"]:
                    pairs.append([left, right])
    return pairs


def variant_records(rows: list[dict]) -> list[dict]:
    items = eligible_items(rows)
    records: list[dict] = []
    for row in items:
        records.append({"variant_id": f"{row['id']}|original", "item_id": row["id"], "check": "original"})
        for index in range(1, 4):
            records.append({"variant_id": f"{row['id']}|paraphrase-{index}", "item_id": row["id"], "check": "paraphrase", "level": index})
        for n in (12, 6, 3):
            context = truncate_marked(marked_context(row), n)
            changed = context != marked_context(row)
            records.append({"variant_id": f"{row['id']}|truncate-{n}", "item_id": row["id"], "check": "truncation", "level": n, "changed": changed, "context": context})
        records.append({"variant_id": f"{row['id']}|speaker-neutral", "item_id": row["id"], "check": "speaker_metadata", "level": "neutral"})
        if row.get("speaker_meta"):
            records.append({"variant_id": f"{row['id']}|speaker-own", "item_id": row["id"], "check": "speaker_metadata", "level": "own"})
        records.append({"variant_id": f"{row['id']}|duplicate-line", "item_id": row["id"], "check": "repeated_occurrence", "level": "duplicate"})
    return records


def prepare() -> None:
    ROBUSTNESS.mkdir(parents=True, exist_ok=True)
    (ROBUSTNESS / "paraphrases.json").write_text(
        json.dumps({"seed": SEED, "method": "hand-written system-instruction paraphrases; no model-generated text", "variants": PARAPHRASES}, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    rows = eligible_items(evalcore.load_corpus())
    with (ROBUSTNESS / "variants.jsonl").open("w", encoding="utf-8", newline="\n") as stream:
        for record in variant_records(rows):
            stream.write(json.dumps(record, ensure_ascii=False, separators=(",", ":")) + "\n")
    for name in ("paraphrases.json", "variants.jsonl"):
        digest = hashlib.sha256((ROBUSTNESS / name).read_bytes()).hexdigest()
        print(f"{name} sha256={digest}")


def score_arm(arm: str) -> None:
    model, route = ARMS[arm]
    rows = evalcore.load_corpus()
    items = eligible_items(rows)
    evalcore.configure_execution_provider("webgpu")
    adapter = evalcore.make_adapter(model, route)
    output = ROBUSTNESS / arm
    output.mkdir(parents=True, exist_ok=True)
    (output / "metadata.json").write_text(json.dumps({
        "arm": arm, "model": model, "route": route, "execution_provider": "webgpu",
        "prompt_version": evalcore.PROMPT_VERSION, "full_prompt": True, "seed": SEED,
        "threshold": {"aion-2.3b-gpu": 0.40, "phi4mini-gpu": 0.15, "smollm3-3b-gpu": 0.75}[arm],
        "split": "dev", "item_count": len(items), "corpus_sha256": evalcore.CORPUS_SHA256,
    }, indent=2) + "\n", encoding="utf-8")
    raw_path = output / "results.jsonl"
    raw_path.write_text("", encoding="utf-8")
    pairs = repeated_pairs(items)
    pair_item_ids = {r["id"] for pair in pairs for r in pair}
    threshold = {"aion-2.3b-gpu": 0.40, "phi4mini-gpu": 0.15, "smollm3-3b-gpu": 0.75}[arm]
    paraphrases = PARAPHRASES
    with raw_path.open("a", encoding="utf-8", newline="\n") as stream:
        for row in items:
            cases = [("original", None, None, None)]
            cases.extend((f"paraphrase-{i}", instruction, None, None) for i, instruction in enumerate(paraphrases, 1))
            cases.extend((f"truncate-{n}", None, truncate_marked(marked_context(row), n), None) for n in (12, 6, 3))
            cases.append(("speaker-neutral", None, None, "Speaker: unnamed character"))
            if row.get("speaker_meta"):
                cases.append(("speaker-own", None, None, str(row["speaker_meta"]).lower()))
            cases.append(("duplicate-line", None, duplicate_line(row), None))
            for name, system, context, metadata in cases:
                transformed = replace_context_and_metadata(row, context=context, metadata=metadata)
                result = {"item_id": row["id"], "variant": name, "check": "original" if name == "original" else name.split("-")[0], "level": name.removeprefix("paraphrase-").removeprefix("truncate-").removeprefix("speaker-") if name != "original" else "original",
                          "category": row["category"], "subtype": row["subtype"], "label": row["label"], "threshold": threshold}
                if name.startswith("truncate-"):
                    result["context_changed"] = context != marked_context(row)
                try:
                    score = adapter.score(make_messages(transformed, rows, system))
                    result.update(score)
                    delta = max(-700, min(700, score["logit_no"] - score["logit_yes"]))
                    result["p_censor"] = 1.0 / (1.0 + math.exp(delta))
                    result["decision"] = "censor" if result["p_censor"] >= threshold else "keep"
                    result["correct"] = result["decision"] == row["label"]
                except Exception as ex:
                    result["error"] = f"{type(ex).__name__}: {ex}"
                stream.write(json.dumps(result, ensure_ascii=False, allow_nan=False) + "\n")
                stream.flush()
    (output / "pairs.json").write_text(json.dumps({
        "pairs": [[r["id"] for r in pair] for pair in pairs],
        "pair_item_ids": sorted(pair_item_ids),
        "pair_count": len(pairs),
        "speaker_meta_true_count": sum(bool(r.get("speaker_meta")) for r in items),
    }, indent=2) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--workspace")
    parser.add_argument("action", choices=("prepare", "run"))
    parser.add_argument("--arm", choices=tuple(ARMS))
    args = parser.parse_args()
    global ROOT, ROBUSTNESS
    ROOT = configure_workspace(args.workspace)
    ROBUSTNESS = ROOT / "runs" / "robustness"
    if args.action == "prepare":
        prepare()
    else:
        if not args.arm:
            parser.error("--arm is required for run")
        score_arm(args.arm)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
