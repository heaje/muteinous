"""Analyze one explicitly selected audiobook in bounded, resumable windows."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import random
import subprocess
import sys
import tempfile
import threading
import time
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from dataclasses import dataclass
from importlib import import_module, metadata
from pathlib import Path
from typing import Any, Iterable, Sequence, cast

import numpy as np

from muteinous.core.audio.pcm import BLOCK_FRAMES, PCMFormat
from muteinous.core.audio.resample import prepare_analysis_audio
from muteinous.core.speech.analysis import SpeechAssessmentKind, analyze_clip
from muteinous.infrastructure.inference.models import ModelStore, SetupBlocker
from muteinous.infrastructure.inference.pipeline import (
    build_speech_pipeline,
    plan_speech_analysis,
)
from muteinous.infrastructure.persistence.performance_settings import (
    audio_in_flight_limit_seconds,
    recommend_settings,
)
from muteinous.infrastructure.platform.hardware import detect_hardware
from muteinous.models.segment import SegmentKey
from muteinous.models.speech import WordTiming

_UNRESOLVED = {
    SpeechAssessmentKind.FAILED,
    SpeechAssessmentKind.NOT_ASSESSED,
    SpeechAssessmentKind.STALE_SOURCE,
}


@dataclass(frozen=True, slots=True)
class Window:
    index: int
    start: float
    end: float

    @property
    def duration(self) -> float:
        return self.end - self.start


def make_windows(
    duration: float, window_seconds: float, overlap_seconds: float
) -> list[Window]:
    if duration <= 0 or window_seconds <= 0 or overlap_seconds < 0:
        raise ValueError("duration/window must be positive and overlap nonnegative")
    if overlap_seconds >= window_seconds:
        raise ValueError("overlap must be shorter than the window")
    stride = window_seconds - overlap_seconds
    starts = [0.0]
    while starts[-1] + window_seconds < duration:
        starts.append(starts[-1] + stride)
    windows = [
        Window(i, start, min(duration, start + window_seconds))
        for i, start in enumerate(starts)
    ]
    if len(windows) > 1 and windows[-1].duration < 5.0:
        previous = windows[-2]
        windows[-2:] = [Window(previous.index, previous.start, duration)]
    return windows


def choose_windows(windows: list[Window], count: int, seed: int) -> list[Window]:
    if count < 1:
        raise ValueError("sample-windows must be positive")
    if count >= len(windows):
        return windows
    rng = random.Random(seed)
    indices = sorted(
        {
            min(len(windows) - 1, int((i + rng.random()) * len(windows) / count))
            for i in range(count)
        }
    )
    while len(indices) < count:
        candidate = min(
            range(len(windows)), key=lambda i: (min(abs(i - x) for x in indices), i)
        )
        indices.append(candidate)
        indices.sort()
    return [windows[i] for i in indices]


def stitch_words(
    windows: Iterable[Window], results: dict[int, list[WordTiming]]
) -> list[dict[str, object]]:
    selected = list(windows)
    output: list[dict[str, object]] = []
    for pos, window in enumerate(selected):
        lo = (
            0.0
            if pos == 0
            else (selected[pos - 1].end + window.start) / 2
            if selected[pos - 1].end > window.start
            else window.start
        )
        hi = (
            window.end
            if pos == len(selected) - 1 or selected[pos + 1].start >= window.end
            else (window.end + selected[pos + 1].start) / 2
        )
        for result_word in results.get(window.index, []):
            start = (
                None if result_word.start is None else window.start + result_word.start
            )
            end = None if result_word.end is None else window.start + result_word.end
            midpoint = None if start is None or end is None else (start + end) / 2
            if midpoint is not None and not (
                lo <= midpoint < hi or (pos == len(selected) - 1 and midpoint == hi)
            ):
                continue
            output.append(
                {
                    "index": len(output),
                    "text": result_word.text,
                    "start_s": start,
                    "end_s": end,
                    "alignment_score": result_word.alignment_score,
                    "window": window.index,
                }
            )
    output.sort(
        key=lambda item: (
            float("inf") if item["start_s"] is None else cast(float, item["start_s"]),
            cast(int, item["window"]),
        )
    )
    for index, item in enumerate(output):
        item["index"] = index
    return output


def unresolved_exit_code(mode: str, unresolved: Sequence[object]) -> int:
    return 3 if mode == "full" and unresolved else 0


def reusable_window(
    path: Path, signature: str, source_sha256: str, window: Window
) -> dict[str, Any] | None:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
        if (
            value.get("pipeline_signature") == signature
            and value.get("source_sha256") == source_sha256
            and value.get("window_start") == window.start
            and value.get("window_duration") == window.duration
            and isinstance(value.get("words"), list)
        ):
            return cast(dict[str, Any], value)
    except OSError, UnicodeError, json.JSONDecodeError:
        pass
    return None


def _atomic_json(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + f".{os.getpid()}.tmp")
    try:
        temporary.write_text(
            json.dumps(value, ensure_ascii=True, indent=2), encoding="utf-8"
        )
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def _hash_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for block in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _source_info(path: Path) -> dict[str, object]:
    stat = path.stat()
    return {
        "sha256": _hash_file(path),
        "size": stat.st_size,
        "mtime_ns": stat.st_mtime_ns,
    }


def validate_output_path(output: Path, repo_root: Path, book: Path) -> Path:
    if not output.is_absolute():
        raise ValueError("relative paths are not accepted")
    resolved = output.resolve()
    for protected in (repo_root.resolve(), book.resolve().parent):
        try:
            resolved.relative_to(protected)
        except ValueError:
            continue
        raise ValueError("--out-dir must be outside the repository and book directory")
    return resolved


def _probe(ffmpeg: Path, book: Path) -> tuple[float, int, int, list[dict[str, Any]]]:
    ffprobe = ffmpeg.with_name("ffprobe.exe" if os.name == "nt" else "ffprobe")
    command = [
        str(ffprobe),
        "-v",
        "error",
        "-show_streams",
        "-show_format",
        "-show_chapters",
        "-of",
        "json",
        str(book),
    ]
    try:
        value = json.loads(
            subprocess.run(
                command,
                check=True,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="strict",
            ).stdout
        )
    except (OSError, subprocess.CalledProcessError, json.JSONDecodeError) as error:
        raise ValueError("ffprobe could not inspect the selected book") from error
    audio = [
        stream
        for stream in value.get("streams", [])
        if stream.get("codec_type") == "audio"
    ]
    if len(audio) != 1 or audio[0].get("codec_name") != "aac":
        raise ValueError("only single-stream AAC audio is supported")
    rate, channels = int(audio[0]["sample_rate"]), int(audio[0]["channels"])
    if channels not in (1, 2):
        raise ValueError("only mono or stereo audio is supported")
    duration = float(audio[0].get("duration") or value["format"]["duration"])
    if duration <= 0:
        raise ValueError("audio duration is invalid")
    return duration, rate, channels, value.get("chapters", [])


def _chapter_title(chapters: list[dict[str, Any]], start: float) -> str | None:
    for chapter in chapters:
        if (
            float(chapter.get("start_time", 0))
            <= start
            < float(chapter.get("end_time", 0))
        ):
            tags = chapter.get("tags", {})
            return cast(str | None, tags.get("title"))
    return None


def _decode(
    ffmpeg: Path, book: Path, rate: int, channels: int, window: Window | None
) -> Iterable[bytes]:
    command = [str(ffmpeg), "-v", "error"]
    if window is not None:
        command += ["-ss", f"{window.start:.9f}"]
    command += ["-i", str(book)]
    if window is not None:
        command += ["-t", f"{window.duration:.9f}"]
    command += [
        "-map",
        "0:a:0",
        "-f",
        "s16le",
        "-acodec",
        "pcm_s16le",
        "-ar",
        str(rate),
        "-ac",
        str(channels),
        "pipe:1",
    ]
    stderr_file = tempfile.TemporaryFile()
    process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=stderr_file)
    assert process.stdout is not None
    frame_bytes = channels * 2
    try:
        while True:
            block = process.stdout.read(BLOCK_FRAMES * frame_bytes)
            if not block:
                break
            yield block
        if process.wait() != 0:
            stderr_file.seek(max(0, stderr_file.tell() - 65536))
            stderr = stderr_file.read(65536)
            raise RuntimeError(
                f"ffmpeg decode failed: {stderr.decode('utf-8', errors='replace')}"
            )
    finally:
        if process.poll() is None:
            process.kill()
            process.wait()
        stderr_file.close()


def _sequential_windows(
    ffmpeg: Path,
    book: Path,
    rate: int,
    channels: int,
    windows: list[Window],
) -> Iterable[tuple[Window, list[bytes], float]]:
    """Yield overlapping ranges from one decode, retaining only the overlap."""
    frame_bytes = channels * 2
    buffer = bytearray()
    buffer_start = 0
    stream_end = 0
    blocks = iter(_decode(ffmpeg, book, rate, channels, None))
    for position, window in enumerate(windows):
        start_frame = round(window.start * rate)
        end_frame = round(window.end * rate)
        decode_started = time.perf_counter()
        while stream_end < end_frame:
            try:
                block = next(blocks)
            except StopIteration:
                break
            buffer.extend(block)
            stream_end += len(block) // frame_bytes
        available_end = min(end_frame, stream_end)
        first = max(0, start_frame - buffer_start) * frame_bytes
        last = max(0, available_end - buffer_start) * frame_bytes
        payload = bytes(buffer[first:last])
        chunks = [
            payload[offset : offset + BLOCK_FRAMES * frame_bytes]
            for offset in range(0, len(payload), BLOCK_FRAMES * frame_bytes)
        ]
        yield window, chunks, time.perf_counter() - decode_started
        if position + 1 < len(windows):
            next_start = round(windows[position + 1].start * rate)
            discard = max(0, next_start - buffer_start) * frame_bytes
            del buffer[:discard]
            buffer_start += discard // frame_bytes


def _peak_working_set() -> int | None:
    try:
        return int(import_module("psutil").Process().memory_info().peak_wset)
    except ImportError, AttributeError, OSError:
        return None


def _version(package: str) -> str | None:
    try:
        return metadata.version(package)
    except metadata.PackageNotFoundError:
        return None


def _args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("ffmpeg", "book", "models-root", "out-dir"):
        parser.add_argument("--" + name, required=True, type=Path)
    parser.add_argument("--mode", choices=("sample", "full"), default="sample")
    parser.add_argument("--sample-windows", type=int, default=10)
    parser.add_argument("--window-seconds", type=float, default=60)
    parser.add_argument("--overlap-seconds", type=float, default=8)
    parser.add_argument("--workers", type=int)
    parser.add_argument("--threads", type=int)
    parser.add_argument("--seed", type=int, default=0)
    return parser.parse_args()


def _run(args: argparse.Namespace) -> int:
    paths = (args.ffmpeg, args.book, args.models_root, args.out_dir)
    if any(not path.is_absolute() for path in paths):
        raise ValueError("relative paths are not accepted")
    root = Path(__file__).resolve().parents[2]
    book = args.book.resolve()
    output = validate_output_path(args.out_dir, root, book)
    ffmpeg = args.ffmpeg.resolve()
    if args.sample_windows < 1 or args.window_seconds <= 0 or args.overlap_seconds < 0:
        raise ValueError("window/sample parameters must be positive")
    before = _source_info(book)
    duration, rate, channels, chapters = _probe(ffmpeg, book)
    store = ModelStore(args.models_root)
    plan = plan_speech_analysis(store)
    hardware = detect_hardware()
    defaults = recommend_settings(hardware)
    workers = args.workers or defaults.workers
    threads = args.threads or defaults.threads_per_worker
    if workers < 1 or threads < 1:
        raise ValueError("workers and threads must be positive")
    in_flight_limit = audio_in_flight_limit_seconds(hardware.physical_memory_bytes)
    pipeline = build_speech_pipeline(plan, store, threads=threads)
    if args.window_seconds > pipeline.max_clip_seconds:
        raise ValueError("--window-seconds exceeds pipeline.max_clip_seconds")
    windows = make_windows(duration, args.window_seconds, args.overlap_seconds)
    if args.mode == "sample":
        windows = choose_windows(windows, args.sample_windows, args.seed)
    signature = plan.signature.sha256
    (output / "windows").mkdir(parents=True, exist_ok=True)
    words_by_window: dict[int, list[WordTiming]] = {}
    records: dict[int, dict[str, Any]] = {}
    unresolved: list[dict[str, object]] = []
    reused = computed = 0
    decode_seconds = prepare_seconds = recognize_seconds = 0.0
    started = time.perf_counter()
    cpu_started = time.process_time()
    stop = threading.Event()

    def run_window(window: Window, chunks: list[bytes]) -> dict[str, Any]:
        prep = time.perf_counter()
        pcm = PCMFormat(rate, channels, "s16", sum(map(len, chunks)) // (channels * 2))
        samples = prepare_analysis_audio(pcm, chunks)
        prep_elapsed = time.perf_counter() - prep
        analysis = time.perf_counter()
        assessment, result = analyze_clip(
            SegmentKey("audiobook-filter", f"window-{window.index:05d}"),
            samples,
            window.duration,
            pipeline,
            stop.is_set,
        )
        return {
            "window": window,
            "assessment": assessment,
            "words": [] if result is None else list(result.words),
            "prepare_seconds": prep_elapsed,
            "recognize_seconds": time.perf_counter() - analysis,
        }

    futures: dict[Future[dict[str, Any]], Window] = {}
    progress_started = time.perf_counter()

    def drain_one() -> None:
        done, _ = wait(futures, return_when=FIRST_COMPLETED)
        for future in done:
            finished = futures.pop(future)
            records[finished.index] = future.result()

    def submit_window(
        pool: ThreadPoolExecutor, window: Window, chunks: list[bytes]
    ) -> None:
        while futures and (
            sum(item.duration for item in futures.values()) + window.duration
            > in_flight_limit
        ):
            drain_one()
        futures[pool.submit(run_window, window, chunks)] = window

    try:
        with ThreadPoolExecutor(max_workers=workers) as pool:
            if args.mode == "full":
                decoded = _sequential_windows(ffmpeg, book, rate, channels, windows)
                for window, chunks, elapsed_decode in decoded:
                    decode_seconds += elapsed_decode
                    path = output / "windows" / f"win_{window.index:05d}.json"
                    cached = reusable_window(
                        path, signature, str(before["sha256"]), window
                    )
                    if cached is not None:
                        records[window.index] = cached
                        reused += 1
                    else:
                        submit_window(pool, window, chunks)
                    while len(futures) >= workers + 2:
                        drain_one()
                    if stop.is_set():
                        break
                    if (window.index + 1) % 10 == 0:
                        print(
                            f"windows={window.index + 1} reused={reused} "
                            f"computed={len(records) - reused} "
                            f"elapsed={time.perf_counter() - progress_started:.1f}s",
                            file=sys.stderr,
                        )
            else:
                for window in windows:
                    decode_started = time.perf_counter()
                    chunks = list(_decode(ffmpeg, book, rate, channels, window))
                    decode_seconds += time.perf_counter() - decode_started
                    path = output / "windows" / f"win_{window.index:05d}.json"
                    cached = reusable_window(
                        path, signature, str(before["sha256"]), window
                    )
                    if cached is not None:
                        records[window.index] = cached
                        reused += 1
                    else:
                        submit_window(pool, window, chunks)
                    while len(futures) >= workers + 2:
                        drain_one()
                    if (window.index + 1) % 10 == 0:
                        print(
                            f"windows={window.index + 1} reused={reused} "
                            f"computed={len(records) - reused} "
                            f"elapsed={time.perf_counter() - progress_started:.1f}s",
                            file=sys.stderr,
                        )
            for future in list(futures):
                window = futures[future]
                records[window.index] = future.result()
    except KeyboardInterrupt:
        stop.set()
        return 130
    computed = len(windows) - reused
    for window in windows:
        record = records.get(window.index)
        if record is None:
            continue
        if "assessment" not in record:
            assessment_kind = record["assessment_kind"]
            data_words = record.get("words", [])
            words_by_window[window.index] = [WordTiming(**item) for item in data_words]
            kind = assessment_kind
        else:
            assessment = record["assessment"]
            kind = assessment.kind.value
            words_by_window[window.index] = record["words"]
            if assessment.kind in _UNRESOLVED:
                unresolved.append(
                    {
                        "index": window.index,
                        "start": window.start,
                        "end": window.end,
                        "kind": kind,
                        "detail": assessment.detail,
                    }
                )
            value = {
                "pipeline_signature": signature,
                "source_sha256": before["sha256"],
                "window_start": window.start,
                "window_duration": window.duration,
                "assessment_kind": kind,
                "detail": assessment.detail,
                "words": [
                    {
                        "text": w.text,
                        "start": w.start,
                        "end": w.end,
                        "alignment_score": w.alignment_score,
                    }
                    for w in record["words"]
                ],
            }
            _atomic_json(output / "windows" / f"win_{window.index:05d}.json", value)
            prepare_seconds += record["prepare_seconds"]
            recognize_seconds += record["recognize_seconds"]
        if kind in {item.value for item in _UNRESOLVED} and not any(
            x["index"] == window.index for x in unresolved
        ):
            unresolved.append(
                {
                    "index": window.index,
                    "start": window.start,
                    "end": window.end,
                    "kind": kind,
                    "detail": record.get("detail"),
                }
            )
    stitched = stitch_words(windows, words_by_window)
    after = _source_info(book)
    metrics = {
        "wall_seconds": time.perf_counter() - started,
        "process_cpu_seconds": time.process_time() - cpu_started,
        "peak_working_set_bytes": _peak_working_set(),
        "decode_seconds": decode_seconds,
        "prepare_seconds": prepare_seconds,
        "recognize_align_seconds": recognize_seconds,
        "windows_total": len(windows),
        "windows_reused": reused,
        "windows_computed": computed,
        "windows_unresolved": unresolved,
        "words_total": len(stitched),
        "words_unaligned": sum(word["start_s"] is None for word in stitched),
        "workers": workers,
        "threads": threads,
        "in_flight_limit_seconds": in_flight_limit,
        "source_before": before,
        "source_after": after,
        "ffmpeg": str(ffmpeg),
        "ffmpeg_sha256": _hash_file(ffmpeg),
        "python": sys.version,
        "numpy": np.__version__,
        "onnxruntime": _version("onnxruntime"),
        "sherpa_onnx": _version("sherpa-onnx"),
        "platform": platform.platform(),
    }
    output_value = {
        "duration_seconds": duration,
        "sample_rate": rate,
        "channels": channels,
        "mode": args.mode,
        "window_seconds": args.window_seconds,
        "overlap_seconds": args.overlap_seconds,
        "seed": args.seed,
        "pipeline_signature": signature,
        "source_sha256": before["sha256"],
        "models": plan.to_json_value()["models"],
        "windows": [
            {
                "index": w.index,
                "start": w.start,
                "duration": w.duration,
                "chapter": _chapter_title(chapters, w.start),
            }
            for w in windows
        ],
        "words": stitched,
    }
    _atomic_json(output / "words.json", output_value)
    _atomic_json(output / "metrics.json", metrics)
    if before != after:
        raise ValueError("source changed during analysis")
    return unresolved_exit_code(args.mode, unresolved)


def main() -> int:
    try:
        return _run(_args())
    except SetupBlocker as error:
        print(str(error), file=sys.stderr)
        return 1
    except (
        OSError,
        RuntimeError,
        ValueError,
        KeyError,
        subprocess.SubprocessError,
    ) as error:
        print(json.dumps({"error": str(error)}, ensure_ascii=True), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
