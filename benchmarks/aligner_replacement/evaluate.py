"""Local, aggregate-only comparison of the Issue #116 aligner candidates."""

from __future__ import annotations

import argparse
import json
import math
import random
import re
import statistics
import subprocess
import sys
import threading
import time
import unicodedata
import wave
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from pathlib import Path
from typing import Any

import numpy as np

from muteinous.core.audio.resample import prepare_analysis_audio
from muteinous.infrastructure.inference.manifest import (
    PARAKEET_TDT_0_6B_V2_INT8,
    WAV2VEC2_BASE_960H_ONNX,
    ModelFile,
    ModelManifest,
    ModelSettings,
)
from muteinous.infrastructure.inference.mfa import MfaAligner
from muteinous.infrastructure.inference.models import ModelStore, ResolvedModel
from muteinous.infrastructure.inference.nemo_ctc import NemoCtcAligner
from muteinous.infrastructure.inference.parakeet import ParakeetRecognizer
from muteinous.infrastructure.inference.wav2vec2 import Wav2Vec2Aligner
from muteinous.infrastructure.sources.fingerprints import open_stable_source
from muteinous.plugins.video_games.formats.audio.supported import AUDIO_FORMATS


def percentile(values: list[float], fraction: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, math.ceil(fraction * len(ordered)) - 1)]


def successful_audio_seconds(
    records: list[dict[str, Any]],
    *,
    repeats: int = 1,
    repeat_field: str | None = None,
) -> float:
    """Count audio-time denominators only for successfully aligned rows."""
    return sum(
        row["duration"]
        * (row.get(repeat_field, repeats) if repeat_field is not None else repeats)
        for row in records
        if row["status"] == "ok"
    )


def iou(a: tuple[float, float], b: tuple[float, float]) -> float:
    intersection = max(0.0, min(a[1], b[1]) - max(a[0], b[0]))
    union = max(a[1], b[1]) - min(a[0], b[0])
    return intersection / union if union else 0.0


def normalize_word(text: str) -> str:
    """Case-fold and discard punctuation/symbols for transcript matching."""
    return "".join(
        char.casefold() for char in text if unicodedata.category(char)[0] in {"L", "N"}
    )


def ordinal_word_matches(
    truth: list[dict[str, Any]], recognized: tuple[str, ...]
) -> dict[str, Any]:
    """Levenshtein-align word sequences and retain normalized exact matches."""
    expected = [normalize_word(row["text"]) for row in truth]
    actual = [normalize_word(word) for word in recognized]
    rows, columns = len(expected), len(actual)
    costs = [[0] * (columns + 1) for _ in range(rows + 1)]
    for i in range(rows + 1):
        costs[i][0] = i
    for j in range(columns + 1):
        costs[0][j] = j
    for i in range(1, rows + 1):
        for j in range(1, columns + 1):
            costs[i][j] = min(
                costs[i - 1][j] + 1,
                costs[i][j - 1] + 1,
                costs[i - 1][j - 1] + (expected[i - 1] != actual[j - 1]),
            )
    matches: list[tuple[int, int]] = []
    substitutions = deletions = insertions = 0
    i, j = rows, columns
    while i or j:
        if (
            i
            and j
            and costs[i][j] == costs[i - 1][j - 1] + (expected[i - 1] != actual[j - 1])
        ):
            if expected[i - 1] == actual[j - 1]:
                matches.append((i - 1, j - 1))
            else:
                substitutions += 1
            i -= 1
            j -= 1
        elif i and costs[i][j] == costs[i - 1][j] + 1:
            deletions += 1
            i -= 1
        else:
            insertions += 1
            j -= 1
    matches.reverse()
    errors = substitutions + deletions + insertions
    return {
        "matches": matches,
        "reference_words": rows,
        "recognized_words": columns,
        "correct_words": len(matches),
        "substitutions": substitutions,
        "deletions": deletions,
        "insertions": insertions,
        "word_accuracy": len(matches) / rows if rows else None,
        "wer": errors / rows if rows else None,
    }


def parse_memory_report(payload: str) -> dict[str, Any]:
    """Parse and validate one child-process memory measurement."""
    result = json.loads(payload)
    fields = (
        "model_load_rss_delta_bytes",
        "steady_state_rss_bytes",
        "peak_rss_bytes",
    )
    if not isinstance(result, dict) or any(
        not isinstance(result.get(field), int) or result[field] < 0 for field in fields
    ):
        raise ValueError("Invalid memory report")
    return result


def compare_repeat_rows(
    baseline: list[dict[str, Any]], repeated: list[dict[str, Any]]
) -> dict[str, Any]:
    """Compare per-clip timings and measured wall totals across two runs."""

    def keyed(rows: list[dict[str, Any]]) -> dict[tuple[str, str], dict[str, Any]]:
        return {
            (row["backend"], row["clip"]): row
            for row in rows
            if row.get("mode") == "ground_truth"
        }

    before, after = keyed(baseline), keyed(repeated)
    results = []
    for backend in sorted({key[0] for key in before} | {key[0] for key in after}):
        left = {key: value for key, value in before.items() if key[0] == backend}
        right = {key: value for key, value in after.items() if key[0] == backend}
        shared = left.keys() & right.keys()
        identical = left.keys() == right.keys() and all(
            left[key].get("words") == right[key].get("words") for key in shared
        )
        wall_before = sum(row.get("seconds", 0.0) for row in left.values())
        wall_after = sum(row.get("seconds", 0.0) for row in right.values())
        results.append(
            {
                "backend": backend,
                "clips_baseline": len(left),
                "clips_repeat": len(right),
                "timings_identical": identical,
                "wall_baseline_seconds": wall_before,
                "wall_repeat_seconds": wall_after,
                "wall_delta_seconds": wall_after - wall_before,
                "wall_delta_percent": (
                    100 * (wall_after - wall_before) / wall_before
                    if wall_before
                    else None
                ),
                "two_run_population_variance_seconds_squared": statistics.pvariance(
                    (wall_before, wall_after)
                ),
            }
        )
    return {"backends": results}


def hallucination_control_audio(
    kind: str, duration_seconds: int, seed: int
) -> np.ndarray:
    """Make deterministic silence/noise controls at the harness sample rate."""
    if kind not in {"silence", "white_noise", "vocal_effort_noise"}:
        raise ValueError("Unknown negative-control kind")
    if not 1 <= duration_seconds <= 6:
        raise ValueError("Control duration must be 1-6 seconds")
    count = duration_seconds * 16000
    samples = np.zeros(count, dtype=np.float32)
    rng = np.random.default_rng(seed)
    if kind == "white_noise":
        samples[:] = rng.normal(0, 0.04, count)
    elif kind == "vocal_effort_noise":
        burst = 1600
        for start in range(8000, count, 16000):
            stop = min(count, start + burst)
            samples[start:stop] = rng.normal(0, 0.07, stop - start)
    return np.clip(samples, -1, 1).astype(np.float32)


def run_hallucination_controls(
    evaluator: Evaluator, output_dir: Path, report_path: Path, seed: int = 1
) -> dict[str, Any]:
    """Force-align fixed hallucination-like words on seeded non-speech clips."""
    controls_dir = output_dir / "hallucination-controls"
    controls_dir.mkdir(parents=True, exist_ok=True)
    rng = random.Random(seed)
    phrases = ("thank you", "hello world", "oh", "yeah okay")
    words = tuple(word for phrase in phrases for word in phrase.split())
    control_kinds = ("silence", "white_noise", "vocal_effort_noise")
    clips: list[tuple[str, np.ndarray]] = []
    for kind_index, kind in enumerate(control_kinds):
        for variant in range(10):
            duration = rng.randint(1, 6)
            clip_seed = seed * 10000 + kind_index * 100 + variant
            samples = hallucination_control_audio(kind, duration, clip_seed)
            path = controls_dir / f"{kind}-{variant + 1:02d}.wav"
            pcm = np.clip(samples * 32767, -32768, 32767).astype("<i2")
            with wave.open(str(path), "wb") as target:
                target.setnchannels(1)
                target.setsampwidth(2)
                target.setframerate(16000)
                target.writeframes(pcm.tobytes())
            clips.append((kind, samples))
    summaries = []
    for backend, aligner in evaluator.aligners.items():
        timed = total = failures = 0
        failure_types: dict[str, int] = {}
        scores: list[float] = []
        per_kind: dict[str, dict[str, int]] = {
            kind: {"clips": 0, "timed_words": 0, "total_words": 0, "failures": 0}
            for kind in control_kinds
        }
        for kind, samples in clips:
            group = per_kind[kind]
            group["clips"] += 1
            group["total_words"] += len(words)
            total += len(words)
            try:
                result = aligner.align(samples, words, lambda: False)
                word_rows = [asdict(word) for word in result]
                timed_count = sum(
                    row.get("start") is not None and row.get("end") is not None
                    for row in word_rows
                )
                timed += timed_count
                group["timed_words"] += timed_count
                scores.extend(
                    row["alignment_score"]
                    for row in word_rows
                    if row.get("alignment_score") is not None
                )
            except Exception as error:
                failures += 1
                group["failures"] += 1
                error_name = type(error).__name__
                failure_types[error_name] = failure_types.get(error_name, 0) + 1
        summaries.append(
            {
                "backend": backend,
                "clips": len(clips),
                "words": total,
                "timed_words": timed,
                "timed_fraction": timed / total if total else None,
                "clip_failures": failures,
                "failure_types": failure_types,
                "average_alignment_score": statistics.mean(scores) if scores else None,
                "scored_words": len(scores),
                "by_kind": per_kind,
            }
        )
    report = {"seed": seed, "variants_per_kind": 10, "backends": summaries}
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(
        json.dumps(report, indent=2, ensure_ascii=True) + "\n", encoding="utf-8"
    )
    markdown = [
        "| Backend | Timed words / total | Timed fraction | Clip failures | Failure types | "
        "Average mean alignment score | Scored words |",
        "|---|---:|---:|---:|---|---:|---:|",
    ]
    for row in summaries:
        score = (
            "not exposed"
            if row["average_alignment_score"] is None
            else f"{row['average_alignment_score']:.6f}"
        )
        markdown.append(
            f"| {row['backend']} | {row['timed_words']} / {row['words']} | "
            f"{row['timed_fraction']:.4f} | {row['clip_failures']} | "
            f"{json.dumps(row['failure_types'], sort_keys=True)} | "
            f"{score} | {row['scored_words']} |"
        )
    markdown.append("")
    markdown.append("| Backend | Kind | Clips | Timed words / total | Failures |")
    markdown.append("|---|---|---:|---:|---:|")
    for row in summaries:
        for kind, details in row["by_kind"].items():
            markdown.append(
                f"| {row['backend']} | {kind} | {details['clips']} | "
                f"{details['timed_words']} / {details['total_words']} | "
                f"{details['failures']} |"
            )
    report_path.with_suffix(".md").write_text(
        "\n".join(markdown) + "\n", encoding="utf-8"
    )
    return report


def metrics(
    truth: list[dict[str, Any]], predicted: list[dict[str, Any]]
) -> dict[str, Any]:
    predicted_by_index = {i: row for i, row in enumerate(predicted)}
    errors_start, errors_end, signed_start, signed_end, ious = [], [], [], [], []
    covered = 0
    invented_errors: list[tuple[float, float]] = []
    invented_total = sum(bool(row.get("is_invented")) for row in truth)
    untimed = 0
    for i, expected in enumerate(truth):
        actual = predicted_by_index.get(i, {})
        start, end = actual.get("start"), actual.get("end")
        if start is None or end is None:
            untimed += 1
            continue
        covered += 1
        ds, de = float(start) - expected["start"], float(end) - expected["end"]
        errors_start.append(abs(ds))
        errors_end.append(abs(de))
        signed_start.append(ds)
        signed_end.append(de)
        ious.append(
            iou((expected["start"], expected["end"]), (float(start), float(end)))
        )
        if expected.get("is_invented"):
            invented_errors.append((abs(ds), abs(de)))
    order_errors = sum(
        1
        for a, b in zip(predicted, predicted[1:])
        if a.get("start") is not None
        and b.get("start") is not None
        and a["start"] > b["start"]
    )
    overlap_count = sum(
        1
        for a, b in zip(predicted, predicted[1:])
        if a.get("end") is not None
        and b.get("start") is not None
        and a["end"] > b["start"]
    )

    def errors_summary(values: list[float]) -> dict[str, Any]:
        return {
            "median": statistics.median(values) if values else None,
            "p90": percentile(values, 0.90),
            "p99": percentile(values, 0.99),
            "within_50ms_percent": 100 * sum(x <= 0.05 for x in values) / len(values)
            if values
            else None,
            "within_100ms_percent": 100 * sum(x <= 0.1 for x in values) / len(values)
            if values
            else None,
            "within_200ms_percent": 100 * sum(x <= 0.2 for x in values) / len(values)
            if values
            else None,
        }

    invented = {
        "truth_words": invented_total,
        "timed_words": len(invented_errors),
        "coverage": len(invented_errors) / invented_total if invented_total else None,
        "onset_error_seconds": errors_summary([x[0] for x in invented_errors]),
        "end_error_seconds": errors_summary([x[1] for x in invented_errors]),
    }
    return {
        "truth_words": len(truth),
        "timed_words": covered,
        "coverage": covered / len(truth) if truth else None,
        "untimed_words": untimed,
        "onset_error_seconds": errors_summary(errors_start),
        "end_error_seconds": errors_summary(errors_end),
        "signed_onset_bias_seconds": statistics.median(signed_start)
        if signed_start
        else None,
        "signed_end_bias_seconds": statistics.median(signed_end)
        if signed_end
        else None,
        "span_iou_median": statistics.median(ious) if ious else None,
        "misordered_adjacent_pairs": order_errors,
        "overlapping_adjacent_pairs": overlap_count,
        "invented_names": invented,
    }


def _manifest(label: str, precision: str, files: tuple[Path, ...]) -> ModelManifest:
    entries = tuple(
        ModelFile(path.name, path.name, max(1, path.stat().st_size), "0" * 64)
        for path in files
    )
    return ModelManifest(
        f"research-{label}",
        "aligner",
        "research-local",
        "local/research",
        "local",
        entries,
        "research-only",
        ModelSettings(precision="int8"),
    )


def backend_views(nemo_dir: Path, mfa_dir: Path) -> dict[str, ResolvedModel]:
    """Build direct research views without activation or manifest.py changes."""
    result = {}
    for label, model_file in (
        ("nemo-fp32", nemo_dir / "model.onnx"),
        ("nemo-int8", nemo_dir / "model.int8.onnx"),
    ):
        selected = (model_file, nemo_dir / "tokens.txt", nemo_dir / "bpe.vocab")
        manifest = _manifest(label, "int8", selected)
        result[label] = ResolvedModel(manifest, nemo_dir, selected)
    mfa_files = tuple(
        p for p in (mfa_dir / "meta.json", mfa_dir / "lexicon.txt") if p.exists()
    )
    manifest = _manifest("mfa", "int8", mfa_files)
    result["mfa"] = ResolvedModel(manifest, mfa_dir, mfa_files)
    return result


def load_wav(path: Path) -> tuple[np.ndarray, float]:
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
        blocks = tuple(reader.blocks())
        samples = prepare_analysis_audio(reader.info, blocks)
    return samples, len(samples) / 16000


class Evaluator:
    def __init__(self, models_root: Path, mfa_dir: Path, nemo_dir: Path, threads: int):
        self.mfa_dir = mfa_dir
        store = ModelStore(models_root)
        wav = store.resolve_active(WAV2VEC2_BASE_960H_ONNX)
        para = store.resolve_active(PARAKEET_TDT_0_6B_V2_INT8)
        views = backend_views(nemo_dir, mfa_dir)
        self.mfa_view = views["mfa"]
        self.aligners = {
            "wav2vec2": Wav2Vec2Aligner(wav, threads=threads),
            "mfa": MfaAligner(views["mfa"]),
            "nemo_fp32": NemoCtcAligner(views["nemo-fp32"], threads=threads),
            "nemo_int8": NemoCtcAligner(views["nemo-int8"], threads=threads),
        }
        self.recognizer = ParakeetRecognizer(para, threads=threads)

    def clip(
        self,
        path: Path,
        kind: str,
        words: tuple[str, ...] | None,
        truth: list[dict[str, Any]],
        repeats: int,
    ) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        samples, duration = load_wav(path)
        raw = []
        if words is None:
            recognition = self.recognizer.recognize(samples, lambda: False)
            words = tuple(recognition.transcript.split())
        for name, aligner in self.aligners.items():
            if duration > aligner.max_clip_seconds:
                output_words = (
                    [{"text": word, "start": None, "end": None} for word in words]
                    if words is not None
                    else []
                )
                raw.append(
                    {
                        "backend": name,
                        "status": "over_cap",
                        "seconds": 0.0,
                        "duration": duration,
                        "words": output_words,
                    }
                )
                continue
            output = ()
            failure = None
            try:
                aligner.align(samples, words, lambda: False)
                started = time.perf_counter()
                for _ in range(repeats):
                    output = aligner.align(samples, words, lambda: False)
                elapsed = time.perf_counter() - started
            except Exception as error:
                elapsed = 0.0
                failure = type(error).__name__
            timings = [asdict(item) for item in output]
            if words is not None:
                timings = [
                    timings[index]
                    if index < len(timings)
                    else {"text": word, "start": None, "end": None}
                    for index, word in enumerate(words)
                ]
            raw.append(
                {
                    "backend": name,
                    "status": "failed" if failure else "ok",
                    "error_type": failure,
                    "identity": getattr(aligner, "identity", None),
                    "seconds": elapsed,
                    "duration": duration,
                    "measured_repeats": repeats,
                    "words": timings,
                }
            )
        return raw, {
            "kind": kind,
            "truth": truth,
            "words": words,
            "duration": duration,
        }


def memory_worker(
    backend: str,
    root: Path,
    models_root: Path,
    mfa_dir: Path,
    nemo_dir: Path,
    threads: int,
) -> dict[str, Any]:
    """Measure one backend in an isolated process; psutil stays optional/lazy."""
    import psutil

    process = psutil.Process()
    baseline = process.memory_info().rss
    store = ModelStore(models_root)
    views = backend_views(nemo_dir, mfa_dir)
    if backend == "wav2vec2":
        aligner = Wav2Vec2Aligner(
            store.resolve_active(WAV2VEC2_BASE_960H_ONNX), threads=threads
        )
    elif backend == "mfa":
        aligner = MfaAligner(views["mfa"])
    elif backend == "nemo_fp32":
        aligner = NemoCtcAligner(views["nemo-fp32"], threads=threads)
    elif backend == "nemo_int8":
        aligner = NemoCtcAligner(views["nemo-int8"], threads=threads)
    else:
        raise ValueError(f"Unknown backend: {backend}")
    loaded = process.memory_info().rss
    truth_map = {
        row["clip_file"]: row["words"]
        for row in map(
            json.loads, (root / "truth.jsonl").read_text(encoding="utf-8").splitlines()
        )
    }
    paths = sorted(root.glob("*.wav"))
    if not paths:
        raise ValueError("Synthetic corpus has no WAV clips")
    first_samples, _ = load_wav(paths[0])
    first_words = tuple(row["text"] for row in truth_map[paths[0].name])
    aligner.align(first_samples, first_words, lambda: False)
    steady_info = process.memory_info()
    steady = steady_info.rss
    peak = max(steady, getattr(steady_info, "peak_wset", 0))
    failures: dict[str, int] = {}
    for path in paths:
        try:
            samples, _ = load_wav(path)
            words = tuple(row["text"] for row in truth_map[path.name])
            aligner.align(samples, words, lambda: False)
            current = process.memory_info()
            peak = max(peak, current.rss, getattr(current, "peak_wset", 0))
        except Exception as error:
            error_name = type(error).__name__
            failures[error_name] = failures.get(error_name, 0) + 1
    return {
        "backend": backend,
        "clips": len(paths),
        "threads": threads,
        "model_load_rss_delta_bytes": max(0, loaded - baseline),
        "steady_state_rss_bytes": steady,
        "peak_rss_bytes": peak,
        "failures_by_type": failures,
    }


def run_memory_measurements(
    root: Path,
    models_root: Path,
    mfa_dir: Path,
    nemo_dir: Path,
    threads: int,
    output: Path,
) -> dict[str, Any]:
    """Run one fresh child per backend and sample each child's peak RSS."""
    import psutil

    results = []
    for backend in ("wav2vec2", "mfa", "nemo_fp32", "nemo_int8"):
        report_path = output.with_name(f"{output.stem}-{backend}.json")
        command = [
            sys.executable,
            str(Path(__file__).resolve()),
            "--memory-worker-backend",
            backend,
            "--synthetic",
            str(root),
            "--models-root",
            str(models_root),
            "--mfa-dir",
            str(mfa_dir),
            "--nemo-dir",
            str(nemo_dir),
            "--threads",
            str(threads),
            "--memory-report",
            str(report_path),
            "--raw",
            str(output.with_suffix(".raw.jsonl")),
            "--aggregate-out",
            str(output),
        ]
        child = subprocess.Popen(
            command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
        )
        measured_peak = 0
        child_process = psutil.Process(child.pid)
        while child.poll() is None:
            try:
                measured_peak = max(measured_peak, child_process.memory_info().rss)
            except psutil.NoSuchProcess:
                break
            time.sleep(0.1)
        return_code = child.wait()
        if return_code != 0 or not report_path.exists():
            raise RuntimeError(f"Memory worker failed for {backend}: {return_code}")
        record = parse_memory_report(report_path.read_text(encoding="utf-8"))
        record["peak_rss_bytes"] = max(record["peak_rss_bytes"], measured_peak)
        record["peak_rss_sampled_bytes"] = measured_peak
        results.append(record)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        json.dumps({"backends": results}, indent=2, ensure_ascii=True) + "\n",
        encoding="utf-8",
    )
    return {"backends": results}


def run_shared_concurrency(
    evaluator: Evaluator, root: Path, output: Path, workers: int
) -> dict[str, Any]:
    """Compare ordered sequential/concurrent outputs on shared aligner instances."""
    truth_map = {
        row["clip_file"]: row["words"]
        for row in map(
            json.loads, (root / "truth.jsonl").read_text(encoding="utf-8").splitlines()
        )
    }
    paths = sorted(root.glob("*.wav"))[:40]
    clips = []
    for path in paths:
        samples, _ = load_wav(path)
        words = tuple(row["text"] for row in truth_map[path.name])
        clips.append((samples, words))
    results = []
    for backend, aligner in evaluator.aligners.items():
        if clips:
            try:
                aligner.align(clips[0][0], clips[0][1], lambda: False)
            except Exception:
                pass

        def align_clip(
            item: tuple[np.ndarray, tuple[str, ...]],
        ) -> list[dict[str, Any]]:
            samples, words = item
            return [asdict(row) for row in aligner.align(samples, words, lambda: False)]

        sequential_start = time.perf_counter()
        try:
            sequential = [align_clip(clip) for clip in clips]
            sequential_error = None
        except Exception as error:
            sequential = []
            sequential_error = type(error).__name__
        sequential_wall = time.perf_counter() - sequential_start
        concurrent_start = time.perf_counter()
        try:
            with ThreadPoolExecutor(max_workers=workers) as executor:
                concurrent = list(executor.map(align_clip, clips))
            concurrent_error = None
        except Exception as error:
            concurrent = []
            concurrent_error = type(error).__name__
        concurrent_wall = time.perf_counter() - concurrent_start
        results.append(
            {
                "backend": backend,
                "clips": len(clips),
                "workers": workers,
                "outputs_identical": sequential_error is None
                and concurrent_error is None
                and sequential == concurrent,
                "sequential_wall_seconds": sequential_wall,
                "concurrent_wall_seconds": concurrent_wall,
                "speedup": sequential_wall / concurrent_wall
                if concurrent_wall
                else None,
                "sequential_error": sequential_error,
                "concurrent_error": concurrent_error,
            }
        )
    report = {"backends": results}
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        json.dumps(report, indent=2, ensure_ascii=True) + "\n", encoding="utf-8"
    )
    return report


def run_parakeet_transcript(
    evaluator: Evaluator, root: Path, raw_path: Path, aggregate_path: Path
) -> dict[str, Any]:
    truth_map = {
        row["clip_file"]: row
        for row in map(
            json.loads, (root / "truth.jsonl").read_text(encoding="utf-8").splitlines()
        )
    }
    backend_rows: dict[str, list[dict[str, Any]]] = {
        name: [] for name in evaluator.aligners
    }
    clip_scores = []
    raw_rows = []
    for path in sorted(root.glob("*.wav")):
        truth_row = truth_map[path.name]
        truth = truth_row["words"]
        samples, duration = load_wav(path)
        recognition_error = None
        try:
            recognition = evaluator.recognizer.recognize(samples, lambda: False)
            recognized = tuple(recognition.words)
        except Exception as error:
            recognition_error = type(error).__name__
            recognized = ()
        score = ordinal_word_matches(truth, recognized)
        score["recognition_error"] = recognition_error
        clip_scores.append(score)
        for name, aligner in evaluator.aligners.items():
            output = ()
            error_type = None
            elapsed = 0.0
            try:
                aligner.align(samples, recognized, lambda: False)
                started = time.perf_counter()
                for _ in range(2):
                    output = aligner.align(samples, recognized, lambda: False)
                elapsed = time.perf_counter() - started
            except Exception as error:
                error_type = type(error).__name__
            output_rows = [asdict(item) for item in output]
            matches = score["matches"]
            selected_truth = [truth[truth_i] for truth_i, _ in matches]
            selected_output = [
                output_rows[pred_i]
                if pred_i < len(output_rows)
                else {"text": recognized[pred_i], "start": None, "end": None}
                for _, pred_i in matches
            ]
            record = {
                "backend": name,
                "status": "failed" if error_type else "ok",
                "error_type": error_type,
                "identity": getattr(aligner, "identity", None),
                "seconds": elapsed,
                "duration": duration,
                "measured_repeats": 2,
                "words": output_rows,
                "matched_truth": selected_truth,
                "matched_output": selected_output,
                "recognizer_words": len(recognized),
                "recognition_error": recognition_error,
                "clip": path.name,
            }
            backend_rows[name].append(record)
            raw_rows.append(record)

    reference_words = sum(row["reference_words"] for row in clip_scores)
    recognized_words = sum(row["recognized_words"] for row in clip_scores)
    correct_words = sum(row["correct_words"] for row in clip_scores)
    substitutions = sum(row["substitutions"] for row in clip_scores)
    deletions = sum(row["deletions"] for row in clip_scores)
    insertions = sum(row["insertions"] for row in clip_scores)
    recognition_errors = sum(bool(row["recognition_error"]) for row in clip_scores)
    total_edits = substitutions + deletions + insertions
    recognition_summary = {
        "clips": len(clip_scores),
        "recognizer_failures": recognition_errors,
        "reference_words": reference_words,
        "recognized_words": recognized_words,
        "correct_words": correct_words,
        "substitutions": substitutions,
        "deletions": deletions,
        "insertions": insertions,
        "word_accuracy": correct_words / reference_words if reference_words else None,
        "wer": total_edits / reference_words if reference_words else None,
    }
    backend_summary = {}
    for name, records in backend_rows.items():
        truth_flat = []
        predicted_flat = []
        offset = 0.0
        failure_types: dict[str, int] = {}
        for record in records:
            truth_flat.extend(
                {
                    **word,
                    "start": word["start"] + offset,
                    "end": word["end"] + offset,
                }
                for word in record["matched_truth"]
            )
            predicted_flat.extend(
                {
                    **word,
                    "start": word["start"] + offset
                    if word.get("start") is not None
                    else None,
                    "end": word["end"] + offset
                    if word.get("end") is not None
                    else None,
                }
                for word in record["matched_output"]
            )
            if record["error_type"]:
                key = record["error_type"]
                failure_types[key] = failure_types.get(key, 0) + 1
            offset += record["duration"]
        timing = metrics(truth_flat, predicted_flat)
        failures = sum(record["status"] == "failed" for record in records)
        backend_summary[name] = {
            "clips": len(records),
            "failures": failures,
            "failure_types": failure_types,
            "wall_seconds": sum(record["seconds"] for record in records),
            "audio_seconds": successful_audio_seconds(records),
            "rtf": sum(record["seconds"] for record in records)
            / max(1e-12, successful_audio_seconds(records, repeats=2)),
            "timing": timing,
        }
    aggregate = {
        "schema": 1,
        "providers": [],
        "gpu": "not available/not run",
        "datasets": {
            "synthetic_parakeet_transcripts": {
                "recognition": recognition_summary,
                "backend": backend_summary,
            }
        },
    }
    try:
        from muteinous.infrastructure.inference.runtime import load_onnxruntime

        onnxruntime = load_onnxruntime()

        aggregate["providers"] = onnxruntime.get_available_providers()
    except Exception:
        pass
    public = safe_aggregate(aggregate)
    payload = json.dumps(public, indent=2, ensure_ascii=True) + "\n"
    if not privacy_check(payload):
        raise SystemExit("Aggregate contains a path")
    raw_path.parent.mkdir(parents=True, exist_ok=True)
    raw_path.write_text(
        "".join(json.dumps(row, ensure_ascii=True) + "\n" for row in raw_rows),
        encoding="utf-8",
    )
    aggregate_path.parent.mkdir(parents=True, exist_ok=True)
    aggregate_path.write_text(payload, encoding="utf-8")
    result = aggregate["datasets"]["synthetic_parakeet_transcripts"]
    recognition = result["recognition"]
    markdown = [
        f"Parakeet recognition: {recognition['correct_words']}/"
        f"{recognition['reference_words']} words correct "
        f"(accuracy {recognition['word_accuracy']:.4f}); "
        f"WER {recognition['wer']:.4f}; "
        f"S/D/I {substitutions}/{deletions}/{insertions}; "
        f"recognizer failures {recognition_errors}.",
        "Whisper/whisper.cpp was not used; Parakeet only was measured.",
        "",
        "| Backend | Parakeet word accuracy | Coverage of matched words | Onset bias ms | "
        "Onset abs median/p90/p99 ms | Onset within 50/100/200 ms % | "
        "End bias ms | End abs median/p90/p99 ms | End within 50/100/200 ms % | "
        "Failures by type | Wall s | RTF |",
        "|---|---:|---:|---:|---|---|---:|---|---|---|---:|---:|",
    ]
    for name, item in backend_summary.items():
        timing = item["timing"]

        def ms(value: float | None) -> str:
            return "-" if value is None else f"{value * 1000:.1f}"

        def triplet(errors: dict[str, Any]) -> str:
            return "/".join(ms(errors[key]) for key in ("median", "p90", "p99"))

        def within(errors: dict[str, Any]) -> str:
            return "/".join(
                "-" if errors[key] is None else f"{errors[key]:.1f}"
                for key in (
                    "within_50ms_percent",
                    "within_100ms_percent",
                    "within_200ms_percent",
                )
            )

        markdown.append(
            f"| {name} | {recognition['word_accuracy']:.4f} | "
            f"{timing['coverage']} | {ms(timing['signed_onset_bias_seconds'])} | "
            f"{triplet(timing['onset_error_seconds'])} | "
            f"{within(timing['onset_error_seconds'])} | "
            f"{ms(timing['signed_end_bias_seconds'])} | "
            f"{triplet(timing['end_error_seconds'])} | "
            f"{within(timing['end_error_seconds'])} | "
            f"{json.dumps(item['failure_types'], sort_keys=True)} | "
            f"{item['wall_seconds']:.3f} | {item['rtf']:.5f} |"
        )
    aggregate_path.with_suffix(".md").write_text(
        "\n".join(markdown) + "\n", encoding="utf-8"
    )
    return public


def compare_outputs(rows: dict[str, list[dict[str, Any]]]) -> dict[str, Any]:
    out = {}
    for left in ("wav2vec2", "mfa"):
        for right, records in rows.items():
            if right == left:
                continue
            pairs = []
            for row in records:
                base = row["outputs"].get(left, [])
                candidate = row["outputs"].get(right, [])
                for a, b in zip(base, candidate):
                    if a.get("start") is not None and b.get("start") is not None:
                        pairs.extend(
                            (
                                abs(a["start"] - b["start"]),
                                abs(a["end"] - b["end"]),
                                iou((a["start"], a["end"]), (b["start"], b["end"])),
                            )
                        )
            out[f"{right}_vs_{left}"] = {
                "timed_word_pairs": len(pairs) // 3,
                "median_onset_difference_seconds": statistics.median(pairs[0::3])
                if pairs
                else None,
                "p90_onset_difference_seconds": percentile(pairs[0::3], 0.9),
                "median_end_difference_seconds": statistics.median(pairs[1::3])
                if pairs
                else None,
                "p90_end_difference_seconds": percentile(pairs[1::3], 0.9),
                "median_iou": statistics.median(pairs[2::3]) if pairs else None,
            }
    return out


def _recognized_words_in_lexicon(
    words: tuple[str, ...], lexicon: set[str]
) -> list[bool]:
    from muteinous.infrastructure.inference.mfa import _tokens

    return [
        bool(tokens) and all(token in lexicon for token in tokens)
        for tokens, _lost_symbol in (_tokens(word) for word in words)
    ]


def run_real_audio(
    evaluator: Evaluator,
    root: Path,
    sample: int,
    seed: int,
    repeats: int,
    raw_path: Path,
    aggregate_path: Path,
    *,
    non_speech_control: bool = False,
) -> dict[str, Any]:
    """Run a private Parakeet/all-aligner sample and publish aggregates only."""
    paths = sorted(root.glob("*.wav"))
    if not paths:
        raise ValueError("Real-audio root contains no WAV clips")
    selected = random.Random(seed).sample(paths, min(sample, len(paths)))
    with (evaluator.mfa_dir / "lexicon.txt").open(
        encoding="utf-8", errors="replace"
    ) as lexicon_file:
        mfa_lexicon = {
            line.split()[0].casefold() for line in lexicon_file if line.split()
        }

    raw_rows: list[dict[str, Any]] = []
    backend_results: dict[str, list[dict[str, Any]]] = {
        name: [] for name in evaluator.aligners
    }
    clip_outputs = []
    recognized_total = recognized_clips = recognizer_failures = 0
    total_audio_seconds = 0.0
    for path in selected:
        samples, duration = load_wav(path)
        total_audio_seconds += duration
        recognition_error = None
        try:
            recognition = evaluator.recognizer.recognize(samples, lambda: False)
            words = tuple(recognition.transcript.split())
        except Exception as error:
            recognition_error = type(error).__name__
            words = ()
            recognizer_failures += 1
        recognized_total += len(words)
        recognized_clips += bool(words)
        outputs: dict[str, list[dict[str, Any]]] = {}
        for backend, aligner in evaluator.aligners.items():
            error_type = None
            over_cap = duration > aligner.max_clip_seconds
            if over_cap:
                result_rows = []
                seconds = 0.0
                status = "over_cap"
            elif non_speech_control and not words:
                result_rows = []
                seconds = 0.0
                status = "no_words"
            else:
                result = ()
                try:
                    aligner.align(samples, words, lambda: False)
                    measured_start = time.perf_counter()
                    for _ in range(repeats):
                        result = aligner.align(samples, words, lambda: False)
                    seconds = time.perf_counter() - measured_start
                    status = "ok"
                except Exception as error:
                    seconds = 0.0
                    error_type = type(error).__name__
                    status = "failed"
                aligned = [asdict(word) for word in result]
                result_rows = [
                    {
                        "text": word,
                        "start": aligned[index].get("start")
                        if index < len(aligned)
                        else None,
                        "end": aligned[index].get("end")
                        if index < len(aligned)
                        else None,
                        "alignment_score": aligned[index].get("alignment_score")
                        if index < len(aligned)
                        else None,
                    }
                    for index, word in enumerate(words)
                ]
            outputs[backend] = result_rows
            record = {
                "backend": backend,
                "status": status,
                "error_type": error_type,
                "over_cap": over_cap,
                "seconds": seconds,
                "duration": duration,
                "measured_repeats": repeats,
                "recognized_words": len(words),
                "words": result_rows,
                "clip": path.name,
                "recognition_error": recognition_error,
            }
            backend_results[backend].append(record)
            raw_rows.append(record)
        clip_outputs.append(
            {"outputs": outputs, "words": words, "recognition_error": recognition_error}
        )

    backend_summary: dict[str, Any] = {}
    for backend, records in backend_results.items():
        used_records = [
            row
            for row in records
            if not non_speech_control or row["recognized_words"] > 0
        ]
        word_count = sum(row["recognized_words"] for row in used_records)
        timed_count = sum(
            word.get("start") is not None and word.get("end") is not None
            for row in used_records
            for word in row["words"]
        )
        failure_types: dict[str, int] = {}
        for row in used_records:
            if row["error_type"]:
                failure_types[row["error_type"]] = (
                    failure_types.get(row["error_type"], 0) + 1
                )
        failures = sum(row["status"] == "failed" for row in used_records)
        over_caps = sum(row["over_cap"] for row in used_records)
        wall = sum(row["seconds"] for row in used_records)
        audio = successful_audio_seconds(used_records)
        measured_audio = successful_audio_seconds(used_records, repeats=repeats)
        backend_summary[backend] = {
            "clips": len(used_records),
            "recognized_words": word_count,
            "timed_words": timed_count,
            "untimed_words": word_count - timed_count,
            "timed_fraction": timed_count / word_count if word_count else None,
            "untimed_rate": (word_count - timed_count) / word_count
            if word_count
            else None,
            "failures": failures,
            "failure_rate": failures / len(used_records) if used_records else None,
            "failure_types": failure_types,
            "over_cap": over_caps,
            "wall_seconds": wall,
            "audio_seconds": audio,
            "rtf": wall / max(1e-12, measured_audio),
        }

    agreements = {}
    if not non_speech_control:
        comparison_rows = [{"outputs": item["outputs"]} for item in clip_outputs]
        comparisons = compare_outputs(
            {backend: comparison_rows for backend in evaluator.aligners}
        )
        agreements = {
            key: {
                "timed_word_pairs": value["timed_word_pairs"],
                "median_abs_onset_difference_ms": (
                    value["median_onset_difference_seconds"] * 1000
                    if value["median_onset_difference_seconds"] is not None
                    else None
                ),
                "p90_abs_onset_difference_ms": (
                    value["p90_onset_difference_seconds"] * 1000
                    if value["p90_onset_difference_seconds"] is not None
                    else None
                ),
                "median_abs_end_difference_ms": (
                    value["median_end_difference_seconds"] * 1000
                    if value["median_end_difference_seconds"] is not None
                    else None
                ),
                "p90_abs_end_difference_ms": (
                    value["p90_end_difference_seconds"] * 1000
                    if value["p90_end_difference_seconds"] is not None
                    else None
                ),
                "median_span_iou": value["median_iou"],
            }
            for key, value in comparisons.items()
            if key.endswith("_vs_wav2vec2")
            or (key.endswith("_vs_mfa") and not key.startswith("wav2vec2_"))
        }

    mfa_summary = backend_summary["mfa"]
    mfa_oov_words = mfa_other_untimed = mfa_failed_clip_words = 0
    if not non_speech_control:
        for row in backend_results["mfa"]:
            if row["status"] != "ok":
                mfa_failed_clip_words += row["recognized_words"]
                continue
            words = tuple(word["text"] for word in row["words"])
            in_lexicon = _recognized_words_in_lexicon(words, mfa_lexicon)
            for word_row, known in zip(row["words"], in_lexicon, strict=True):
                if word_row["start"] is None or word_row["end"] is None:
                    if known:
                        mfa_other_untimed += 1
                    else:
                        mfa_oov_words += 1

    dataset = "real_effects" if non_speech_control else "real_voice"
    if non_speech_control:
        dataset_summary = {
            "clips_sampled": len(selected),
            "clips_with_parakeet_words": recognized_clips,
            "parakeet_hallucination_clip_rate": (
                recognized_clips / len(selected) if selected else None
            ),
            "recognized_words": recognized_total,
            "parakeet_failures": recognizer_failures,
            "backend": backend_summary,
        }
    else:
        dataset_summary = {
            "clips_sampled": len(selected),
            "parakeet_clips_with_words": recognized_clips,
            "parakeet_recognized_words": recognized_total,
            "parakeet_failures": recognizer_failures,
            "backend": backend_summary,
            "agreement": agreements,
            "mfa_untimed_word_breakdown": {
                "untimed_words": mfa_summary["untimed_words"],
                "classified_out_of_lexicon": mfa_oov_words,
                "other_or_unclassified_successful_clip_words": mfa_other_untimed,
                "on_failed_clips": mfa_failed_clip_words,
            },
        }
    aggregate = {
        "schema": 1,
        "publication": "local-only; do not publish without maintainer approval",
        "providers": [],
        "gpu": "not available/not run",
        "datasets": {dataset: dataset_summary},
    }
    try:
        from muteinous.infrastructure.inference.runtime import load_onnxruntime

        onnxruntime = load_onnxruntime()

        aggregate["providers"] = onnxruntime.get_available_providers()
    except Exception:
        pass
    public = safe_aggregate(aggregate)
    payload = json.dumps(public, indent=2, ensure_ascii=True) + "\n"
    if not privacy_check(payload):
        raise SystemExit("Aggregate contains a path")
    raw_path.parent.mkdir(parents=True, exist_ok=True)
    raw_path.write_text(
        "".join(json.dumps(row, ensure_ascii=True) + "\n" for row in raw_rows),
        encoding="utf-8",
    )
    aggregate_path.parent.mkdir(parents=True, exist_ok=True)
    aggregate_path.write_text(payload, encoding="utf-8")

    markdown = [
        "publication: local-only; do not publish without maintainer approval",
        f"Sample: {len(selected)} clips; Parakeet word-producing clips: "
        f"{recognized_clips}; Parakeet failures: {recognizer_failures}.",
        "",
        "| Backend | Recognized words | Timed words | Timed fraction | Untimed words | "
        "Untimed rate | Failed clips / rate | Failure types | Over-cap | Wall s | RTF |",
        "|---|---:|---:|---:|---:|---:|---|---|---:|---:|---:|",
    ]
    for backend, result in backend_summary.items():
        markdown.append(
            f"| {backend} | {result['recognized_words']} | {result['timed_words']} | "
            f"{result['timed_fraction']} | {result['untimed_words']} | "
            f"{result['untimed_rate']} | {result['failures']} / "
            f"{result['failure_rate']} | {json.dumps(result['failure_types'], sort_keys=True)} | "
            f"{result['over_cap']} | {result['wall_seconds']:.3f} | {result['rtf']:.5f} |"
        )
    if non_speech_control:
        markdown = [
            f"Sample: {len(selected)} effects clips; Parakeet returned words for "
            f"{recognized_clips} clips ({recognized_clips / len(selected):.4f} hallucination clip rate); "
            f"recognizer failures: {recognizer_failures}.",
            "",
            "| Backend | Clips with Parakeet words | Recognized words | Timed words | "
            "Timed fraction | Failed clips / rate | Failure types | Over-cap |",
            "|---|---:|---:|---:|---:|---|---|---:|",
        ]
        for backend, result in backend_summary.items():
            markdown.append(
                f"| {backend} | {result['clips']} | {result['recognized_words']} | "
                f"{result['timed_words']} | {result['timed_fraction']} | "
                f"{result['failures']} / {result['failure_rate']} | "
                f"{json.dumps(result['failure_types'], sort_keys=True)} | {result['over_cap']} |"
            )
    else:
        markdown.extend(
            [
                "",
                "| Comparison | Timed pairs | |Onset diff| median/p90 ms | "
                "|End diff| median/p90 ms | Span IoU median |",
                "|---|---:|---|---|---:|",
            ]
        )
        for name, result in agreements.items():
            markdown.append(
                f"| {name} | {result['timed_word_pairs']} | "
                f"{result['median_abs_onset_difference_ms']} / "
                f"{result['p90_abs_onset_difference_ms']} | "
                f"{result['median_abs_end_difference_ms']} / "
                f"{result['p90_abs_end_difference_ms']} | {result['median_span_iou']} |"
            )
        markdown.extend(
            [
                "",
                f"MFA untimed words: {mfa_summary['untimed_words']}; "
                f"classified out-of-lexicon: {mfa_oov_words}; "
                f"other/unclassified on successful clips: {mfa_other_untimed}; "
                f"on failed clips: {mfa_failed_clip_words}.",
            ]
        )
    markdown_payload = "\n".join(markdown) + "\n"
    if not privacy_check(markdown_payload):
        raise SystemExit("Aggregate Markdown contains a path")
    aggregate_path.with_suffix(".md").write_text(markdown_payload, encoding="utf-8")
    return public


def timing_difference_summary(
    baseline: list[list[dict[str, Any]]],
    candidate: list[list[dict[str, Any]]],
) -> dict[str, Any]:
    """Summarize output differences without retaining or publishing word text."""
    differing_clips = []
    differing_words = []
    onset_deltas: list[float] = []
    end_deltas: list[float] = []
    max_words = max(len(baseline), len(candidate))
    for clip_index in range(max_words):
        before = baseline[clip_index] if clip_index < len(baseline) else []
        after = candidate[clip_index] if clip_index < len(candidate) else []
        changed_in_clip = False
        for word_index in range(max(len(before), len(after))):
            left = before[word_index] if word_index < len(before) else {}
            right = after[word_index] if word_index < len(after) else {}
            fields_differ = any(
                left.get(field) != right.get(field) for field in ("start", "end")
            )
            if not fields_differ:
                continue
            changed_in_clip = True
            differing_words.append([clip_index + 1, word_index + 1])
            if left.get("start") is not None and right.get("start") is not None:
                onset_deltas.append(abs(left["start"] - right["start"]) * 1000)
            if left.get("end") is not None and right.get("end") is not None:
                end_deltas.append(abs(left["end"] - right["end"]) * 1000)
        if changed_in_clip:
            differing_clips.append(clip_index + 1)

    def summarize(values: list[float]) -> dict[str, float | None]:
        return {
            "median_ms": statistics.median(values) if values else None,
            "p90_ms": percentile(values, 0.90),
            "max_ms": max(values) if values else None,
        }

    return {
        "identical": not differing_words and len(baseline) == len(candidate),
        "differing_clip_count": len(differing_clips),
        "differing_clip_ordinals": differing_clips,
        "differing_word_count": len(differing_words),
        "differing_clip_word_ordinals": differing_words,
        "absolute_onset_difference": summarize(onset_deltas),
        "absolute_end_difference": summarize(end_deltas),
    }


def call_order_difference_summary(
    baseline: list[list[dict[str, Any]]],
    candidate: list[list[dict[str, Any]]],
    candidate_call_order: list[int],
) -> dict[str, Any]:
    """Attach candidate call positions to changed original clip ordinals."""
    result = timing_difference_summary(baseline, candidate)
    result["differing_candidate_call_ordinals"] = [
        candidate_call_order[clip_ordinal - 1]
        for clip_ordinal in result["differing_clip_ordinals"]
    ]
    return result


def diagnose_mfa_concurrency(
    root: Path, evaluator: Evaluator, output: Path
) -> dict[str, Any]:
    """Compare sequential, per-worker aligners, and a locked shared aligner."""
    mfa_view = evaluator.mfa_view
    truth_map = {
        row["clip_file"]: row["words"]
        for row in map(
            json.loads, (root / "truth.jsonl").read_text(encoding="utf-8").splitlines()
        )
    }
    paths = sorted(root.glob("*.wav"))[:40]
    clips = []
    for path in paths:
        samples, _ = load_wav(path)
        clips.append((samples, tuple(word["text"] for word in truth_map[path.name])))

    shared = MfaAligner(mfa_view)

    def align(
        aligner: MfaAligner, clip: tuple[np.ndarray, tuple[str, ...]]
    ) -> list[dict[str, Any]]:
        return [asdict(word) for word in aligner.align(clip[0], clip[1], lambda: False)]

    sequential = [align(shared, clip) for clip in clips]
    chunks = [list(enumerate(clips))[index::4] for index in range(4)]

    def own_worker(
        chunk: list[tuple[int, tuple[np.ndarray, tuple[str, ...]]]],
    ) -> list[tuple[int, list[dict[str, Any]]]]:
        worker_aligner = MfaAligner(mfa_view)
        return [(index, align(worker_aligner, clip)) for index, clip in chunk]

    with ThreadPoolExecutor(max_workers=4) as executor:
        own_results = [
            item
            for worker_result in executor.map(own_worker, chunks)
            for item in worker_result
        ]
    own_outputs = [[] for _ in clips]
    for index, result in own_results:
        own_outputs[index] = result

    lock = threading.Lock()

    def locked_job(
        item: tuple[int, tuple[np.ndarray, tuple[str, ...]]],
    ) -> tuple[int, list[dict[str, Any]]]:
        index, clip = item
        with lock:
            return index, align(shared, clip)

    with ThreadPoolExecutor(max_workers=4) as executor:
        locked_results = list(executor.map(locked_job, enumerate(clips)))
    locked_outputs = [[] for _ in clips]
    for index, result in locked_results:
        locked_outputs[index] = result

    report = {
        "clips": len(clips),
        "workers": 4,
        "comparisons": {
            "own_instances_vs_sequential": timing_difference_summary(
                sequential, own_outputs
            ),
            "locked_shared_vs_sequential": timing_difference_summary(
                sequential, locked_outputs
            ),
            "own_instances_vs_locked_shared": timing_difference_summary(
                locked_outputs, own_outputs
            ),
        },
    }
    report_json = json.dumps(report, indent=2, ensure_ascii=True) + "\n"
    markdown = [
        "| Comparison | Identical? | Differing clips | Differing words | "
        "Onset abs diff median/p90/max ms | End abs diff median/p90/max ms |",
        "|---|---|---:|---:|---|---|",
    ]

    def fmt(values: dict[str, float | None]) -> str:
        return "/".join(
            "-" if values[key] is None else f"{values[key]:.6f}"
            for key in ("median_ms", "p90_ms", "max_ms")
        )

    for name, result in report["comparisons"].items():
        onset = result["absolute_onset_difference"]
        end = result["absolute_end_difference"]
        markdown.append(
            f"| {name} | {result['identical']} | "
            f"{result['differing_clip_count']} | {result['differing_word_count']} | "
            f"{fmt(onset)} | {fmt(end)} |"
        )
    markdown.extend(["", "Differing 1-based clip ordinals and word ordinals:"])
    for name, result in report["comparisons"].items():
        positions = result["differing_clip_word_ordinals"]
        markdown.append(
            f"- {name}: clips {result['differing_clip_ordinals']}; "
            f"clip/word positions {positions}"
        )
    report_markdown = "\n".join(markdown) + "\n"
    if not privacy_check(report_json) or not privacy_check(report_markdown):
        raise SystemExit("MFA concurrency aggregate contains a path")
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(report_json, encoding="utf-8")
    output.with_suffix(".md").write_text(report_markdown, encoding="utf-8")
    return report


def diagnose_mfa_history(
    root: Path, evaluator: Evaluator, output: Path
) -> dict[str, Any]:
    """Compare per-clip fresh, ordered/reversed shared, and repeated-call output."""
    truth_map = {
        row["clip_file"]: row["words"]
        for row in map(
            json.loads, (root / "truth.jsonl").read_text(encoding="utf-8").splitlines()
        )
    }
    paths = sorted(root.glob("*.wav"))[:40]
    clips = []
    for path in paths:
        samples, _ = load_wav(path)
        clips.append((samples, tuple(word["text"] for word in truth_map[path.name])))

    def align(
        aligner: MfaAligner, clip: tuple[np.ndarray, tuple[str, ...]]
    ) -> list[dict[str, Any]]:
        return [asdict(word) for word in aligner.align(clip[0], clip[1], lambda: False)]

    # A: every clip gets an independently constructed wrapper/native aligner.
    fresh_outputs = []
    for clip in clips:
        fresh_outputs.append(align(MfaAligner(evaluator.mfa_view), clip))

    # B: the same instance handles two consecutive passes in original order.
    ordered_aligner = MfaAligner(evaluator.mfa_view)
    first_pass = [align(ordered_aligner, clip) for clip in clips]
    second_pass = [align(ordered_aligner, clip) for clip in clips]

    # C: one instance processes the clips in reverse order; restore original
    # clip ordinals before comparing it to A.
    reversed_aligner = MfaAligner(evaluator.mfa_view)
    reversed_outputs = [align(reversed_aligner, clip) for clip in reversed(clips)][::-1]

    def compare(
        baseline: list[list[dict[str, Any]]],
        candidate: list[list[dict[str, Any]]],
        candidate_call_order: list[int],
    ) -> dict[str, Any]:
        return call_order_difference_summary(baseline, candidate, candidate_call_order)

    original_order = list(range(1, len(clips) + 1))
    reversed_call_order = list(range(len(clips), 0, -1))
    comparisons = {
        "B_pass1_vs_A_fresh": compare(fresh_outputs, first_pass, original_order),
        "B_pass2_vs_A_fresh": compare(fresh_outputs, second_pass, original_order),
        "C_reversed_vs_A_fresh": compare(
            fresh_outputs, reversed_outputs, reversed_call_order
        ),
        "B_pass2_vs_B_pass1": compare(first_pass, second_pass, original_order),
        "C_reversed_vs_B_pass1": compare(
            first_pass, reversed_outputs, reversed_call_order
        ),
        "C_reversed_vs_B_pass2": compare(
            second_pass, reversed_outputs, reversed_call_order
        ),
    }

    # D: use the previously observed differing clip ordinal 7, if present;
    # otherwise use the first clip. Compare every later call to its first call.
    repeated_clip_ordinal = 7 if len(clips) >= 7 else 1
    repeated_aligner = MfaAligner(evaluator.mfa_view)
    repeated_clip = clips[repeated_clip_ordinal - 1]
    repeated_outputs = [align(repeated_aligner, repeated_clip) for _ in range(10)]
    repeat_comparisons = []
    differing_repeat_words: set[int] = set()
    for call_ordinal, later in enumerate(repeated_outputs[1:], start=2):
        summary = timing_difference_summary([repeated_outputs[0]], [later])
        word_ordinals = [
            position[1] for position in summary["differing_clip_word_ordinals"]
        ]
        differing_repeat_words.update(word_ordinals)
        repeat_comparisons.append(
            {
                "first_call_vs_call": call_ordinal,
                "identical": summary["identical"],
                "differing_word_count": summary["differing_word_count"],
                "differing_word_ordinals": word_ordinals,
                "absolute_onset_difference": summary["absolute_onset_difference"],
                "absolute_end_difference": summary["absolute_end_difference"],
            }
        )
    report = {
        "clips": len(clips),
        "design": {
            "A": "fresh MFA instance per clip",
            "B": "one MFA instance, original order, two passes",
            "C": "one MFA instance, reversed order",
            "D": "one MFA instance, clip ordinal "
            f"{repeated_clip_ordinal} repeated 10 times",
        },
        "comparisons": comparisons,
        "D_repeated_clip": {
            "clip_ordinal": repeated_clip_ordinal,
            "calls": 10,
            "first_call_vs_later_calls": repeat_comparisons,
            "later_call_ordinals_with_differences": [
                row["first_call_vs_call"]
                for row in repeat_comparisons
                if not row["identical"]
            ],
            "unique_differing_word_ordinals": sorted(differing_repeat_words),
        },
    }
    report_json = json.dumps(report, indent=2, ensure_ascii=True) + "\n"
    markdown = [
        "| Comparison | Identical? | Differing clips | Differing words | "
        "Candidate call ordinals | Onset abs diff median/p90/max ms | "
        "End abs diff median/p90/max ms |",
        "|---|---|---:|---:|---|---|---|",
    ]

    def fmt(values: dict[str, float | None]) -> str:
        return "/".join(
            "-" if values[key] is None else f"{values[key]:.6f}"
            for key in ("median_ms", "p90_ms", "max_ms")
        )

    for name, result in comparisons.items():
        markdown.append(
            f"| {name} | {result['identical']} | "
            f"{result['differing_clip_count']} | {result['differing_word_count']} | "
            f"{result['differing_candidate_call_ordinals']} | "
            f"{fmt(result['absolute_onset_difference'])} | "
            f"{fmt(result['absolute_end_difference'])} |"
        )
    markdown.extend(["", "Differing original clip and word ordinals:"])
    for name, result in comparisons.items():
        markdown.append(
            f"- {name}: clips {result['differing_clip_ordinals']}; "
            f"clip/word positions {result['differing_clip_word_ordinals']}"
        )
    markdown.extend(
        [
            "",
            f"D: clip ordinal {repeated_clip_ordinal}, calls 1-10; "
            f"calls differing from call 1: "
            f"{report['D_repeated_clip']['later_call_ordinals_with_differences']}; "
            f"unique differing word ordinals: "
            f"{report['D_repeated_clip']['unique_differing_word_ordinals']}.",
            "",
            "| D comparison | Identical? | Differing words | Word ordinals | "
            "Onset abs diff median/p90/max ms | End abs diff median/p90/max ms |",
            "|---|---|---|---|---|---|",
        ]
    )
    for result in repeat_comparisons:
        markdown.append(
            f"| call 1 vs {result['first_call_vs_call']} | {result['identical']} | "
            f"{result['differing_word_count']} | {result['differing_word_ordinals']} | "
            f"{fmt(result['absolute_onset_difference'])} | "
            f"{fmt(result['absolute_end_difference'])} |"
        )
    report_markdown = "\n".join(markdown) + "\n"
    if not privacy_check(report_json) or not privacy_check(report_markdown):
        raise SystemExit("MFA history aggregate contains a path")
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(report_json, encoding="utf-8")
    output.with_suffix(".md").write_text(report_markdown, encoding="utf-8")
    return report


def safe_aggregate(value: dict[str, Any]) -> dict[str, Any]:
    """Allow-list aggregate fields; never copy raw identifiers or paths."""
    return {
        "schema": 1,
        "providers": value.get("providers"),
        "gpu": value.get("gpu"),
        "datasets": value.get("datasets"),
        "publication": value.get("publication"),
    }


def privacy_check(payload: str) -> bool:
    return not re.search(r"[A-Za-z]:[\\/]|(?:^|[\s\"'])[/\\][^/\\\s]", payload)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--synthetic", type=Path)
    parser.add_argument("--parakeet-transcript", action="store_true")
    parser.add_argument("--hallucination-controls", action="store_true")
    parser.add_argument("--memory", action="store_true")
    parser.add_argument("--shared-concurrency", action="store_true")
    parser.add_argument("--repeat-baseline", type=Path)
    parser.add_argument("--non-speech-control", action="store_true")
    parser.add_argument("--diagnose-mfa-concurrency", action="store_true")
    parser.add_argument("--diagnose-mfa-history", action="store_true")
    parser.add_argument("--memory-worker-backend")
    parser.add_argument("--memory-report", type=Path)
    parser.add_argument("--root", type=Path)
    parser.add_argument("--models-root", type=Path, required=True)
    parser.add_argument("--mfa-dir", type=Path, required=True)
    parser.add_argument("--nemo-dir", type=Path, required=True)
    parser.add_argument("--raw", type=Path, required=True)
    parser.add_argument("--aggregate-out", type=Path, required=True)
    parser.add_argument("--sample", type=int, default=150)
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--threads", type=int, default=4)
    parser.add_argument("--repeats", type=int, default=2)
    parser.add_argument("--concurrency", type=int, default=4)
    args = parser.parse_args()
    if args.root is not None and args.synthetic is not None:
        parser.error(
            "--root is real-audio mode and cannot be combined with --synthetic"
        )
    if args.sample < 1:
        parser.error("--sample must be at least 1")
    from muteinous.infrastructure.inference.runtime import load_onnxruntime

    onnxruntime = load_onnxruntime()

    if args.memory_worker_backend:
        if args.synthetic is None or args.memory_report is None:
            parser.error("memory worker requires --synthetic and --memory-report")
        report = memory_worker(
            args.memory_worker_backend,
            args.synthetic,
            args.models_root,
            args.mfa_dir,
            args.nemo_dir,
            args.threads,
        )
        args.memory_report.parent.mkdir(parents=True, exist_ok=True)
        args.memory_report.write_text(
            json.dumps(report, ensure_ascii=True) + "\n", encoding="utf-8"
        )
        return
    if args.repeat_baseline is not None:
        if not args.raw.exists():
            parser.error("repeat comparison requires the repeated run at --raw")
        baseline = [
            json.loads(line)
            for line in args.repeat_baseline.read_text(encoding="utf-8").splitlines()
        ]
        repeated = [
            json.loads(line)
            for line in args.raw.read_text(encoding="utf-8").splitlines()
        ]
        report = compare_repeat_rows(baseline, repeated)
        args.aggregate_out.parent.mkdir(parents=True, exist_ok=True)
        args.aggregate_out.write_text(
            json.dumps(report, indent=2, ensure_ascii=True) + "\n", encoding="utf-8"
        )
        print(json.dumps(report, indent=2))
        return
    if args.memory:
        if args.synthetic is None:
            parser.error("--memory requires --synthetic")
        print(
            json.dumps(
                run_memory_measurements(
                    args.synthetic,
                    args.models_root,
                    args.mfa_dir,
                    args.nemo_dir,
                    args.threads,
                    args.aggregate_out,
                ),
                indent=2,
            )
        )
        return

    evaluator = Evaluator(args.models_root, args.mfa_dir, args.nemo_dir, args.threads)
    if args.diagnose_mfa_concurrency:
        if args.synthetic is None:
            parser.error("--diagnose-mfa-concurrency requires --synthetic")
        print(
            json.dumps(
                diagnose_mfa_concurrency(args.synthetic, evaluator, args.aggregate_out),
                indent=2,
            )
        )
        return
    if args.diagnose_mfa_history:
        if args.synthetic is None:
            parser.error("--diagnose-mfa-history requires --synthetic")
        print(
            json.dumps(
                diagnose_mfa_history(args.synthetic, evaluator, args.aggregate_out),
                indent=2,
            )
        )
        return
    if args.non_speech_control and args.root is None:
        parser.error("--non-speech-control requires --root")
    if args.root is not None and args.synthetic is None:
        public = run_real_audio(
            evaluator,
            args.root,
            args.sample,
            args.seed,
            args.repeats,
            args.raw,
            args.aggregate_out,
            non_speech_control=args.non_speech_control,
        )
        print(json.dumps(public, indent=2))
        return
    if args.hallucination_controls:
        report = run_hallucination_controls(
            evaluator, args.synthetic or args.aggregate_out.parent, args.aggregate_out
        )
        print(json.dumps(report, indent=2))
        return
    if args.shared_concurrency:
        if args.synthetic is None:
            parser.error("--shared-concurrency requires --synthetic")
        print(
            json.dumps(
                run_shared_concurrency(
                    evaluator, args.synthetic, args.aggregate_out, args.concurrency
                ),
                indent=2,
            )
        )
        return
    if args.parakeet_transcript:
        if args.synthetic is None:
            parser.error("--parakeet-transcript requires --synthetic")
        public = run_parakeet_transcript(
            evaluator, args.synthetic, args.raw, args.aggregate_out
        )
        print(json.dumps(public, indent=2))
        return
    all_rows: list[dict[str, Any]] = []
    dataset_summaries: dict[str, Any] = {}
    for dataset, root in (("synthetic", args.synthetic), ("real", args.root)):
        if root is None:
            continue
        truth_map = {}
        if dataset == "synthetic":
            truth_path = root / "truth.jsonl"
            truth_map = {
                row["clip_file"]: row
                for row in map(
                    json.loads, truth_path.read_text(encoding="utf-8").splitlines()
                )
            }
        paths = sorted(root.glob("*.wav"))
        if dataset == "real":
            paths = random.Random(args.seed).sample(paths, min(args.sample, len(paths)))
        backend_records: dict[str, list[dict[str, Any]]] = {
            name: [] for name in evaluator.aligners
        }
        clip_records: list[dict[str, Any]] = []
        for path in paths:
            truth_row = truth_map.get(path.name, {})
            truth = truth_row.get("words", [])
            words = (
                tuple(row["text"] for row in truth) if dataset == "synthetic" else None
            )
            raw, meta = evaluator.clip(
                path, truth_row.get("kind", dataset), words, truth, args.repeats
            )
            outputs: dict[str, list[dict[str, Any]]] = {}
            for row in raw:
                outputs[row["backend"]] = row.get("words", [])
                backend_records[row["backend"]].append(row)
                row.update(
                    {
                        "clip": path.name,
                        "mode": "ground_truth" if words is not None else "parakeet",
                    }
                )
            all_rows.extend(raw)
            clip_records.append(
                {"kind": meta["kind"], "truth": truth, "outputs": outputs}
            )

        backend_summary = {}
        for name, records in backend_records.items():
            truth_flat: list[dict[str, Any]] = []
            predicted_flat: list[dict[str, Any]] = []
            failure_types: dict[str, int] = {}
            negative_clips = negative_timed = negative_returned_words = 0
            negative_by_kind: dict[str, dict[str, int]] = {}
            audio_offset = 0.0
            for clip, record in zip(clip_records, records, strict=True):
                truth_flat.extend(
                    {
                        **word,
                        "start": word["start"] + audio_offset,
                        "end": word["end"] + audio_offset,
                    }
                    for word in clip["truth"]
                )
                predicted = clip["outputs"][name]
                predicted_flat.extend(
                    {
                        **word,
                        "start": word["start"] + audio_offset
                        if word.get("start") is not None
                        else None,
                        "end": word["end"] + audio_offset
                        if word.get("end") is not None
                        else None,
                    }
                    for word in predicted
                )
                error_type = record.get("error_type")
                if error_type:
                    failure_types[error_type] = failure_types.get(error_type, 0) + 1
                if clip["kind"] != "speech":
                    negative_clips += 1
                    negative_returned_words += len(predicted)
                    timed_words = sum(
                        word.get("start") is not None and word.get("end") is not None
                        for word in predicted
                    )
                    negative_timed += timed_words
                    kind_totals = negative_by_kind.setdefault(
                        clip["kind"],
                        {"clips": 0, "returned_words": 0, "timed_words": 0},
                    )
                    kind_totals["clips"] += 1
                    kind_totals["returned_words"] += len(predicted)
                    kind_totals["timed_words"] += timed_words
                audio_offset += record["duration"]
            timing = metrics(truth_flat, predicted_flat)
            failures = sum(row["status"] == "failed" for row in records)
            backend_summary[name] = {
                "clips": len(records),
                "failures": failures,
                "failure_types": failure_types,
                "failure_rate": failures / len(records) if records else None,
                "wall_seconds": sum(row["seconds"] for row in records),
                "audio_seconds": successful_audio_seconds(records),
                "rtf": sum(row["seconds"] for row in records)
                / max(
                    1e-12,
                    successful_audio_seconds(records, repeat_field="measured_repeats"),
                ),
                "timing": timing,
                "negative_controls": {
                    "clips": negative_clips,
                    "returned_words": negative_returned_words,
                    "timed_words": negative_timed,
                    "by_kind": negative_by_kind,
                },
            }
        dataset_summaries[dataset] = {
            "backend": backend_summary,
        }
    try:
        providers = onnxruntime.get_available_providers()
    except Exception:
        providers = []
    aggregate = {
        "providers": providers,
        "gpu": "available"
        if any("CUDA" in x or "Dml" in x for x in providers)
        else "not available/not run",
        "datasets": dataset_summaries,
    }
    if args.root is not None:
        aggregate["publication"] = (
            "local-only; do not publish without maintainer approval"
        )
    args.raw.parent.mkdir(parents=True, exist_ok=True)
    args.raw.write_text(
        "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in all_rows),
        encoding="utf-8",
    )
    public = safe_aggregate(aggregate)
    payload = json.dumps(public, indent=2, ensure_ascii=False) + "\n"
    if not privacy_check(payload):
        raise SystemExit("Aggregate contains a path")
    args.aggregate_out.parent.mkdir(parents=True, exist_ok=True)
    args.aggregate_out.write_text(payload, encoding="utf-8")
    markdown = [
        *(
            ["publication: local-only; do not publish without maintainer approval"]
            if args.root is not None
            else []
        ),
        "| Backend | Coverage | Onset bias ms | Onset abs median/p90/p99 ms | "
        "Onset within 50/100/200 ms % | End bias ms | End abs median/p90/p99 ms | "
        "End within 50/100/200 ms % | Invented coverage | Negative controls "
        "(clips/words/timed) | Failures | Failures by type | Wall s | RTF |",
        "|---|---:|---:|---|---|---:|---|---|---:|---:|---|---:|---:|",
    ]
    invented_markdown = [
        "| Backend | Invented coverage | Onset abs median/p90/p99 ms | "
        "Onset within 50/100/200 ms % | End abs median/p90/p99 ms | "
        "End within 50/100/200 ms % |",
        "|---|---:|---|---|---|---|",
    ]
    for dataset_name, summary in dataset_summaries.items():
        for backend_name, result in summary["backend"].items():
            timing = result["timing"]
            onset = timing["onset_error_seconds"]
            end = timing["end_error_seconds"]
            names = timing["invented_names"]

            def ms(value: float | None) -> str:
                return "-" if value is None else f"{value * 1000:.1f}"

            def triplet(errors: dict[str, Any]) -> str:
                return "/".join(ms(errors[key]) for key in ("median", "p90", "p99"))

            def within(errors: dict[str, Any]) -> str:
                return "/".join(
                    "-" if errors[key] is None else f"{errors[key]:.1f}"
                    for key in (
                        "within_50ms_percent",
                        "within_100ms_percent",
                        "within_200ms_percent",
                    )
                )

            markdown.append(
                f"| {dataset_name}/{backend_name} | {timing['coverage']} | "
                f"{ms(timing['signed_onset_bias_seconds'])} | {triplet(onset)} | "
                f"{within(onset)} | {ms(timing['signed_end_bias_seconds'])} | "
                f"{triplet(end)} | {within(end)} | {names['coverage']} | "
                f"{result['negative_controls']['clips']}/"
                f"{result['negative_controls']['returned_words']}/"
                f"{result['negative_controls']['timed_words']} | "
                f"{result['failures']} | "
                f"{json.dumps(result['failure_types'], sort_keys=True)} | "
                f"{result['wall_seconds']:.3f} | "
                f"{result['rtf']:.5f} |"
            )
            invented_markdown.append(
                f"| {dataset_name}/{backend_name} | {names['coverage']} | "
                f"{triplet(names['onset_error_seconds'])} | "
                f"{within(names['onset_error_seconds'])} | "
                f"{triplet(names['end_error_seconds'])} | "
                f"{within(names['end_error_seconds'])} |"
            )
    markdown.append(
        "\nNeMo feature policy: "
        f"{evaluator.aligners['nemo_fp32'].identity['feature_policy']}."
    )
    args.aggregate_out.with_suffix(".md").write_text(
        "\n".join(markdown + ["", "Invented-name subset:", *invented_markdown]) + "\n",
        encoding="utf-8",
    )
    print(json.dumps(public, indent=2))


if __name__ == "__main__":
    main()
