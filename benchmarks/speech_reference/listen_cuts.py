"""Prepare private listening cuts and emit privacy-preserving aggregates."""

from __future__ import annotations

import argparse
import hashlib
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

from schema import (
    clip_binding, fingerprint, load_annotation, load_manifest, reference_binding, run_binding,
)
from score import FILLERS, tokens

_REPO_ROOT = Path(__file__).resolve().parents[2]
_RESIDUE = ("none", "start", "end", "both", "most")
_DAMAGE = ("no", "before", "after", "both")
_UNKNOWN = "unknown"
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
    except (OSError, UnicodeError, json.JSONDecodeError) as error:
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
            output.flush()
            os.fsync(output.fileno())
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


def _hypotheses(path: Path) -> dict[str, Any]:
    result: dict[str, Any] = {}
    with path.open(encoding="utf-8") as stream:
        for line in stream:
            if line.strip():
                record = json.loads(line)
                if not isinstance(record, dict):
                    raise ValueError("invalid hypothesis record")
                cid = record.get("clip_id")
                if not isinstance(cid, str) or not re.fullmatch(r"c\d{4,}", cid):
                    raise ValueError("invalid hypothesis clip")
                if cid in result:
                    raise ValueError("duplicate hypothesis clip")
                result[cid] = record
    return result


def _sequence(words: list[dict[str, Any]]) -> str:
    return hashlib.sha256(
        json.dumps(
            [tokens(str(word.get("word", ""))) for word in words],
            ensure_ascii=False,
        ).encode("utf-8")
    ).hexdigest()


def _valid_interval(word: dict[str, Any], duration: float) -> bool:
    start, end = word.get("start"), word.get("end")
    return (
        all(
            isinstance(t, (int, float)) and not isinstance(t, bool) and math.isfinite(t)
            for t in (start, end)
        )
        and 0 <= start < end <= duration
    )


def prepare(args: argparse.Namespace) -> dict[str, Any]:
    output = args.out.resolve()
    clips_dir = args.clips_dir.resolve()
    if args.annotations is None:
        raise ValueError("--annotations is required")
    protected = [_REPO_ROOT, clips_dir, args.annotations.resolve(), args.manifest.resolve(), args.hypotheses.resolve()]
    paired_sources = getattr(args, "paired_hypotheses", None) or []
    protected.extend(path.resolve() for path in paired_sources)
    if getattr(args, "paired_with", None):
        protected.append(args.paired_with.resolve())
    if any(_inside(output, path) or _inside(path, output) for path in protected):
        raise ValueError("output must be disjoint from the repository and inputs")
    if (output / "items.json").exists():
        raise ValueError("items.json already exists")
    judgments_dir = output / "judgments"
    if judgments_dir.is_dir() and any(judgments_dir.iterdir()):
        raise ValueError("judgments directory is not empty")
    if (
        args.targets_per_clip < 0
        or args.limit_clips is not None
        and args.limit_clips < 0
    ):
        raise ValueError("counts must be nonnegative")
    if args.min_letters < 3:
        raise ValueError("listening targets require at least three letters")
    if args.head_ms < 0 or args.tail_ms < 0:
        raise ValueError("margins must be nonnegative")
    manifest = load_manifest(args.manifest)
    dataset_id = hashlib.sha256(args.manifest.read_bytes()).hexdigest()
    dataset = fingerprint(manifest)
    hypotheses_id = hashlib.sha256(args.hypotheses.read_bytes()).hexdigest()
    run_metadata = args.hypotheses.parent / "run.json"
    metadata = _json(run_metadata) if run_metadata.is_file() else None
    run_verified = run_binding(metadata, dataset, hypotheses_id)
    selected_identities_verified = True
    paired_path = getattr(args, "paired_with", None)
    if paired_path and paired_sources:
        raise ValueError("choose paired selection or replay of an existing selection, not both")
    paired = load_items(paired_path) if paired_path else None
    if paired and (
        paired["schema"] != 2
        or paired["dataset_id"] != dataset_id
        or paired["mode"] != args.mode
        or paired["min_letters"] != args.min_letters
    ):
        raise ValueError("paired comparison inputs differ")
    requested = {
        (item["clip_id"], item["word_index"]): item for item in paired["items"]
    } if paired else {}
    clips = manifest["clips"]
    if args.limit_clips is not None:
        clips = clips[: args.limit_clips]
    hypotheses = _hypotheses(args.hypotheses)
    counterparts = [_hypotheses(path) for path in paired_sources]
    rng = random.Random(args.seed)
    selected: list[dict[str, Any]] = []
    audio_by_clip: dict[str, tuple[bytes, bytes, int, int, int, int]] = {}
    eligible_total = 0
    skipped: Counter[str] = Counter()
    for clip in clips:
        cid = clip["clip_id"]
        hyp = hypotheses.get(cid)
        if hyp is None or hyp.get("mode") != args.mode:
            skipped["missing or wrong mode"] += 1
            continue
        hypothesis_bound = clip_binding(hyp, clip, dataset)
        try:
            source = clips_dir / f"{cid}.wav"
            original = source.read_bytes()
            raw, channels, rate, width, frames = _pcm_data(original)
            duration = frames / rate
        except OSError, ValueError, wave.Error:
            skipped["unreadable clip"] += 1
            continue
        annotation = None
        if args.annotations is not None:
            try:
                annotation = load_annotation(args.annotations / f"{cid}.json", duration)
                if (
                    annotation["clip_id"] != cid
                    or annotation["status"] != "complete"
                    or annotation["content"] != "speech"
                    or annotation["language"] != "english"
                ):
                    skipped["incomplete or non-English annotation"] += 1
                    continue
            except OSError, ValueError:
                skipped["missing or invalid annotation"] += 1
                continue
        annotation_bound = clip_binding(annotation, clip, dataset)
        reference_bound = (
            reference_binding(hyp, annotation) if args.mode == "reference-aligned" else True
        )
        words = hyp.get("words")
        if not isinstance(words, list):
            skipped["no hypothesis words"] += 1
            continue
        if any(not isinstance(word, dict) for word in words):
            raise ValueError("invalid hypothesis word")
        sequence_id = _sequence(words)
        original_sha256 = hashlib.sha256(original).hexdigest()
        if original_sha256 != clip["source_sha256"].lower():
            skipped["clip identity mismatch"] += 1
            continue
        if args.mode == "reference-aligned" and (
            len(words) != len(annotation["words"])
            or any(tokens(str(word.get("word", ""))) != tokens(ref["text"])
                   for word, ref in zip(words, annotation["words"]))
        ):
            skipped["reference sequence mismatch"] += 1
            continue
        comparison_words = []
        for other in counterparts:
            comparison = other.get(cid, {})
            if comparison:
                clip_binding(comparison, clip, dataset)
                if args.mode == "reference-aligned" and comparison.get("mode") == args.mode:
                    reference_binding(comparison, annotation)
            other_words = comparison.get("words")
            if (
                comparison.get("mode") != args.mode
                or not isinstance(other_words, list)
                or any(not isinstance(word, dict) for word in other_words)
                or _sequence(other_words) != sequence_id
            ):
                break
            comparison_words.append(other_words)
        if len(comparison_words) != len(counterparts):
            skipped["no equivalent comparison sequence"] += 1
            continue
        choices = []
        for index, word in enumerate(words):
            start, end = word.get("start"), word.get("end")
            if not _valid_interval(word, duration) or any(
                index >= len(other) or not _valid_interval(other[index], duration)
                for other in comparison_words
            ):
                continue
            if args.mode == "reference-aligned":
                if annotation is None or index >= len(annotation["words"]):
                    continue
                reference_word = annotation["words"][index]
                if reference_word["filler"] or reference_word["uncertain"]:
                    continue
                text = reference_word["text"]
            else:
                text = word.get("word")
            if not isinstance(text, str):
                continue
            normalized = tokens(text)
            if (
                sum(character.isalpha() for character in text) < args.min_letters
                or not normalized
            ):
                continue
            if any(token in FILLERS for token in normalized):
                continue
            if args.mode == "asr" and any(
                not isinstance(other[index].get("word"), str)
                or sum(c.isalpha() for c in other[index]["word"]) < args.min_letters
                for other in comparison_words
            ):
                continue
            if paired:
                counterpart = requested.get((cid, index))
                if (
                    counterpart is None
                    or counterpart["sequence_id"] != sequence_id
                    or counterpart["original_sha256"] != original_sha256
                    or tokens(counterpart["word"]) != normalized
                ):
                    continue
            choices.append((index, text, float(start), float(end)))
        eligible_total += len(choices)
        rng.shuffle(choices)
        if not paired:
            choices = choices[: args.targets_per_clip]
        choices.sort(key=lambda item: item[2])
        if choices:
            selected_identities_verified &= hypothesis_bound and annotation_bound and reference_bound
            audio_by_clip[cid] = (original, raw, channels, rate, width, frames)
        for index, text, start, end in choices:
            selected.append(
                {
                    "clip_id": cid,
                    "word_index": index,
                    "word": text,
                    "sequence_id": sequence_id,
                    "original_sha256": original_sha256,
                    "start": start,
                    "end": end,
                    "clip_duration": duration,
                }
            )
    if paired and len(selected) != len(requested):
        raise ValueError("paired targets unavailable or not equivalent")
    rng.shuffle(selected)
    if output.exists() and any(output.iterdir()):
        raise ValueError("use a new empty listening output directory")
    output.mkdir(parents=True, exist_ok=True)
    (output / "audio").mkdir()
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
                "sequence_id": target["sequence_id"],
                "original_sha256": target["original_sha256"],
                "cut_sha256": hashlib.sha256(
                    (output / "audio" / f"{item_id}_cut.wav").read_bytes()
                ).hexdigest(),
                "start": target["start"],
                "end": target["end"],
                "cut_start": cut_start,
                "cut_end": cut_end,
                "clip_duration": duration,
            }
        )
    result = {
        "schema": 2,
        "dataset_id": dataset_id,
        "hypotheses_id": hypotheses_id,
        "source_identities_verified": run_verified and selected_identities_verified,
        "run_metadata_id": (
            hashlib.sha256(run_metadata.read_bytes()).hexdigest()
            if run_metadata.is_file() else None
        ),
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


def load_items(directory: Path) -> dict[str, Any]:
    """Read prepared items for interactive use, including private identity."""
    data = _json(directory / "items.json")
    if (
        not isinstance(data, dict)
        or type(data.get("schema")) is not int
        or data["schema"] not in (1, 2)
        or data.get("mode") not in ("asr", "reference-aligned")
        or not isinstance(data.get("run_id"), str)
        or not data["run_id"]
        or type(data.get("min_letters")) is not int
        or data["min_letters"] < 3
        or not isinstance(data.get("items"), list)
    ):
        raise ValueError("invalid listening items manifest")
    if data["schema"] == 2:
        if "source_identities_verified" in data and type(data["source_identities_verified"]) is not bool:
            raise ValueError("invalid source identity verification marker")
        if (
            type(data.get("seed")) is not int
            or any(type(data.get(key)) is not int or data[key] < 0
                   for key in ("head_ms", "tail_ms"))
            or data.get("english_annotations") is not True
        ):
            raise ValueError("invalid listening preparation metadata")
        metadata_id = data.get("run_metadata_id")
        if metadata_id is not None and (
            not isinstance(metadata_id, str) or not re.fullmatch(r"[0-9a-f]{64}", metadata_id)
        ):
            raise ValueError("invalid run metadata identity")
        for field in ("dataset_id", "hypotheses_id"):
            if not isinstance(data.get(field), str) or not re.fullmatch(
                r"[0-9a-f]{64}", data[field]
            ):
                raise ValueError("invalid listening identity")
    seen = set()
    for item in data["items"]:
        if (
            not isinstance(item, dict)
            or not isinstance(item.get("item_id"), str)
            or not _ID.fullmatch(item["item_id"])
            or item["item_id"] in seen
            or not isinstance(item.get("word"), str)
            or sum(c.isalpha() for c in item["word"]) < data["min_letters"]
            or not isinstance(item.get("clip_id"), str)
            or not re.fullmatch(r"c\d{4,}", item["clip_id"])
            or type(item.get("word_index")) is not int
            or item["word_index"] < 0
        ):
            raise ValueError("invalid listening item")
        seen.add(item["item_id"])
        for field in ("start", "end", "cut_start", "cut_end", "clip_duration"):
            value = item.get(field)
            if (
                not isinstance(value, (int, float))
                or isinstance(value, bool)
                or not math.isfinite(value)
            ):
                raise ValueError("invalid listening time")
        if not (
            0 <= item["start"] < item["end"] <= item["clip_duration"]
            and 0 <= item["cut_start"] <= item["start"]
            and item["end"] <= item["cut_end"] <= item["clip_duration"]
        ):
            raise ValueError("invalid listening interval")
        if data["schema"] == 2:
            for key in ("sequence_id", "original_sha256", "cut_sha256"):
                if not isinstance(item.get(key), str) or not re.fullmatch(
                    r"[0-9a-f]{64}", item[key]
                ):
                    raise ValueError("invalid target identity")
    return data


def validate_judgment(
    judgment: Any, item: dict[str, Any], run_id: str
) -> dict[str, Any]:
    """Validate historical complete judgments or explicit v2 draft/complete data."""
    if not isinstance(judgment, dict) or type(judgment.get("schema")) is not int:
        raise ValueError("invalid judgment schema")
    version = judgment["schema"]
    if version not in (1, 2) or judgment.get("item_id") != item["item_id"]:
        raise ValueError("invalid judgment identity")
    recorded_run = judgment.get("run_id")
    if version == 2 and (not isinstance(recorded_run, str) or not recorded_run):
        raise ValueError("missing judgment run identity")
    if (version == 2 or recorded_run is not None) and recorded_run != run_id:
        raise ValueError("judgment run_id does not match items")
    status = judgment.get("status") if version == 2 else "complete"
    if status not in ("draft", "complete"):
        raise ValueError("invalid judgment status")
    for field, choices in (("residue", _RESIDUE), ("neighbor_damage", _DAMAGE)):
        value = judgment.get(field)
        allowed = choices + ((_UNKNOWN,) if version == 2 else ())
        if value not in allowed and not (status == "draft" and value is None):
            raise ValueError("invalid judgment")
    if (
        not isinstance(judgment.get("note"), str)
        or len(judgment["note"]) > 300
        or not isinstance(judgment.get("judged_at"), str)
        or (version == 2 and not judgment["judged_at"])
    ):
        raise ValueError("invalid judgment fields")
    boundary = judgment.get("human_boundary")
    if boundary is not None:
        if version != 2 or not isinstance(boundary, dict):
            raise ValueError("invalid human boundary")
        start, end = boundary.get("start"), boundary.get("end")
        if (
            not all(
                isinstance(x, (float, int))
                and not isinstance(x, bool)
                and math.isfinite(x)
                for x in (start, end)
            )
            or not 0 <= start < end <= item["clip_duration"]
        ):
            raise ValueError("invalid human boundary")
    return judgment


def _cell(records: list[tuple[dict[str, Any], dict[str, Any]]]) -> dict[str, Any]:
    n = len(records)
    residue = Counter(j["residue"] for _, j in records)
    damage = Counter(j["neighbor_damage"] for _, j in records)
    joint = [
        j for _, j in records
        if j["residue"] != _UNKNOWN and j["neighbor_damage"] != _UNKNOWN
    ]
    residue_n = n - residue[_UNKNOWN]
    damage_n = n - damage[_UNKNOWN]
    return {
        "n": n,
        "clean_cut_denominator": len(joint),
        "residual_denominator": residue_n,
        "neighbor_damage_denominator": damage_n,
        "uncertain_either": n - len(joint),
        "human_boundary_count": sum(
            j.get("human_boundary") is not None for _, j in records
        ),
        "clean_cut_rate": (
            sum(j["residue"] == "none" and j["neighbor_damage"] == "no" for j in joint)
            / len(joint) if joint else None
        ),
        "residual_rate": (residue_n - residue["none"]) / residue_n if residue_n else None,
        "neighbor_damage_rate": (damage_n - damage["no"]) / damage_n if damage_n else None,
        "residue": {key: residue[key] for key in (*_RESIDUE, _UNKNOWN)},
        "neighbor_damage": {key: damage[key] for key in (*_DAMAGE, _UNKNOWN)},
        "small_n": n < 5,
        "small_denominators": {
            "clean_cut": len(joint) < 5,
            "residual": residue_n < 5,
            "neighbor_damage": damage_n < 5,
        },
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
    directory = getattr(args, "judgments_dir", None) or args.items_dir / "judgments"
    if len({path.resolve() for path in output_paths}) != len(output_paths):
        raise ValueError("aggregate outputs must be distinct")
    if any(
        _inside(path, protected) or _inside(protected, path)
        for path in output_paths
        for protected in (_REPO_ROOT, args.items_dir, directory)
    ):
        raise ValueError("aggregate outputs must be disjoint from the repository and inputs")
    items_file = _json(args.items_dir / "items.json")
    if items_file.get("schema") not in (1, 2) or items_file.get("mode") not in {
        "asr",
        "reference-aligned",
    }:
        raise ValueError("invalid items file")
    if args.label == "held-out" and items_file["schema"] != 2:
        raise ValueError("held-out summaries require current prepared-item identities")
    if items_file["schema"] == 2:
        items_file = load_items(args.items_dir)
    if args.label == "held-out" and items_file.get("source_identities_verified") is not True:
        raise ValueError("held-out summaries require verified dataset/audio and hypothesis run identities")
    run_id = items_file.get("run_id")
    items = items_file.get("items")
    if not isinstance(items, list):
        raise ValueError("invalid items")
    by_id = {}
    for item in items:
        item_id = item.get("item_id")
        if (
            not isinstance(item_id, str)
            or not _ID.fullmatch(item_id)
            or item_id in by_id
        ):
            raise ValueError("invalid item id")
        by_id[item_id] = item
    judgments = {}
    drafts = 0
    for path in directory.glob("*.json") if directory.exists() else ():
        judgment = _json(path)
        if not isinstance(judgment, dict):
            raise ValueError("invalid judgment")
        item_id = judgment.get("item_id")
        if (
            not isinstance(item_id, str)
            or item_id not in by_id
            or item_id in judgments
            or path.stem != item_id
        ):
            raise ValueError("unknown or duplicate judgment id")
        if args.label == "held-out" and judgment.get("schema") != 2:
            raise ValueError("held-out summaries require run-bound schema 2 judgments")
        validate_judgment(judgment, by_id[item_id], run_id)
        if judgment.get("schema") == 2 and judgment["status"] == "draft":
            drafts += 1
            continue
        judgments[item_id] = judgment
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
        "schema": 2,
        "label": args.label,
        "protocol_revision": args.protocol_revision,
        "n_items": len(items),
        "source_identities_verified": items_file.get("source_identities_verified") is True,
        "n_judged": len(pairs),
        "n_drafts": drafts,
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
    prep.add_argument("--annotations", required=True, type=Path)
    prep.add_argument("--mode", required=True, choices=("asr", "reference-aligned"))
    prep.add_argument("--out", required=True, type=Path)
    prep.add_argument("--targets-per-clip", type=int, default=2)
    prep.add_argument("--seed", required=True, type=int)
    prep.add_argument("--head-ms", type=int, default=0)
    prep.add_argument("--tail-ms", type=int, default=0)
    prep.add_argument("--min-letters", type=int, default=3)
    prep.add_argument("--limit-clips", type=int)
    prep.add_argument("--paired-with", type=Path)
    prep.add_argument("--paired-hypotheses", type=Path, action="append")
    summary = commands.add_parser("summarize")
    summary.add_argument("--items-dir", required=True, type=Path)
    summary.add_argument("--judgments-dir", type=Path)
    summary.add_argument("--out", required=True, type=Path)
    summary.add_argument("--markdown", type=Path)
    summary.add_argument("--label", required=True, choices=("pilot", "held-out"))
    summary.add_argument("--protocol-revision", required=True)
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
