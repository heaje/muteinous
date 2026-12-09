"""Local-only confirmation listening test for word-cut timing."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import random
import shutil
import statistics
import tempfile
import threading
from collections import Counter
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, unquote, urlparse

import listen
from evaluate import backend_views, load_wav, privacy_check

BACKENDS = ("wav2vec2", "nemo_int8")
LEFTOVER = ("no", "yes", "skip")
DAMAGE = ("no", "before", "after", "both", "yes")
CONTRACTION_STOPWORDS = {
    "i'm",
    "you're",
    "we're",
    "they're",
    "he's",
    "she's",
    "it's",
    "that's",
    "what's",
    "there's",
    "here's",
    "who's",
    "let's",
    "don't",
    "doesn't",
    "didn't",
    "can't",
    "couldn't",
    "wouldn't",
    "shouldn't",
    "won't",
    "isn't",
    "aren't",
    "wasn't",
    "weren't",
    "haven't",
    "hasn't",
    "hadn't",
    "i've",
    "we've",
    "they've",
    "i'll",
    "we'll",
    "they'll",
    "i'd",
    "we'd",
    "they'd",
}
HEADER = "local-only; do not publish without maintainer approval"
FIELDS = ("item", "target_word", "context_words", "version label", "leftover", "damage")
LOCK = threading.RLock()


def cut_span(
    rows: list[dict[str, Any]], index: int, duration: float, margin: float = 0.150
) -> tuple[float, float]:
    """Return the specified expansion around one timed word."""
    if index >= len(rows) or not listen.timed(rows[index]):
        raise ValueError("target word has no timing")
    word = rows[index]
    next_start = next(
        (float(row["start"]) for row in rows[index + 1 :] if listen.timed(row)),
        duration,
    )
    start = max(0.0, float(word["start"]) - margin)
    end = min(duration, max(float(word["end"]), next_start))
    if start >= end:
        raise ValueError("invalid cut span")
    return start, end


def wilson_interval(successes: int, total: int) -> list[float] | None:
    if not total:
        return None
    z = 1.959963984540054
    rate = successes / total
    denominator = 1 + z * z / total
    center = (rate + z * z / (2 * total)) / denominator
    margin = (
        z
        * (rate * (1 - rate) / total + z * z / (4 * total * total)) ** 0.5
        / denominator
    )
    return [center - margin, center + margin]


def eligible_midline(
    words: list[str],
    outputs: dict[str, list[dict[str, Any]]],
    duration: float,
) -> list[int]:
    ordinary, profanity = listen.eligible_targets(words, outputs)
    candidates = set(ordinary) | set(profanity)
    return [
        index
        for index in sorted(candidates)
        if 0 < index < len(words) - 1
        and listen.normalized_letters(words[index])
        not in {listen.normalized_letters(value) for value in CONTRACTION_STOPWORDS}
        and all(
            0
            <= cut_span(outputs[backend], index, duration)[0]
            < cut_span(outputs[backend], index, duration)[1]
            <= duration
            for backend in BACKENDS
        )
    ]


def choose_eligible_target(
    words: list[str],
    eligible: list[int],
    rng: random.Random,
) -> int:
    profanity = [
        index
        for index in eligible
        if listen.normalized_letters(words[index]) in listen.PROFANITY
    ]
    return rng.choice(profanity or eligible)


def summarize_confirmation(
    sheet: list[dict[str, str]], key: dict[str, Any]
) -> dict[str, Any]:
    items = key["items"]
    by_id = {row["item"]: row for row in items}
    expected = {(item["item"], label) for item in items for label in item["labels"]}
    seen: set[tuple[str, str]] = set()
    complete_rows = rated_rows = 0
    rated: dict[str, list[tuple[str, str, str, dict[str, Any]]]] = {
        backend: [] for backend in BACKENDS
    }
    paired: dict[str, dict[str, tuple[int, int]]] = {}
    skips: dict[str, set[str]] = {}
    for row in sheet:
        item_id, label = row["item"], row["version label"]
        identity = item_id, label
        if identity not in expected or identity in seen:
            raise ValueError("Unknown or duplicate rating row")
        seen.add(identity)
        leftover = row.get("leftover", "").strip().casefold()
        damage = row.get("damage", "").strip().casefold()
        if (leftover and leftover not in LEFTOVER) or (damage and damage not in DAMAGE):
            raise ValueError("Unknown rating value")
        if leftover == "skip":
            if damage:
                raise ValueError("Skipped rows must have blank damage")
            skips.setdefault(item_id, set()).add(label)
            complete_rows += 1
            continue
        if bool(leftover) != bool(damage):
            continue
        if not leftover:
            continue
        complete_rows += 1
        item = by_id[item_id]
        paired.setdefault(item_id, {})
        rated_rows += 1
        for backend in item["labels"][label]:
            rated[backend].append((leftover, damage, item_id, item))
            paired[item_id][backend] = (
                leftover == "no" and damage == "no",
                leftover == "yes",
                damage not in {"", "no"},
            )
    for item_id, labels in skips.items():
        expected_labels = {label for item, label in expected if item == item_id}
        if labels != expected_labels:
            raise ValueError("Skip must be selected for every version of an item")

    def metrics(
        entries: list[tuple[str, str, str, dict[str, Any]]], backend: str
    ) -> dict[str, Any]:
        total = len(entries)
        clean = sum(left == damage == "no" for left, damage, _, _ in entries)
        leftover = sum(left == "yes" for left, _, _, _ in entries)
        damaged = sum(damage not in {"", "no"} for _, damage, _, _ in entries)
        damage_counts = Counter(
            "unspecified" if damage == "yes" else damage for _, damage, _, _ in entries
        )
        clean_interval = wilson_interval(clean, total)
        muted_lengths = [
            (item["spans"][backend][1] - item["spans"][backend][0]) * 1000
            for _, _, _, item in entries
            if backend in item.get("raw_spans", {})
        ]
        beyond_word_lengths = [
            max(
                0.0,
                (
                    item["spans"][backend][1]
                    - item["spans"][backend][0]
                    - item["raw_spans"][backend][1]
                    + item["raw_spans"][backend][0]
                )
                * 1000,
            )
            for _, _, _, item in entries
            if backend in item.get("raw_spans", {})
        ]
        return {
            "rated": total,
            "clean": clean,
            "clean_rate": clean / total if total else None,
            "clean_wilson_95": clean_interval,
            "median_muted_ms": (
                statistics.median(muted_lengths) if muted_lengths else None
            ),
            "median_muted_beyond_word_ms": (
                statistics.median(beyond_word_lengths) if beyond_word_lengths else None
            ),
            "any_leftover": leftover,
            "any_leftover_rate": leftover / total if total else None,
            "any_damage": damaged,
            "any_damage_rate": damaged / total if total else None,
            "leftover_counts": dict(Counter(left for left, _, _, _ in entries)),
            "damage_counts": dict(damage_counts),
        }

    backend_metrics = {name: metrics(rows, name) for name, rows in rated.items()}
    groups = sorted({group for item in items for group in item.get("groups", ["all"])})
    subgroup = {}
    for group in groups:
        subgroup[group] = {
            backend: metrics(
                [
                    entry
                    for entry in rated[backend]
                    if group in entry[3].get("groups", ["all"])
                ],
                backend,
            )
            for backend in BACKENDS
        }
    comparisons = {}
    for left, right in (BACKENDS,):
        compared = both_clean = only_left = only_right = neither = 0
        for item_ratings in paired.values():
            if left not in item_ratings or right not in item_ratings:
                continue
            compared += 1
            left_clean, right_clean = item_ratings[left][0], item_ratings[right][0]
            if left_clean and right_clean:
                both_clean += 1
            elif left_clean:
                only_left += 1
            elif right_clean:
                only_right += 1
            else:
                neither += 1
        comparisons[f"{left}_vs_{right}"] = {
            "items_compared": compared,
            "both_clean": both_clean,
            f"only_{left}_clean": only_left,
            f"only_{right}_clean": only_right,
            "neither": neither,
        }
    complete_skips = sum(
        labels == {label for item, label in expected if item == item_id}
        for item_id, labels in skips.items()
    )
    return {
        "publication": HEADER,
        "items": len(items),
        "rated_rows": rated_rows,
        "skipped_items": complete_skips,
        "partial": complete_rows < len(expected),
        "backends": backend_metrics,
        "subgroups": subgroup,
        "paired_comparisons": comparisons,
    }


def read_confirm_sheet(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8-sig") as stream:
        first = stream.readline()
        try:
            delimiter = csv.Sniffer().sniff(first, delimiters=",;").delimiter
        except csv.Error:
            delimiter = ","
        stream.seek(0)
        reader = csv.DictReader(stream, delimiter=delimiter)
        fields = [field.strip() for field in (reader.fieldnames or [])]
        if any(field not in fields for field in FIELDS):
            raise ValueError("Rating sheet is missing required columns")
        reader.fieldnames = fields
        return [
            {
                key: (value or "").strip().casefold()
                if key in {"leftover", "damage"}
                else (value or "").strip()
                for key, value in row.items()
            }
            for row in reader
        ]


def excluded_hashes(roots: list[Path]) -> set[bytes]:
    return {
        hashlib.sha256(path.read_bytes()).digest()
        for root in roots
        if root.exists()
        for path in root.glob("items/item-*/original.wav")
    }


def summarize_confirm(out: Path, sheet_path: Path | None = None) -> dict[str, Any]:
    key = json.loads((out / "key.json").read_text(encoding="utf-8"))
    metrics_path = out / "retained-raw-spans.json"
    if metrics_path.is_file():
        retained_spans = json.loads(metrics_path.read_text(encoding="utf-8"))
        for item in key["items"]:
            if item["item"] in retained_spans:
                item["raw_spans"] = retained_spans[item["item"]]
    sheet = read_confirm_sheet(sheet_path or out / "sheet.csv")
    summary = summarize_confirmation(sheet, key)
    payload = json.dumps(summary, indent=2, ensure_ascii=True) + "\n"
    markdown = (
        HEADER
        + "\n\n"
        + f"Items: {summary['items']}; rated rows: {summary['rated_rows']}; "
        + f"skipped items: {summary['skipped_items']}; partial: {summary['partial']}.\n\n"
        + "| Aligner | Rated | Clean | Wilson 95% | Any leftover | Any damage | "
        "Damage sides | Median muted ms | Median excess ms |\n"
        + "|---|---:|---:|---|---:|---:|---|---:|---:|\n"
        + "".join(
            f"| {name} | {values['rated']} | {values['clean']} | "
            f"{values['clean_wilson_95']} | {values['any_leftover']} | "
            f"{values['any_damage']} | {values['damage_counts']} | "
            f"{values['median_muted_ms']} | "
            f"{values['median_muted_beyond_word_ms']} |\n"
            for name, values in summary["backends"].items()
        )
        + "\n## Subgroups\n\n"
        + "| Group | Aligner | Rated | Clean | Any leftover | Any damage |\n"
        + "|---|---|---:|---:|---:|---:|\n"
        + "".join(
            f"| {group} | {name} | {values['rated']} | {values['clean']} | "
            f"{values['any_leftover']} | {values['any_damage']} |\n"
            for group, members in summary["subgroups"].items()
            for name, values in members.items()
        )
        + "\n## Paired comparisons\n\n"
        + "```json\n"
        + json.dumps(summary["paired_comparisons"], indent=2)
        + "\n```\n"
    )
    if not privacy_check(payload) or not privacy_check(markdown):
        raise ValueError("Summary failed privacy check")
    (out / "summary.json").write_text(payload, encoding="utf-8")
    (out / "summary.md").write_text(markdown, encoding="utf-8")
    return summary


def verify_dataset(out: Path, require_complete: bool = True) -> None:
    """Check selection, cut formulas, and exact PCM preservation outside cuts."""
    key = json.loads((out / "key.json").read_text(encoding="utf-8"))
    expected_items = {f"item-{index:04d}" for index in range(1, 31)}
    if require_complete and (
        len(key["items"]) != 30
        or {item["item"] for item in key["items"]} != expected_items
    ):
        raise ValueError("Confirmation dataset must contain exactly items 1–30")
    retained_path = out / "retained-raw-spans.json"
    retained_raw_spans = (
        json.loads(retained_path.read_text(encoding="utf-8"))
        if retained_path.is_file()
        else {}
    )
    timing_path = out / "retained-raw-timings.json"
    retained_raw_timings = (
        json.loads(timing_path.read_text(encoding="utf-8"))
        if timing_path.is_file()
        else {}
    )
    report = []
    for item in key["items"]:
        item_dir = out / "items" / item["item"]
        info, original = listen._read_pcm(item_dir / "original.wav")
        duration = info.frames / info.rate
        spans = item["spans"]
        retained = int(item["item"].rsplit("-", maxsplit=1)[1]) <= 3
        if retained:
            normalized = ""
            stopword = False
            raw_span = retained_raw_spans.get(item["item"], {}).get("wav2vec2")
            if item["item"] in retained_raw_timings:
                for backend in BACKENDS:
                    expected = cut_span(
                        retained_raw_timings[item["item"]][backend],
                        item["target_index"],
                        duration,
                    )
                    if any(
                        abs(actual - wanted) > 1e-9
                        for actual, wanted in zip(spans[backend], expected)
                    ):
                        raise ValueError(
                            f"{item['item']} has an invalid retained {backend} cut span"
                        )
            elif require_complete:
                raise ValueError(f"Missing retained raw timings for {item['item']}")
        else:
            index = item["target_index"]
            normalized = listen.normalized_letters(item["target_word"])
            word_count = item["word_count"]
            is_profanity = normalized in listen.PROFANITY
            stopword = normalized in {
                *listen.STOPWORDS,
                *(listen.normalized_letters(value) for value in CONTRACTION_STOPWORDS),
            }
            raw_span = item["raw_spans"]["wav2vec2"]
            if not (0 < index < word_count - 1):
                raise ValueError(f"{item['item']} target is not mid-line")
            eligible = (
                raw_span[1] - raw_span[0] >= 0.15
                if is_profanity
                else len(normalized) >= 4
                and not stopword
                and raw_span[1] - raw_span[0] >= 0.25
            )
            if not eligible:
                raise ValueError(f"{item['item']} target violates word eligibility")
            for backend in BACKENDS:
                expected = cut_span(item["raw_timings"][backend], index, duration)
                if any(
                    abs(actual - wanted) > 1e-9
                    for actual, wanted in zip(spans[backend], expected)
                ):
                    raise ValueError(
                        f"{item['item']} has an invalid {backend} cut span"
                    )
        for backend, span in spans.items():
            if (
                not isinstance(span, list)
                or len(span) != 2
                or not all(isinstance(value, (int, float)) for value in span)
                or not 0 <= span[0] < span[1] <= duration
            ):
                raise ValueError(f"Invalid numeric span for {backend}")
        for label, backends in item["labels"].items():
            span = spans[backends[0]]
            first = max(0, int(span[0] * info.rate))
            last = min(info.frames, int(-(-span[1] * info.rate // 1)))
            for suffix in (".wav", "-silent.wav"):
                _, edited = listen._read_pcm(item_dir / f"{label}{suffix}")
                if len(edited) != len(original):
                    raise ValueError("Edited audio changed the original frame count")
                boundary_start = first * info.frame_bytes
                boundary_end = last * info.frame_bytes
                if (
                    edited[:boundary_start] != original[:boundary_start]
                    or edited[boundary_end:] != original[boundary_end:]
                ):
                    raise ValueError("Audio outside the cut span was changed")
        report.append(
            {
                "item": item["item"],
                "letters_only_target_length": len(normalized),
                "in_stopword_list": stopword,
                "wav2vec2_raw_span_seconds": (
                    round(raw_span[1] - raw_span[0], 6) if raw_span else None
                ),
                "eligibility_checked": not retained,
                "cut_formula_checked": (
                    not retained or item["item"] in retained_raw_timings
                ),
                "word_position_index": index if not retained else None,
                "number_of_words": word_count if not retained else None,
                "profanity": is_profanity if not retained else None,
            }
        )
    print(json.dumps(report, indent=2))


def _preserve_repair(out: Path) -> tuple[list[dict[str, Any]], list[dict[str, str]]]:
    key_path, sheet_path = out / "key.json", out / "sheet.csv"
    existing_key = json.loads(key_path.read_text(encoding="utf-8"))
    existing_sheet = read_confirm_sheet(sheet_path)
    retained_ids = {"item-0001", "item-0002", "item-0003"}
    rated_replacements = [
        row
        for row in existing_sheet
        if row["item"] not in retained_ids
        and (row.get("leftover", "").strip() or row.get("damage", "").strip())
    ]
    if rated_replacements:
        raise ValueError(
            "Refusing to replace items with existing ratings outside items 1–3"
        )
    retained_key = existing_key["items"][:3]
    retained_rows = [row for row in existing_sheet if row["item"] in retained_ids]
    if len(retained_key) != 3 or len(retained_rows) < 6:
        raise ValueError("Existing first three items are incomplete")
    backups = (
        (sheet_path, out / "sheet.pre-repair.csv"),
        (key_path, out / "key.pre-repair.json"),
    )
    if any(backup.exists() for _, backup in backups):
        raise ValueError("A pre-repair backup already exists")
    for source, backup in backups:
        shutil.copy2(source, backup)
    return retained_key, retained_rows


def prepare(args: argparse.Namespace) -> None:
    from muteinous.infrastructure.inference.manifest import (
        PARAKEET_TDT_0_6B_V2_INT8,
        WAV2VEC2_BASE_960H_ONNX,
    )
    from muteinous.infrastructure.inference.models import ModelStore
    from muteinous.infrastructure.inference.nemo_ctc import NemoCtcAligner
    from muteinous.infrastructure.inference.parakeet import ParakeetRecognizer
    from muteinous.infrastructure.inference.wav2vec2 import Wav2Vec2Aligner

    root, out = args.root.resolve(), args.out.resolve()
    repo = Path(__file__).resolve().parents[2]
    if out == repo or repo in out.parents or out == root or root in out.parents:
        raise ValueError("Output must be outside repository and source root")
    repair = out.exists()
    retained_key: list[dict[str, Any]] = []
    retained_rows: list[dict[str, str]] = []
    if repair:
        retained_key, retained_rows = _preserve_repair(out)
    seen_hashes = excluded_hashes(args.exclude)
    seen_hashes.update(
        hashlib.sha256(
            (out / "items" / f"item-{index:04d}" / "original.wav").read_bytes()
        ).digest()
        for index in range(1, 31)
        if (out / "items" / f"item-{index:04d}" / "original.wav").is_file()
    )
    paths = sorted(root.rglob("*.wav"))
    random.Random(args.seed).shuffle(paths)
    store = ModelStore(args.models_root)
    views = backend_views(args.nemo_dir, args.nemo_dir)
    aligners = {
        "wav2vec2": Wav2Vec2Aligner(
            store.resolve_active(WAV2VEC2_BASE_960H_ONNX), threads=4
        ),
        "nemo_int8": NemoCtcAligner(views["nemo-int8"], threads=4),
    }
    recognizer = ParakeetRecognizer(
        store.resolve_active(PARAKEET_TDT_0_6B_V2_INT8), threads=4
    )
    candidates = []
    candidate_hashes = set(seen_hashes)
    target_rng = random.Random(args.seed)
    retained_raw_spans: dict[str, dict[str, list[float]]] = {}
    retained_raw_timings: dict[str, dict[str, list[dict[str, float]]]] = {}
    # Keep the original cuts and labels for the already-rated lines, but enrich
    # a separate metrics-only sidecar with raw alignment spans.
    for item in retained_key:
        original_path = out / "items" / item["item"] / "original.wav"
        samples, duration = load_wav(original_path)
        rows = recognizer.recognize(samples, lambda: False).transcript.split()
        outputs = {
            name: [
                {"start": word.start, "end": word.end}
                for word in aligner.align(samples, rows, lambda: False)
            ]
            for name, aligner in aligners.items()
        }
        target_row = next(row for row in retained_rows if row["item"] == item["item"])
        index = item["target_index"]
        if index >= len(rows):
            raise ValueError(f"Retained {item['item']} target index is unavailable")
        raw_spans = {
            backend: [outputs[backend][index]["start"], outputs[backend][index]["end"]]
            for backend in BACKENDS
        }
        retained_raw_spans[item["item"]] = raw_spans
        retained_raw_timings[item["item"]] = outputs
        if item["item"] in {"item-0002", "item-0003"}:
            eligible_indices = eligible_midline(rows, outputs, duration)
            raw_span = raw_spans["wav2vec2"]
            target = listen.normalized_letters(target_row["target_word"])
            profanity_target = target in listen.PROFANITY
            ordinary_target = (
                len(target) >= 4
                and target not in listen.STOPWORDS
                and target
                not in {
                    listen.normalized_letters(value) for value in CONTRACTION_STOPWORDS
                }
            )
            meets_rule = index in eligible_indices and (
                (profanity_target and raw_span[1] - raw_span[0] >= 0.15)
                or (ordinary_target and raw_span[1] - raw_span[0] >= 0.25)
            )
            print(
                f"{item['item']}: informational_meets_new_line_rules={meets_rule}; "
                f"position={index}; words={len(rows)}"
            )
    for path in paths:
        try:
            original_hash = hashlib.sha256(path.read_bytes()).digest()
            if original_hash in candidate_hashes:
                continue
            candidate_hashes.add(original_hash)
            samples, duration = load_wav(path)
            if duration > 25:
                continue
            words = tuple(
                recognizer.recognize(samples, lambda: False).transcript.split()
            )
            if len(words) < 3:
                continue
            outputs = {}
            for name, aligner in aligners.items():
                timings = aligner.align(samples, words, lambda: False)
                outputs[name] = [
                    {"start": word.start, "end": word.end} for word in timings
                ]
            eligible = eligible_midline(list(words), outputs, duration)
            if eligible:
                target = choose_eligible_target(list(words), eligible, target_rng)
                profanity = [
                    index
                    for index in eligible
                    if listen.normalized_letters(words[index]) in listen.PROFANITY
                ]
                candidates.append(
                    {
                        "path": path,
                        "duration": duration,
                        "words": words,
                        "outputs": outputs,
                        "target": target,
                        "profanity": bool(profanity),
                    }
                )
        except Exception:
            continue
        if len(candidates) >= 300:
            break
    profanity = [row for row in candidates if row["profanity"]]
    ordinary = [row for row in candidates if not row["profanity"]]
    rng = random.Random(args.seed)
    rng.shuffle(profanity)
    rng.shuffle(ordinary)
    target_count = 30 - len(retained_key)
    selected = (profanity + ordinary)[:target_count]
    if len(selected) < target_count or any(
        row["target"] in {0, len(row["words"]) - 1} for row in selected
    ):
        raise ValueError(f"Insufficient eligible lines: {len(selected)}")
    key: dict[str, Any] = {"schema": 1, "items": retained_key}
    sheet_rows = retained_rows
    label_rng = random.Random(args.seed)
    out.mkdir(parents=True, exist_ok=True)
    (out / "items").mkdir(exist_ok=True)
    first_new_item = len(retained_key) + 1
    for ordinal in range(first_new_item, 31):
        shutil.rmtree(out / "items" / f"item-{ordinal:04d}", ignore_errors=True)
    for ordinal, clip in enumerate(selected, first_new_item):
        index = clip["target"]
        item_id = f"item-{ordinal:04d}"
        backend_spans = {
            backend: cut_span(clip["outputs"][backend], index, clip["duration"])
            for backend in BACKENDS
        }
        versions, labels = listen.blind_versions(
            backend_spans, label_rng.randrange(2**32)
        )
        target_dir = out / "items" / item_id
        target_dir.mkdir()
        shutil.copyfile(clip["path"], target_dir / "original.wav")
        for label, (start, end) in versions.items():
            _write_version(
                clip["path"], target_dir / f"{label}.wav", (start, end), False
            )
            _write_version(
                clip["path"], target_dir / f"{label}-silent.wav", (start, end), True
            )
            sheet_rows.append(
                {
                    "item": item_id,
                    "target_word": clip["words"][index],
                    "context_words": " ".join(
                        (
                            *clip["words"][max(0, index - 3) : index],
                            "[TARGET]",
                            *clip["words"][index + 1 : index + 4],
                        )
                    ),
                    "version label": label,
                    "leftover": "",
                    "damage": "",
                }
            )
        groups = ["all", "midline"] + (
            ["profanity"] if clip["profanity"] else ["ordinary"]
        )
        key["items"].append(
            {
                "item": item_id,
                "labels": labels,
                "label_names": list(versions),
                "groups": groups,
                "target_index": index,
                "target_word": clip["words"][index],
                "word_count": len(clip["words"]),
                "spans": {
                    backend: list(span) for backend, span in backend_spans.items()
                },
                "raw_spans": {
                    backend: [
                        clip["outputs"][backend][index]["start"],
                        clip["outputs"][backend][index]["end"],
                    ]
                    for backend in BACKENDS
                },
                "raw_timings": clip["outputs"],
                "duration": clip["duration"],
            }
        )
    with (out / "sheet.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(sheet_rows)
    (out / "key.json").write_text(json.dumps(key, indent=2) + "\n", encoding="utf-8")
    (out / "retained-raw-spans.json").write_text(
        json.dumps(retained_raw_spans, indent=2) + "\n", encoding="utf-8"
    )
    (out / "retained-raw-timings.json").write_text(
        json.dumps(retained_raw_timings, indent=2) + "\n", encoding="utf-8"
    )
    (out / "README.txt").write_text(
        "Listen to the original and each labelled cut. Use the beep to locate the "
        "removed audio, then replay either beep or silent cut. Rate leftover target "
        "audio no/yes; rate other-word damage no/before/after/both. Choose skip "
        "for every version of a line that cannot be judged. "
        "Labels do not identify aligners. Keep key.json private.\n",
        encoding="utf-8",
    )
    print(
        f"items={len(key['items'])} versions={len(sheet_rows)} "
        f"profanity_items={sum(row['profanity'] for row in selected)}"
    )


def _write_version(
    source: Path, destination: Path, span: tuple[float, float], silent: bool
) -> None:
    info, pcm = listen._read_pcm(source)
    edited = (
        listen.mute_pcm(info, pcm, [span])
        if silent
        else listen.beep_pcm(info, pcm, span)
    )
    listen._write_pcm(destination, edited, info)


def make_server(out: Path, host: str, port: int) -> ThreadingHTTPServer:
    out = out.resolve()
    if host not in {"127.0.0.1", "localhost"}:
        raise ValueError("The listening server must bind to loopback")

    class Handler(BaseHTTPRequestHandler):
        def _host_allowed(self) -> bool:
            expected = {
                f"127.0.0.1:{self.server.server_port}",
                f"localhost:{self.server.server_port}",
            }
            return self.headers.get("Host", "").casefold() in expected

        def _origin_allowed(self) -> bool:
            origin = self.headers.get("Origin")
            if origin is None:
                return True
            parsed = urlparse(origin)
            return (
                parsed.scheme == "http"
                and parsed.path == ""
                and parsed.params == ""
                and parsed.query == ""
                and parsed.fragment == ""
                and parsed.netloc.casefold() == self.headers.get("Host", "").casefold()
                and self._host_allowed()
            )

        def _send(
            self,
            status: int,
            body: bytes,
            content_type: str = "text/html; charset=utf-8",
        ) -> None:
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self) -> None:
            if not self._host_allowed():
                self._send(403, b"forbidden")
                return
            path = unquote(urlparse(self.path).path)
            if path == "/":
                self._send(200, _page().encode())
            elif path == "/data":
                key = json.loads((out / "key.json").read_text(encoding="utf-8"))
                rows = read_confirm_sheet(out / "sheet.csv")
                public = []
                for item in key["items"]:
                    item_rows = [row for row in rows if row["item"] == item["item"]]
                    public.append(
                        {
                            "item": item["item"],
                            "labels": sorted(item["label_names"]),
                            "target": item_rows[0]["target_word"],
                            "context": item_rows[0]["context_words"],
                            "ratings": {
                                row["version label"]: {
                                    "leftover": row.get("leftover", ""),
                                    "damage": row.get("damage", ""),
                                }
                                for row in item_rows
                            },
                        }
                    )
                self._send(200, json.dumps(public).encode(), "application/json")
            elif path.startswith("/audio/"):
                parts = path.split("/")
                if len(parts) != 4:
                    self._send(404, b"not found")
                    return
                item, filename = parts[2], parts[3]
                if item not in {
                    f"item-{i:04d}" for i in range(1, 31)
                } or filename not in {
                    "original.wav",
                    "A.wav",
                    "B.wav",
                    "C.wav",
                    "A-silent.wav",
                    "B-silent.wav",
                    "C-silent.wav",
                }:
                    self._send(404, b"not found")
                    return
                audio = out / "items" / item / filename
                self._send(200, audio.read_bytes(), "audio/wav")
            else:
                self._send(404, b"not found")

        def do_POST(self) -> None:
            if not self._host_allowed() or not self._origin_allowed():
                self._send(403, b"forbidden")
                return
            if urlparse(self.path).path != "/rate":
                self._send(404, b"not found")
                return
            length_text = self.headers.get("Content-Length")
            if (
                length_text is None
                or not length_text.isascii()
                or not length_text.isdigit()
                or int(length_text) > 4096
            ):
                self._send(400, b"invalid content length")
                return
            values = parse_qs(self.rfile.read(int(length_text)).decode())
            item, label = values.get("item", [""])[0], values.get("label", [""])[0]
            leftover, damage = (
                values.get("leftover", [""])[0],
                values.get("damage", [""])[0],
            )
            if (
                leftover not in LEFTOVER
                or damage not in (*DAMAGE, "")
                or (leftover == "skip" and damage)
            ):
                self._send(400, b"invalid rating")
                return
            with LOCK:
                path = out / "sheet.csv"
                rows = read_confirm_sheet(path)
                match = next(
                    (
                        row
                        for row in rows
                        if row["item"] == item and row["version label"] == label
                    ),
                    None,
                )
                if match is None:
                    self._send(404, b"unknown rating row")
                    return
                match["leftover"], match["damage"] = leftover, damage
                descriptor, temporary = tempfile.mkstemp(
                    prefix=f".{path.name}.", suffix=".tmp", dir=out
                )
                try:
                    with os.fdopen(
                        descriptor, "w", newline="", encoding="utf-8"
                    ) as stream:
                        writer = csv.DictWriter(stream, fieldnames=FIELDS)
                        writer.writeheader()
                        writer.writerows(rows)
                    os.replace(temporary, path)
                finally:
                    if os.path.exists(temporary):
                        os.unlink(temporary)
            self._send(200, b'{"saved":true}', "application/json")

        def log_message(self, _format: str, *_args: Any) -> None:
            return

    return ThreadingHTTPServer((host, port), Handler)


def serve(out: Path, host: str, port: int) -> None:
    make_server(out, host, port).serve_forever()


def _page() -> str:
    return """<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width"><title>Listening confirmation</title>
<style>
body{font:18px/1.5 system-ui;max-width:900px;margin:2rem auto;padding:0 1rem}
button{font:inherit;padding:.55rem .8rem;margin:.2rem;cursor:pointer}
.selected,.active{outline:3px solid #2670c7;background:#e6f0ff}
.version{border-top:1px solid #aaa;padding:1rem 0}
.toolbar,.answers{display:flex;flex-wrap:wrap;gap:.3rem}
.target{font-weight:800;text-decoration:underline;text-decoration-thickness:3px}
#word{font-size:1.7rem;font-weight:800}progress{width:100%;height:1rem}
.error{color:#a00;font-weight:700}.tick{color:#17633a;font-weight:700}
.legacy-note{font-size:.8rem;padding:.2rem .35rem}
</style><main>
<header><h1 id="position">Loading</h1><span id="progress-count"></span>
<progress id="progress" max="1" value="0" aria-label="Line progress"></progress>
<span id="version-count"></span></header>
<p id="word"></p><p id="context"></p>
<p>The beep may run on until the next word starts - that is expected. Judge only: is any of the word left, and is another word damaged?</p>
<div class="toolbar" aria-label="Playback mode">
<button id="beep" aria-pressed="true">Beep</button>
<button id="silence" aria-pressed="false">Silence</button>
<button id="slow" aria-pressed="false">Slow</button></div>
<div id="players" class="toolbar"></div><div id="ratings"></div>
<div class="toolbar"><button id="skip">Skip this line</button>
<button id="previous">Previous</button><button id="unrated">Next unrated</button>
<button id="next">Next</button></div>
<p>You can stop any time.</p><p id="status" role="status"></p></main><script>
let items=[],index=0,mode='beep',slow=false,lastPlayer=null,lastButton=null;
 const $=id=>document.getElementById(id), answers=[['no','No'],['yes','Yes']],
 damageAnswers=[['no','No'],['before','The word before'],['after','The word after'],['both','Both']];
 function complete(item,label){const rating=item.ratings[label];return rating.leftover==='skip'||
 (rating.leftover==='no'||rating.leftover==='yes')&&
 ['no','before','after','both','yes'].includes(rating.damage)}
function counts(){let done=0,total=0;for(const item of items)for(const label of item.labels){
total++;if(complete(item,label))done++}return{done,total}}
async function save(item,label,leftover,damage){$('status').className='';$('status').textContent='Saving…';
try{const body=new URLSearchParams({item:item.item,label,leftover,damage});
const response=await fetch('/rate',{method:'POST',body});
if(!response.ok)throw new Error(await response.text());item.ratings[label]={leftover,damage};
$('status').textContent='Saved';render()}catch(error){$('status').className='error';
$('status').textContent='Save failed: '+error.message}}
 function addQuestion(card,item,label,field,question,choices){const heading=document.createElement('p');
 heading.textContent=question;card.append(heading);const row=document.createElement('div');
 row.className='answers';for(const [value,text] of choices){const button=document.createElement('button');
 button.textContent=text;if(item.ratings[label][field]===value)button.className='selected';
 button.onclick=()=>save(item,label,field==='leftover'?value:item.ratings[label].leftover,
 field==='damage'?value:item.ratings[label].damage);row.append(button)}card.append(row)}
function play(item,label,button){if(lastPlayer){lastPlayer.pause();lastPlayer.currentTime=0}
const file=label==='original'?'original.wav':label+(mode==='silence'?'-silent.wav':'.wav');
lastPlayer=new Audio('/audio/'+item+'/'+file);lastPlayer.playbackRate=slow?0.7:1;
lastPlayer.preservesPitch=true;lastPlayer.webkitPreservesPitch=true;lastButton=button;
document.querySelectorAll('[data-player]').forEach(node=>node.classList.remove('active'));
button.classList.add('active');lastPlayer.play().catch(error=>{$('status').className='error';
$('status').textContent='Playback failed: '+error.message})}
function render(){if(!items.length)return;const item=items[index],{done,total}=counts();
$('position').textContent=`Line ${index+1} of ${items.length}`;
$('progress').max=items.length;$('progress').value=index+1;
$('progress-count').textContent=`${index+1} of ${items.length} lines`;
$('version-count').textContent=`${done} / ${total} versions complete`;
$('word').textContent='Word being removed: '+item.target;
const context=$('context');context.replaceChildren();const marker='[TARGET]',at=item.context.indexOf(marker);
if(at<0)context.textContent=item.context;else{context.append(document.createTextNode(item.context.slice(0,at)));
const target=document.createElement('span');target.className='target';target.textContent=item.target;
context.append(target,document.createTextNode(item.context.slice(at+marker.length)))}
$('players').replaceChildren();$('ratings').replaceChildren();
for(const label of ['original',...item.labels]){const button=document.createElement('button');
button.dataset.player=label;button.textContent=label==='original'?'Original':label;
button.onclick=()=>play(item.item,label,button);$('players').append(button)}
for(const label of item.labels){const card=document.createElement('section');card.className='version';
const heading=document.createElement('h2');heading.textContent='Version '+label;
const tick=document.createElement('span');tick.className='tick';
tick.textContent=complete(item,label)?' ✓ Complete':'';heading.append(tick);card.append(heading);
const clean=document.createElement('button');clean.textContent='Clean';
clean.onclick=()=>save(item,label,'no','no');card.append(clean);
 addQuestion(card,item,label,'leftover','Can you still hear any of the word?',answers);
 addQuestion(card,item,label,'damage','Is another word damaged or missing?',damageAnswers);
 if(item.ratings[label].damage==='yes'){const note=document.createElement('button');
 note.textContent='side not recorded - click to add';note.className='legacy-note';
 note.onclick=()=>{const buttons=card.querySelectorAll('.answers')[1].querySelectorAll('button');
 buttons[1].focus()};card.append(note)}$('ratings').append(card)}
$('beep').classList.toggle('active',mode==='beep');$('silence').classList.toggle('active',mode==='silence');
$('beep').setAttribute('aria-pressed',String(mode==='beep'));
$('silence').setAttribute('aria-pressed',String(mode==='silence'));
$('slow').classList.toggle('active',slow);$('slow').setAttribute('aria-pressed',String(slow));
$('previous').disabled=index===0;$('next').disabled=index===items.length-1}
async function skipLine(){const item=items[index];for(const label of item.labels){
await save(item,label,'skip','');if($('status').className==='error')return}
if(index<items.length-1){index++;render()}}
fetch('/data').then(response=>response.json()).then(data=>{items=data;
const first=items.findIndex(item=>!item.labels.every(label=>complete(item,label)));
index=first<0?0:first;render()}).catch(error=>{$('status').className='error';
$('status').textContent='Could not load review: '+error.message});
$('beep').onclick=()=>{mode='beep';render()};$('silence').onclick=()=>{mode='silence';render()};
$('slow').onclick=()=>{slow=!slow;if(lastPlayer)lastPlayer.playbackRate=slow?0.7:1;render()};
$('previous').onclick=()=>{if(index){index--;render()}};
$('next').onclick=()=>{if(index+1<items.length){index++;render()}};
$('unrated').onclick=()=>{for(let step=1;step<=items.length;step++){
const candidate=(index+step)%items.length;
if(!items[candidate].labels.every(label=>complete(items[candidate],label))){
index=candidate;render();return}}};
$('skip').onclick=skipLine;
document.onkeydown=event=>{if(event.altKey||event.ctrlKey||event.metaKey)return;
if(event.key===' '){event.preventDefault();if(lastPlayer&&lastButton)play(
items[index].item,lastButton.dataset.player,lastButton)}
else if(/^[012]$/.test(event.key)){const label=['original','A','B'][Number(event.key)];
const button=[...document.querySelectorAll('[data-player]')].find(node=>node.dataset.player===label);
if(button){event.preventDefault();button.click()}}};
</script></html>"""


def main() -> None:
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(dest="command", required=True)
    prep = commands.add_parser("prepare")
    prep.add_argument("--root", type=Path, required=True)
    prep.add_argument("--exclude", type=Path, action="append", required=True)
    prep.add_argument("--out", type=Path, required=True)
    prep.add_argument("--seed", type=int, default=11)
    prep.add_argument("--models-root", type=Path, required=True)
    prep.add_argument("--nemo-dir", type=Path, required=True)
    summary = commands.add_parser("summarize-confirm")
    summary.add_argument("--out", type=Path, required=True)
    summary.add_argument("--sheet", type=Path)
    verify = commands.add_parser("verify")
    verify.add_argument("--out", type=Path, required=True)
    server = commands.add_parser("serve")
    server.add_argument("--out", type=Path, required=True)
    server.add_argument("--host", default="127.0.0.1")
    server.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    if args.command == "prepare":
        prepare(args)
    elif args.command == "summarize-confirm":
        print(json.dumps(summarize_confirm(args.out, args.sheet), indent=2))
    elif args.command == "verify":
        verify_dataset(args.out)
        print("dataset verification passed")
    else:
        serve(args.out, args.host, args.port)


if __name__ == "__main__":
    main()
