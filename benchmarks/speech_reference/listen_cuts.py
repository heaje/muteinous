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
    clip_binding,
    fingerprint,
    load_annotation,
    load_manifest,
    reference_binding,
    run_binding,
)
from score import FILLERS, tokens
from record_lock import record_locks
from muteinous.core.audio import pcm as _pcm_module
from muteinous.core.audio.pcm import BLOCK_FRAMES, PCMFormat, censor_blocks

_REPO_ROOT = Path(__file__).resolve().parents[2]
_RESIDUE = ("none", "start", "end", "both", "most")
_DAMAGE = ("no", "before", "after", "both")
_UNKNOWN = "unknown"
_WIDTHS = {1, 2, 3, 4}
_ID = re.compile(r"i\d{4,}\Z")
# "legacy" is the default linear 5 ms renderer; items without cut_renderer metadata are legacy.
LEGACY_RENDERER = "legacy"
# Research-only opt-in: production censor_blocks with the AudioSettings defaults
# (core/filtering/settings.py). Fixed here so the listened cut cannot drift silently.
PRODUCTION_RENDERER = "production-censor-blocks"
NEIGHBOR_RENDERER = "neighbor-bounded-tail"
NEIGHBOR_HEAD_TAIL_RENDERER = "neighbor-bounded-head-tail"
RENDERERS = (LEGACY_RENDERER, PRODUCTION_RENDERER, NEIGHBOR_RENDERER, NEIGHBOR_HEAD_TAIL_RENDERER)
_PRODUCTION_MARGIN_MS = 80
_PRODUCTION_FADE_MS = 8
_PRODUCTION_CURVE = "cosine"
_REPRESENTATIONS = {1: "u8", 2: "s16", 3: "s24", 4: "s32"}
_BASELINE_MARGIN_SECONDS = 0.080


def neighbor_bounded_tail_seconds(
    target_end: Any,
    next_word: Any,
    clip_duration: Any,
    max_extra_ms: Any,
    guard_ms: Any,
    *,
    is_last: bool = False,
) -> tuple[float, str]:
    """Return (tail seconds, rule class) for the immediate successor only."""
    values = (target_end, clip_duration, max_extra_ms, guard_ms)
    if any(
        not isinstance(value, (int, float))
        or isinstance(value, bool)
        or not math.isfinite(value)
        for value in values
    ):
        return _BASELINE_MARGIN_SECONDS, "next-invalid"
    if (
        target_end < 0
        or target_end > clip_duration
        or clip_duration <= 0
        or max_extra_ms < 0
        or guard_ms < 0
    ):
        return _BASELINE_MARGIN_SECONDS, "next-invalid"
    if is_last:
        return _BASELINE_MARGIN_SECONDS + max_extra_ms / 1000, "final"
    if not isinstance(next_word, dict):
        return _BASELINE_MARGIN_SECONDS, "next-invalid"
    next_start, next_end = next_word.get("start"), next_word.get("end")
    if next_start is None and next_end is None:
        return _BASELINE_MARGIN_SECONDS, "next-untimed"
    if any(
        not isinstance(value, (int, float))
        or isinstance(value, bool)
        or not math.isfinite(value)
        for value in (next_start, next_end)
    ):
        return _BASELINE_MARGIN_SECONDS, "next-invalid"
    if not (0 <= next_start < next_end <= clip_duration) or next_start <= target_end:
        return _BASELINE_MARGIN_SECONDS, "next-invalid"
    tail = max(
        0.0,
        min(
            _BASELINE_MARGIN_SECONDS + max_extra_ms / 1000,
            next_start - guard_ms / 1000 - target_end,
        ),
    )
    # Keep decimal-second annotation values from misclassifying an exact
    # 80 ms boundary due only to binary floating-point subtraction noise.
    tail = round(tail, 12)
    if tail < _BASELINE_MARGIN_SECONDS:
        return tail, "bounded-shortened"
    if tail > _BASELINE_MARGIN_SECONDS:
        return tail, "bounded-extended"
    return tail, "bounded-baseline-range"


def neighbor_bounded_head_seconds(
    target_start: Any,
    previous_word: Any,
    clip_duration: Any,
    max_extra_ms: Any,
    guard_ms: Any,
    *,
    is_first: bool = False,
) -> tuple[float, str]:
    """Return (head seconds, rule class) for the immediate predecessor only."""
    values = (target_start, clip_duration, max_extra_ms, guard_ms)
    if any(
        not isinstance(value, (int, float))
        or isinstance(value, bool)
        or not math.isfinite(value)
        for value in values
    ):
        return _BASELINE_MARGIN_SECONDS, "head-previous-invalid"
    if (
        target_start < 0
        or target_start > clip_duration
        or clip_duration <= 0
        or max_extra_ms < 0
        or guard_ms < 0
    ):
        return _BASELINE_MARGIN_SECONDS, "head-previous-invalid"
    if is_first:
        return _BASELINE_MARGIN_SECONDS + max_extra_ms / 1000, "head-first-word"
    if not isinstance(previous_word, dict):
        return _BASELINE_MARGIN_SECONDS, "head-previous-invalid"
    previous_start, previous_end = previous_word.get("start"), previous_word.get("end")
    if previous_start is None and previous_end is None:
        return _BASELINE_MARGIN_SECONDS, "head-previous-untimed"
    if any(
        not isinstance(value, (int, float))
        or isinstance(value, bool)
        or not math.isfinite(value)
        for value in (previous_start, previous_end)
    ):
        return _BASELINE_MARGIN_SECONDS, "head-previous-invalid"
    if not (0 <= previous_start < previous_end <= clip_duration) or previous_end >= target_start:
        return _BASELINE_MARGIN_SECONDS, "head-previous-invalid"
    head = max(
        0.0,
        min(
            _BASELINE_MARGIN_SECONDS + max_extra_ms / 1000,
            target_start - guard_ms / 1000 - previous_end,
        ),
    )
    head = round(head, 12)
    if head < _BASELINE_MARGIN_SECONDS:
        return head, "head-bounded-shortened"
    if head > _BASELINE_MARGIN_SECONDS:
        return head, "head-bounded-extended"
    return head, "head-bounded-baseline-range"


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


def _production_fields() -> dict[str, Any]:
    return {
        "name": PRODUCTION_RENDERER,
        "before_ms": _PRODUCTION_MARGIN_MS,
        "after_ms": _PRODUCTION_MARGIN_MS,
        "fade_ms": _PRODUCTION_FADE_MS,
        "curve": _PRODUCTION_CURVE,
        "block_frames": BLOCK_FRAMES,
    }


def _production_record() -> dict[str, Any]:
    """Renderer identity stored in items.json; the digest names the pcm.py code used."""
    return {
        **_production_fields(),
        "pcm_module_sha256": hashlib.sha256(
            Path(_pcm_module.__file__).read_bytes()
        ).hexdigest(),
    }


def _neighbor_record(max_extra_ms: int, guard_ms: int) -> dict[str, Any]:
    return {
        "name": NEIGHBOR_RENDERER,
        "before_ms": _PRODUCTION_MARGIN_MS,
        "max_extra_ms": max_extra_ms,
        "guard_ms": guard_ms,
        "fade_ms": _PRODUCTION_FADE_MS,
        "curve": _PRODUCTION_CURVE,
        "block_frames": BLOCK_FRAMES,
        "rule": "bounded-tail v1",
        "pcm_module_sha256": hashlib.sha256(
            Path(_pcm_module.__file__).read_bytes()
        ).hexdigest(),
    }


def _neighbor_head_tail_record(
    max_extra_ms: int, max_head_extra_ms: int, guard_ms: int
) -> dict[str, Any]:
    record = _neighbor_record(max_extra_ms, guard_ms)
    record.update(
        name=NEIGHBOR_HEAD_TAIL_RENDERER,
        max_head_extra_ms=max_head_extra_ms,
        rule="bounded-head-tail v1",
    )
    return record


def _valid_renderer(record: Any, head_ms: int, tail_ms: int) -> bool:
    if isinstance(record, dict) and record.get("name") == NEIGHBOR_HEAD_TAIL_RENDERER:
        expected_keys = {
            "name", "before_ms", "max_extra_ms", "max_head_extra_ms", "guard_ms",
            "fade_ms", "curve", "block_frames", "rule", "pcm_module_sha256",
        }
        digest = record.get("pcm_module_sha256")
        return (
            set(record) == expected_keys
            and all(type(record.get(key)) is int and record[key] >= 0
                    for key in ("before_ms", "max_extra_ms", "max_head_extra_ms", "guard_ms"))
            and record["before_ms"] == 80
            and record.get("fade_ms") == 8
            and record.get("curve") == "cosine"
            and record.get("block_frames") == BLOCK_FRAMES
            and type(record.get("block_frames")) is int
            and record.get("rule") == "bounded-head-tail v1"
            and isinstance(digest, str)
            and re.fullmatch(r"[0-9a-f]{64}", digest) is not None
            and (head_ms, tail_ms) == (80, 80)
        )
    if isinstance(record, dict) and record.get("name") == NEIGHBOR_RENDERER:
        expected_keys = {
            "name", "before_ms", "max_extra_ms", "guard_ms", "fade_ms",
            "curve", "block_frames", "rule", "pcm_module_sha256",
        }
        digest = record.get("pcm_module_sha256")
        return (
            set(record) == expected_keys
            and all(type(record.get(key)) is int and record[key] >= 0
                    for key in ("before_ms", "max_extra_ms", "guard_ms"))
            and record["before_ms"] == 80
            and record.get("fade_ms") == 8
            and record.get("curve") == "cosine"
            and record.get("block_frames") == BLOCK_FRAMES
            and type(record.get("block_frames")) is int
            and record.get("rule") == "bounded-tail v1"
            and isinstance(digest, str)
            and re.fullmatch(r"[0-9a-f]{64}", digest) is not None
            and (head_ms, tail_ms) == (80, 80)
        )
    fields = _production_fields()
    digest = record.get("pcm_module_sha256") if isinstance(record, dict) else None
    return (
        isinstance(record, dict)
        and set(record) == {*fields, "pcm_module_sha256"}
        and all(
            type(record[key]) is type(value) and record[key] == value
            for key, value in fields.items()
        )
        and isinstance(digest, str)
        and re.fullmatch(r"[0-9a-f]{64}", digest) is not None
        and (head_ms, tail_ms) == (_PRODUCTION_MARGIN_MS, _PRODUCTION_MARGIN_MS)
    )


def _replay_renderer_compatible(predecessor: Any, renderer: Any) -> bool:
    if predecessor == renderer:
        return True
    return (
        isinstance(predecessor, dict)
        and isinstance(renderer, dict)
        and (
            predecessor.get("name") == PRODUCTION_RENDERER
            and renderer.get("name") in {NEIGHBOR_RENDERER, NEIGHBOR_HEAD_TAIL_RENDERER}
            or predecessor.get("name") == NEIGHBOR_RENDERER
            and renderer.get("name") == NEIGHBOR_HEAD_TAIL_RENDERER
        )
    )


def _render_production(
    raw: bytes,
    channels: int,
    rate: int,
    width: int,
    frames: int,
    start: float,
    end: float,
    after: float = _BASELINE_MARGIN_SECONDS,
    before: float = _BASELINE_MARGIN_SECONDS,
) -> bytes:
    """Research-only: one cut through the production censor_blocks path.

    The clip is fed to censor_blocks in BLOCK_FRAMES-sized slices. Block size applies
    per block inside censor_blocks, not per call. Each call still holds the whole
    clip: ``raw`` is the decoded clip, the slices are copies, the censor_blocks output
    is joined into one bytes object, and _wav_bytes copies that into a BytesIO whose
    getvalue() adds another copy. The caller also holds the original file bytes. No
    peak has been measured and no memory bound is implied. No streaming refactor is
    made here.
    """
    if width not in _REPRESENTATIONS:
        raise ValueError("unsupported WAV format")
    info = PCMFormat(
        rate=rate,
        channels=channels,
        representation=_REPRESENTATIONS[width],
        frames=frames,
    )
    step = BLOCK_FRAMES * info.frame_bytes
    blocks = (raw[offset : offset + step] for offset in range(0, len(raw), step))
    return b"".join(
        censor_blocks(
            info,
            blocks,
            [(start, end)],
            before=before,
            after=after,
            fade=_PRODUCTION_FADE_MS / 1000,
            curve=_PRODUCTION_CURVE,
        )
    )


def _wav_bytes(channels: int, width: int, rate: int, samples: bytes | bytearray) -> bytes:
    """Encode PCM as WAV in memory so no intermediate cut is written to disk.

    The result is a complete copy of the cut (BytesIO.getvalue), held alongside the
    PCM it was built from. Memory is not bounded; see _render_production.
    """
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as output:
        output.setnchannels(channels)
        output.setsampwidth(width)
        output.setframerate(rate)
        output.writeframes(samples)
    return buffer.getvalue()


def _render_cut(
    raw: bytes,
    channels: int,
    rate: int,
    width: int,
    frames: int,
    start: float,
    end: float,
    head_ms: int,
    tail_ms: int,
    renderer: str = LEGACY_RENDERER,
    after_ms: float | None = None,
    before_ms: float | None = None,
) -> tuple[bytes, float, float, float]:
    """Return (cut WAV bytes, cut_start, cut_end, duration) without touching disk."""
    if renderer not in RENDERERS:
        raise ValueError("unknown cut renderer")
    duration = frames / rate
    if renderer in (PRODUCTION_RENDERER, NEIGHBOR_RENDERER, NEIGHBOR_HEAD_TAIL_RENDERER):
        if (head_ms, tail_ms) != (_PRODUCTION_MARGIN_MS, _PRODUCTION_MARGIN_MS):
            raise ValueError("production renderer requires fixed 80 ms margins")
        if after_ms is None:
            after_ms = _PRODUCTION_MARGIN_MS
        if before_ms is None:
            before_ms = _PRODUCTION_MARGIN_MS
        if not math.isfinite(after_ms) or after_ms < 0:
            raise ValueError("invalid tail")
        if not math.isfinite(before_ms) or before_ms < 0:
            raise ValueError("invalid head")
        if renderer == PRODUCTION_RENDERER and after_ms != _PRODUCTION_MARGIN_MS:
            raise ValueError("production renderer does not accept a changed tail")
        if renderer != NEIGHBOR_HEAD_TAIL_RENDERER and before_ms != _PRODUCTION_MARGIN_MS:
            raise ValueError("renderer does not accept a changed head")
        samples = _render_production(
            raw, channels, rate, width, frames, start, end,
            after=after_ms / 1000, before=before_ms / 1000,
        )
        # Outer bounds of the rendered region; the 8 ms fades lie inside them.
        return (
            _wav_bytes(channels, width, rate, samples),
            max(0.0, start - before_ms / 1000),
            min(duration, end + after_ms / 1000),
            duration,
        )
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
    return _wav_bytes(channels, width, rate, samples), cut_start, cut_end, duration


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
    renderer: str = LEGACY_RENDERER,
    after_ms: float | None = None,
    before_ms: float | None = None,
) -> tuple[float, float, float]:
    wav, cut_start, cut_end, duration = _render_cut(
        raw, channels, rate, width, frames, start, end, head_ms, tail_ms, renderer,
        after_ms, before_ms,
    )
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_bytes(wav)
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


def _private_sources(args: argparse.Namespace, paired_sources: list[Path]) -> dict[str, Any]:
    return {
        "items_dir": str(args.out.resolve()),
        "manifest": str(args.manifest.resolve()),
        "hypotheses": str(args.hypotheses.resolve()),
        "annotations": str(args.annotations.resolve()),
        "counterparts": [str(path.resolve()) for path in paired_sources],
    }


def _lineage(directory: Path, depth: int = 0, seen: set[Path] | None = None) -> dict[str, Any]:
    if depth >= 64:
        raise ValueError("replay lineage exceeds maximum depth")
    seen = set() if seen is None else seen
    directory = directory.resolve()
    if directory in seen:
        raise ValueError("replay lineage cycle")
    seen.add(directory)
    raw = (directory / "items.json").read_bytes()
    data = load_items(directory)
    sources = data.get("provenance_sources")
    if data.get("schema") != 2 or not isinstance(sources, dict):
        raise ValueError("predecessor lacks verifiable provenance")
    ancestors = data.get("replay_lineage")
    if data.get("paired_with_run_id") is not None:
        if not isinstance(ancestors, dict):
            raise ValueError("predecessor lineage is missing")
        # Unverified predecessors are recorded, not verified, as at the top-level prepare check.
        if data.get("source_identities_verified") is True:
            _validate_lineage(ancestors, data.get("annotation_fingerprints", {}), depth + 1, seen)
    elif ancestors is not None:
        raise ValueError("predecessor lineage is stray")
    return {
        "items_dir": str(directory),
        "items_sha256": hashlib.sha256(raw).hexdigest(),
        "run_id": data["run_id"],
        "sources": sources,
        "annotation_fingerprints": data.get("annotation_fingerprints", {}),
        "ancestors": ancestors,
    }


def _validate_lineage(lineage: Any, current_annotations: dict[str, str],
                      depth: int = 0, seen: set[Path] | None = None) -> None:
    if (depth >= 64 or not isinstance(lineage, dict)
            or not isinstance(lineage.get("items_dir"), str)
            or not Path(lineage["items_dir"]).is_absolute()
            or not isinstance(lineage.get("items_sha256"), str)
            or not re.fullmatch(r"[0-9a-f]{64}", lineage["items_sha256"])
            or not isinstance(lineage.get("run_id"), str)
            or not isinstance(lineage.get("annotation_fingerprints"), dict)):
        raise ValueError("invalid or excessive replay lineage")
    seen = set() if seen is None else seen
    directory = Path(lineage.get("items_dir", "")).resolve()
    if directory in seen:
        raise ValueError("replay lineage cycle")
    seen.add(directory)
    raw = (directory / "items.json").read_bytes()
    if hashlib.sha256(raw).hexdigest() != lineage.get("items_sha256"):
        raise ValueError("predecessor items identity mismatch")
    data = load_items(directory)
    if data.get("source_identities_verified") is not True:
        raise ValueError("predecessor source identities are unverified")
    if data.get("run_id") != lineage.get("run_id"):
        raise ValueError("predecessor run identity mismatch")
    sources = lineage.get("sources")
    if (
        not isinstance(sources, dict)
        or set(sources) != {"items_dir", "manifest", "hypotheses", "annotations", "counterparts"}
        or any(not isinstance(sources.get(key), str) or not Path(sources[key]).is_absolute()
               for key in ("items_dir", "manifest", "hypotheses", "annotations"))
        or not isinstance(sources.get("counterparts"), list)
        or any(not isinstance(path, str) or not Path(path).is_absolute()
               for path in sources["counterparts"])
        or data.get("provenance_sources") != sources
    ):
        raise ValueError("predecessor provenance is missing")
    manifest_path = Path(sources["manifest"])
    hypotheses_path = Path(sources["hypotheses"])
    annotations_dir = Path(sources["annotations"])
    manifest = load_manifest(manifest_path)
    dataset = fingerprint(manifest)
    if (hashlib.sha256(manifest_path.read_bytes()).hexdigest() != data["dataset_id"]
            or dataset != data.get("dataset_fingerprint")
            or hashlib.sha256(hypotheses_path.read_bytes()).hexdigest() != data["hypotheses_id"]):
        raise ValueError("predecessor source identity mismatch")
    run_path = hypotheses_path.parent / "run.json"
    run_hash = hashlib.sha256(run_path.read_bytes()).hexdigest() if run_path.is_file() else None
    if run_hash != data.get("run_metadata_id"):
        raise ValueError("predecessor run metadata mismatch")
    metadata = _json(run_path) if run_path.is_file() else None
    run_binding(metadata, dataset, data["hypotheses_id"], required=True)
    clips = {clip["clip_id"]: clip for clip in manifest["clips"]}
    primary = _hypotheses(hypotheses_path)
    annotation_records: dict[str, dict[str, Any]] = {}
    fingerprints = lineage.get("annotation_fingerprints")
    if not isinstance(fingerprints, dict) or fingerprints != data.get("annotation_fingerprints"):
        raise ValueError("predecessor annotation provenance is missing")
    for item in data["items"]:
        cid = item["clip_id"]
        clip = clips.get(cid)
        if clip is None or clip["source_sha256"].lower() != item["original_sha256"]:
            raise ValueError("predecessor audio identity mismatch")
        ann = load_annotation(annotations_dir / f"{cid}.json", clip["duration_seconds"])
        if ann.get("clip_id") != cid or ann.get("status") != "complete":
            raise ValueError("predecessor annotation is incomplete")
        clip_binding(ann, clip, dataset, required=True)
        if fingerprint(ann) != fingerprints.get(cid):
            raise ValueError("predecessor annotation identity mismatch")
        annotation_records[cid] = ann
        if cid in current_annotations and current_annotations[cid] != fingerprints.get(cid):
            raise ValueError("predecessor annotation differs from current revision")
        for suffix, identity in (("orig", item["original_sha256"]), ("cut", item["cut_sha256"])):
            audio = directory / "audio" / f"{item['item_id']}_{suffix}.wav"
            if hashlib.sha256(audio.read_bytes()).hexdigest() != identity:
                raise ValueError("predecessor prepared audio identity mismatch")
        hyp = primary.get(cid)
        if not isinstance(hyp, dict) or hyp.get("mode") != data["mode"]:
            raise ValueError("predecessor hypothesis is missing or has wrong mode")
        clip_binding(hyp, clip, dataset, required=True)
        if data["mode"] == "reference-aligned":
            reference_binding(hyp, ann, required=True)
        words = hyp.get("words")
        index = item["word_index"]
        if (not isinstance(words, list) or index >= len(words)
                or any(not isinstance(word, dict) for word in words)
                or _sequence(words) != item["sequence_id"]
                or tokens(str(words[index].get("word", ""))) != tokens(item["word"])
                or words[index].get("start") != item["start"]
                or words[index].get("end") != item["end"]
                or not _valid_interval(words[index], item["clip_duration"])
                or sum(ch.isalpha() for ch in str(words[index].get("word", ""))) < data["min_letters"]):
            raise ValueError("predecessor item does not match selected hypothesis")
    expected_counterparts = data.get("counterparts", [])
    paths = sources.get("counterparts")
    if not isinstance(paths, list) or len(paths) != len(expected_counterparts):
        raise ValueError("predecessor counterpart provenance is missing")
    counterparts = []
    for path, identity in zip(paths, expected_counterparts, strict=True):
        if not isinstance(identity, dict) or not isinstance(identity.get("hypotheses_id"), str):
            raise ValueError("invalid predecessor counterpart identity")
        p = Path(path)
        run = p.parent / "run.json"
        counterpart_hash = hashlib.sha256(p.read_bytes()).hexdigest()
        if counterpart_hash != identity["hypotheses_id"]:
            raise ValueError("predecessor counterpart identity mismatch")
        if (hashlib.sha256(run.read_bytes()).hexdigest() if run.is_file() else None) != identity["run_metadata_id"]:
            raise ValueError("predecessor counterpart identity mismatch")
        run_binding(_json(run) if run.is_file() else None, dataset, counterpart_hash, required=True)
        counterparts.append(_hypotheses(p))
    for item in data["items"]:
        clip = clips[item["clip_id"]]
        index = item["word_index"]
        for counterpart in counterparts:
            record = counterpart.get(item["clip_id"])
            if not isinstance(record, dict) or record.get("mode") != data["mode"]:
                raise ValueError("predecessor counterpart missing or wrong mode")
            clip_binding(record, clip, dataset, required=True)
            if data["mode"] == "reference-aligned":
                reference_binding(record, annotation_records[item["clip_id"]], required=True)
            words = record.get("words")
            if (not isinstance(words, list) or index >= len(words)
                    or any(not isinstance(word, dict) for word in words)
                    or _sequence(words) != item["sequence_id"]
                    or not _valid_interval(words[index], item["clip_duration"])
                    or tokens(str(words[index].get("word", ""))) != tokens(item["word"])
                    or sum(ch.isalpha() for ch in str(words[index].get("word", ""))) < data["min_letters"]):
                raise ValueError("predecessor counterpart differs from selected item")
    if "ancestors" not in lineage:
        raise ValueError("predecessor lineage is incomplete")
    ancestor = lineage["ancestors"]
    if data.get("paired_with_run_id") is None:
        if data.get("replay_lineage") is not None:
            raise ValueError("predecessor lineage is stray")
    elif not isinstance(data.get("replay_lineage"), dict):
        raise ValueError("predecessor lineage is missing")
    if ancestor != data.get("replay_lineage"):
        raise ValueError("predecessor lineage mismatch")
    if data.get("paired_with_run_id") is not None:
        if data["paired_with_run_id"] != ancestor.get("run_id"):
            raise ValueError("predecessor lineage run mismatch")
        ancestor_items = load_items(Path(ancestor.get("items_dir", "")))
        selected = lambda d: {
            (i["clip_id"], i["word_index"], i["sequence_id"], i["original_sha256"])
            for i in d["items"]
        }
        if (ancestor_items["dataset_id"] != data["dataset_id"]
                or ancestor_items["mode"] != data["mode"]
                or selected(ancestor_items) != selected(data)):
            raise ValueError("predecessor selection lineage differs")
        edge_annotations = data.get("annotation_fingerprints")
        _validate_lineage(ancestor, edge_annotations, depth + 1, seen)


def _lineage_lock_dirs(lineage: Any, depth: int = 0,
                       seen: set[Path] | None = None) -> list[Path]:
    """Enumerate every annotation directory a lineage verifier can read."""
    if (depth >= 64 or not isinstance(lineage, dict)
            or not isinstance(lineage.get("items_dir"), str)
            or not Path(lineage["items_dir"]).is_absolute()
            or not isinstance(lineage.get("items_sha256"), str)
            or not re.fullmatch(r"[0-9a-f]{64}", lineage["items_sha256"])
            or not isinstance(lineage.get("run_id"), str)
            or not isinstance(lineage.get("annotation_fingerprints"), dict)):
        raise ValueError("invalid or excessive replay lineage")
    seen = set() if seen is None else seen
    directory = Path(lineage["items_dir"]).resolve()
    if directory in seen:
        raise ValueError("replay lineage cycle")
    seen.add(directory)
    sources = lineage.get("sources")
    if (not isinstance(sources, dict)
            or set(sources) != {"items_dir", "manifest", "hypotheses", "annotations", "counterparts"}
            or any(not isinstance(sources.get(key), str) or not Path(sources[key]).is_absolute()
                   for key in ("items_dir", "manifest", "hypotheses", "annotations"))
            or not isinstance(sources.get("counterparts"), list)
            or any(not isinstance(path, str) or not Path(path).is_absolute()
                   for path in sources["counterparts"])):
        raise ValueError("predecessor provenance is missing")
    dirs = [Path(sources["annotations"]).resolve()]
    ancestor = lineage.get("ancestors")
    if ancestor is not None:
        dirs.extend(_lineage_lock_dirs(ancestor, depth + 1, seen))
    return dirs


def _lineage_conditions_sample(lineage: Any, depth: int = 0) -> bool | None:
    """Walk a recorded replay chain: True if a predecessor was counterpart-conditioned,
    False if every recorded predecessor is known unconditioned, None if the chain is
    unreadable or too deep to establish either."""
    if (
        depth >= 64
        or not isinstance(lineage, dict)
        or not isinstance(lineage.get("sources"), dict)
        or not isinstance(lineage["sources"].get("counterparts"), list)
        or "ancestors" not in lineage
    ):
        return None
    if lineage["sources"]["counterparts"]:
        return True
    if lineage["ancestors"] is None:
        return False
    return _lineage_conditions_sample(lineage["ancestors"], depth + 1)


def _inherited_conditioning(items_file: dict[str, Any]) -> bool | None:
    """Conditioning recorded by replay ancestors; None when that lineage is not established.

    An original must carry no lineage; a replay must carry lineage whose run identity
    matches its recorded predecessor link.
    """
    if "replay_lineage" not in items_file or "paired_with_run_id" not in items_file:
        return None
    lineage = items_file["replay_lineage"]
    if items_file["paired_with_run_id"] is None:
        return False if lineage is None else None
    if not isinstance(lineage, dict) or lineage.get("run_id") != items_file["paired_with_run_id"]:
        return None
    return _lineage_conditions_sample(lineage)


def _selection_conditioned(items_file: dict[str, Any]) -> bool | None:
    """Conditioning of a prepared sample; None when recorded evidence does not establish it.

    True needs own counterparts or a conditioned replay ancestor. False needs an
    unconditioned original, or a replay whose full recorded chain is unconditioned.
    Missing keys, stray or absent lineage, and unreadable lineage are not established.
    """
    counterparts = items_file.get("counterparts")
    own = bool(counterparts) if isinstance(counterparts, list) else None
    inherited = _inherited_conditioning(items_file)
    if own is True or inherited is True:
        return True
    if own is False and inherited is False:
        return False
    return None


def _paired_selection_rule(conditioned: bool | None, verified: bool) -> str:
    """Rule text; unverified (pilot) samples state their marker as recorded, not verified."""
    basis = "recorded provenance" if verified else "recorded, unverified provenance"
    if conditioned is True:
        restriction = (
            "paired selection is restricted to clips where all compared runs produced "
            "the same normalized word sequence"
        )
        if verified:
            return f"{restriction}; this conditions the sample"
        return (
            f"{basis} states that {restriction}; if that provenance is accurate, "
            "this conditions the sample"
        )
    if conditioned is False:
        return (
            f"{basis} {'establishes' if verified else 'states'} no paired selection for this sample; the "
            "same-normalized-sequence restriction applies only where "
            "paired_selection_conditions_sample is true"
        )
    return (
        "paired selection is not established for this sample; whether the "
        "same-normalized-sequence restriction applied is not established"
    )


def _replay_lock_snapshot(directory: Path) -> tuple[str, tuple[str, ...]]:
    raw = (directory / "items.json").read_bytes()
    data = load_items(directory)
    if data.get("schema") != 2 or not isinstance(data.get("provenance_sources"), dict):
        raise ValueError("predecessor lacks verifiable provenance")
    source = data["provenance_sources"].get("annotations")
    if not isinstance(source, str) or not Path(source).is_absolute():
        raise ValueError("predecessor annotation directory is missing")
    dirs = [Path(source).resolve()]
    lineage = data.get("replay_lineage")
    if data.get("paired_with_run_id") is not None:
        dirs.extend(_lineage_lock_dirs(lineage))
    return hashlib.sha256(raw).hexdigest(), tuple(sorted({str(p) for p in dirs}, key=str.casefold))


def _summary_lineage_snapshot(items_dir: Path) -> tuple[str, tuple[str, ...]]:
    raw = (items_dir / "items.json").read_bytes()
    data = load_items(items_dir)
    dirs: list[Path] = []
    if data.get("paired_with_run_id") is not None:
        dirs.extend(_lineage_lock_dirs(data.get("replay_lineage")))
    return hashlib.sha256(raw).hexdigest(), tuple(sorted({str(p) for p in dirs}, key=str.casefold))


def _valid_interval(word: dict[str, Any], duration: float) -> bool:
    start, end = word.get("start"), word.get("end")
    return (
        all(
            isinstance(t, (int, float)) and not isinstance(t, bool) and math.isfinite(t)
            for t in (start, end)
        )
        and 0 <= start < end <= duration
    )


def _prepare(args: argparse.Namespace) -> dict[str, Any]:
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
    renderer = getattr(args, "cut_renderer", LEGACY_RENDERER)
    if renderer not in RENDERERS:
        raise ValueError("unknown cut renderer")
    max_extra_ms = getattr(args, "max_extra_ms", 60)
    max_head_extra_ms = getattr(args, "max_head_extra_ms", 60)
    guard_ms = getattr(args, "guard_ms", None)
    if renderer in (NEIGHBOR_RENDERER, NEIGHBOR_HEAD_TAIL_RENDERER) and (
        guard_ms is None
        or type(max_extra_ms) is not int
        or max_extra_ms < 0
        or type(max_head_extra_ms) is not int
        or max_head_extra_ms < 0
        or type(guard_ms) is not int
        or guard_ms < 0
    ):
        raise ValueError("neighbor-bounded renderer requires nonnegative --guard-ms and extra limits")
    if renderer in (
        PRODUCTION_RENDERER, NEIGHBOR_RENDERER, NEIGHBOR_HEAD_TAIL_RENDERER
    ) and (args.head_ms, args.tail_ms) != (
        _PRODUCTION_MARGIN_MS,
        _PRODUCTION_MARGIN_MS,
    ):
        raise ValueError("production renderers require fixed 80 ms margins")
    renderer_record = (
        None if renderer == LEGACY_RENDERER
        else _neighbor_head_tail_record(max_extra_ms, max_head_extra_ms, guard_ms)
        if renderer == NEIGHBOR_HEAD_TAIL_RENDERER
        else _neighbor_record(max_extra_ms, guard_ms)
        if renderer == NEIGHBOR_RENDERER
        else _production_record()
    )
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
    if paired and not _replay_renderer_compatible(paired.get("cut_renderer"), renderer_record):
        raise ValueError("paired cut renderer differs from predecessor")
    requested = {
        (item["clip_id"], item["word_index"]): item for item in paired["items"]
    } if paired else {}
    clips = manifest["clips"]
    if args.limit_clips is not None:
        clips = clips[: args.limit_clips]
    hypotheses = _hypotheses(args.hypotheses)
    counterparts = [_hypotheses(path) for path in paired_sources]
    counterpart_identities = []
    counterpart_runs_verified = []
    for path in paired_sources:
        counterpart_id = hashlib.sha256(path.read_bytes()).hexdigest()
        run_path = path.parent / "run.json"
        run = _json(run_path) if run_path.is_file() else None
        counterpart_runs_verified.append(run_binding(run, dataset, counterpart_id))
        counterpart_identities.append({
            "hypotheses_id": counterpart_id,
            "run_metadata_id": hashlib.sha256(run_path.read_bytes()).hexdigest()
            if run_path.is_file() else None,
        })
    if paired and paired.get("source_identities_verified") is not True:
        selected_identities_verified = False
    rng = random.Random(args.seed)
    selected: list[dict[str, Any]] = []
    audio_by_clip: dict[str, tuple[bytes, bytes, int, int, int, int]] = {}
    eligible_total = 0
    skipped: Counter[str] = Counter()
    target_exclusions: Counter[str] = Counter()
    annotation_fingerprints: dict[str, str] = {}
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
        annotation_fingerprints[cid] = fingerprint(annotation)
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
        comparison_reason = None
        comparison_verified = True
        for other in counterparts:
            comparison = other.get(cid, {})
            if not comparison:
                comparison_reason = "counterpart missing"
                break
            if comparison:
                comparison_verified &= clip_binding(comparison, clip, dataset)
                if args.mode == "reference-aligned" and comparison.get("mode") == args.mode:
                    comparison_verified &= reference_binding(comparison, annotation)
            other_words = comparison.get("words")
            if comparison.get("mode") != args.mode:
                comparison_reason = "counterpart wrong mode"
                break
            if not isinstance(other_words, list):
                comparison_reason = "counterpart missing"
                break
            if (
                any(not isinstance(word, dict) for word in other_words)
                or _sequence(other_words) != sequence_id
            ):
                comparison_reason = "differing normalized word sequence"
                break
            comparison_words.append(other_words)
        if len(comparison_words) != len(counterparts):
            skipped[comparison_reason or "counterpart missing"] += 1
            continue
        choices = []
        for index, word in enumerate(words):
            start, end = word.get("start"), word.get("end")
            if not _valid_interval(word, duration) or any(
                index >= len(other) or not _valid_interval(other[index], duration)
                for other in comparison_words
            ):
                target_exclusions["invalid or absent timing"] += 1
                continue
            if args.mode == "reference-aligned":
                if annotation is None or index >= len(annotation["words"]):
                    target_exclusions["filler or uncertain reference word"] += 1
                    continue
                reference_word = annotation["words"][index]
                if reference_word["filler"] or reference_word["uncertain"]:
                    target_exclusions["filler or uncertain reference word"] += 1
                    continue
                text = reference_word["text"]
            else:
                text = word.get("word")
            if not isinstance(text, str):
                target_exclusions["below minimum letters"] += 1
                continue
            normalized = tokens(text)
            if (
                sum(character.isalpha() for character in text) < args.min_letters
                or not normalized
            ):
                target_exclusions["below minimum letters"] += 1
                continue
            if any(token in FILLERS for token in normalized):
                target_exclusions["filler or uncertain reference word"] += 1
                continue
            if args.mode == "asr" and any(
                not isinstance(other[index].get("word"), str)
                or sum(c.isalpha() for c in other[index]["word"]) < args.min_letters
                for other in comparison_words
            ):
                target_exclusions["below minimum letters"] += 1
                continue
            if paired:
                counterpart = requested.get((cid, index))
                if (
                    counterpart is None
                    or counterpart["sequence_id"] != sequence_id
                    or counterpart["original_sha256"] != original_sha256
                    or tokens(counterpart["word"]) != normalized
                ):
                    target_exclusions["not requested by predecessor/not equivalent"] += 1
                    continue
                if counterpart["start"] != start or counterpart["end"] != end:
                    raise ValueError("paired target interval differs from predecessor")
            choices.append((index, text, float(start), float(end)))
        eligible_total += len(choices)
        rng.shuffle(choices)
        if not paired:
            choices = choices[: args.targets_per_clip]
        choices.sort(key=lambda item: item[2])
        if choices:
            selected_identities_verified &= (
                hypothesis_bound and annotation_bound and reference_bound
                and comparison_verified and all(counterpart_runs_verified)
            )
            audio_by_clip[cid] = (original, raw, channels, rate, width, frames)
        for index, text, start, end in choices:
            next_word = words[index + 1] if index + 1 < len(words) else None
            tail_seconds, tail_class = (
                neighbor_bounded_tail_seconds(
                    end, next_word, duration, max_extra_ms, guard_ms,
                    is_last=index + 1 == len(words),
                )
                if renderer in (NEIGHBOR_RENDERER, NEIGHBOR_HEAD_TAIL_RENDERER)
                else (_BASELINE_MARGIN_SECONDS, "")
            )
            previous_word = words[index - 1] if index > 0 else None
            head_seconds, head_class = (
                neighbor_bounded_head_seconds(
                    start, previous_word, duration, max_head_extra_ms, guard_ms,
                    is_first=index == 0,
                )
                if renderer == NEIGHBOR_HEAD_TAIL_RENDERER
                else (_BASELINE_MARGIN_SECONDS, "")
            )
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
                    "tail_ms": tail_seconds * 1000,
                    "tail_class": tail_class,
                    "tail_clamped": end + tail_seconds > duration,
                    "head_ms": head_seconds * 1000,
                    "head_class": head_class,
                }
            )
    if paired and len(selected) != len(requested):
        raise ValueError("paired targets unavailable or not equivalent")
    predecessor_lineage = _lineage(paired_path) if paired_path else None
    if predecessor_lineage:
        if paired.get("source_identities_verified") is True:
            _validate_lineage(
                predecessor_lineage, {
                    item["clip_id"]: annotation_fingerprints[item["clip_id"]]
                    for item in selected
                }
            )
        else:
            selected_identities_verified = False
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
            renderer=renderer,
            after_ms=target.get("tail_ms", _PRODUCTION_MARGIN_MS),
            before_ms=target.get("head_ms", _PRODUCTION_MARGIN_MS),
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
                **(
                    {
                        "tail_ms": target["tail_ms"],
                        "tail_class": target["tail_class"],
                        "tail_clamped": target["tail_clamped"],
                    }
                    if renderer in (NEIGHBOR_RENDERER, NEIGHBOR_HEAD_TAIL_RENDERER) else {}
                ),
                **(
                    {
                        "head_ms": target["head_ms"],
                        "head_class": target["head_class"],
                    }
                    if renderer == NEIGHBOR_HEAD_TAIL_RENDERER else {}
                ),
            }
        )
    result = {
        "schema": 2,
        "dataset_id": dataset_id,
        "dataset_fingerprint": dataset,
        "hypotheses_id": hypotheses_id,
        "source_identities_verified": run_verified and selected_identities_verified,
        "run_metadata_id": (
            hashlib.sha256(run_metadata.read_bytes()).hexdigest()
            if run_metadata.is_file() else None
        ),
        "counterparts": counterpart_identities,
        "paired_with_run_id": paired.get("run_id") if paired else None,
        "provenance_sources": _private_sources(args, paired_sources),
        "replay_lineage": predecessor_lineage,
        "annotation_fingerprints": {
            cid: annotation_fingerprints[cid]
            for cid in {item["clip_id"] for item in selected}
        },
        "exclusions": {
            "clips": dict(skipped),
            "targets": dict(target_exclusions),
            "counterparts": len(counterparts),
        },
        "mode": args.mode,
        "head_ms": args.head_ms,
        "tail_ms": args.tail_ms,
        "seed": args.seed,
        "min_letters": args.min_letters,
        "english_annotations": True,
        "run_id": secrets.token_hex(8),
        "items": items,
    }
    if renderer_record is not None:
        result["cut_renderer"] = renderer_record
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


def prepare(args: argparse.Namespace) -> dict[str, Any]:
    if args.annotations is None:
        return _prepare(args)
    paired_path = getattr(args, "paired_with", None)
    snapshot = _replay_lock_snapshot(paired_path) if paired_path else None
    directories = [args.annotations]
    if snapshot:
        directories.extend(Path(value) for value in snapshot[1])
    with record_locks(directories):
        if paired_path and _replay_lock_snapshot(paired_path) != snapshot:
            raise ValueError("replay lineage changed while acquiring record locks")
        return _prepare(args)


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
        if "run_metadata_id" not in data:
            raise ValueError("missing run metadata identity")
        metadata_id = data["run_metadata_id"]
        if metadata_id is not None and (
            not isinstance(metadata_id, str) or not re.fullmatch(r"[0-9a-f]{64}", metadata_id)
        ):
            raise ValueError("invalid run metadata identity")
        for field in ("dataset_id", "hypotheses_id"):
            if not isinstance(data.get(field), str) or not re.fullmatch(
                r"[0-9a-f]{64}", data[field]
            ):
                raise ValueError("invalid listening identity")
        if "dataset_fingerprint" in data and (
            not isinstance(data["dataset_fingerprint"], str)
            or not re.fullmatch(r"[0-9a-f]{64}", data["dataset_fingerprint"])
        ):
            raise ValueError("invalid dataset fingerprint")
        if "annotation_fingerprints" in data:
            fingerprints = data["annotation_fingerprints"]
            if not isinstance(fingerprints, dict) or any(
                not isinstance(cid, str) or not re.fullmatch(r"c\d{4,}", cid)
                or not isinstance(value, str) or not re.fullmatch(r"[0-9a-f]{64}", value)
                for cid, value in fingerprints.items()
            ):
                raise ValueError("invalid annotation fingerprints")
        if "counterparts" in data:
            counterparts = data["counterparts"]
            if not isinstance(counterparts, list) or any(
                not isinstance(entry, dict)
                or not isinstance(entry.get("hypotheses_id"), str)
                or not re.fullmatch(r"[0-9a-f]{64}", entry["hypotheses_id"])
                or entry.get("run_metadata_id") is not None
                and (
                    not isinstance(entry["run_metadata_id"], str)
                    or not re.fullmatch(r"[0-9a-f]{64}", entry["run_metadata_id"])
                )
                for entry in counterparts
            ):
                raise ValueError("invalid counterpart identities")
        if "paired_with_run_id" in data and data["paired_with_run_id"] is not None and (
            not isinstance(data["paired_with_run_id"], str)
            or not data["paired_with_run_id"]
        ):
            raise ValueError("invalid predecessor run identity")
    if data["schema"] == 2:
        if "cut_renderer" in data and not _valid_renderer(
            data["cut_renderer"], data["head_ms"], data["tail_ms"]
        ):
            raise ValueError("invalid cut renderer")
    elif "cut_renderer" in data:
        raise ValueError("invalid cut renderer")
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
            record = data.get("cut_renderer")
            if isinstance(record, dict) and record.get("name") in (
                NEIGHBOR_RENDERER, NEIGHBOR_HEAD_TAIL_RENDERER
            ):
                tail = item.get("tail_ms")
                maximum = record["max_extra_ms"]
                tail_class = item.get("tail_class")
                valid_tail_class = (
                    isinstance(tail, (int, float))
                    and not isinstance(tail, bool)
                    and math.isfinite(tail)
                    and isinstance(tail_class, str)
                    and (
                        tail_class == "final"
                        and tail == _PRODUCTION_MARGIN_MS + maximum
                        or tail_class == "bounded-shortened"
                        and tail < _PRODUCTION_MARGIN_MS
                        or tail_class == "bounded-baseline-range"
                        and tail == _PRODUCTION_MARGIN_MS
                        or tail_class == "bounded-extended"
                        and _PRODUCTION_MARGIN_MS < tail <= _PRODUCTION_MARGIN_MS + maximum
                        or tail_class in {"next-untimed", "next-invalid"}
                        and tail == _PRODUCTION_MARGIN_MS
                    )
                )
                if (
                    not isinstance(tail, (int, float))
                    or isinstance(tail, bool)
                    or not math.isfinite(tail)
                    or not 0 <= tail <= _PRODUCTION_MARGIN_MS + maximum
                    or not valid_tail_class
                    or type(item.get("tail_clamped")) is not bool
                    or item["tail_clamped"]
                    != (item["end"] + tail / 1000 > item["clip_duration"])
                ):
                    raise ValueError("invalid neighbor-bounded item metadata")
                if record["name"] == NEIGHBOR_HEAD_TAIL_RENDERER:
                    head = item.get("head_ms")
                    head_class = item.get("head_class")
                    maximum_head = record["max_head_extra_ms"]
                    valid_head_class = isinstance(head, (int, float)) and not isinstance(
                        head, bool
                    ) and math.isfinite(head) and (
                        head_class == "head-first-word"
                        and head == _PRODUCTION_MARGIN_MS + maximum_head
                        or head_class == "head-bounded-shortened"
                        and head < _PRODUCTION_MARGIN_MS
                        or head_class == "head-bounded-baseline-range"
                        and head == _PRODUCTION_MARGIN_MS
                        or head_class == "head-bounded-extended"
                        and _PRODUCTION_MARGIN_MS < head <= _PRODUCTION_MARGIN_MS + maximum_head
                        or head_class in {"head-previous-untimed", "head-previous-invalid"}
                        and head == _PRODUCTION_MARGIN_MS
                    )
                    if (
                        not isinstance(head, (int, float))
                        or isinstance(head, bool)
                        or not math.isfinite(head)
                        or not 0 <= head <= _PRODUCTION_MARGIN_MS + maximum_head
                        or not valid_head_class
                    ):
                        raise ValueError("invalid neighbor-bounded item metadata")
    return data


def verify_cut_renders(items_dir: Path) -> int:
    """Verify each prepared cut against its original audio and recorded parameters.

    Research reproduction check. The stored ``_cut.wav`` is hashed against
    ``cut_sha256``; the cut is then re-rendered in memory from the original and the
    recorded parameters and must reproduce the stored bytes and recorded interval.
    The comparison is of full WAV file bytes, headers included, as written by the
    runtime's ``wave`` module, so a match also depends on a compatible Python and
    ``wave`` output, not only on the PCM samples. Nothing is written. Raises
    ValueError on any mismatch and otherwise returns the number of verified items.
    It buffers one item at a time: the original, the stored cut and the re-rendered
    WAV are held in memory together, with no memory bound implied.
    """
    data = load_items(items_dir)
    if data["schema"] != 2:
        raise ValueError("cut re-render verification requires schema 2 items")
    renderer_record = data.get("cut_renderer")
    renderer = LEGACY_RENDERER if renderer_record is None else renderer_record["name"]
    for item in data["items"]:
        original = (items_dir / "audio" / f"{item['item_id']}_orig.wav").read_bytes()
        if hashlib.sha256(original).hexdigest() != item["original_sha256"]:
            raise ValueError("prepared original audio identity mismatch")
        stored = (items_dir / "audio" / f"{item['item_id']}_cut.wav").read_bytes()
        if hashlib.sha256(stored).hexdigest() != item["cut_sha256"]:
            raise ValueError("prepared cut identity mismatch")
        raw, channels, rate, width, frames = _pcm_data(original)
        rendered, cut_start, cut_end, duration = _render_cut(
            raw,
            channels,
            rate,
            width,
            frames,
            item["start"],
            item["end"],
            data["head_ms"],
            data["tail_ms"],
            renderer=renderer,
            after_ms=item.get("tail_ms", _PRODUCTION_MARGIN_MS),
            before_ms=item.get("head_ms", _PRODUCTION_MARGIN_MS),
        )
        if rendered != stored or (cut_start, cut_end, duration) != (
            item["cut_start"],
            item["cut_end"],
            item["clip_duration"],
        ):
            raise ValueError("re-rendered cut does not match prepared cut")
    return len(data["items"])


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


def _summarize(args: argparse.Namespace) -> dict[str, Any]:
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
    if any(os.path.lexists(path) for path in output_paths):
        raise ValueError("aggregate output already exists")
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
    elif "cut_renderer" in items_file:
        raise ValueError("invalid cut renderer")
    if args.label == "held-out" and items_file.get("source_identities_verified") is not True:
        raise ValueError("held-out summaries require verified dataset/audio and hypothesis run identities")
    freshness_options = (
        getattr(args, "manifest", None), getattr(args, "hypotheses", None),
        getattr(args, "annotations", None),
    )
    paired_paths = getattr(args, "paired_hypotheses", None) or []
    if args.label == "held-out" and (
        any(path is None for path in freshness_options)
        or "dataset_fingerprint" not in items_file
        or "annotation_fingerprints" not in items_file
        or "counterparts" not in items_file
        or "replay_lineage" not in items_file
        or "paired_with_run_id" not in items_file
    ):
        raise ValueError("held-out items lack fresh identities; re-prepare with current inputs")
    if any(path is not None for path in freshness_options) or paired_paths:
        if any(path is None for path in freshness_options):
            raise ValueError("freshness validation requires --manifest, --hypotheses, and --annotations")
        manifest_path, hypotheses_path, annotations_dir = freshness_options
        manifest = load_manifest(manifest_path)
        dataset = fingerprint(manifest)
        if hashlib.sha256(manifest_path.read_bytes()).hexdigest() != items_file["dataset_id"]:
            raise ValueError("manifest identity mismatch")
        if items_file.get("dataset_fingerprint") != dataset:
            raise ValueError("dataset fingerprint mismatch")
        if hashlib.sha256(hypotheses_path.read_bytes()).hexdigest() != items_file["hypotheses_id"]:
            raise ValueError("hypothesis identity mismatch")
        run_path = hypotheses_path.parent / "run.json"
        run_id = hashlib.sha256(run_path.read_bytes()).hexdigest() if run_path.is_file() else None
        if run_id != items_file.get("run_metadata_id"):
            raise ValueError("hypothesis run identity mismatch")
        manifest_clips = {clip["clip_id"]: clip for clip in manifest["clips"]}
        annotation_fingerprints = items_file.get("annotation_fingerprints", {})
        if args.label == "held-out" and set(annotation_fingerprints) != {
            item["clip_id"] for item in items_file["items"]
        }:
            raise ValueError("annotation identities are incomplete; re-prepare")
        for item in items_file["items"]:
            clip = manifest_clips.get(item["clip_id"])
            if clip is None or item["original_sha256"] != clip["source_sha256"].lower():
                raise ValueError("prepared audio identity mismatch")
            audio_dir = args.items_dir / "audio"
            for suffix, identity in (
                ("orig", item["original_sha256"]),
                ("cut", item["cut_sha256"]),
            ):
                audio_path = audio_dir / f"{item['item_id']}_{suffix}.wav"
                try:
                    actual_identity = hashlib.sha256(audio_path.read_bytes()).hexdigest()
                except OSError as error:
                    raise ValueError("prepared audio is missing or unreadable") from error
                if actual_identity != identity:
                    raise ValueError("prepared audio identity mismatch")
            annotation = load_annotation(
                annotations_dir / f"{item['clip_id']}.json", clip["duration_seconds"]
            )
            if annotation["clip_id"] != item["clip_id"] or annotation["status"] != "complete":
                raise ValueError("current annotation is incomplete")
            if fingerprint(annotation) != annotation_fingerprints.get(item["clip_id"]):
                raise ValueError("annotation identity mismatch")
        expected = items_file.get("counterparts", [])
        if len(expected) != len(paired_paths):
            raise ValueError("counterpart identities do not match; re-prepare")
        for path, identity in zip(paired_paths, expected, strict=True):
            hyp_id = hashlib.sha256(path.read_bytes()).hexdigest()
            counterpart_run = path.parent / "run.json"
            run_hash = hashlib.sha256(counterpart_run.read_bytes()).hexdigest() if counterpart_run.is_file() else None
            if hyp_id != identity["hypotheses_id"] or run_hash != identity["run_metadata_id"]:
                raise ValueError("counterpart identity mismatch")
    if args.label == "held-out":
        lineage = items_file["replay_lineage"]
        if items_file["paired_with_run_id"] is None:
            if lineage is not None:
                raise ValueError("held-out original carries unexpected replay lineage")
        else:
            if not isinstance(lineage, dict):
                raise ValueError("held-out replay lacks verifiable lineage")
            if lineage.get("run_id") != items_file["paired_with_run_id"]:
                raise ValueError("held-out replay lineage run mismatch")
            _validate_lineage(lineage, items_file.get("annotation_fingerprints", {}))
            predecessor = load_items(Path(lineage["items_dir"]))
            if not _replay_renderer_compatible(
                predecessor.get("cut_renderer"), items_file.get("cut_renderer")
            ):
                raise ValueError("held-out replay cut renderer differs from predecessor")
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

    conditioned = _selection_conditioned(items_file)
    if args.label == "held-out" and conditioned is None:
        raise ValueError("held-out conditioning is not established; re-prepare with current inputs")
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
            "paired_selection_conditions_sample": conditioned,
            "paired_selection_rule": _paired_selection_rule(
                conditioned, items_file.get("source_identities_verified") is True
            ),
        },
        "selection": items_file.get("exclusions", {}),
    }
    if items_file.get("cut_renderer") is not None:
        # Legacy aggregates carry no marker; absence means the legacy renderer.
        aggregate["markers"]["cut_renderer"] = items_file["cut_renderer"]["name"]
    _privacy_check(aggregate)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    _exclusive_json(args.out, aggregate)
    if args.markdown:
        args.markdown.parent.mkdir(parents=True, exist_ok=True)
        _atomic_text(
            args.markdown,
            "# Listening cut aggregate\n\n```json\n"
            + json.dumps(aggregate, indent=2)
            + "\n```\n",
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


def summarize(args: argparse.Namespace) -> dict[str, Any]:
    judgments = getattr(args, "judgments_dir", None) or args.items_dir / "judgments"
    directories = [judgments]
    annotations = getattr(args, "annotations", None)
    if annotations is not None:
        directories.append(annotations)
    replay_snapshot = None
    if args.label == "held-out":
        replay_snapshot = _summary_lineage_snapshot(args.items_dir)
        directories.extend(Path(value) for value in replay_snapshot[1])
    with record_locks(directories):
        if replay_snapshot is not None and _summary_lineage_snapshot(args.items_dir) != replay_snapshot:
            raise ValueError("replay lineage changed while acquiring record locks")
        return _summarize(args)


def _atomic_text(path: Path, value: str) -> None:
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(
            "w", encoding="utf-8", dir=path.parent, suffix=".tmp", delete=False
        ) as output:
            temporary = output.name
            output.write(value)
            output.flush()
            os.fsync(output.fileno())
        os.link(temporary, path)
    finally:
        if temporary and os.path.exists(temporary):
            os.unlink(temporary)


def _exclusive_json(path: Path, value: Any) -> None:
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
        os.link(temporary, path)
    finally:
        if temporary and os.path.exists(temporary):
            os.unlink(temporary)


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
    prep.add_argument("--cut-renderer", choices=RENDERERS, default=LEGACY_RENDERER)
    prep.add_argument("--max-extra-ms", type=int, default=60)
    prep.add_argument("--max-head-extra-ms", type=int, default=60)
    prep.add_argument("--guard-ms", type=int)
    verify = commands.add_parser("verify-renders")
    verify.add_argument("--items-dir", required=True, type=Path)
    summary = commands.add_parser("summarize")
    summary.add_argument("--items-dir", required=True, type=Path)
    summary.add_argument("--judgments-dir", type=Path)
    summary.add_argument("--out", required=True, type=Path)
    summary.add_argument("--markdown", type=Path)
    summary.add_argument("--label", required=True, choices=("pilot", "held-out"))
    summary.add_argument("--protocol-revision", required=True)
    summary.add_argument("--manifest", type=Path)
    summary.add_argument("--hypotheses", type=Path)
    summary.add_argument("--annotations", type=Path)
    summary.add_argument("--paired-hypotheses", type=Path, action="append")
    args = parser.parse_args(argv)
    try:
        if args.command == "prepare":
            prepare(args)
        elif args.command == "summarize":
            summarize(args)
        else:
            verified = verify_cut_renders(args.items_dir)
            print(json.dumps({"items_verified": verified}, sort_keys=True))
        return 0
    except (OSError, ValueError, wave.Error, json.JSONDecodeError) as error:
        detail = str(error) if isinstance(error, ValueError) else type(error).__name__
        print(f"listen cuts failed: {detail}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
