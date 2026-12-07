"""Local-only blind listening exercise for aligner word-cut timing."""

from __future__ import annotations

import argparse
import csv
import json
import math
import random
import shutil
import statistics
import sys
import unicodedata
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
from muteinous.infrastructure.inference.models import ModelStore
from muteinous.infrastructure.inference.nemo_ctc import NemoCtcAligner
from muteinous.infrastructure.inference.parakeet import ParakeetRecognizer
from muteinous.infrastructure.inference.wav2vec2 import Wav2Vec2Aligner
from muteinous.infrastructure.sources.fingerprints import open_stable_source
from muteinous.plugins.video_games.formats.audio.supported import AUDIO_FORMATS

BACKENDS = ("wav2vec2", "nemo_int8", "nemo_int8_endfix")
LEFTOVER = ("none", "start", "end", "both", "most", "skip")
DAMAGE = ("none", "before", "after", "both")
PROFANITY = {
    "damn",
    "damned",
    "dammit",
    "hell",
    "crap",
    "bastard",
    "ass",
    "shit",
    "fuck",
    "fucking",
    "bitch",
    "bloody",
    "piss",
    "pissed",
}
STOPWORDS = {
    "a",
    "an",
    "the",
    "and",
    "or",
    "but",
    "if",
    "then",
    "so",
    "because",
    "as",
    "at",
    "by",
    "for",
    "from",
    "in",
    "into",
    "of",
    "on",
    "onto",
    "to",
    "up",
    "with",
    "without",
    "is",
    "am",
    "are",
    "was",
    "were",
    "be",
    "been",
    "being",
    "do",
    "does",
    "did",
    "have",
    "has",
    "had",
    "i",
    "me",
    "my",
    "we",
    "us",
    "our",
    "you",
    "your",
    "he",
    "she",
    "it",
    "they",
    "them",
    "this",
    "that",
    "these",
    "those",
    "what",
    "which",
    "who",
    "when",
    "where",
    "why",
    "how",
    "not",
    "no",
    "yes",
    "can",
    "could",
    "would",
    "should",
    "will",
    "shall",
    "may",
    "might",
    "must",
}
END_BIAS_SECONDS = 0.104
HEADER = "local-only; do not publish without maintainer approval"
TIMING_ERRORS = (KeyError, TypeError, ValueError)


def normalized_letters(word: str) -> str:
    return "".join(
        char.casefold()
        for char in unicodedata.normalize("NFKC", word)
        if unicodedata.category(char).startswith("L")
    )


def eligible_targets(
    words: list[str], outputs: dict[str, list[dict[str, Any]]]
) -> tuple[list[int], list[int]]:
    """Return ordinary and profanity targets meeting both timing/span limits."""
    ordinary: list[int] = []
    profanity: list[int] = []
    for index, word in enumerate(words):
        normalized = normalized_letters(word)
        is_profanity = normalized in PROFANITY
        if not normalized or not all(
            index < len(outputs.get(name, ())) and timed(outputs[name][index])
            for name in ("wav2vec2", "nemo_int8")
        ):
            continue
        start = float(outputs["wav2vec2"][index]["start"])
        end = float(outputs["wav2vec2"][index]["end"])
        minimum = 0.15 if is_profanity else 0.25
        if end - start < minimum:
            continue
        if is_profanity:
            profanity.append(index)
        elif len(normalized) >= 4 and normalized not in STOPWORDS:
            ordinary.append(index)
    return ordinary, profanity


def choose_target(
    words: list[str], outputs: dict[str, list[dict[str, Any]]], seed: int
) -> int | None:
    ordinary, profanity = eligible_targets(words, outputs)
    choices = profanity or ordinary
    return random.Random(seed).choice(choices) if choices else None


def timed(row: dict[str, Any]) -> bool:
    try:
        start, end = float(row["start"]), float(row["end"])
        return math.isfinite(start) and math.isfinite(end) and 0 <= start < end
    except TIMING_ERRORS:
        return False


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


def beep_pcm(
    info: Any,
    pcm: bytes,
    span: tuple[float, float],
    *,
    fade_seconds: float = 0.005,
) -> bytes:
    """Replace one span with a clip-RMS-matched 1 kHz tone and short fades."""
    import numpy as np

    representation = info.representation
    width = info.width
    if representation == "u8":
        values = (np.frombuffer(pcm, dtype=np.uint8).astype(np.float64) - 128) / 128
    elif representation == "s24":
        raw = np.frombuffer(pcm, dtype=np.uint8).reshape(-1, 3).astype(np.int32)
        integers = raw[:, 0] | (raw[:, 1] << 8) | (raw[:, 2] << 16)
        integers = (integers ^ 0x800000) - 0x800000
        values = integers.astype(np.float64) / (1 << 23)
    elif representation in {"s16", "s32"}:
        bits = int(representation[1:])
        values = np.frombuffer(pcm, dtype=f"<i{width}").astype(np.float64) / (
            1 << (bits - 1)
        )
    elif representation in {"f32", "f64"}:
        float_dtype = "<f4" if representation == "f32" else "<f8"
        values = np.frombuffer(pcm, dtype=float_dtype).astype(np.float64)
    else:
        raise ValueError(f"Unsupported PCM representation: {representation}")
    if not len(values) or not np.isfinite(values).all():
        raise ValueError("Audio samples must be nonempty and finite")
    rms = float(np.sqrt(np.mean(np.square(values))))
    peak = min(0.999, rms * math.sqrt(2))
    first = max(0, math.floor(span[0] * info.rate))
    last = min(info.frames, math.ceil(span[1] * info.rate))
    if first >= last:
        raise ValueError("invalid beep span")
    frames = np.arange(first, last, dtype=np.float64)
    tone = peak * np.sin(2 * math.pi * 1000 * frames / info.rate)
    fade_frames = min(math.floor(fade_seconds * info.rate), (last - first) // 2)
    if fade_frames:
        positions = np.arange(last - first)
        envelope = np.minimum(
            1.0,
            np.minimum(
                (positions + 1) / fade_frames,
                (last - first - positions) / fade_frames,
            ),
        )
        tone *= envelope
    tone = np.repeat(tone[:, None], info.channels, axis=1).reshape(-1)
    if representation == "u8":
        encoded = np.clip(np.rint(tone * 128 + 128), 0, 255).astype(np.uint8).tobytes()
    elif representation in {"s16", "s24", "s32"}:
        bits = int(representation[1:])
        quantized = np.clip(
            np.rint(tone * (1 << (bits - 1))),
            -(1 << (bits - 1)),
            (1 << (bits - 1)) - 1,
        ).astype(np.int64)
        if representation == "s24":
            unsigned = quantized & 0xFFFFFF
            octets = np.empty((len(unsigned), 3), dtype=np.uint8)
            octets[:, 0] = unsigned & 0xFF
            octets[:, 1] = (unsigned >> 8) & 0xFF
            octets[:, 2] = (unsigned >> 16) & 0xFF
            encoded = octets.tobytes()
        else:
            encoded = quantized.astype(f"<i{width}").tobytes()
    else:
        encoded = tone.astype("<f4" if representation == "f32" else "<f8").tobytes()
    result = bytearray(pcm)
    start_byte = first * info.frame_bytes
    end_byte = last * info.frame_bytes
    result[start_byte:end_byte] = encoded
    return bytes(result)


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
    item_labels = {
        (item["item"], label): item["labels"][label]
        for item in key.get("_items", [])
        if isinstance(item.get("labels"), dict)
        for label in item["labels"]
    }
    expected_labels = (
        {label for _, label in item_labels} if item_labels else set(key) - {"_items"}
    )
    expected_rows = (
        {(item["item"], label) for item in key["_items"] for label in item["labels"]}
        if "_items" in key
        else None
    )
    seen: set[tuple[str, str]] = set()
    skip_rows: set[tuple[str, str]] = set()
    half_rated_rows = rated_rows = 0
    per_backend: dict[str, list[tuple[str, str, str]]] = {
        backend: [] for backend in BACKENDS
    }
    per_item: dict[str, dict[str, tuple[str, str]]] = {}
    for row in sheet:
        item, label = row["item"], row["version label"]
        leftover = row.get("leftover", "").strip().casefold()
        damage = row.get("damage", "").strip().casefold()
        if (item_labels and (item, label) not in item_labels) or (
            not item_labels and label not in expected_labels
        ):
            raise ValueError(f"Unknown version label {label!r} for {item}")
        identity = (item, label)
        if expected_rows is not None and identity not in expected_rows:
            raise ValueError(f"Unknown sheet row for {item} {label}")
        if identity in seen:
            raise ValueError(f"Duplicate sheet row for {item} {label}")
        seen.add(identity)
        if leftover and leftover not in LEFTOVER:
            raise ValueError(f"Unknown leftover value {leftover!r} for {item} {label}")
        if damage and damage not in DAMAGE:
            raise ValueError(f"Unknown damage value {damage!r} for {item} {label}")
        if leftover == "skip":
            if damage:
                raise ValueError(
                    f"Skipped row must have blank damage for {item} {label}"
                )
            skip_rows.add(identity)
            continue
        if bool(leftover) != bool(damage):
            half_rated_rows += 1
            continue
        if not leftover:
            continue
        rated_rows += 1
        backends = item_labels[(item, label)] if item_labels else key[label]
        for backend in backends:
            per_backend[backend].append((leftover, damage, item))
            per_item.setdefault(item, {})[backend] = (leftover, damage)

    if expected_rows is not None:
        for item in {item for item, _ in skip_rows}:
            item_rows = {pair for pair in expected_rows if pair[0] == item}
            if not item_rows.issubset(skip_rows):
                raise ValueError(f"Skip must be selected for every version of {item}")
        total_rows = len(expected_rows)
        skipped_items = len({item for item, _ in skip_rows})
    else:
        total_rows = len(seen)
        skipped_items = 0
    skipped_rows = len(skip_rows)
    severity_left = {"none": 0, "start": 1, "end": 1, "both": 2, "most": 3}
    severity_damage = {"none": 0, "before": 1, "after": 1, "both": 2}
    backend_summaries = {}
    for backend in BACKENDS:
        entries = per_backend[backend]
        leftovers = Counter(leftover for leftover, _damage, _item in entries)
        damages = Counter(damage for _leftover, damage, _item in entries)
        total = len(entries)
        clean = sum(
            leftover == "none" and damage == "none"
            for leftover, damage, _item in entries
        )
        removed = leftovers["none"]
        backend_summaries[backend] = {
            "rows_rated": total,
            "clean_count": clean,
            "clean_rate": clean / total if total else None,
            "clean_rate_wilson_95": wilson(clean, total),
            "word_fully_removed_count": removed,
            "word_fully_removed_rate": removed / total if total else None,
            "leftover_counts": {value: leftovers[value] for value in LEFTOVER[:-1]},
            "damage_counts": {value: damages[value] for value in DAMAGE},
        }
    comparisons = {}
    for index, left in enumerate(BACKENDS):
        for right in BACKENDS[index + 1 :]:
            compared = left_better = right_better = ties = 0
            for item_ratings in per_item.values():
                if left not in item_ratings or right not in item_ratings:
                    continue
                compared += 1
                a = (
                    severity_left[item_ratings[left][0]],
                    severity_damage[item_ratings[left][1]],
                )
                b = (
                    severity_left[item_ratings[right][0]],
                    severity_damage[item_ratings[right][1]],
                )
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
        "half_rated_rows": half_rated_rows,
        "skipped_items": skipped_items,
        "partial": rated_rows + skipped_rows < total_rows,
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
        required = (
            "item",
            "target_word",
            "context_words",
            "version label",
            "leftover",
            "damage",
            "note",
        )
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
                "leftover": (row.get("leftover") or "").strip().casefold(),
                "damage": (row.get("damage") or "").strip().casefold(),
                "note": (row.get("note") or "").strip(),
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


def corrected_nemo_rows(
    rows: list[dict[str, Any]], duration: float
) -> list[dict[str, Any]]:
    """Apply the listening-only 104 ms end extension, capped at the next word."""
    corrected = [dict(row) for row in rows]
    for index, row in enumerate(rows):
        if not timed(row):
            continue
        raw_end = float(row["end"])
        next_start = next(
            (
                float(candidate["start"])
                for candidate in rows[index + 1 :]
                if timed(candidate)
            ),
            duration,
        )
        corrected[index]["end"] = max(
            raw_end, min(raw_end + END_BIAS_SECONDS, next_start, duration)
        )
    return corrected


def transcript_candidate(words: tuple[str, ...]) -> bool:
    return any(
        (normalized_letters(word) in PROFANITY)
        or (
            len(normalized_letters(word)) >= 4
            and normalized_letters(word) not in STOPWORDS
        )
        for word in words
    )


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
    ordinary_clips: list[dict[str, Any]] = []
    profanity_clips: list[dict[str, Any]] = []
    transcribed = 0
    for path in paths:
        if transcribed >= 600:
            break
        try:
            samples, duration = load_wav(path)
            if duration > 30:
                continue
            words = tuple(
                recognizer.recognize(samples, lambda: False).transcript.split()
            )
        except Exception:
            continue
        transcribed += 1
        if not words or not transcript_candidate(words):
            continue
        outputs: dict[str, list[dict[str, Any]]] = {}
        for name, aligner in aligners.items():
            try:
                timings = aligner.align(samples, words, lambda: False)
                outputs[name] = [
                    {"text": word.text, "start": word.start, "end": word.end}
                    for word in timings
                ]
            except Exception:
                outputs[name] = []
        ordinary, profanity = eligible_targets(list(words), outputs)
        rng = random.Random(args.seed + transcribed)
        targets = []
        if profanity:
            targets.extend(
                rng.sample(profanity, min(args.words_per_clip, len(profanity)))
            )
        if len(targets) < args.words_per_clip and ordinary:
            remaining = [index for index in ordinary if index not in targets]
            targets.extend(
                rng.sample(
                    remaining, min(args.words_per_clip - len(targets), len(remaining))
                )
            )
        if not targets:
            continue
        clip = {
            "path": path,
            "duration": duration,
            "words": words,
            "outputs": outputs,
            "targets": targets,
            "profanity": bool(profanity and targets[0] in profanity),
        }
        (profanity_clips if clip["profanity"] else ordinary_clips).append(clip)
        if len(ordinary_clips) >= args.sample and len(profanity_clips) >= args.sample:
            break

    selected = profanity_clips[: args.sample]
    selected.extend(ordinary_clips[: max(0, args.sample - len(selected))])
    if len(selected) < args.sample:
        raise ValueError(
            f"Only {len(selected)} eligible clips found in {transcribed} transcribed clips"
        )
    out.mkdir(parents=True)
    (out / "items").mkdir()
    key: dict[str, Any] = {"schema": 2, "items": []}
    sheet_rows = []
    label_rng = random.Random(args.seed)
    version_count = profanity_count = 0
    for clip in selected:
        info, pcm = _read_pcm(clip["path"])
        duration = info.frames / info.rate
        nemo_rows = clip["outputs"]["nemo_int8"]
        spans_by_target = {}
        for index in clip["targets"]:
            spans: dict[str, tuple[float, float]] = {}
            for backend in ("wav2vec2", "nemo_int8"):
                rows = clip["outputs"][backend]
                if index >= len(rows) or not timed(rows[index]):
                    continue
                row = rows[index]
                start = max(0.0, float(row["start"]))
                end = min(duration, float(row["end"]))
                if start < end:
                    spans[backend] = (start, end)
            corrected_rows = corrected_nemo_rows(nemo_rows, duration)
            if index < len(corrected_rows) and timed(corrected_rows[index]):
                row = corrected_rows[index]
                start = max(0.0, float(row["start"]))
                end = min(duration, float(row["end"]))
                if start < end:
                    spans["nemo_int8_endfix"] = (start, end)
            if len(spans) >= 2:
                spans_by_target[index] = spans
        for index in clip["targets"]:
            spans = spans_by_target.get(index)
            if not spans:
                continue
            item_id = f"item-{len(key['items']) + 1:04d}"
            versions, item_key = blind_versions(spans, label_rng.randrange(2**32))
            folder = out / "items" / item_id
            folder.mkdir()
            shutil.copyfile(clip["path"], folder / "original.wav")
            for label, span in versions.items():
                _write_pcm(folder / f"{label}.wav", beep_pcm(info, pcm, span), info)
                _write_pcm(
                    folder / f"{label}-silent.wav",
                    mute_pcm(info, pcm, [span]),
                    info,
                )
            item_labels = list(versions)
            version_count += len(item_labels)
            profanity_count += normalized_letters(clip["words"][index]) in PROFANITY
            preceding = clip["words"][max(0, index - 3) : index]
            following = clip["words"][index + 1 : index + 4]
            context = " ".join((*preceding, "[TARGET]", *following))
            for label in item_labels:
                sheet_rows.append(
                    {
                        "item": item_id,
                        "target_word": clip["words"][index],
                        "context_words": context,
                        "version label": label,
                        "leftover": "",
                        "damage": "",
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
                "leftover",
                "damage",
                "note",
            ),
        )
        writer.writeheader()
        writer.writerows(sheet_rows)
    (out / "key.json").write_text(json.dumps(key, indent=2) + "\n", encoding="utf-8")
    (out / "README.txt").write_text(
        "Listen to the original and each labelled version. "
        "The beep marks what was removed; use Beep or Silence playback. "
        "Record leftover as none/start/end/most and damage as none/before/after/both. "
        "Use skip on every version of a line when it cannot be judged. "
        "The trial nemo_int8_endfix extends the raw NeMo end by at most 0.104 s, "
        "capped at the next timed NeMo word or clip end. The 0.104 s value is the "
        "median end-bias magnitude on synthetic ground truth; it is a research "
        "trial, not an adopted policy. Keep key.json private.\n",
        encoding="utf-8",
    )
    print(
        f"items={len(key['items'])} versions={version_count} "
        f"profanity_items={profanity_count} transcribed_clips={transcribed}"
    )


def summarize(out: Path, sheet_path: Path | None = None) -> None:
    key = json.loads((out / "key.json").read_text(encoding="utf-8"))
    sheet = read_sheet(sheet_path or out / "sheet.csv")
    payload_key = {
        (item["item"], label): backends
        for item in key["items"]
        for label, backends in item["labels"].items()
    }
    payload_key["_items"] = [
        {"item": item["item"], "labels": item["labels"]} for item in key["items"]
    ]
    summary = summarize_rows(sheet, payload_key)
    if (
        summary["rows_rated"] == 0
        and summary["half_rated_rows"] == 0
        and summary["skipped_items"] == 0
    ):
        print("No complete ratings yet; fill both rating fields to generate a summary.")
        return
    encoded = json.dumps(summary, indent=2, ensure_ascii=True) + "\n"
    markdown = [
        HEADER,
        "",
        f"Rows rated: {summary['rows_rated']} of {summary['total_rows']}; "
        f"half-rated rows: {summary['half_rated_rows']}; "
        f"skipped items: {summary['skipped_items']}."
        + (
            " Partial summary; unrated rows are excluded." if summary["partial"] else ""
        ),
        "",
        "| Backend | Rows rated | Clean | Clean rate | Wilson 95% | Fully removed | "
        "Leftover none/start/end/both/most | Damage none/before/after/both |",
        "|---|---:|---:|---:|---|---:|---|---|",
    ]
    for backend, result in summary["backends"].items():
        interval = result["clean_rate_wilson_95"]
        ci = "n/a" if interval is None else f"{interval[0]:.3f}-{interval[1]:.3f}"
        clean_rate = (
            "n/a" if result["clean_rate"] is None else f"{result['clean_rate']:.3f}"
        )
        fully_removed = (
            "n/a"
            if result["word_fully_removed_rate"] is None
            else f"{result['word_fully_removed_rate']:.3f}"
        )
        leftover_counts = "/".join(
            str(result["leftover_counts"][value]) for value in LEFTOVER[:-1]
        )
        damage_counts = "/".join(
            str(result["damage_counts"][value]) for value in DAMAGE
        )
        markdown.append(
            f"| {backend} | {result['rows_rated']} | {result['clean_count']} | "
            f"{clean_rate} | {ci} | {fully_removed} | {leftover_counts} | "
            f"{damage_counts} |"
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


MARK_MARGIN_GRID_MS = (0, 50, 100, 150, 200, 250, 300)
MARK_TOLERANCE_SECONDS = 0.010


def _nearest_rank(values: list[float], fraction: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    rank = max(1, math.ceil(fraction * len(ordered)))
    return ordered[rank - 1]


def _mark_stats(values: list[float]) -> dict[str, float | None]:
    return {
        "median": round(statistics.median(values), 6) if values else None,
        "p90": round(_nearest_rank(values, 0.90), 6) if values else None,
        "max": round(max(values), 6) if values else None,
    }


def summarize_mark_data(
    key: dict[str, Any],
    marks: dict[str, Any],
    durations: dict[str, float],
) -> dict[str, Any]:
    """Aggregate human marks against private key spans without exposing item data."""
    items = key.get("items")
    if not isinstance(items, list):
        raise ValueError("key.json must contain an items list")
    item_by_id = {
        item.get("item"): item
        for item in items
        if isinstance(item, dict) and isinstance(item.get("item"), str)
    }
    if len(item_by_id) != len(items):
        raise ValueError("key.json contains invalid or duplicate item ids")
    if not isinstance(marks, dict):
        raise ValueError("marks.json must be an object keyed by item id")
    unknown = set(marks) - set(item_by_id)
    if unknown:
        raise ValueError("marks.json contains an unknown item id")

    marked: list[tuple[str, float, float, dict[str, Any]]] = []
    skipped = 0
    for item_id, entry in marks.items():
        if not isinstance(entry, dict):
            raise ValueError(f"Invalid mark for {item_id}")
        if entry.get("skip") is True:
            if set(entry) != {"skip"}:
                raise ValueError(
                    f"Skipped mark contains unexpected fields for {item_id}"
                )
            skipped += 1
            continue
        start, end = entry.get("start"), entry.get("end")
        if (
            isinstance(start, bool)
            or isinstance(end, bool)
            or not isinstance(start, (int, float))
            or not isinstance(end, (int, float))
        ):
            raise ValueError(f"Invalid mark times for {item_id}")
        start, end = float(start), float(end)
        duration = durations.get(item_id)
        if (
            duration is None
            or not math.isfinite(duration)
            or not math.isfinite(start)
            or not math.isfinite(end)
            or not 0 <= start < end <= duration
        ):
            raise ValueError(f"Mark is outside clip bounds for {item_id}")
        marked.append((item_id, start, end, item_by_id[item_id]))

    backend_rows: dict[str, list[dict[str, float]]] = {name: [] for name in BACKENDS}
    for item_id, human_start, human_end, item in marked:
        spans = item.get("spans")
        if not isinstance(spans, dict):
            raise ValueError(f"Invalid backend spans for {item_id}")
        duration = durations[item_id]
        for backend in BACKENDS:
            if backend not in spans:
                continue
            span = spans[backend]
            if (
                not isinstance(span, list)
                or len(span) != 2
                or any(
                    isinstance(value, bool) or not isinstance(value, (int, float))
                    for value in span
                )
            ):
                raise ValueError(f"Invalid {backend} span for {item_id}")
            aligner_start, aligner_end = map(float, span)
            if (
                not math.isfinite(aligner_start)
                or not math.isfinite(aligner_end)
                or not 0 <= aligner_start < aligner_end <= duration
            ):
                raise ValueError(f"{backend} span is outside clip bounds for {item_id}")
            backend_rows[backend].append(
                {
                    "human_start": human_start,
                    "human_end": human_end,
                    "aligner_start": aligner_start,
                    "aligner_end": aligner_end,
                    "duration": duration,
                    "needed_before_ms": max(0.0, aligner_start - human_start) * 1000,
                    "needed_after_ms": max(0.0, human_end - aligner_end) * 1000,
                    "signed_start_difference_ms": (aligner_start - human_start) * 1000,
                    "signed_end_difference_ms": (aligner_end - human_end) * 1000,
                }
            )

    backend_summaries: dict[str, Any] = {}
    for backend, rows in backend_rows.items():
        before_values = [row["needed_before_ms"] for row in rows]
        after_values = [row["needed_after_ms"] for row in rows]
        start_differences = [row["signed_start_difference_ms"] for row in rows]
        end_differences = [row["signed_end_difference_ms"] for row in rows]
        grid: list[dict[str, Any]] = []
        for before_ms in MARK_MARGIN_GRID_MS:
            for after_ms in MARK_MARGIN_GRID_MS:
                fully_covered = 0
                for row in rows:
                    expanded_start = max(0.0, row["aligner_start"] - before_ms / 1000)
                    expanded_end = min(
                        row["duration"], row["aligner_end"] + after_ms / 1000
                    )
                    if (
                        expanded_start <= row["human_start"] + MARK_TOLERANCE_SECONDS
                        and expanded_end >= row["human_end"] - MARK_TOLERANCE_SECONDS
                    ):
                        fully_covered += 1
                share = fully_covered / len(rows) if rows else None
                grid.append(
                    {
                        "before_ms": before_ms,
                        "after_ms": after_ms,
                        "fully_covered_count": fully_covered,
                        "share": share,
                    }
                )

        thresholds: dict[str, Any] = {}
        for threshold in (0.90, 0.95):
            qualifying = [
                point
                for point in grid
                if point["share"] is not None and point["share"] >= threshold
            ]
            if not qualifying:
                thresholds[f"{int(threshold * 100)}_percent"] = "none in grid"
                continue
            chosen = min(
                qualifying,
                key=lambda point: (
                    point["before_ms"] + point["after_ms"],
                    point["before_ms"],
                    point["after_ms"],
                ),
            )
            before_seconds = chosen["before_ms"] / 1000
            after_seconds = chosen["after_ms"] / 1000
            extras = []
            for row in rows:
                expanded_start = max(0.0, row["aligner_start"] - before_seconds)
                expanded_end = min(row["duration"], row["aligner_end"] + after_seconds)
                expanded_length = max(0.0, expanded_end - expanded_start)
                overlap = max(
                    0.0,
                    min(expanded_end, row["human_end"])
                    - max(expanded_start, row["human_start"]),
                )
                extras.append(max(0.0, expanded_length - overlap) * 1000)
            thresholds[f"{int(threshold * 100)}_percent"] = {
                "before_ms": chosen["before_ms"],
                "after_ms": chosen["after_ms"],
                "fully_covered_count": chosen["fully_covered_count"],
                "share": chosen["share"],
                "median_extra_audio_removed_outside_human_span_ms": (
                    round(statistics.median(extras), 6) if extras else None
                ),
            }

        backend_summaries[backend] = {
            "lines": len(rows),
            "needed_before_ms": _mark_stats(before_values),
            "needed_after_ms": _mark_stats(after_values),
            "signed_start_difference_ms_median": (
                round(statistics.median(start_differences), 6)
                if start_differences
                else None
            ),
            "signed_end_difference_ms_median": (
                round(statistics.median(end_differences), 6)
                if end_differences
                else None
            ),
            "coverage_grid": grid,
            "minimum_margin_pairs": thresholds,
        }

    marked_count = len(marked)
    total_items = len(items)
    return {
        "publication": HEADER,
        "marked_lines": marked_count,
        "skipped_lines": skipped,
        "total_lines": total_items,
        "partial": marked_count + skipped < total_items,
        "fully_covered_tolerance_ms": MARK_TOLERANCE_SECONDS * 1000,
        "signed_difference_convention": "aligner boundary minus human boundary",
        "percentile_method": "nearest rank",
        "margin_grid_ms": list(MARK_MARGIN_GRID_MS),
        "backends": backend_summaries,
    }


def summarize_marks(out: Path, marks_path: Path | None = None) -> None:
    key = json.loads((out / "key.json").read_text(encoding="utf-8"))
    source = marks_path or out / "marks.json"
    marks = json.loads(source.read_text(encoding="utf-8")) if source.exists() else {}
    durations: dict[str, float] = {}
    for item in key.get("items", []):
        item_id = item.get("item")
        if not isinstance(item_id, str):
            raise ValueError("key.json contains an invalid item id")
        wav_path = out / "items" / item_id / "original.wav"
        with wave.open(str(wav_path), "rb") as audio:
            if audio.getframerate() <= 0:
                raise ValueError(f"Invalid clip sample rate for {item_id}")
            durations[item_id] = audio.getnframes() / audio.getframerate()
    summary = summarize_mark_data(key, marks, durations)
    encoded = json.dumps(summary, indent=2, ensure_ascii=True) + "\n"
    markdown = [
        HEADER,
        "",
        (
            f"Marked lines: {summary['marked_lines']} of {summary['total_lines']}; "
            f"skipped: {summary['skipped_lines']}."
            + (" Partial summary." if summary["partial"] else "")
        ),
        (
            "Fully covered allows a 10 ms boundary tolerance; signed differences "
            "are aligner minus human. Percentiles use nearest rank."
        ),
        "",
    ]
    for backend, result in summary["backends"].items():
        markdown.extend(
            [
                f"## {backend} ({result['lines']} marked lines)",
                "",
                "| Measure | Median ms | P90 ms | Max ms |",
                "|---|---:|---:|---:|",
                "| Needed before | "
                f"{result['needed_before_ms']['median']} | "
                f"{result['needed_before_ms']['p90']} | "
                f"{result['needed_before_ms']['max']} |",
                "| Needed after | "
                f"{result['needed_after_ms']['median']} | "
                f"{result['needed_after_ms']['p90']} | "
                f"{result['needed_after_ms']['max']} |",
                "",
                "Signed median start difference: "
                f"{result['signed_start_difference_ms_median']} ms; "
                "end difference: "
                f"{result['signed_end_difference_ms_median']} ms.",
                "",
                "| Before ms | After ms | Fully covered | Share |",
                "|---:|---:|---:|---:|",
            ]
        )
        for point in result["coverage_grid"]:
            share = "n/a" if point["share"] is None else f"{point['share']:.3f}"
            markdown.append(
                f"| {point['before_ms']} | {point['after_ms']} | "
                f"{point['fully_covered_count']} | {share} |"
            )
        markdown.extend(
            [
                "",
                "| Target coverage | Minimum pair (before, after) ms | "
                "Words covered | Median extra outside human span ms |",
                "|---|---:|---:|---:|",
            ]
        )
        for target, choice in result["minimum_margin_pairs"].items():
            if choice == "none in grid":
                markdown.append(f"| {target} | none in grid | — | — |")
            else:
                markdown.append(
                    f"| {target} | ({choice['before_ms']}, {choice['after_ms']}) | "
                    f"{choice['fully_covered_count']} ({choice['share']:.3f}) | "
                    f"{choice['median_extra_audio_removed_outside_human_span_ms']} |"
                )
        markdown.append("")
    if summary["marked_lines"] == 0:
        markdown.insert(
            3,
            "No human-marked lines yet; mark or skip lines before interpreting coverage.",
        )
    markdown_text = "\n".join(markdown)
    if not privacy_check(encoded) or not privacy_check(markdown_text):
        raise ValueError("Summary contains a path")
    (out / "summary-marks.json").write_text(encoded, encoding="utf-8")
    (out / "summary-marks.md").write_text(markdown_text, encoding="utf-8")
    if summary["marked_lines"] == 0:
        print(
            "No marked lines yet; summary-marks.json and summary-marks.md "
            "contain zero-mark aggregates."
        )
    else:
        print(encoded, end="")


def main() -> None:
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(dest="command", required=True)
    prep = commands.add_parser("prepare")
    prep.add_argument("--root", type=Path, required=True)
    prep.add_argument("--sample", type=int, default=30)
    prep.add_argument("--seed", type=int, default=1)
    prep.add_argument("--words-per-clip", type=int, default=1)
    prep.add_argument("--out", type=Path, required=True)
    prep.add_argument("--models-root", type=Path, required=True)
    prep.add_argument("--nemo-dir", type=Path, required=True)
    summary = commands.add_parser("summarize")
    summary.add_argument("--out", type=Path, required=True)
    summary.add_argument("--sheet", type=Path)
    marks_summary = commands.add_parser("summarize-marks")
    marks_summary.add_argument("--out", type=Path, required=True)
    marks_summary.add_argument("--marks", type=Path)
    args = parser.parse_args()
    if args.command == "prepare":
        if args.sample < 1 or args.words_per_clip < 1:
            parser.error("--sample and --words-per-clip must be positive")
        prepare(args)
    elif args.command == "summarize":
        summarize(args.out, args.sheet)
    else:
        summarize_marks(args.out, args.marks)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError) as error:
        print(f"error: {error}", file=sys.stderr)
        raise SystemExit(1) from error
