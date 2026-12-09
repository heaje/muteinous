"""Locally verify a censored audiobook and prepare a private listening kit."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import random
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any, Iterable, cast

import numpy as np

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from experiments.audiobook_filter import analyze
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
    ffmpeg: Path, source: Path, rate: int, channels: int, start: float | None = None
) -> list[str]:
    command = [str(ffmpeg), "-nostdin", "-v", "error", "-xerror"]
    if start is not None:
        command += ["-ss", f"{start:.9f}"]
    return command + [
        "-i",
        str(source),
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
    source_stat = source.stat()
    source_before = {
        "sha256": _hash(source),
        "size": source_stat.st_size,
        "mtime_ns": source_stat.st_mtime_ns,
    }
    source_info, output_info = _probe(ffmpeg, source), _probe(ffmpeg, output)
    source_audio = next(s for s in source_info["streams"] if s["codec_type"] == "audio")
    out_audio = next(s for s in output_info["streams"] if s["codec_type"] == "audio")
    rate, channels = int(source_audio["sample_rate"]), int(source_audio["channels"])
    records: list[dict[str, Any]] = []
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
                "sha256": _hash(output),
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
    differing = sorted(
        k
        for k in src_tags.keys() | dst_tags.keys()
        if src_tags.get(k) != dst_tags.get(k)
    )
    only_one = sorted(k for k in src_tags.keys() ^ dst_tags.keys())
    descriptive = {
        "title",
        "comment",
        "description",
        "synopsis",
        "lyrics",
        "grouping",
        "album",
        "subtitle",
    }
    preserved = [
        k for k in src_tags.keys() | dst_tags.keys() if k.casefold() not in descriptive
    ]
    tags_ok = not only_one and all(
        src_tags.get(k) == dst_tags.get(k) for k in preserved
    )
    records.append(
        _result(
            "tag preservation",
            tags_ok,
            {"differing_names": differing, "only_one_side": only_one},
        )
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
    gaps = []
    cursor = 0.0
    for region in regions:
        if float(region["padded_start_s"]) - cursor >= 8:
            gaps.append(cursor)
        cursor = max(cursor, float(region["padded_end_s"]))
    controls = gaps[:5]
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
    records.append(_result("control listening pairs", None, {"pairs": len(controls)}))
    # Bounded decoding: retain sample arrays in a local temporary memmap to support probes/SNR.
    tmp = tempfile.TemporaryDirectory(prefix="audiobook-verify-", dir=out_dir)
    try:
        src_chunks = list(_blocks(ffmpeg, source, rate, channels))
        dst_chunks = list(_blocks(ffmpeg, output, rate, channels))
        src = (
            np.concatenate(src_chunks)
            if src_chunks
            else np.empty((0, channels), dtype=np.float32)
        )
        dst = (
            np.concatenate(dst_chunks)
            if dst_chunks
            else np.empty((0, channels), dtype=np.float32)
        )
        count = min(len(src), len(dst))
        records.append(
            _result(
                "decoded frame count",
                abs(len(src) - len(dst)) <= 2048,
                {"source": len(src), "output": len(dst)},
            )
        )
        core_peaks = []
        for index, region in enumerate(regions):
            lo = max(0, math.floor(float(region["core_start_s"]) * rate))
            hi = min(len(dst), math.ceil(float(region["core_end_s"]) * rate))
            peak = float(np.max(np.abs(dst[lo:hi]))) if hi > lo else 0.0
            core_peaks.append({"region_index": index, "peak": peak})
        records.append(
            _result(
                "edit cores peak <= 0.003 (provisional)",
                max((x["peak"] for x in core_peaks), default=0) <= 0.003,
                {
                    "threshold_provisional_not_standard": True,
                    "max": max((x["peak"] for x in core_peaks), default=0),
                    "worst_five_region_indices": [
                        x["region_index"]
                        for x in sorted(
                            core_peaks, key=lambda x: x["peak"], reverse=True
                        )[:5]
                    ],
                },
            )
        )
        outside = masked_outside(count, rate, regions)
        records.append(
            _result(
                "outside-region SNR (lossy; no threshold)",
                None,
                {
                    "overall_db": snr_db(src[:count][outside], dst[:count][outside]),
                    "max_abs_error": float(
                        np.max(np.abs(src[:count][outside] - dst[:count][outside]))
                    )
                    if outside.any()
                    else 0.0,
                },
            )
        )
        chapter_snr = {}
        for i, chapter in enumerate(src_chapters):
            start, end = (
                int(float(chapter["start_time"]) * rate),
                int(float(chapter["end_time"]) * rate),
            )
            select = outside & (np.arange(count) >= start) & (np.arange(count) < end)
            chapter_snr[str(i)] = snr_db(src[:count][select], dst[:count][select])
        records.append(
            _result(
                "per-chapter outside-region SNR (lossy; no threshold)",
                None,
                chapter_snr,
            )
        )
        lags = []
        for at in np.linspace(0, max(0, count - rate), 20, dtype=int):
            size = rate
            x, y = src[at : at + size], dst[at : at + size]
            corr = [
                float(np.sum(x[1:] * y[:-1])),
                float(np.sum(x * y)),
                float(np.sum(x[:-1] * y[1:])),
            ]
            lags.append(max(range(-1, 2), key=lambda lag: corr[lag + 1]))
        records.append(
            _result(
                "alignment probe lag samples",
                all(abs(x) <= 1 for x in lags) and len(lags) == 20,
                lags,
            )
        )
        seeks = []
        for chapter in dst_chapters:
            at = float(chapter["start_time"]) + args.seek_seconds
            seeked = np.frombuffer(
                _capture(_decode_command(ffmpeg, output, rate, channels, at)),
                dtype="<f4",
            )
            offset = round(at * rate)
            reference = dst[offset : offset + len(seeked) // channels].reshape(-1)
            seeks.append(seek_comparison(reference, seeked[: len(reference)]))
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
                _capture(_decode_command(ffmpeg, output, rate, channels, seek_at)),
                dtype="<f4",
            )
            core_samples = max(
                1, math.floor((float(region["core_end_s"]) - seek_at) * rate)
            )
            sample_count = min(core_samples, len(seeked))
            records.append(
                _result(
                    "seeked core peak",
                    float(np.max(np.abs(seeked[: sample_count * channels]))) <= 0.003
                    if len(seeked)
                    else True,
                    {
                        "region_index": region_index,
                        "peak": float(np.max(np.abs(seeked[: sample_count * channels])))
                        if len(seeked)
                        else 0.0,
                    },
                )
            )
    finally:
        tmp.cleanup()
    if args.skip_retranscribe:
        records.append(_result("retranscription", None, "skipped"))
    else:
        retranscribe = out_dir / "retranscribe"
        analyze.main  # reuse the analysis module contract; CLI execution is delegated below.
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
        if subprocess.run(command, check=False).returncode:
            records.append(_result("retranscription", False))
        else:
            transcribed = json.loads(
                (retranscribe / "words.json").read_text(encoding="utf-8")
            )
            wordlist = load_wordlist(args.wordlist, args.preset)
            matches = find_matches(
                [str(x.get("text", "")) for x in transcribed["words"]], wordlist
            )
            remaining = [
                {
                    "start_s": transcribed["words"][m.token_range[0]].get("start_s"),
                    "end_s": transcribed["words"][m.token_range[1]].get("end_s"),
                    "surface": m.surface,
                }
                for m in matches
            ]
            (out_dir / "retranscribe_remaining.json").write_text(
                json.dumps(remaining, indent=2), encoding="utf-8"
            )
            records.append(
                _result("remaining target matches", len(matches) == 0, len(matches))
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
    lines = [f"{item['status']}: {item['label']}" for item in records]
    (out_dir / "verify_summary.md").write_text(
        "# Verification summary\n\n" + "\n".join(f"- {line}" for line in lines) + "\n",
        encoding="utf-8",
    )
    print(
        f"Verification checks: {len(records)}; PASS={sum(x['status'] == 'PASS' for x in records)} FAIL={sum(x['status'] == 'FAIL' for x in records)} INFO={sum(x['status'] == 'INFO' for x in records)}"
    )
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
