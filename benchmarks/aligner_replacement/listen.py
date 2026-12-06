"""Local-only blind listening exercise for aligner word-cut timing."""

from __future__ import annotations

import argparse
import csv
import json
import math
import random
import shutil
import sys
import wave
from collections import Counter
from pathlib import Path
from typing import Any

from evaluate import backend_views, load_wav, privacy_check

from muteinous.core.audio.pcm import censor_blocks
from muteinous.infrastructure.inference.manifest import (
    PARAKEET_TDT_0_6B_V2_INT8,
    WAV2VEC2_BASE_960H_ONNX,
)
from muteinous.infrastructure.inference.mfa import MfaAligner
from muteinous.infrastructure.inference.models import ModelStore
from muteinous.infrastructure.inference.nemo_ctc import NemoCtcAligner
from muteinous.infrastructure.inference.parakeet import ParakeetRecognizer
from muteinous.infrastructure.inference.wav2vec2 import Wav2Vec2Aligner
from muteinous.infrastructure.sources.fingerprints import open_stable_source
from muteinous.plugins.video_games.formats.audio.supported import AUDIO_FORMATS

BACKENDS = ("wav2vec2", "nemo_int8", "mfa")
RATINGS = ("good", "early", "late", "clipped", "too wide", "missed")
ORDER = {
    "good": 0,
    "early": 1,
    "late": 1,
    "clipped": 2,
    "too wide": 2,
    "missed": 3,
}
HEADER = "local-only; do not publish without maintainer approval"


def select_clips(
    rows: list[dict[str, Any]], count: int, seed: int
) -> list[dict[str, Any]]:
    """Seeded sample among recognized clips satisfying the listening limits."""
    eligible = [row for row in rows if len(row["words"]) >= 3 and row["duration"] <= 25]
    return random.Random(seed).sample(eligible, min(count, len(eligible)))


def choose_targets(
    words: list[str],
    outputs: dict[str, list[dict[str, Any]]],
    count: int,
    seed: int,
) -> list[int]:
    eligible = [
        i
        for i in range(len(words))
        if all(
            i < len(outputs[name]) and timed(outputs[name][i])
            for name in ("wav2vec2", "nemo_int8")
        )
    ]
    selected = random.Random(seed).sample(eligible, min(count, len(eligible)))
    return sorted(selected)


def timed(row: dict[str, Any]) -> bool:
    return row.get("start") is not None and row.get("end") is not None


def mute_pcm(
    info: Any, pcm: bytes, spans: list[tuple[float, float]], fade_seconds: float = 0.005
) -> bytes:
    """Mute ranges with 5 ms edge fades, preserving frame count and untouched bytes."""
    block_size = info.frame_bytes * 4096
    blocks = (pcm[i : i + block_size] for i in range(0, len(pcm), block_size))
    if any(not 0 <= start < end for start, end in spans):
        raise ValueError("invalid mute span")
    ramp = min((fade_seconds, *((end - start) / 2 for start, end in spans)))
    edits = [(start + ramp, end - ramp) for start, end in spans]
    # The censor primitive fades in its before/after margins. Place those margins
    # inside the requested span, leaving all audio outside it byte-identical.
    return b"".join(
        censor_blocks(
            info,
            blocks,
            edits,
            before=ramp,
            after=ramp,
            fade=ramp,
        )
    )


def blind_versions(
    spans: dict[str, tuple[float, float]], seed: int
) -> tuple[dict[str, tuple[float, float]], dict[str, list[str]]]:
    """Merge spans equal within 1 ms and randomly label each unique version."""
    groups: list[tuple[tuple[float, float], list[str]]] = []
    for backend in BACKENDS:
        span = spans.get(backend)
        if span is None:
            continue
        group = next(
            (
                group
                for group in groups
                if abs(group[0][0] - span[0]) <= 0.001
                and abs(group[0][1] - span[1]) <= 0.001
            ),
            None,
        )
        if group is None:
            groups.append((span, [backend]))
        else:
            group[1].append(backend)
    labels = list("ABC")[: len(groups)]
    random.Random(seed).shuffle(labels)
    files: dict[str, tuple[float, float]] = {}
    key: dict[str, list[str]] = {}
    for (span, backends), label in zip(groups, labels, strict=True):
        files[label] = span
        key[label] = backends
    return files, key


def wilson(successes: int, total: int) -> tuple[float, float] | None:
    if total == 0:
        return None
    z = 1.959963984540054
    p = successes / total
    denominator = 1 + z * z / total
    center = (p + z * z / (2 * total)) / denominator
    margin = (
        z * math.sqrt(p * (1 - p) / total + z * z / (4 * total * total)) / denominator
    )
    return max(0.0, center - margin), min(1.0, center + margin)


def summarize_rows(sheet: list[dict[str, str]], key: dict[str, Any]) -> dict[str, Any]:
    expected = set(key) - {"_items"}
    expected_rows = (
        {(item["item"], label) for item in key["_items"] for label in item["labels"]}
        if "_items" in key
        else None
    )
    seen: set[tuple[str, str]] = set()
    ratings: dict[str, Counter[str]] = {backend: Counter() for backend in BACKENDS}
    per_item: dict[str, dict[str, str]] = {}
    rated_rows = 0
    for row in sheet:
        item = row["item"]
        label = row["version label"]
        rating = row["rating"].strip()
        if label not in expected:
            raise ValueError(f"Unknown version label {label!r} for {item}")
        identity = (item, label)
        if expected_rows is not None and identity not in expected_rows:
            raise ValueError(f"Unknown sheet row for {item} {label}")
        if identity in seen:
            raise ValueError(f"Duplicate sheet row for {item} {label}")
        seen.add(identity)
        if not rating:
            continue
        if rating not in RATINGS:
            raise ValueError(f"Unknown rating {rating!r} for {item} {label}")
        rated_rows += 1
        for backend in key[label]:
            ratings[backend][rating] += 1
            per_item.setdefault(item, {})[backend] = rating
    total_rows = len(expected_rows) if expected_rows is not None else len(seen)
    backend_summaries = {}
    for backend in BACKENDS:
        counts = {rating: ratings[backend].get(rating, 0) for rating in RATINGS}
        total = sum(counts.values())
        backend_summaries[backend] = {
            "items_rated": total,
            "ratings": counts,
            "percentages": {
                rating: (100 * count / total if total else None)
                for rating, count in counts.items()
            },
            "good_rate": counts["good"] / total if total else None,
            "good_rate_wilson_95": wilson(counts["good"], total),
        }
    comparisons = {}
    for i, left in enumerate(BACKENDS):
        for right in BACKENDS[i + 1 :]:
            compared = left_better = right_better = ties = 0
            for item_ratings in per_item.values():
                if left not in item_ratings or right not in item_ratings:
                    continue
                compared += 1
                a, b = ORDER[item_ratings[left]], ORDER[item_ratings[right]]
                if a < b:
                    left_better += 1
                elif b < a:
                    right_better += 1
                else:
                    ties += 1
            comparisons[f"{left}_vs_{right}"] = {
                "items_compared": compared,
                f"{left}_better": left_better,
                f"{right}_better": right_better,
                "ties": ties,
            }
    return {
        "publication": HEADER,
        "rows_rated": rated_rows,
        "total_rows": total_rows,
        "partial": rated_rows < total_rows,
        "backends": backend_summaries,
        "paired_comparisons": comparisons,
    }


def read_sheet(path: Path) -> list[dict[str, str]]:
    """Read comma- or semicolon-delimited rating sheets, including Excel BOMs."""
    with path.open(newline="", encoding="utf-8-sig") as stream:
        header = stream.readline()
        try:
            delimiter = csv.Sniffer().sniff(header, delimiters=",;").delimiter
        except csv.Error:
            delimiter = ","
        stream.seek(0)
        reader = csv.DictReader(stream, delimiter=delimiter)
        fields = [field.strip() for field in (reader.fieldnames or [])]
        required = ("item", "version label", "rating")
        missing = [field for field in required if field not in fields]
        if missing:
            raise ValueError(
                "Sheet is missing required column(s): " + ", ".join(missing)
            )
        if len(fields) != len(set(fields)):
            raise ValueError("Sheet contains duplicate column names")
        reader.fieldnames = fields
        return [
            {
                **row,
                "rating": (row.get("rating") or "").strip().casefold(),
            }
            for row in reader
        ]


def _read_pcm(path: Path) -> tuple[Any, bytes]:
    fmt = next(
        (
            item
            for item in AUDIO_FORMATS
            if path.suffix.casefold() == ".wav" and "wav" in item.id.casefold()
        ),
        None,
    )
    if fmt is None:
        raise ValueError("Production WAV decoder was not found")
    with open_stable_source(path) as (stream, size):
        reader = fmt.open(
            stream, size, observe=lambda _data: None, cancelled=lambda: False
        )
        pcm = b"".join(reader.blocks())
        return reader.info, pcm


def _write_pcm(path: Path, pcm: bytes, info: Any) -> None:
    # The standard writer keeps original rate, channel count and integer PCM width.
    with wave.open(str(path), "wb") as target:
        target.setnchannels(info.channels)
        target.setsampwidth(info.width)
        target.setframerate(info.rate)
        target.writeframes(pcm)


def prepare(args: argparse.Namespace) -> None:
    root, out = args.root.resolve(), args.out.resolve()
    repo = Path(__file__).resolve().parents[2]
    if out == repo or repo in out.parents or out == root or root in out.parents:
        raise ValueError("--out must be outside the repository and --root")
    if out.exists():
        raise ValueError("--out already exists")
    paths = sorted(root.rglob("*.wav"))
    if not paths:
        raise ValueError("WAV root contains no WAV clips")
    store = ModelStore(args.models_root)
    views = backend_views(args.nemo_dir, args.mfa_dir)
    aligners = {
        "wav2vec2": Wav2Vec2Aligner(
            store.resolve_active(WAV2VEC2_BASE_960H_ONNX), threads=4
        ),
        "nemo_int8": NemoCtcAligner(views["nemo-int8"], threads=4),
        "mfa": MfaAligner(views["mfa"]),
    }
    recognizer = ParakeetRecognizer(
        store.resolve_active(PARAKEET_TDT_0_6B_V2_INT8), threads=4
    )
    eligible = []
    for path in paths:
        samples, duration = load_wav(path)
        if duration > 25:
            continue
        try:
            words = tuple(
                recognizer.recognize(samples, lambda: False).transcript.split()
            )
        except Exception:
            continue
        if len(words) >= 3:
            eligible.append({"path": path, "duration": duration, "words": words})
    selected = select_clips(eligible, args.sample, args.seed)
    if not selected:
        raise ValueError("No eligible clips with at least three Parakeet words")
    for clip in selected:
        clip["samples"], clip["duration"] = load_wav(clip["path"])
        clip["info"], clip["pcm"] = _read_pcm(clip["path"])
        clip["original_duration"] = clip["info"].frames / clip["info"].rate
    out.mkdir(parents=True)
    (out / "items").mkdir()
    key: dict[str, Any] = {"schema": 1, "items": []}
    sheet_rows = []
    rng = random.Random(args.seed)
    no_mfa = version_count = 0
    for ordinal, clip in enumerate(selected, 1):
        outputs = {}
        for backend, aligner in aligners.items():
            try:
                timings = aligner.align(clip["samples"], clip["words"], lambda: False)
                outputs[backend] = [
                    {"text": word.text, "start": word.start, "end": word.end}
                    for word in timings
                ]
            except Exception:
                outputs[backend] = []
        indices = choose_targets(
            list(clip["words"]),
            outputs,
            args.words_per_clip,
            args.seed + ordinal,
        )
        for index in indices:
            item_id = f"item-{len(key['items']) + 1:04d}"
            spans = {}
            for backend in BACKENDS:
                if index >= len(outputs[backend]) or not timed(outputs[backend][index]):
                    continue
                start = max(0.0, float(outputs[backend][index]["start"]))
                end = min(
                    clip["original_duration"],
                    float(outputs[backend][index]["end"]),
                )
                if start < end:
                    spans[backend] = (start, end)
            versions, item_key = blind_versions(spans, rng.randrange(2**32))
            folder = out / "items" / item_id
            folder.mkdir()
            shutil.copyfile(clip["path"], folder / "original.wav")
            for label, span in versions.items():
                _write_pcm(
                    folder / f"{label}.wav",
                    mute_pcm(clip["info"], clip["pcm"], [span]),
                    clip["info"],
                )
            item_labels = list(versions)
            version_count += len(item_labels)
            if "mfa" not in spans:
                no_mfa += 1
            preceding = clip["words"][max(0, index - 2) : index]
            following = clip["words"][index + 1 : index + 3]
            context = " ".join((*preceding, "[TARGET]", *following))
            for label in item_labels:
                sheet_rows.append(
                    {
                        "item": item_id,
                        "target_word": clip["words"][index],
                        "context_words": context,
                        "version label": label,
                        "MFA timing": (
                            "available" if "mfa" in spans else "MFA: no timing"
                        ),
                        "rating": "",
                        "note": "",
                    }
                )
            key["items"].append(
                {
                    "item": item_id,
                    "source": clip["path"].name,
                    "target_index": index,
                    "target_word": clip["words"][index],
                    "spans": {backend: list(span) for backend, span in spans.items()},
                    "labels": item_key,
                    "label_names": item_labels,
                }
            )
    with (out / "sheet.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(
            stream,
            fieldnames=(
                "item",
                "target_word",
                "context_words",
                "version label",
                "MFA timing",
                "rating",
                "note",
            ),
        )
        writer.writeheader()
        writer.writerows(sheet_rows)
    (out / "key.json").write_text(json.dumps(key, indent=2) + "\n", encoding="utf-8")
    (out / "README.txt").write_text(
        "Listen to original first, then each labelled version. "
        "Fill the rating column with one of: "
        + ", ".join(repr(value) for value in RATINGS)
        + ". Ratings: good (the word is gone and nothing else is cut), "
        "early (cut starts too soon: part of the previous sound is gone/word "
        "still partly audible at start), late, clipped (part of the target "
        "word is still audible), too wide (neighbouring words damaged), "
        "missed (word clearly still there). Save the CSV when complete. "
        "Each muted span uses a short 5 ms fade in/out. "
        "You can stop at any time; leave the remaining ratings blank. "
        "Rate items in order.\n",
        encoding="utf-8",
    )
    print(
        f"items={len(key['items'])} versions={version_count} "
        f"items_without_mfa_timing={no_mfa}"
    )


def summarize(out: Path, sheet_path: Path | None = None) -> None:
    key = json.loads((out / "key.json").read_text(encoding="utf-8"))
    sheet = read_sheet(sheet_path or out / "sheet.csv")
    payload_key = {
        label: backends
        for item in key["items"]
        for label, backends in item["labels"].items()
    }
    payload_key["_items"] = [
        {"item": item["item"], "labels": item["label_names"]} for item in key["items"]
    ]
    summary = summarize_rows(sheet, payload_key)
    if summary["rows_rated"] == 0:
        print("No ratings yet; fill in ratings to generate a summary.")
        return
    encoded = json.dumps(summary, indent=2, ensure_ascii=True) + "\n"
    markdown = [
        HEADER,
        "",
        (
            f"Rows rated: {summary['rows_rated']} of {summary['total_rows']}."
            + (
                " Partial summary; unrated rows are excluded."
                if summary["partial"]
                else ""
            )
        ),
        "",
        "| Backend | Items rated | Good | Early | Late | Clipped | Too wide | "
        "Missed | Good rate | Wilson 95% |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---|",
    ]
    for backend, result in summary["backends"].items():
        counts = result["ratings"]
        percentages = result["percentages"]
        interval = result["good_rate_wilson_95"]
        ci = "n/a" if interval is None else f"{interval[0]:.3f}-{interval[1]:.3f}"
        detail = " | ".join(
            (
                f"{counts[value]} ({percentages[value]:.1f}%)"
                if percentages[value] is not None
                else f"{counts[value]} (n/a)"
            )
            for value in RATINGS
        )
        markdown.append(
            f"| {backend} | {result['items_rated']} | {detail} | "
            f"{result['good_rate']} | {ci} |"
        )
    markdown += [
        "",
        "Paired comparisons:",
        "",
        "```json",
        json.dumps(summary["paired_comparisons"], indent=2),
        "```",
        "",
    ]
    if not privacy_check(encoded) or not privacy_check("\n".join(markdown)):
        raise ValueError("Summary contains a path")
    (out / "summary.json").write_text(encoded, encoding="utf-8")
    (out / "summary.md").write_text("\n".join(markdown), encoding="utf-8")
    print(encoded, end="")


def main() -> None:
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(dest="command", required=True)
    prep = commands.add_parser("prepare")
    prep.add_argument("--root", type=Path, required=True)
    prep.add_argument("--sample", type=int, default=40)
    prep.add_argument("--seed", type=int, default=1)
    prep.add_argument("--words-per-clip", type=int, default=2)
    prep.add_argument("--out", type=Path, required=True)
    prep.add_argument("--models-root", type=Path, required=True)
    prep.add_argument("--mfa-dir", type=Path, required=True)
    prep.add_argument("--nemo-dir", type=Path, required=True)
    summary = commands.add_parser("summarize")
    summary.add_argument("--out", type=Path, required=True)
    summary.add_argument("--sheet", type=Path)
    args = parser.parse_args()
    if args.command == "prepare":
        if args.sample < 1 or args.words_per_clip < 1:
            parser.error("--sample and --words-per-clip must be positive")
        prepare(args)
    else:
        summarize(args.out, args.sheet)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError) as error:
        print(f"error: {error}", file=sys.stderr)
        raise SystemExit(1) from error
