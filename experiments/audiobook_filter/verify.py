"""Locally verify a censored audiobook and prepare a private listening kit."""

from __future__ import annotations

import argparse
import difflib
import hashlib
import json
import math
import os
import random
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable, cast

import numpy as np

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from experiments.audiobook_filter.censor import compare_format_tags
from experiments.audiobook_filter.wordmatch import find_matches, load_wordlist


def _hash(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _capture(command: list[str]) -> bytes:
    result = subprocess.run(command, stdin=subprocess.DEVNULL, capture_output=True)
    if result.returncode:
        raise RuntimeError(
            f"external command failed ({Path(command[0]).name}, {result.returncode})"
        )
    return result.stdout


def _probe(ffmpeg: Path, path: Path) -> dict[str, Any]:
    ffprobe = ffmpeg.with_name("ffprobe.exe" if os.name == "nt" else "ffprobe")
    return cast(
        dict[str, Any],
        json.loads(
            _capture(
                [
                    str(ffprobe),
                    "-v",
                    "error",
                    "-show_streams",
                    "-show_format",
                    "-show_chapters",
                    "-of",
                    "json",
                    str(path),
                ]
            )
        ),
    )


def _decode_command(
    ffmpeg: Path,
    source: Path,
    rate: int,
    channels: int,
    start: float | None = None,
    duration: float | None = None,
) -> list[str]:
    command = [str(ffmpeg), "-nostdin", "-v", "error", "-xerror"]
    command += ["-i", str(source)]
    if start is not None:
        command += ["-ss", f"{start:.9f}"]
    if duration is not None:
        command += ["-t", f"{duration:.9f}"]
    return command + [
        "-map",
        "0:a:0",
        "-f",
        "f32le",
        "-acodec",
        "pcm_f32le",
        "-ar",
        str(rate),
        "-ac",
        str(channels),
        "pipe:1",
    ]


def _blocks(
    ffmpeg: Path, source: Path, rate: int, channels: int
) -> Iterable[np.ndarray]:
    process = subprocess.Popen(
        _decode_command(ffmpeg, source, rate, channels),
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
    )
    assert process.stdout is not None
    try:
        while block := process.stdout.read(65536 * channels * 4):
            if len(block) % (channels * 4):
                raise RuntimeError("decoder returned a partial frame")
            yield np.frombuffer(block, dtype="<f4").reshape(-1, channels).copy()
        if process.wait() != 0:
            raise RuntimeError("FFmpeg stream decode failed")
    finally:
        if process.poll() is None:
            process.kill()
            process.wait()


def _sequential_slice(
    ffmpeg: Path, source: Path, rate: int, channels: int, start_frame: int, count: int
) -> np.ndarray:
    output: list[np.ndarray] = []
    cursor = 0
    for block in _blocks(ffmpeg, source, rate, channels):
        end = cursor + len(block)
        lo, hi = max(cursor, start_frame), min(end, start_frame + count)
        if hi > lo:
            output.append(block[lo - cursor : hi - cursor].copy())
        cursor = end
        if cursor >= start_frame + count:
            break
    return (
        np.concatenate(output) if output else np.empty((0, channels), dtype=np.float32)
    )


@dataclass
class StreamStats:
    frames_source: int = 0
    frames_output: int = 0
    core_peaks: list[float] = field(default_factory=list)
    signal_energy: float = 0.0
    error_energy: float = 0.0
    max_abs_error: float = 0.0
    chapter_signal: list[float] = field(default_factory=list)
    chapter_error: list[float] = field(default_factory=list)
    lags: list[int] = field(default_factory=list)


def compare_streams(
    source_blocks: Iterable[np.ndarray],
    output_blocks: Iterable[np.ndarray],
    rate: int,
    channels: int,
    regions: list[dict[str, Any]],
    chapters: list[dict[str, Any]],
    block_frames: int = 65536,
    duration_frames: int | None = None,
) -> StreamStats:
    """Compare synchronized bounded blocks, retaining only state and 20 probes."""
    stats = StreamStats(
        core_peaks=[0.0] * len(regions),
        chapter_signal=[0.0] * len(chapters),
        chapter_error=[0.0] * len(chapters),
    )
    source_iter, output_iter = iter(source_blocks), iter(output_blocks)
    pending_source = np.empty((0, channels), dtype=np.float32)
    pending_output = np.empty((0, channels), dtype=np.float32)
    source_done = output_done = False
    duration_frames = duration_frames or (
        round(float(chapters[-1]["end_time"]) * rate) if chapters else 0
    )
    probe_starts = np.linspace(0, max(0, duration_frames - rate), 20, dtype=int)
    probes: list[tuple[int, tuple[list[np.ndarray], list[np.ndarray]]]] = [
        (int(start), ([], [])) for start in probe_starts
    ]
    absolute = 0
    guard_frames = round(rate * 0.05)
    while not (
        source_done
        and output_done
        and not len(pending_source)
        and not len(pending_output)
    ):
        if len(pending_source) < block_frames and not source_done:
            try:
                pending_source = np.concatenate((pending_source, next(source_iter)))
            except StopIteration:
                source_done = True
        if len(pending_output) < block_frames and not output_done:
            try:
                pending_output = np.concatenate((pending_output, next(output_iter)))
            except StopIteration:
                output_done = True
        count = min(block_frames, len(pending_source), len(pending_output))
        if not count:
            if len(pending_source):
                stats.frames_source += len(pending_source)
                pending_source = np.empty((0, channels), dtype=np.float32)
            if len(pending_output):
                stats.frames_output += len(pending_output)
                pending_output = np.empty((0, channels), dtype=np.float32)
            continue
        src = pending_source[:count]
        dst = pending_output[:count]
        pending_source, pending_output = pending_source[count:], pending_output[count:]
        stats.frames_source += count
        stats.frames_output += count
        for index, region in enumerate(regions):
            lo = max(0, math.floor(float(region["core_start_s"]) * rate) - absolute)
            hi = min(count, math.ceil(float(region["core_end_s"]) * rate) - absolute)
            if hi > lo:
                stats.core_peaks[index] = max(
                    stats.core_peaks[index], float(np.max(np.abs(dst[lo:hi])))
                )
        frame_positions = np.arange(absolute, absolute + count)
        outside = np.ones(count, dtype=bool)
        for region in regions:
            lo = math.floor(float(region["padded_start_s"]) * rate) - guard_frames
            hi = math.ceil(float(region["padded_end_s"]) * rate) + guard_frames
            outside &= (frame_positions < lo) | (frame_positions >= hi)
        err = src.astype(np.float64) - dst.astype(np.float64)
        for i, chapter in enumerate(chapters):
            chapter_start, chapter_end = (
                float(chapter["start_time"]) * rate,
                float(chapter["end_time"]) * rate,
            )
            selected = (
                outside
                & (frame_positions >= chapter_start)
                & (frame_positions < chapter_end)
            )
            stats.chapter_signal[i] += float(
                np.sum(src[selected].astype(np.float64) ** 2)
            )
            stats.chapter_error[i] += float(np.sum(err[selected] ** 2))
        stats.signal_energy += float(np.sum(src[outside].astype(np.float64) ** 2))
        stats.error_energy += float(np.sum(err[outside] ** 2))
        if outside.any():
            stats.max_abs_error = max(
                stats.max_abs_error, float(np.max(np.abs(err[outside])))
            )
        for start, captured in probes:
            lo, hi = max(0, start - absolute), min(count, start + rate - absolute)
            if hi > lo:
                captured[0].append(src[lo:hi].copy())
                captured[1].append(dst[lo:hi].copy())
        absolute += count
    for _, (src_parts, dst_parts) in probes:
        if sum(len(part) for part in src_parts) < rate:
            continue
        x, y = np.concatenate(src_parts)[:rate], np.concatenate(dst_parts)[:rate]
        corr = [
            float(np.sum(x[1:] * y[:-1])),
            float(np.sum(x * y)),
            float(np.sum(x[:-1] * y[1:])),
        ]
        stats.lags.append(max(range(-1, 2), key=lambda lag: corr[lag + 1]))
    return stats


def snr_from_energies(signal: float, error: float) -> float:
    if error == 0:
        return math.inf
    if signal == 0:
        return -math.inf
    return 10 * math.log10(signal / error)


def render_summary(records: list[dict[str, Any]]) -> str:
    """Render only check states, labels and aggregate numeric values."""
    return (
        "# Verification summary\n\n"
        + "\n".join(f"- {record['status']}: {record['label']}" for record in records)
        + "\n"
    )


def render_stdout_summary(records: list[dict[str, Any]]) -> str:
    counts = {
        status: sum(record["status"] == status for record in records)
        for status in ("PASS", "FAIL", "INFO")
    }
    summary = (
        f"Verification checks: {len(records)}; "
        f"PASS={counts['PASS']} FAIL={counts['FAIL']} INFO={counts['INFO']}"
    )
    for record in records:
        if record["label"] != "tag preservation":
            continue
        details = record.get("value", {})
        mismatches = details.get("mismatches", [])
        infos = details.get("info", [])
        if mismatches:
            summary += "; tag mismatches: " + ", ".join(
                f"{item['name']} (expected length "
                f"{len(item['expected']) if isinstance(item.get('expected'), str) else 'n/a'}, "
                f"actual length "
                f"{len(item['actual']) if isinstance(item.get('actual'), str) else 'n/a'})"
                for item in mismatches
            )
        if infos:
            summary += "; tag INFO: " + ", ".join(
                str(item.get("name", item.get("actual_name", "unknown")))
                for item in infos
            )
    return summary


def retranscription_metrics(
    matches: list[Any],
    output_words: list[dict[str, Any]],
    source_words: list[dict[str, Any]],
    regions: list[dict[str, Any]],
) -> dict[str, float]:
    spans = []
    for match in matches:
        matched_words = output_words[match.token_range[0] : match.token_range[1] + 1]
        start = next(
            (
                word.get("start_s")
                for word in matched_words
                if word.get("start_s") is not None
            ),
            None,
        )
        end = next(
            (
                word.get("end_s")
                for word in reversed(matched_words)
                if word.get("end_s") is not None
            ),
            None,
        )
        if start is not None and end is not None:
            spans.append((float(start), float(end)))
    padded_total = 0.0
    matched_total = 0.0
    for region in regions:
        lo, hi = float(region["padded_start_s"]), float(region["padded_end_s"])
        padded_total += max(0.0, hi - lo)
        overlaps = sorted(
            (max(lo, start), min(hi, end))
            for start, end in spans
            if min(hi, end) > max(lo, start)
        )
        merged: list[tuple[float, float]] = []
        for start, end in overlaps:
            if merged and start <= merged[-1][1]:
                merged[-1] = (merged[-1][0], max(merged[-1][1], end))
            else:
                merged.append((start, end))
        matched_total += sum(end - start for start, end in merged)
    outside_words = [
        str(word.get("text", ""))
        for word in source_words
        if word.get("start_s") is not None
        and not any(
            float(region["start_s"]) <= float(word["start_s"]) <= float(region["end_s"])
            for region in regions
        )
    ]
    output_text = [str(word.get("text", "")) for word in output_words]
    matcher = difflib.SequenceMatcher(a=outside_words, b=output_text, autojunk=False)
    disappeared = sum(
        i2 - i1
        for tag, i1, i2, _, _ in matcher.get_opcodes()
        if tag in ("delete", "replace")
    )
    return {
        "fraction_padded_time_with_target": (
            min(1.0, matched_total / padded_total) if padded_total else 0.0
        ),
        "output_to_source_word_count_ratio": (
            len(output_words) / len(source_words) if source_words else 0.0
        ),
        "outside_edit_words_disappeared_ratio": (
            disappeared / len(outside_words) if outside_words else 0.0
        ),
    }


def snr_db(source: np.ndarray, output: np.ndarray) -> float | None:
    if source.size != output.size:
        return None
    error = source.astype(np.float64) - output.astype(np.float64)
    signal = source.astype(np.float64)
    denominator = float(np.sum(error * error))
    return (
        math.inf
        if denominator == 0
        else 10 * math.log10(float(np.sum(signal * signal)) / denominator)
    )


def masked_outside(
    frame_count: int, rate: int, regions: list[dict[str, Any]]
) -> np.ndarray:
    mask = np.ones(frame_count, dtype=bool)
    guard = round(rate * 0.05)
    for region in regions:
        start = max(0, math.floor(float(region["padded_start_s"]) * rate) - guard)
        end = min(frame_count, math.ceil(float(region["padded_end_s"]) * rate) + guard)
        mask[start:end] = False
    return mask


def seek_comparison(
    sequential: np.ndarray, seeked: np.ndarray
) -> dict[str, float | int]:
    count = min(len(sequential), len(seeked))
    return {
        "sample_count": count,
        "max_abs_error": float(np.max(np.abs(sequential[:count] - seeked[:count])))
        if count
        else 0.0,
    }


def tag_mask_only(original: Any, output: Any) -> bool:
    if original == output:
        return True
    if not isinstance(original, str) or not isinstance(output, str):
        return False
    return len(original) == len(output) and all(
        left == right or right == "*" for left, right in zip(original, output)
    )


def _result(label: str, passed: bool | None, value: Any = None) -> dict[str, Any]:
    status = "INFO" if passed is None else "PASS" if passed else "FAIL"
    return {"status": status, "label": label, "value": value}


def _require_source_bound_words(words_data: dict[str, Any], source_hash: str) -> None:
    if not words_data.get("source_sha256"):
        raise ValueError(
            "words.json has no source_sha256; bind it with bind_legacy_words_json.py"
        )
    if words_data["source_sha256"] != source_hash:
        raise ValueError("words.json source sha256 does not match the source")


def _stamp_derived_words(
    words_path: Path, source_sha256: str, output_sha256: str
) -> None:
    words_data = json.loads(words_path.read_text(encoding="utf-8"))
    if words_data.get("source_sha256") != output_sha256:
        raise ValueError("retranscribed words.json is not bound to the output")
    words_data["derived_from_source_sha256"] = source_sha256
    words_path.write_text(
        json.dumps(words_data, ensure_ascii=True, indent=2), encoding="utf-8"
    )


def _chapter_for(chapters: list[dict[str, Any]], timestamp: float) -> int:
    for index, chapter in enumerate(chapters):
        if (
            float(chapter.get("start_time", 0))
            <= timestamp
            < float(chapter.get("end_time", 0))
        ):
            return index
    return 0


def _run(args: argparse.Namespace) -> int:
    paths = [
        args.ffmpeg,
        args.source,
        args.output,
        args.edits_json,
        args.words_json,
        args.wordlist,
        args.models_root,
        args.out_dir,
    ]
    if any(not path.is_absolute() for path in paths):
        raise ValueError("all paths must be absolute")
    ffmpeg, source, output = (path.resolve() for path in paths[:3])
    out_dir = args.out_dir.resolve()
    repo = Path(__file__).resolve().parents[2]
    if not ffmpeg.is_file() or not source.is_file() or not output.is_file():
        raise ValueError("FFmpeg, source and output must exist")
    if source == output or output.parent == source.parent:
        raise ValueError("output must differ from source and be outside its directory")
    if out_dir == repo or repo in out_dir.parents:
        raise ValueError("out-dir must be outside the repository")
    out_dir.mkdir(parents=True, exist_ok=True)
    edit_data = json.loads(args.edits_json.read_text(encoding="utf-8"))
    words_data = json.loads(args.words_json.read_text(encoding="utf-8"))
    edits, regions, params = (
        edit_data["edits"],
        edit_data["regions"],
        edit_data["params"],
    )
    if params.get("preset") != args.preset:
        raise ValueError("requested preset differs from edits.json")
    source_stat = source.stat()
    source_before = {
        "sha256": _hash(source),
        "size": source_stat.st_size,
        "mtime_ns": source_stat.st_mtime_ns,
    }
    _require_source_bound_words(words_data, source_before["sha256"])
    source_info, output_info = _probe(ffmpeg, source), _probe(ffmpeg, output)
    source_audio = next(s for s in source_info["streams"] if s["codec_type"] == "audio")
    out_audio = next(s for s in output_info["streams"] if s["codec_type"] == "audio")
    rate, channels = int(source_audio["sample_rate"]), int(source_audio["channels"])
    records: list[dict[str, Any]] = []
    output_sha256 = _hash(output)
    records.append(
        _result(
            "source unchanged",
            source_before
            == {
                "sha256": _hash(source),
                "size": source.stat().st_size,
                "mtime_ns": source.stat().st_mtime_ns,
            },
            source_before,
        )
    )
    records.append(
        _result(
            "output identity/size",
            True,
            {
                "sha256": output_sha256,
                "size": output.stat().st_size,
                "not_source": output != source,
                "outside_source_directory": output.parent != source.parent,
            },
        )
    )
    duration_diff_ms = (
        abs(float(source_audio["duration"]) - float(out_audio["duration"])) * 1000
    )
    records += [
        _result(
            "audio structure",
            all(
                source_audio.get(k) == out_audio.get(k)
                for k in ("codec_name", "profile", "sample_rate", "channels")
            ),
            {
                k: {"source": source_audio.get(k), "output": out_audio.get(k)}
                for k in ("codec_name", "profile", "sample_rate", "channels")
            },
        ),
        _result("duration difference ms", duration_diff_ms <= 25, duration_diff_ms),
    ]
    src_chapters, dst_chapters = (
        source_info.get("chapters", []),
        output_info.get("chapters", []),
    )
    ch_delta = max(
        (
            abs(float(a["start_time"]) - float(b["start_time"]))
            for a, b in zip(src_chapters, dst_chapters)
        ),
        default=0,
    )
    titles_ok = len(src_chapters) == len(dst_chapters) and all(
        tag_mask_only(a.get("tags", {}).get("title"), b.get("tags", {}).get("title"))
        for a, b in zip(src_chapters, dst_chapters)
    )
    records += [
        _result(
            "chapter count", len(src_chapters) == len(dst_chapters), len(dst_chapters)
        ),
        _result(
            "chapter starts max delta ms",
            len(src_chapters) == len(dst_chapters) and ch_delta <= 0.001,
            ch_delta * 1000,
        ),
        _result("chapter titles equal or masked", titles_ok),
    ]
    src_tags = source_info.get("format", {}).get("tags", {})
    dst_tags = output_info.get("format", {}).get("tags", {})
    descriptive = frozenset(
        {
            "title",
            "comment",
            "description",
            "synopsis",
            "lyrics",
            "grouping",
            "album",
            "subtitle",
        }
    )
    metadata_mismatches, metadata_infos = compare_format_tags(
        src_tags, dst_tags, maskable_names=descriptive
    )
    records.append(
        _result(
            "tag preservation",
            not metadata_mismatches,
            {"mismatches": metadata_mismatches, "info": metadata_infos},
        )
    )
    cover_streams = [
        s
        for s in source_info.get("streams", [])
        if s.get("disposition", {}).get("attached_pic")
    ]
    output_covers = [
        s
        for s in output_info.get("streams", [])
        if s.get("disposition", {}).get("attached_pic")
    ]
    if cover_streams and output_covers:
        try:
            source_cover_index = next(
                i
                for i, stream in enumerate(source_info["streams"])
                if stream.get("disposition", {}).get("attached_pic")
            )
            output_cover_index = next(
                i
                for i, stream in enumerate(output_info["streams"])
                if stream.get("disposition", {}).get("attached_pic")
            )
            source_cover = _capture(
                [
                    str(ffmpeg),
                    "-nostdin",
                    "-v",
                    "error",
                    "-i",
                    str(source),
                    "-map",
                    f"0:{source_cover_index}",
                    "-c",
                    "copy",
                    "-f",
                    "image2pipe",
                    "-",
                ]
            )
            output_cover = _capture(
                [
                    str(ffmpeg),
                    "-nostdin",
                    "-v",
                    "error",
                    "-i",
                    str(output),
                    "-map",
                    f"0:{output_cover_index}",
                    "-c",
                    "copy",
                    "-f",
                    "image2pipe",
                    "-",
                ]
            )
            cover_value = {
                "source_sha256": hashlib.sha256(source_cover).hexdigest(),
                "output_sha256": hashlib.sha256(output_cover).hexdigest(),
            }
            records.append(
                _result(
                    "attached cover bytes sha256",
                    cover_value["source_sha256"] == cover_value["output_sha256"],
                    cover_value,
                )
            )
        except RuntimeError:
            records.append(
                _result("attached cover bytes sha256", None, "extraction failed")
            )
    else:
        records.append(
            _result("attached cover bytes sha256", None, "cover unavailable")
        )
    listen = out_dir / "listen"
    listen.mkdir(exist_ok=True)
    selected = list(range(len(edits)))
    if len(selected) > args.listen_count:
        selected = sorted(
            {
                round(i * (len(edits) - 1) / max(1, args.listen_count - 1))
                for i in range(args.listen_count)
            }
        )
    selected = sorted(
        set(selected)
        | set(
            sorted(
                range(len(edits)),
                key=lambda i: edits[i]["end_s"] - edits[i]["start_s"],
                reverse=True,
            )[:3]
        )
    )
    chapter_edit_indices: dict[str, list[int]] = {}
    for i, edit in enumerate(edits):
        chapter_edit_indices.setdefault(
            str(edit.get("chapter_title") or ""), []
        ).append(i)
    for chapter_indices in chapter_edit_indices.values():
        selected = sorted(set(selected) | set(chapter_indices[:2]))
    wordlist = load_wordlist(args.wordlist, args.preset)
    strict = load_wordlist(args.wordlist, "strict")
    tokens = [str(word.get("text", "")) for word in words_data["words"]]
    current = {(m.entry_text, m.token_range) for m in find_matches(tokens, wordlist)}
    strict_only = [
        m
        for m in find_matches(tokens, strict)
        if (m.entry_text, m.token_range) not in current
    ]
    strict_indices = [
        i
        for i, edit in enumerate(edits)
        if any(m.token_range[0] == edit["index"] for m in strict_only)
    ][:3]
    selected = sorted(set(selected) | set(strict_indices))
    listen_rows = []
    for index in selected:
        edit = edits[index]
        start = max(0.0, float(edit["start_s"]) - 4.0)
        duration = float(edit["end_s"]) - float(edit["start_s"]) + 8.0
        base = f"edit-{index + 1:04d}"
        for label, media in (("original", source), ("censored", output)):
            _capture(
                [
                    str(ffmpeg),
                    "-nostdin",
                    "-v",
                    "error",
                    "-y",
                    "-ss",
                    f"{start:.6f}",
                    "-i",
                    str(media),
                    "-t",
                    f"{duration:.6f}",
                    "-ac",
                    "2",
                    "-ar",
                    "44100",
                    "-c:a",
                    "pcm_s16le",
                    str(listen / f"{base}-{label}.wav"),
                ]
            )
        listen_rows.append((base, edit))
    (listen / "INDEX.md").write_text(
        "# Local listening kit\n\n"
        "| Files | Chapter | Timestamp | Category | Matched entry | Context | Maintainer checklist |\n"
        "|---|---|---:|---|---|---|---|\n"
        + "".join(
            f"| {name}-original.wav / {name}-censored.wav | {edit.get('chapter_title') or ''} | {edit['start_s']:.3f} | {edit['category']} | {edit['matched_entry']} | {edit.get('context', '')} | [ ] word plays? [ ] transitions audible? [ ] neighbouring words clipped? [ ] unnatural? |\n"
            for name, edit in listen_rows
        ),
        encoding="utf-8",
    )
    records.append(
        _result("private listening kit", None, {"edit_pairs": len(listen_rows)})
    )
    # Five unedited controls are sampled from gaps outside all padded regions.
    total_duration = float(params["duration_seconds"])
    controls = []
    candidate_starts = np.linspace(0, max(0.0, total_duration - 8.0), 200)
    for candidate in candidate_starts:
        start = float(candidate)
        if all(
            start + 8.0 <= float(region["padded_start_s"]) - 0.05
            or start >= float(region["padded_end_s"]) + 0.05
            for region in regions
        ):
            controls.append(start)
            if len(controls) == 5:
                break
    for i, start in enumerate(controls):
        for label, media in (("original", source), ("censored", output)):
            _capture(
                [
                    str(ffmpeg),
                    "-nostdin",
                    "-v",
                    "error",
                    "-y",
                    "-ss",
                    f"{start:.6f}",
                    "-i",
                    str(media),
                    "-t",
                    "8",
                    "-ac",
                    "2",
                    "-ar",
                    "44100",
                    "-c:a",
                    "pcm_s16le",
                    str(listen / f"control-{i + 1:02d}-{label}.wav"),
                ]
            )
    records.append(
        _result("control listening pairs", len(controls) == 5, {"pairs": len(controls)})
    )
    source_duration_frames = round(float(source_audio["duration"]) * rate)
    stats = compare_streams(
        _blocks(ffmpeg, source, rate, channels),
        _blocks(ffmpeg, output, rate, channels),
        rate,
        channels,
        regions,
        src_chapters,
        duration_frames=source_duration_frames,
    )
    records.append(
        _result(
            "decoded frame count",
            abs(stats.frames_source - stats.frames_output) <= 2048,
            {"source": stats.frames_source, "output": stats.frames_output},
        )
    )
    records.append(
        _result(
            "edit cores peak <= 0.003 (provisional)",
            max(stats.core_peaks, default=0) <= 0.003,
            {
                "threshold_provisional_not_standard": True,
                "max": max(stats.core_peaks, default=0),
                "worst_five_region_indices": sorted(
                    range(len(stats.core_peaks)),
                    key=lambda i: stats.core_peaks[i],
                    reverse=True,
                )[:5],
            },
        )
    )
    records.append(
        _result(
            "outside-region SNR (lossy; no threshold)",
            None,
            {
                "overall_db": snr_from_energies(
                    stats.signal_energy, stats.error_energy
                ),
                "max_abs_error": stats.max_abs_error,
            },
        )
    )
    records.append(
        _result(
            "per-chapter outside-region SNR (lossy; no threshold)",
            None,
            {
                str(index): snr_from_energies(signal, error)
                for index, (signal, error) in enumerate(
                    zip(stats.chapter_signal, stats.chapter_error, strict=True)
                )
            },
        )
    )
    records.append(
        _result(
            "alignment probe lag samples",
            len(stats.lags) == 20 and all(abs(lag) <= 1 for lag in stats.lags),
            stats.lags,
        )
    )
    seeks = []
    for chapter in dst_chapters:
        at = float(chapter["start_time"]) + args.seek_seconds
        seeked = np.frombuffer(
            _capture(_decode_command(ffmpeg, output, rate, channels, at, 1.0)),
            dtype="<f4",
        ).reshape(-1, channels)
        sample_count = min(rate, len(seeked))
        sequential = _sequential_slice(
            ffmpeg, output, rate, channels, round(at * rate), sample_count
        )
        seeks.append(seek_comparison(sequential, seeked[:sample_count]))
    records.append(
        _result(
            "chapter seek comparisons",
            all(x["max_abs_error"] <= 1e-3 for x in seeks),
            seeks,
        )
    )
    rng = random.Random(0)
    for region_index in rng.sample(range(len(regions)), min(5, len(regions))):
        region = regions[region_index]
        seek_at = (float(region["core_start_s"]) + float(region["core_end_s"])) / 2
        seeked = np.frombuffer(
            _capture(_decode_command(ffmpeg, output, rate, channels, seek_at, 1.0)),
            dtype="<f4",
        ).reshape(-1, channels)
        core_samples = max(
            1, math.floor((float(region["core_end_s"]) - seek_at) * rate)
        )
        sample_count = min(core_samples, len(seeked))
        peak = float(np.max(np.abs(seeked[:sample_count]))) if sample_count else 0.0
        records.append(
            _result(
                "seeked core peak",
                peak <= 0.003,
                {
                    "region_index": region_index,
                    "peak": peak,
                },
            )
        )
    if args.skip_retranscribe:
        records.append(_result("retranscription", None, "skipped"))
    else:
        retranscribe = out_dir / "retranscribe"
        command = [
            sys.executable,
            str(Path(__file__).with_name("analyze.py")),
            "--ffmpeg",
            str(ffmpeg),
            "--book",
            str(output),
            "--models-root",
            str(args.models_root),
            "--out-dir",
            str(retranscribe),
            "--mode",
            "full",
        ]
        if subprocess.run(
            command,
            check=False,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="strict",
        ).returncode:
            records.append(_result("retranscription", False))
        else:
            transcribed = json.loads(
                (retranscribe / "words.json").read_text(encoding="utf-8")
            )
            if transcribed.get("source_sha256") != output_sha256:
                raise ValueError("retranscribed words.json is not bound to the output")
            if (
                params.get("source_sha256") == source_before["sha256"]
                and duration_diff_ms <= 25
                and abs(stats.frames_source - stats.frames_output) <= 2048
                and _hash(source) == source_before["sha256"]
                and _hash(output) == output_sha256
            ):
                _stamp_derived_words(
                    retranscribe / "words.json",
                    source_before["sha256"],
                    output_sha256,
                )
            wordlist = load_wordlist(args.wordlist, args.preset)
            matches = find_matches(
                [str(x.get("text", "")) for x in transcribed["words"]], wordlist
            )
            remaining = []
            for match in matches:
                matched_words = transcribed["words"][
                    match.token_range[0] : match.token_range[1] + 1
                ]
                match_start = next(
                    (
                        word.get("start_s")
                        for word in matched_words
                        if word.get("start_s") is not None
                    ),
                    None,
                )
                match_end = next(
                    (
                        word.get("end_s")
                        for word in reversed(matched_words)
                        if word.get("end_s") is not None
                    ),
                    None,
                )
                remaining.append(
                    {
                        "start_s": match_start,
                        "end_s": match_end,
                        "surface": match.surface,
                    }
                )
            (out_dir / "retranscribe_remaining.json").write_text(
                json.dumps(remaining, indent=2), encoding="utf-8"
            )
            records.append(
                _result("remaining target matches", len(matches) == 0, len(matches))
            )
            metrics = retranscription_metrics(
                matches, transcribed["words"], words_data["words"], regions
            )
            records.append(
                _result(
                    "fraction of padded edit time with recognized target",
                    None,
                    metrics["fraction_padded_time_with_target"],
                )
            )
            records.append(
                _result(
                    "transcript collateral ratios",
                    None,
                    {
                        "output_to_source_word_count_ratio": metrics[
                            "output_to_source_word_count_ratio"
                        ],
                        "outside_edit_words_disappeared_ratio": metrics[
                            "outside_edit_words_disappeared_ratio"
                        ],
                    },
                )
            )
            records.append(
                _result(
                    "pipeline signature",
                    transcribed.get("pipeline_signature")
                    == words_data.get("pipeline_signature"),
                    transcribed.get("pipeline_signature")
                    == words_data.get("pipeline_signature"),
                )
            )
    # The output transcript and local listening kit contain sensitive content; never print it.
    summary = {"preset": params.get("preset"), "params": params, "checks": records}
    (out_dir / "verify.json").write_text(
        json.dumps(summary, indent=2), encoding="utf-8"
    )
    (out_dir / "verify_summary.md").write_text(
        render_summary(records), encoding="utf-8"
    )
    print(render_stdout_summary(records))
    return 4 if any(x["status"] == "FAIL" for x in records) else 0


def _arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    for name in (
        "ffmpeg",
        "source",
        "output",
        "edits-json",
        "words-json",
        "wordlist",
        "models-root",
        "out-dir",
    ):
        parser.add_argument("--" + name, required=True, type=Path)
    parser.add_argument("--preset", default="moderate")
    parser.add_argument("--seek-seconds", type=float, default=5)
    parser.add_argument("--listen-count", type=int, default=25)
    parser.add_argument("--skip-retranscribe", action="store_true")
    return parser.parse_args()


def main() -> int:
    try:
        return _run(_arguments())
    except (
        OSError,
        RuntimeError,
        ValueError,
        KeyError,
        subprocess.SubprocessError,
        json.JSONDecodeError,
    ) as error:
        print(f"verification refused/failed: {type(error).__name__}")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
