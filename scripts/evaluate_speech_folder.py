"""Evaluate the local CPU speech pipeline against PCM WAV files in a folder."""

from __future__ import annotations

import argparse
import ctypes
import json
import os
import random
import sys
import time
import wave
from collections import Counter
from collections.abc import Sequence
from pathlib import Path
from statistics import median
from typing import Any

import numpy as np

from muteinous.core.audio.pcm import BLOCK_FRAMES, PCMFormat
from muteinous.core.audio.resample import prepare_analysis_audio
from muteinous.core.speech.analysis import (
    SpeechAssessment,
    SpeechAssessmentKind,
    analyze_clip,
)
from muteinous.infrastructure.inference.devices import Automatic
from muteinous.infrastructure.inference.models import ModelStore
from muteinous.infrastructure.inference.pipeline import (
    CPU_ENGINE,
    build_speech_pipeline,
    plan_speech_analysis,
)
from muteinous.models.segment import SegmentKey
from muteinous.models.speech import WordTiming

_REPRESENTATIONS = {1: "u8", 2: "s16", 3: "s24", 4: "s32"}


def _arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--models-root", required=True, type=Path)
    parser.add_argument("--input", required=True, type=Path)
    parser.add_argument("--sample", type=int)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--label", default="")
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--threads", type=int, default=4)
    parser.add_argument("--listen", type=int, default=20)
    args = parser.parse_args()
    if args.sample is not None and args.sample < 0:
        parser.error("--sample must be nonnegative")
    if args.threads <= 0:
        parser.error("--threads must be positive")
    if args.listen < 0:
        parser.error("--listen must be nonnegative")
    return args


def _validate_paths(input_path: Path, output_path: Path) -> tuple[Path, Path]:
    if not input_path.is_dir():
        raise ValueError("--input must be an existing directory")
    input_dir = input_path.resolve()
    output_dir = output_path.resolve()
    try:
        output_dir.relative_to(input_dir)
    except ValueError:
        pass
    else:
        raise ValueError("--out must resolve outside the input directory")
    repo_root = Path(__file__).resolve().parents[1]
    try:
        output_dir.relative_to(repo_root)
    except ValueError:
        pass
    else:
        raise ValueError("--out must resolve outside the repository root")
    return input_dir, output_dir


def _wav_samples(path: Path) -> tuple[np.ndarray, PCMFormat]:
    with wave.open(str(path), "rb") as source:
        channels = source.getnchannels()
        rate = source.getframerate()
        width = source.getsampwidth()
        frames = source.getnframes()
        if source.getcomptype() != "NONE":
            raise ValueError("compressed WAV is unsupported")
        try:
            representation = _REPRESENTATIONS[width]
        except KeyError as error:
            raise ValueError(f"unsupported PCM sample width: {width} bytes") from error
        info = PCMFormat(rate, channels, representation, frames)  # type: ignore[arg-type]
        blocks: list[bytes] = []
        read_frames = 0
        while read_frames < frames:
            block = source.readframes(min(BLOCK_FRAMES, frames - read_frames))
            if not block:
                raise ValueError("WAV ended before its declared frame count")
            blocks.append(block)
            read_frames += len(block) // info.frame_bytes
        samples = prepare_analysis_audio(info, blocks)
    return samples, info


def _memory_peak_bytes() -> int | None:
    if os.name != "nt":
        return None
    from ctypes import wintypes

    class ProcessMemoryCounters(ctypes.Structure):
        _fields_ = [
            ("cb", wintypes.DWORD),
            ("PageFaultCount", wintypes.DWORD),
            ("PeakWorkingSetSize", ctypes.c_size_t),
            ("WorkingSetSize", ctypes.c_size_t),
            ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
            ("QuotaPagedPoolUsage", ctypes.c_size_t),
            ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
            ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
            ("PagefileUsage", ctypes.c_size_t),
            ("PeakPagefileUsage", ctypes.c_size_t),
        ]

    psapi = ctypes.WinDLL("Psapi.dll")
    kernel = ctypes.WinDLL("Kernel32.dll")
    kernel.GetCurrentProcess.restype = wintypes.HANDLE
    kernel.GetCurrentProcess.argtypes = []
    psapi.GetProcessMemoryInfo.argtypes = [
        wintypes.HANDLE,
        ctypes.POINTER(ProcessMemoryCounters),
        wintypes.DWORD,
    ]
    psapi.GetProcessMemoryInfo.restype = wintypes.BOOL
    counters = ProcessMemoryCounters()
    counters.cb = ctypes.sizeof(counters)
    if not psapi.GetProcessMemoryInfo(
        kernel.GetCurrentProcess(), ctypes.byref(counters), counters.cb
    ):
        return None
    return int(counters.PeakWorkingSetSize)


def _percentile(values: Sequence[float], percentile: float) -> float | None:
    return float(np.percentile(values, percentile)) if values else None


def _short_reason(error: Exception) -> str:
    text = str(error).replace("\r", " ").replace("\n", " ").strip()
    return text[:240] or type(error).__name__


def _record(
    relative_path: str,
    samples: np.ndarray,
    info: PCMFormat,
    pipeline: Any,
) -> dict[str, Any]:
    duration = info.frames / info.rate
    started = time.perf_counter()
    try:
        assessment, result = analyze_clip(
            SegmentKey("local-eval", relative_path),
            samples,
            duration,
            pipeline,
            lambda: False,
        )
    except Exception as error:
        assessment = SpeechAssessment(SpeechAssessmentKind.FAILED, _short_reason(error))
        result = None
    elapsed = time.perf_counter() - started
    words = () if result is None else result.words
    aligned = sum(word.start is not None and word.end is not None for word in words)
    return {
        "path": relative_path,
        "duration_seconds": duration,
        "native_rate": info.rate,
        "channels": info.channels,
        "bits": info.width * 8,
        "assessment_kind": assessment.kind.value,
        "detail": assessment.detail,
        "bounded_output": assessment.bounded_output,
        "transcript": None if result is None else result.transcript,
        "words": [_word_json(word) for word in words],
        "aligned_words": aligned,
        "unaligned_words": len(words) - aligned,
        "elapsed_seconds": elapsed,
        "rtf": elapsed / duration if duration > 0 else None,
    }


def _word_json(word: WordTiming) -> dict[str, object]:
    return {
        "word": word.text,
        "start": word.start,
        "end": word.end,
        "score": word.alignment_score,
    }


def _unreadable_record(relative_path: str, error: Exception) -> dict[str, Any]:
    return {
        "path": relative_path,
        "duration_seconds": None,
        "native_rate": None,
        "channels": None,
        "bits": None,
        "assessment_kind": "unreadable",
        "detail": _short_reason(error),
        "bounded_output": False,
        "transcript": None,
        "words": [],
        "aligned_words": 0,
        "unaligned_words": 0,
        "elapsed_seconds": 0.0,
        "rtf": None,
    }


def _listen_clips(
    records: Sequence[dict[str, Any]], limit: int
) -> list[dict[str, Any]]:
    recognized = sorted(
        (
            record
            for record in records
            if record["assessment_kind"] == SpeechAssessmentKind.SPEECH_RECOGNIZED.value
        ),
        key=lambda record: (record["duration_seconds"], record["path"]),
    )
    count = min(limit, len(recognized))
    if count == 0:
        return []
    if count == 1:
        indices = [0]
    else:
        indices = [
            round(index * (len(recognized) - 1) / (count - 1)) for index in range(count)
        ]
    return [recognized[index] for index in indices]


def _write_listen(path: Path, records: Sequence[dict[str, Any]]) -> None:
    lines = ["# Human spot-check clips", ""]
    if not records:
        lines.extend(["No speech-recognized clips were selected.", ""])
    for record in records:
        transcript = str(record["transcript"] or "").replace("\n", " ")
        lines.extend(
            [
                f"## {record['path']}",
                "",
                f"Duration: {record['duration_seconds']:.3f} s",
                "",
                f"Transcript: {transcript}",
                "",
                "| Word | Start (s) | End (s) |",
                "| --- | ---: | ---: |",
            ]
        )
        for word in record["words"]:
            start = "—" if word["start"] is None else f"{word['start']:.3f}"
            end = "—" if word["end"] is None else f"{word['end']:.3f}"
            safe_word = str(word["word"]).replace("|", "\\|")
            lines.append(f"| {safe_word} | {start} | {end} |")
        lines.append("")
    path.write_text("\n".join(lines), encoding="utf-8")


def _summary(
    records: Sequence[dict[str, Any]],
    label: str,
    found_count: int,
    elapsed: float,
    peak_memory: int | None,
) -> dict[str, Any]:
    kinds = Counter(str(record["assessment_kind"]) for record in records)
    readable = [
        record for record in records if record["assessment_kind"] != "unreadable"
    ]
    words_per_clip = [float(len(record["words"])) for record in readable]
    words = [word for record in records for word in record["words"]]
    overlapping_consecutive_words = 0
    for record in records:
        previous_end: float | None = None
        for word in record["words"]:
            start = word["start"]
            end = word["end"]
            if start is None or end is None:
                continue
            if previous_end is not None and start < previous_end:
                overlapping_consecutive_words += 1
            previous_end = end
    aligned = [
        float(word["end"] - word["start"])
        for word in words
        if word["start"] is not None and word["end"] is not None
    ]
    rtf = [float(record["rtf"]) for record in records if record["rtf"] is not None]
    word_count = len(words)
    aligned_count = sum(
        word["start"] is not None and word["end"] is not None for word in words
    )
    return {
        "label": label,
        "files_found": found_count,
        "files_sampled": len(records),
        "counts": dict(sorted(kinds.items())),
        "speech_recognized_share": (
            kinds[SpeechAssessmentKind.SPEECH_RECOGNIZED.value] / len(readable)
            if readable
            else 0.0
        ),
        "words_per_clip": {
            "median": median(words_per_clip) if words_per_clip else None,
            "p90": _percentile(words_per_clip, 90),
        },
        "unaligned_word_share": (word_count - aligned_count) / word_count
        if word_count
        else 0.0,
        "bounded_outputs": sum(bool(record["bounded_output"]) for record in records),
        "aligned_word_durations_seconds": {
            "median": median(aligned) if aligned else None,
            "p90": _percentile(aligned, 90),
            "max": max(aligned) if aligned else None,
        },
        "overlapping_consecutive_words": overlapping_consecutive_words,
        "overlap_metric_note": "Informational only; D68 permits overlapping word intervals.",
        "rtf": {
            "median": median(rtf) if rtf else None,
            "p90": _percentile(rtf, 90),
        },
        "total_wall_seconds": elapsed,
        "peak_working_set_bytes": peak_memory,
    }


def _run(args: argparse.Namespace) -> int:
    started = time.perf_counter()
    input_dir, output_dir = _validate_paths(args.input, args.out)
    paths = sorted(
        (
            path
            for path in input_dir.rglob("*")
            if path.is_file() and path.suffix.lower() == ".wav"
        ),
        key=lambda path: path.relative_to(input_dir).as_posix().casefold(),
    )
    found_count = len(paths)
    if args.sample is not None and args.sample < found_count:
        paths = random.Random(args.seed).sample(paths, args.sample)
        paths.sort(key=lambda path: path.relative_to(input_dir).as_posix().casefold())

    store = ModelStore(args.models_root)
    plan = plan_speech_analysis(Automatic(), store, whisper_tool=None)
    if plan.engine != CPU_ENGINE:
        raise RuntimeError(
            f"Automatic planning resolved to unexpected engine: {plan.engine}"
        )
    output_dir.mkdir(parents=True, exist_ok=True)
    pipeline = build_speech_pipeline(
        plan,
        store,
        whisper_tool=None,
        scratch_dir=output_dir,
        threads=args.threads,
    )

    records: list[dict[str, Any]] = []
    clips_path = output_dir / "clips.jsonl"
    with clips_path.open("w", encoding="utf-8", newline="\n") as clips_file:
        for path in paths:
            relative_path = path.relative_to(input_dir).as_posix()
            try:
                samples, info = _wav_samples(path)
                record = _record(relative_path, samples, info, pipeline)
            except Exception as error:
                record = _unreadable_record(relative_path, error)
            records.append(record)
            clips_file.write(
                json.dumps(record, ensure_ascii=False, allow_nan=False) + "\n"
            )
    total_elapsed = time.perf_counter() - started
    summary = _summary(
        records, args.label, found_count, total_elapsed, _memory_peak_bytes()
    )
    (output_dir / "summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
        encoding="utf-8",
    )
    _write_listen(output_dir / "listen.md", _listen_clips(records, args.listen))
    print(
        json.dumps(
            {
                "label": summary["label"],
                "counts": summary["counts"],
                "speech_recognized_share": summary["speech_recognized_share"],
                "words_per_clip": summary["words_per_clip"],
                "unaligned_word_share": summary["unaligned_word_share"],
                "bounded_outputs": summary["bounded_outputs"],
                "aligned_word_durations_seconds": summary[
                    "aligned_word_durations_seconds"
                ],
                "overlapping_consecutive_words": summary[
                    "overlapping_consecutive_words"
                ],
                "overlap_metric_note": summary["overlap_metric_note"],
                "rtf": summary["rtf"],
                "total_wall_seconds": summary["total_wall_seconds"],
                "peak_working_set_bytes": summary["peak_working_set_bytes"],
            },
            ensure_ascii=False,
            allow_nan=False,
        )
    )
    return 0


if __name__ == "__main__":
    try:
        sys.exit(_run(_arguments()))
    except Exception as error:
        print(_short_reason(error), file=sys.stderr)
        sys.exit(2)
