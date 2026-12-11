"""Prepare private listening cuts and emit privacy-preserving aggregates."""

from __future__ import annotations

import argparse
import io
import json
import math
import os
import random
import re
import secrets
import sys
import tempfile
import wave
from collections import Counter
from pathlib import Path
from typing import Any

from schema import load_annotation, load_manifest, validate_mark
from score import FILLERS, _percentile, tokens

_REPO_ROOT = Path(__file__).resolve().parents[2]
_RESIDUE = ("none", "start", "end", "both", "most")
_DAMAGE = ("no", "before", "after", "both")
_WIDTHS = {1, 2, 3, 4}
_ID = re.compile(r"i\d{4,}\Z")


def _inside(path: Path, root: Path) -> bool:
    try:
        path.resolve().relative_to(root.resolve())
        return True
    except ValueError:
        return False


def _json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (
        OSError,
        UnicodeError,
        json.JSONDecodeError,
        RecursionError,
        OverflowError,
    ) as error:
        raise ValueError("invalid JSON input") from error


def _atomic_json(path: Path, value: Any) -> None:
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(
            "w", encoding="utf-8", dir=path.parent, suffix=".tmp", delete=False
        ) as output:
            temporary = output.name
            json.dump(value, output, ensure_ascii=False, allow_nan=False, indent=2)
            output.write("\n")
        os.replace(temporary, path)
    finally:
        if temporary and os.path.exists(temporary):
            os.unlink(temporary)


def _pcm_data(data: bytes) -> tuple[bytes, int, int, int, int]:
    with wave.open(io.BytesIO(data), "rb") as source:
        channels, rate, width, frames = (
            source.getnchannels(),
            source.getframerate(),
            source.getsampwidth(),
            source.getnframes(),
        )
        if rate <= 0:
            raise ValueError("invalid WAV frame rate")
        if source.getcomptype() != "NONE" or width not in _WIDTHS:
            raise ValueError("unsupported WAV format")
        data = source.readframes(frames)
        if len(data) != frames * channels * width:
            raise ValueError("truncated WAV")
    return data, channels, rate, width, frames


def _pcm(path: Path) -> tuple[bytes, int, int, int, int]:
    return _pcm_data(path.read_bytes())


def _decode(sample: bytes, width: int) -> int:
    if width == 1:
        return sample[0] - 128
    if width == 3:
        value = int.from_bytes(sample, "little", signed=False)
        return value - (1 << 24) if value & (1 << 23) else value
    return int.from_bytes(sample, "little", signed=True)


def _encode(value: int, width: int) -> bytes:
    if width == 1:
        return bytes((max(-128, min(127, value)) + 128,))
    return max(
        -(1 << (width * 8 - 1)), min((1 << (width * 8 - 1)) - 1, value)
    ).to_bytes(width, "little", signed=True)


def _cut_wav(
    source: Path,
    destination: Path,
    start: float,
    end: float,
    head_ms: int,
    tail_ms: int,
) -> tuple[float, float, float]:
    raw, channels, rate, width, frames = _pcm(source)
    return _write_cut(
        raw, channels, rate, width, frames, destination, start, end, head_ms, tail_ms
    )


def _write_cut(
    raw: bytes,
    channels: int,
    rate: int,
    width: int,
    frames: int,
    destination: Path,
    start: float,
    end: float,
    head_ms: int,
    tail_ms: int,
) -> tuple[float, float, float]:
    duration = frames / rate
    cut_start = max(0.0, start - head_ms / 1000)
    cut_end = min(duration, end + tail_ms / 1000)
    first = max(0, min(frames, round(cut_start * rate)))
    last = max(first, min(frames, round(cut_end * rate)))
    samples = bytearray(raw)
    fade = round(rate * 0.005)
    # The five-ms ramps border the exactly silent interval; other audio is
    # byte-identical.
    for frame in range(first, last):
        start_byte = frame * channels * width
        samples[start_byte : start_byte + channels * width] = (
            b"\x80" * channels if width == 1 else b"\0" * (channels * width)
        )
    fade_start = max(0, first - fade)
    for frame in range(fade_start, first):
        gain = (first - frame) / (first - fade_start)
        for channel in range(channels):
            i = (frame * channels + channel) * width
            samples[i : i + width] = _encode(
                round(_decode(samples[i : i + width], width) * gain), width
            )
    for frame in range(last, min(frames, last + fade)):
        gain = (frame - last) / max(1, min(fade, frames - last))
        for channel in range(channels):
            i = (frame * channels + channel) * width
            samples[i : i + width] = _encode(
                round(_decode(samples[i : i + width], width) * gain), width
            )
    destination.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(destination), "wb") as output:
        output.setnchannels(channels)
        output.setsampwidth(width)
        output.setframerate(rate)
        output.writeframes(samples)
    return cut_start, cut_end, duration


def prepare(args: argparse.Namespace) -> dict[str, Any]:
    output = args.out.resolve()
    clips_dir = args.clips_dir.resolve()
    annotations_dir = getattr(args, "annotations", None)
    if annotations_dir is not None:
        annotations_dir = Path(annotations_dir)
        if not annotations_dir.is_dir():
            raise ValueError("annotations directory must exist and be a directory")
    if _inside(output, _REPO_ROOT) or _inside(output, clips_dir):
        raise ValueError("output must resolve outside repository and clips")
    if (output / "items.json").exists():
        raise ValueError("items.json already exists")
    judgments_dir = output / "judgments"
    if judgments_dir.is_dir() and any(judgments_dir.iterdir()):
        raise ValueError("judgments directory is not empty")
    marks_dir = output / "marks"
    if marks_dir.is_dir() and any(marks_dir.iterdir()):
        raise ValueError("marks directory is not empty")
    if (
        args.targets_per_clip < 0
        or args.min_letters < 0
        or args.limit_clips is not None
        and args.limit_clips < 0
    ):
        raise ValueError("counts must be nonnegative")
    if args.head_ms < 0 or args.tail_ms < 0:
        raise ValueError("margins must be nonnegative")
    manifest = load_manifest(args.manifest)
    clips = manifest["clips"]
    if args.limit_clips is not None:
        clips = clips[: args.limit_clips]
    hypotheses: dict[str, Any] = {}
    with args.hypotheses.open(encoding="utf-8") as stream:
        for line in stream:
            if line.strip():
                record = json.loads(line)
                cid = record.get("clip_id")
                if cid in hypotheses:
                    raise ValueError("duplicate hypothesis clip")
                hypotheses[cid] = record
    rng = random.Random(args.seed)
    selected: list[dict[str, Any]] = []
    annotations_by_clip: dict[str, dict[str, Any]] = {}
    audio_by_clip: dict[str, tuple[bytes, bytes, int, int, int, int]] = {}
    eligible_total = 0
    skipped: Counter[str] = Counter()
    for clip in clips:
        cid = clip["clip_id"]
        hyp = hypotheses.get(cid)
        if hyp is None or hyp.get("mode") != args.mode:
            skipped["missing or wrong mode"] += 1
            continue
        try:
            source = clips_dir / f"{cid}.wav"
            original = source.read_bytes()
            raw, channels, rate, width, frames = _pcm_data(original)
            duration = frames / rate
        except OSError, ValueError, wave.Error:
            skipped["unreadable clip"] += 1
            continue
        annotation = None
        if annotations_dir is not None:
            try:
                annotation = load_annotation(annotations_dir / f"{cid}.json", duration)
                if (
                    annotation["clip_id"] != cid
                    or annotation["status"] != "complete"
                    or annotation["content"] != "speech"
                    or annotation["language"] != "english"
                ):
                    raise ValueError
                annotations_by_clip[cid] = annotation
            except OSError, ValueError, RecursionError, OverflowError:
                skipped["no complete English annotation"] += 1
                continue
        words = hyp.get("words")
        if not isinstance(words, list):
            skipped["no hypothesis words"] += 1
            continue
        choices = []
        for index, word in enumerate(words):
            start, end = word.get("start"), word.get("end")
            if (
                not isinstance(start, (int, float))
                or isinstance(start, bool)
                or not isinstance(end, (int, float))
                or isinstance(end, bool)
                or not math.isfinite(start)
                or not math.isfinite(end)
                or not 0 <= start < end <= duration
            ):
                continue
            if args.mode == "reference-aligned":
                text = word.get("word")
            else:
                text = word.get("word")
            if not isinstance(text, str):
                continue
            normalized = tokens(text)
            if (
                sum(character.isalpha() for token in normalized for character in token)
                < args.min_letters
            ):
                continue
            if any(token in FILLERS for token in normalized):
                continue
            reference_words = (
                annotation["words"]
                if annotation is not None
                else (
                    [{"text": candidate.get("word", "")} for candidate in words]
                    if args.mode == "reference-aligned"
                    else None
                )
            )
            context = (
                " ".join(w["text"] for w in reference_words) if reference_words else ""
            )
            occurrence = None
            occurrence_count = 0
            if reference_words:
                normalized_target = tuple(tokens(text))
                ref_positions = [
                    n + 1
                    for n, w in enumerate(reference_words)
                    if tuple(tokens(w["text"])) == normalized_target
                ]
                occurrence_count = len(ref_positions)
                model_ordinal = 1 + sum(
                    tuple(tokens(prior.get("word", ""))) == normalized_target
                    for prior in words[:index]
                )
                if ref_positions:
                    occurrence = {
                        "index": ref_positions[
                            min(model_ordinal, len(ref_positions)) - 1
                        ],
                        "count": len(ref_positions),
                    }
            choices.append(
                (
                    index,
                    text,
                    float(start),
                    float(end),
                    context,
                    occurrence,
                    occurrence_count,
                )
            )
        eligible_total += len(choices)
        rng.shuffle(choices)
        choices = choices[: args.targets_per_clip]
        choices.sort(key=lambda item: item[2])
        if choices:
            audio_by_clip[cid] = (original, raw, channels, rate, width, frames)
        for index, text, start, end, context, occurrence, occurrence_count in choices:
            selected.append(
                {
                    "clip_id": cid,
                    "word_index": index,
                    "word": text,
                    "start": start,
                    "end": end,
                    "clip_duration": duration,
                    "context": context,
                    "occurrence": occurrence,
                    "occurrence_count": occurrence_count,
                }
            )
    rng.shuffle(selected)
    output.mkdir(parents=True, exist_ok=True)
    (output / "audio").mkdir(exist_ok=True)
    items = []
    for number, target in enumerate(selected, 1):
        item_id = f"i{number:04d}"
        original, raw, channels, rate, width, frames = audio_by_clip[target["clip_id"]]
        cut_start, cut_end, duration = _write_cut(
            raw,
            channels,
            rate,
            width,
            frames,
            output / "audio" / f"{item_id}_cut.wav",
            target["start"],
            target["end"],
            args.head_ms,
            args.tail_ms,
        )
        (output / "audio" / f"{item_id}_orig.wav").write_bytes(original)
        items.append(
            {
                "item_id": item_id,
                "clip_id": target["clip_id"],
                "word_index": target["word_index"],
                "word": target["word"],
                "start": target["start"],
                "end": target["end"],
                "cut_start": cut_start,
                "cut_end": cut_end,
                "clip_duration": duration,
                "context": target["context"],
                "occurrence": target["occurrence"],
                "occurrence_count": target["occurrence_count"],
            }
        )
    result = {
        "schema": 1,
        "mode": args.mode,
        "head_ms": args.head_ms,
        "tail_ms": args.tail_ms,
        "seed": args.seed,
        "min_letters": args.min_letters,
        "english_annotations": True,
        "run_id": secrets.token_hex(8),
        "items": items,
    }
    _atomic_json(output / "items.json", result)
    print(
        json.dumps(
            {
                "clips_considered": len(clips),
                "eligible_words": eligible_total,
                "items_created": len(items),
                "skipped_clips": dict(skipped),
            },
            sort_keys=True,
        )
    )
    return result


def _cell(records: list[tuple[dict[str, Any], dict[str, Any]]]) -> dict[str, Any]:
    n = len(records)
    residue = Counter(j["residue"] for _, j in records)
    damage = Counter(j["neighbor_damage"] for _, j in records)
    return {
        "n": n,
        "clean_cut_rate": sum(
            j["residue"] == "none" and j["neighbor_damage"] == "no" for _, j in records
        )
        / n
        if n
        else None,
        "residual_rate": sum(j["residue"] != "none" for _, j in records) / n
        if n
        else None,
        "neighbor_damage_rate": sum(j["neighbor_damage"] != "no" for _, j in records)
        / n
        if n
        else None,
        "residue": {key: residue[key] for key in _RESIDUE},
        "neighbor_damage": {key: damage[key] for key in _DAMAGE},
        "small_n": n < 5,
    }


def _bucket(value: float, boundaries: tuple[float, ...], names: tuple[str, ...]) -> str:
    for boundary, name in zip(boundaries, names):
        if value < boundary:
            return name
    return names[-1]


def summarize(args: argparse.Namespace) -> dict[str, Any]:
    if not re.fullmatch(r"[A-Za-z0-9._+-]{1,64}", args.protocol_revision):
        raise ValueError("invalid protocol revision")
    output_paths = [args.out] + ([args.markdown] if args.markdown else [])
    if any(_inside(path, _REPO_ROOT) for path in output_paths):
        raise ValueError("aggregate outputs must resolve outside repository")
    items_file = _json(args.items_dir / "items.json")
    if (
        not isinstance(items_file, dict)
        or not {"schema", "mode", "head_ms", "tail_ms", "seed", "items"}.issubset(
            items_file
        )
        or items_file.get("schema") != 1
        or items_file.get("mode") not in {"asr", "reference-aligned"}
    ):
        raise ValueError("invalid items")
    run_id = items_file.get("run_id")
    items = items_file.get("items")
    if not isinstance(items, list):
        raise ValueError("invalid items")
    by_id = {}
    for item in items:
        if not isinstance(item, dict) or not {
            "item_id",
            "start",
            "end",
            "cut_start",
            "cut_end",
            "clip_duration",
        }.issubset(item):
            raise ValueError("invalid items")
        item_id = item.get("item_id")
        if (
            not isinstance(item_id, str)
            or not _ID.fullmatch(item_id)
            or item_id in by_id
        ):
            raise ValueError("invalid item id")
        by_id[item_id] = item
    judgments = {}
    directory = args.items_dir / "judgments"
    for path in directory.glob("*.json") if directory.exists() else ():
        judgment = _json(path)
        judgment_run_id = judgment.get("run_id")
        if judgment_run_id is not None and judgment_run_id != run_id:
            raise ValueError("judgment run_id does not match items")
        item_id = judgment.get("item_id")
        if item_id not in by_id or item_id in judgments or path.stem != item_id:
            raise ValueError("unknown or duplicate judgment id")
        if (
            judgment.get("schema") != 1
            or judgment.get("residue") not in _RESIDUE
            or judgment.get("neighbor_damage") not in _DAMAGE
        ):
            raise ValueError("invalid judgment")
        if (
            not isinstance(judgment.get("note"), str)
            or len(judgment["note"]) > 300
            or not isinstance(judgment.get("judged_at"), str)
        ):
            raise ValueError("invalid judgment fields")
        judgments[item_id] = judgment
    marks = {}
    marks_dir = args.items_dir / "marks"
    for path in marks_dir.glob("*.json") if marks_dir.exists() else ():
        try:
            mark = validate_mark(
                _json(path),
                path.stem,
                run_id,
                by_id.get(path.stem, {}).get("clip_duration"),
            )
        except (ValueError, RecursionError, OverflowError) as error:
            raise ValueError("invalid mark or mark identity") from error
        item_id = mark.get("item_id")
        if item_id not in by_id or item_id in marks or path.stem != item_id:
            raise ValueError("unknown or duplicate mark id")
        marks[item_id] = mark
    pairs = [
        (item, judgments[item["item_id"]])
        for item in items
        if item["item_id"] in judgments
    ]

    def make_groups(keyfn: Any, keys: tuple[str, ...]) -> dict[str, Any]:
        return {
            key: _cell([pair for pair in pairs if keyfn(pair[0]) == key])
            for key in keys
        }

    aggregate = {
        "schema": 1,
        "label": args.label,
        "protocol_revision": args.protocol_revision,
        "n_items": len(items),
        "n_judged": len(pairs),
        "n_unjudged": len(items) - len(pairs),
        "mode": items_file["mode"],
        "english_annotations": items_file.get("english_annotations") is True,
        "head_ms": items_file["head_ms"],
        "tail_ms": items_file["tail_ms"],
        "seed": items_file["seed"],
        "overall": _cell(pairs),
        "target_span_duration": make_groups(
            lambda item: _bucket(
                item["end"] - item["start"], (0.2, 0.5), ("<0.2", "0.2-0.5", ">=0.5")
            ),
            ("<0.2", "0.2-0.5", ">=0.5"),
        ),
        "clip_duration": make_groups(
            lambda item: _bucket(
                item["clip_duration"], (1, 3, 10), ("<1", "1-3", "3-10", ">=10")
            ),
            ("<1", "1-3", "3-10", ">=10"),
        ),
        "markers": {
            "not_blind_to_model_output": True,
            "measures": "cut usability, not boundary accuracy in ms",
            "single_annotator_provisional": True,
        },
    }
    tolerance = getattr(args, "tolerance_ms", 10)
    if (
        not isinstance(tolerance, (int, float))
        or isinstance(tolerance, bool)
        or not math.isfinite(tolerance)
        or tolerance < 0
    ):
        raise ValueError(
            "tolerance must be a finite nonnegative number of milliseconds"
        )
    tolerance_s = tolerance / 1000
    marked = [
        (item, marks[item["item_id"]])
        for item in items
        if item["item_id"] in marks and not marks[item["item_id"]].get("skipped")
    ]

    def mark_cell(
        rows: list[tuple[dict[str, Any], dict[str, Any]]],
    ) -> dict[str, Any]:
        data = {"start_margin_needed": [], "end_margin_needed": [], "extra_audio": []}
        within = full = 0
        for item, mark in rows:
            model_start, model_end = item["start"], item["end"]
            cut_start, cut_end = item["cut_start"], item["cut_end"]
            hs, he = mark["start"], mark["end"]
            data["start_margin_needed"].append(max(0.0, model_start - hs))
            data["end_margin_needed"].append(max(0.0, he - model_end))
            data["extra_audio"].append(
                max(0.0, min(cut_end, hs) - cut_start)
                + max(0.0, cut_end - max(cut_start, he))
            )
            within += model_start <= hs + tolerance_s and model_end >= he - tolerance_s
            full += cut_start <= hs + tolerance_s and cut_end >= he - tolerance_s
        return {
            "n": len(rows),
            "small_n": len(rows) < 5,
            **{
                key: {"median": _percentile(values, 50), "p90": _percentile(values, 90)}
                for key, values in data.items()
            },
            "covers_human_within_tolerance_share": within / len(rows) if rows else None,
            "fully_covered_at_prepared_margins_share": full / len(rows)
            if rows
            else None,
        }

    def mark_groups(fn: Any, keys: tuple[str, ...]) -> dict[str, Any]:
        return {
            key: mark_group([item for item in items if fn(item) == key]) for key in keys
        }

    def mark_group(group_items: list[dict[str, Any]]) -> dict[str, Any]:
        group_ids = {item["item_id"] for item in group_items}
        rows = [pair for pair in marked if pair[0]["item_id"] in group_ids]
        return {
            "n_targets": len(group_items),
            "n_marked": len(rows),
            "n_skipped": sum(
                marks.get(item["item_id"], {}).get("skipped") is True
                for item in group_items
            ),
            "n_unmarked": sum(item["item_id"] not in marks for item in group_items),
            "small_n": len(group_items) < 5,
            **mark_cell(rows),
        }

    consistency = {
        "none_remaining_but_mark_not_covered": 0,
        "residue_but_mark_covered": 0,
        "judged_without_mark": 0,
        "marked_without_judgment": 0,
        "skipped_without_judgment": 0,
    }
    for item in items:
        item_id = item["item_id"]
        mark, judgment = marks.get(item_id), judgments.get(item_id)
        consistency["judged_without_mark"] += judgment is not None and mark is None
        consistency["marked_without_judgment"] += (
            mark is not None and not mark.get("skipped") and judgment is None
        )
        consistency["skipped_without_judgment"] += (
            mark is not None and mark.get("skipped") and judgment is None
        )
        if not mark or mark.get("skipped") or not judgment:
            continue
        covered = (
            item["cut_start"] <= mark["start"] + tolerance_s
            and item["cut_end"] >= mark["end"] - tolerance_s
        )
        consistency["none_remaining_but_mark_not_covered"] += (
            judgment["residue"] == "none" and not covered
        )
        consistency["residue_but_mark_covered"] += (
            judgment["residue"] != "none" and covered
        )
    aggregate["human_marks"] = {
        "n_marked": len(marked),
        "n_skipped": sum(mark.get("skipped") is True for mark in marks.values()),
        "n_unmarked": len(items) - len(marks),
        "tolerance_ms": tolerance,
        "overall": mark_group(items),
        "target_span_duration": mark_groups(
            lambda item: _bucket(
                item["end"] - item["start"],
                (0.2, 0.5),
                ("<0.2", "0.2-0.5", ">=0.5"),
            ),
            ("<0.2", "0.2-0.5", ">=0.5"),
        ),
        "clip_duration": mark_groups(
            lambda item: _bucket(
                item["clip_duration"], (1, 3, 10), ("<1", "1-3", "3-10", ">=10")
            ),
            ("<1", "1-3", "3-10", ">=10"),
        ),
        "judgment_mark_consistency": consistency,
    }
    _privacy_check(aggregate)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    _atomic_json(args.out, aggregate)
    if args.markdown:
        args.markdown.parent.mkdir(parents=True, exist_ok=True)
        args.markdown.write_text(
            "# Listening cut aggregate\n\n```json\n"
            + json.dumps(aggregate, indent=2)
            + "\n```\n",
            encoding="utf-8",
        )
    print(
        json.dumps(
            {
                "n_items": len(items),
                "n_judged": len(pairs),
                "n_unjudged": len(items) - len(pairs),
            }
        )
    )
    return aggregate


def _privacy_check(value: Any, key: str = "") -> None:
    if isinstance(value, dict):
        for child_key, child in value.items():
            _privacy_check(child, str(child_key))
    elif isinstance(value, list):
        for child in value:
            _privacy_check(child, key)
    elif isinstance(value, str) and key not in {
        "label",
        "protocol_revision",
        "measures",
    }:
        if (
            re.fullmatch(r"c\d{4,}", value)
            or re.fullmatch(r"i\d{4,}", value)
            or "/" in value
            or "\\" in value
        ):
            raise ValueError("privacy backstop rejected aggregate string")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    prep = commands.add_parser("prepare")
    prep.add_argument("--manifest", required=True, type=Path)
    prep.add_argument("--clips-dir", required=True, type=Path)
    prep.add_argument("--hypotheses", required=True, type=Path)
    prep.add_argument("--annotations", type=Path)
    prep.add_argument("--mode", required=True, choices=("asr", "reference-aligned"))
    prep.add_argument("--out", required=True, type=Path)
    prep.add_argument("--targets-per-clip", type=int, default=2)
    prep.add_argument("--seed", required=True, type=int)
    prep.add_argument("--head-ms", type=int, default=0)
    prep.add_argument("--tail-ms", type=int, default=0)
    prep.add_argument("--min-letters", type=int, default=3)
    prep.add_argument("--limit-clips", type=int)
    summary = commands.add_parser("summarize")
    summary.add_argument("--items-dir", required=True, type=Path)
    summary.add_argument("--out", required=True, type=Path)
    summary.add_argument("--markdown", type=Path)
    summary.add_argument("--label", required=True, choices=("pilot", "held-out"))
    summary.add_argument("--protocol-revision", required=True)
    summary.add_argument(
        "--tolerance-ms",
        type=float,
        default=10,
        help="tolerance for mark coverage comparisons in milliseconds (default: 10)",
    )
    args = parser.parse_args(argv)
    try:
        prepare(args) if args.command == "prepare" else summarize(args)
        return 0
    except (OSError, ValueError, wave.Error, json.JSONDecodeError) as error:
        detail = str(error) if isinstance(error, ValueError) else type(error).__name__
        print(f"listen cuts failed: {detail}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
