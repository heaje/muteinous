"""Launch one real-installation job with live, sanitized output collection."""

from __future__ import annotations

import argparse
import json
import math
import subprocess
import sys
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from probe import _safe_error, _sample_gpu


def _display_reset_events(start: datetime, end: datetime) -> int | None:
    if sys.platform != "win32":
        return None
    script = f"""
$start = [datetime]::Parse('{start.isoformat()}')
$end = [datetime]::Parse('{end.isoformat()}')
$events = @(Get-WinEvent -FilterHashtable @{{LogName='System';ProviderName='Display';Id=4101;StartTime=$start;EndTime=$end}} -ErrorAction SilentlyContinue)
[Console]::Write($events.Count)
"""
    try:
        result = subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script],
            capture_output=True,
            text=True,
            check=False,
        )
    except OSError:
        return None
    if result.returncode:
        return None
    try:
        return int(result.stdout.strip() or "0")
    except ValueError:
        return None


def _arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", required=True, type=Path)
    parser.add_argument("--models-root", required=True, type=Path)
    parser.add_argument("--candidate-models", type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--role", choices=("baseline", "candidate"), required=True)
    parser.add_argument("--research-aligner", choices=("nemo-int8",))
    parser.add_argument("--workers", type=int, default=8)
    parser.add_argument("--aligner-threads", type=int, default=2)
    parser.add_argument("--decoder-threads", type=int, default=1)
    parser.add_argument("--batch-size", type=int, default=1)
    parser.add_argument("--batch-length-bucket-ms", type=int)
    parser.add_argument("--batch-length-buckets-seconds")
    parser.add_argument("--batch-max-padded-seconds", type=float)
    parser.add_argument("--max-wait-ms", type=float, default=5)
    parser.add_argument("--subset-size", type=int, default=0)
    parser.add_argument("--seed", type=int, default=125)
    parser.add_argument("--sample-gpu", action="store_true")
    parser.add_argument("--word-timings", action="store_true")
    parser.add_argument("--timeout", type=float, default=1800)
    args = parser.parse_args()
    if args.timeout <= 0:
        parser.error("--timeout must be positive")
    if args.batch_max_padded_seconds is not None and (
        not math.isfinite(args.batch_max_padded_seconds)
        or args.batch_max_padded_seconds <= 0
    ):
        parser.error("--batch-max-padded-seconds must be positive and finite")
    return args


def _drain(stream: Any, destination: Path) -> None:
    with destination.open("w", encoding="utf-8") as output:
        for line in iter(stream.readline, ""):
            output.write(_safe_error(line.replace("\x00", "")))
            output.flush()


def _run(args: argparse.Namespace) -> int:
    args.out.mkdir(parents=True, exist_ok=True)
    ready = args.out / "inference-started.ready"
    ready.unlink(missing_ok=True)
    child = [
        sys.executable,
        "-u",
        str(Path(__file__).with_name("speech_job.py")),
        "--root",
        str(args.root),
        "--models-root",
        str(args.models_root),
        "--out",
        str(args.out),
        "--role",
        args.role,
        "--research-aligner",
        args.research_aligner or "none",
        "--workers",
        str(args.workers),
        "--aligner-threads",
        str(args.aligner_threads),
        "--decoder-threads",
        str(args.decoder_threads),
        "--batch-size",
        str(args.batch_size),
        "--max-wait-ms",
        str(args.max_wait_ms),
        "--subset-size",
        str(args.subset_size),
        "--seed",
        str(args.seed),
        "--ready-file",
        str(ready),
    ]
    if args.batch_length_bucket_ms is not None:
        if args.batch_length_bucket_ms < 1:
            raise ValueError("--batch-length-bucket-ms must be positive")
        child.extend(["--batch-length-bucket-ms", str(args.batch_length_bucket_ms)])
    if args.batch_length_buckets_seconds is not None:
        child.extend(
            [
                "--batch-length-buckets-seconds",
                args.batch_length_buckets_seconds,
            ]
        )
    if args.batch_max_padded_seconds is not None:
        child.extend(
            [
                "--batch-max-padded-seconds",
                str(args.batch_max_padded_seconds),
            ]
        )
    if args.candidate_models is not None:
        child.extend(["--candidate-models", str(args.candidate_models)])
    if args.word_timings:
        child.append("--word-timings")
    process = subprocess.Popen(
        child,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
        bufsize=1,
    )
    assert process.stdout is not None
    assert process.stderr is not None
    logs = args.out / "logs"
    logs.mkdir(exist_ok=True)
    readers = [
        threading.Thread(
            target=_drain,
            args=(process.stdout, logs / "speech-job.stdout.log"),
            daemon=True,
        ),
        threading.Thread(
            target=_drain,
            args=(process.stderr, logs / "speech-job.stderr.log"),
            daemon=True,
        ),
    ]
    for reader in readers:
        reader.start()
    started = datetime.now(timezone.utc)
    deadline = time.monotonic() + args.timeout
    counter_sample: dict[str, Any] | None = None
    if args.sample_gpu and args.role == "candidate":
        while (
            process.poll() is None
            and not ready.exists()
            and time.monotonic() < deadline
        ):
            time.sleep(0.1)
        if ready.exists() and process.poll() is None:
            counter_sample = _sample_gpu(process.pid)
        else:
            counter_sample = {
                "available": False,
                "error": "recognition did not reach its sampling point",
            }
    timed_out = time.monotonic() >= deadline and process.poll() is None
    if timed_out:
        process.kill()
        status = process.wait()
    else:
        try:
            status = process.wait(timeout=max(0.001, deadline - time.monotonic()))
        except subprocess.TimeoutExpired:
            timed_out = True
            process.kill()
            status = process.wait()
    finished = datetime.now(timezone.utc)
    for reader in readers:
        reader.join()
    if timed_out:
        raise TimeoutError(
            f"speech worker exceeded --timeout {args.timeout:g}s; "
            "child killed; inspect sanitized logs under --out"
        )
    if status:
        raise RuntimeError("speech worker failed; inspect sanitized logs under --out")
    summary_path = args.out / "summary.json"
    summary = json.loads(summary_path.read_text(encoding="utf-8"))
    summary["speech_job_benchmark"]["gpu_counter_sample"] = counter_sample
    summary["speech_job_benchmark"]["worker_return_code"] = status
    summary["speech_job_benchmark"]["display_driver_reset_events_4101"] = (
        _display_reset_events(started, finished) if args.role == "candidate" else None
    )
    summary_path.write_text(
        json.dumps(summary, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
        encoding="utf-8",
    )
    report = summary["speech_job_benchmark"]
    print(
        json.dumps(
            {
                "role": report["role"],
                "workers": report["workers"],
                "aligner_threads": report["aligner_threads"],
                "decoder_threads": report["decoder_threads"],
                "batch_size": report["batch_size"],
                "batch_max_padded_seconds": report["batch_max_padded_seconds"],
                "subset_size": report["subset_size"],
                "speech_job_wall_seconds": report["speech_job_wall_seconds"],
                "speech_job_process_cpu_seconds": report[
                    "speech_job_process_cpu_seconds"
                ],
                "peak_working_set_bytes": report["peak_working_set_bytes"],
                "gpu_counter_sample": counter_sample,
            }
        )
    )
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(_run(_arguments()))
    except Exception as error:
        from probe import _safe_error

        print(
            _safe_error(f"{type(error).__name__}: {error}"),
            file=sys.stderr,
            flush=True,
        )
        raise SystemExit(2)
