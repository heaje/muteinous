"""Run the real installation scan and speech job with local research backends."""

from __future__ import annotations

import argparse
import importlib.metadata
import importlib.util
import json
import math
import random
import sys
import threading
import time
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import psutil
from candidate_runtime import FixedBucketModel, load_candidate
from microbatch import MicroBatchRecognizer
from research_aligner import nemo_int8_backend
from stage_metrics import StageMetrics, instrument_model


def _write_word_timings(path: Path, result: Any) -> None:
    with path.open("w", encoding="utf-8") as output:
        for segment_id, analysis in sorted(result.analyses.items()):
            for word in analysis.words:
                output.write(
                    json.dumps(
                        {
                            "segment_id": segment_id,
                            "text": word.text,
                            "start": word.start,
                            "end": word.end,
                        },
                        ensure_ascii=False,
                        allow_nan=False,
                    )
                    + "\n"
                )


class _TimedStage:
    def __init__(self, stage: Any, metrics: StageMetrics, name: str) -> None:
        self._stage = stage
        self._metrics = metrics
        self._name = name

    def __getattr__(self, name: str) -> Any:
        return getattr(self._stage, name)

    def recognize(self, samples: Any, cancelled: Any) -> Any:
        return self._metrics.measure(
            self._name, self._stage.recognize, samples, cancelled
        )

    def align(self, samples: Any, words: Any, cancelled: Any) -> Any:
        return self._metrics.measure(
            self._name, self._stage.align, samples, words, cancelled
        )


def _arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", required=True, type=Path)
    parser.add_argument("--models-root", required=True, type=Path)
    parser.add_argument("--candidate-models", type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--role", choices=("baseline", "candidate"), required=True)
    parser.add_argument(
        "--research-aligner", choices=("none", "nemo-int8"), default="none"
    )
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
    parser.add_argument("--ready-file", type=Path)
    parser.add_argument("--word-timings", action="store_true")
    args = parser.parse_args()
    if args.role == "candidate" and args.candidate_models is None:
        parser.error("--candidate-models is required for candidate runs")
    for name in ("workers", "aligner_threads", "decoder_threads", "batch_size"):
        if getattr(args, name) < 1:
            parser.error(f"--{name.replace('_', '-')} must be positive")
    if args.batch_size > args.workers:
        parser.error("batch size cannot exceed speech worker count")
    if args.batch_length_bucket_ms is not None and args.batch_length_bucket_ms < 1:
        parser.error("--batch-length-bucket-ms must be positive")
    if args.batch_max_padded_seconds is not None and (
        not math.isfinite(args.batch_max_padded_seconds)
        or args.batch_max_padded_seconds <= 0
    ):
        parser.error("--batch-max-padded-seconds must be positive and finite")
    if args.batch_length_buckets_seconds is not None:
        try:
            boundaries = tuple(
                float(value) for value in args.batch_length_buckets_seconds.split(",")
            )
        except ValueError:
            parser.error(
                "--batch-length-buckets-seconds must be comma-separated values"
            )
        if (
            not boundaries
            or any(not math.isfinite(value) or value <= 0 for value in boundaries)
            or tuple(sorted(set(boundaries))) != boundaries
        ):
            parser.error(
                "--batch-length-buckets-seconds must be positive and increasing"
            )
    else:
        boundaries = None
    if args.batch_length_bucket_ms is not None and boundaries is not None:
        parser.error("choose either fixed-width or explicit length buckets")
    args.length_bucket_boundaries_seconds = boundaries
    if args.subset_size < 0 or args.max_wait_ms < 0:
        parser.error("subset size and maximum wait must not be negative")
    return args


def _load_validation_script() -> Any:
    script_path = (
        Path(__file__).resolve().parents[2] / "scripts" / "validate_installation.py"
    )
    spec = importlib.util.spec_from_file_location(
        "muteinous_validate_installation_research", script_path
    )
    if spec is None or spec.loader is None:
        raise RuntimeError("validation script could not be loaded")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _subset_scan(scan: Any, count: int, seed: int) -> tuple[Any, tuple[str, ...]]:
    if count == 0 or count >= len(scan.segments):
        selected = tuple(scan.segments)
    else:
        selected = tuple(
            sorted(
                random.Random(seed).sample(list(scan.segments), count),
                key=lambda segment: segment.id,
            )
        )
    selected_ids = {segment.id for segment in selected}
    assets = set().union(*(scan.dependencies[key] for key in selected_ids))
    subset = replace(
        scan,
        segments=selected,
        audio={key: scan.audio[key] for key in selected_ids},
        dependencies={key: scan.dependencies[key] for key in selected_ids},
        fingerprints={asset: scan.fingerprints[asset] for asset in assets},
        failures={},
        enumeration_failures={},
    )
    return subset, tuple(sorted(selected_ids))


def _candidate_identity(args: argparse.Namespace) -> dict[str, object]:
    identity: dict[str, object] = {
        "engine": "onnx-asr-webgpu-microbatch-research",
        "version": importlib.metadata.version("onnx-asr"),
        "model": "nemo-parakeet-tdt-0.6b-v2",
        "language": "en",
        "encoder_provider": "WebGpuExecutionProvider",
        "decoder_provider": "CPUExecutionProvider",
        "decoder_threads": args.decoder_threads,
        "batch_size": args.batch_size,
        "max_wait_ms": args.max_wait_ms,
        "batch_length_bucket_ms": args.batch_length_bucket_ms,
        "batch_length_buckets_seconds": args.length_bucket_boundaries_seconds,
    }
    if args.batch_max_padded_seconds is not None:
        identity["batch_max_padded_seconds"] = args.batch_max_padded_seconds
    return identity


def _install_hooks(args: argparse.Namespace, validation: Any) -> dict[str, Any]:
    from muteinous.core.audio.resample import PREPARATION_IDENTITY
    from muteinous.core.speech.analysis import SpeechPipeline
    from muteinous.core.speech.limits import LIMITS_IDENTITY
    from muteinous.core.speech.signature import analysis_signature
    from muteinous.core.speech.stages import NoOpGate
    from muteinous.infrastructure.inference.pipeline import (
        _default_aligner_backend,
    )
    from muteinous.plugins.video_games.scanning import speech as speech_scanner

    old_plan = validation.plan_speech_analysis
    old_build = validation.build_speech_pipeline
    old_submit = validation.submit_speech_analysis
    old_wait = validation._wait
    state: dict[str, Any] = {
        "selected_ids": (),
        "recognizer": None,
        "cpu_start": None,
        "job_started": None,
        "cpu_samples": [],
        "cpu_sampler": None,
        "cpu_stop": threading.Event(),
        "cpu_peak_working_set_bytes": None,
        "stage_metrics": StageMetrics(),
    }
    original_prepare = speech_scanner.prepare_analysis_audio
    research_backend = (
        nemo_int8_backend() if args.research_aligner == "nemo-int8" else None
    )

    def selected_aligner_backend() -> Any:
        return research_backend or _default_aligner_backend()

    def timed_prepare(*positional: Any, **keywords: Any) -> Any:
        return state["stage_metrics"].measure(
            "audio_preparation", original_prepare, *positional, **keywords
        )

    speech_scanner.prepare_analysis_audio = timed_prepare

    def plan(*positional: Any, **keywords: Any) -> Any:
        backend = selected_aligner_backend()
        keywords["aligner_backend"] = backend
        planned = old_plan(*positional, **keywords)
        if args.role != "candidate":
            return planned
        identity = _candidate_identity(args)
        state["candidate_identity"] = identity

        recognizer_identity = SimpleNamespace(identity=identity, max_clip_seconds=120.0)
        aligner_identity = SimpleNamespace(identity=backend.identity(backend.manifest))

        signature = analysis_signature(
            recognizer_identity,
            aligner_identity,
            NoOpGate(),
            limits=LIMITS_IDENTITY,
            audio_preparation=PREPARATION_IDENTITY,
        )
        return replace(planned, signature=signature)

    def build(
        speech_plan: Any,
        store: Any,
        *,
        whisper_tool: Any,
        scratch_dir: Path,
        threads: int,
    ) -> SpeechPipeline:
        if args.role != "candidate":
            pipeline = old_build(
                speech_plan,
                store,
                whisper_tool=whisper_tool,
                scratch_dir=scratch_dir,
                threads=threads,
                aligner_backend=selected_aligner_backend(),
            )
            return replace(
                pipeline,
                recognizer=_TimedStage(
                    pipeline.recognizer, state["stage_metrics"], "recognition_wait"
                ),
                aligner=_TimedStage(
                    pipeline.aligner, state["stage_metrics"], "alignment"
                ),
            )

        aligner_backend = selected_aligner_backend()

        def factory(
            _plan: Any,
            models: dict[str, Any],
            _tool: Any,
            _scratch: Path,
            aligner_threads: int,
        ) -> tuple[object, object]:
            model, runtime = load_candidate(
                args.candidate_models,
                decoder_threads=args.decoder_threads,
            )
            instrument_model(model, state["stage_metrics"])
            bucket_samples = (
                None
                if args.batch_length_bucket_ms is None
                else args.batch_length_bucket_ms * 16
            )
            bucket_boundaries = (
                None
                if args.length_bucket_boundaries_seconds is None
                else tuple(
                    round(value * 16_000)
                    for value in args.length_bucket_boundaries_seconds
                )
            )
            if bucket_samples is not None or bucket_boundaries is not None:
                model = FixedBucketModel(
                    model,
                    bucket_samples=bucket_samples,
                    bucket_boundaries_samples=bucket_boundaries,
                )
            state["runtime"] = runtime
            recognizer = MicroBatchRecognizer(
                model,
                max_batch_size=args.batch_size,
                max_wait_seconds=args.max_wait_ms / 1000,
                length_bucket_samples=bucket_samples,
                length_bucket_boundaries_samples=bucket_boundaries,
                batch_max_padded_seconds=args.batch_max_padded_seconds,
                ready_file=None if args.ready_file is None else str(args.ready_file),
                identity=state["candidate_identity"],
                max_clip_seconds=120.0,
            )
            state["recognizer"] = recognizer
            aligner = aligner_backend.build(
                models[aligner_backend.manifest.model_id], aligner_threads
            )
            return recognizer, aligner

        started = time.perf_counter()
        pipeline = old_build(
            speech_plan,
            store,
            whisper_tool=whisper_tool,
            scratch_dir=scratch_dir,
            threads=threads,
            backend_factory=factory,
            aligner_backend=aligner_backend,
        )
        state["model_load_wall_seconds"] = time.perf_counter() - started
        return replace(
            pipeline,
            recognizer=_TimedStage(
                pipeline.recognizer, state["stage_metrics"], "recognition_wait"
            ),
            aligner=_TimedStage(pipeline.aligner, state["stage_metrics"], "alignment"),
        )

    def submit(*positional: Any, **keywords: Any) -> str:
        scan = keywords.get("scan")
        if scan is not None and args.subset_size:
            subset, selected_ids = _subset_scan(scan, args.subset_size, args.seed)
            keywords["scan"] = subset
            state["selected_ids"] = selected_ids
        state["job_started"] = time.perf_counter()
        process = psutil.Process()
        before = process.cpu_times()
        state["cpu_start"] = before.user + before.system
        psutil.cpu_percent(interval=None)

        def sample_cpu() -> None:
            while not state["cpu_stop"].wait(2.0):
                state["cpu_samples"].append(psutil.cpu_percent(interval=None))

        sampler = threading.Thread(target=sample_cpu, name="system-cpu-sampler")
        state["cpu_sampler"] = sampler
        sampler.start()
        return old_submit(*positional, **keywords)

    def wait_job(queue: Any, job_id: str, operation: str) -> Any:
        try:
            result = old_wait(queue, job_id, operation)
            if operation == "Speech analysis" and args.word_timings:
                _write_word_timings(args.out / "word-timings.jsonl", result)
            return result
        finally:
            if operation == "Speech analysis":
                state["job_wall_seconds"] = (
                    time.perf_counter() - state["job_started"]
                    if state["job_started"] is not None
                    else None
                )
                process = psutil.Process()
                after = process.cpu_times()
                state["job_cpu_seconds"] = (
                    after.user + after.system - (state["cpu_start"] or 0.0)
                )
                state["cpu_stop"].set()
                sampler = state["cpu_sampler"]
                if sampler is not None:
                    sampler.join()
                state["cpu_peak_working_set_bytes"] = (
                    process.memory_info().peak_wset
                    if hasattr(process.memory_info(), "peak_wset")
                    else process.memory_info().rss
                )
                recognizer = state.get("recognizer")
                if recognizer is not None:
                    recognizer.close()
                    state["queue_stats"] = recognizer.stats

    validation.plan_speech_analysis = plan
    validation.build_speech_pipeline = build
    validation.submit_speech_analysis = submit
    validation._wait = wait_job
    return state


def _run(args: argparse.Namespace) -> int:
    if args.out.resolve().is_relative_to(Path(__file__).resolve().parents[2]):
        raise ValueError("output must remain outside the repository")
    args.out.mkdir(parents=True, exist_ok=True)
    validation = _load_validation_script()
    state = _install_hooks(args, validation)
    try:
        sys.argv = [
            str(Path(validation.__file__)),
            "--root",
            str(args.root),
            "--out",
            str(args.out),
            "--models-root",
            str(args.models_root),
            "--workers",
            str(args.workers),
            "--threads",
            str(args.aligner_threads),
        ]
        result = validation._run(validation._arguments())
        summary_path = args.out / "summary.json"
        summary = json.loads(summary_path.read_text(encoding="utf-8"))
        selected_ids = state["selected_ids"]
        if selected_ids:
            selected = set(selected_ids)
            occurrence_path = args.out / "occurrences.jsonl"
            rows = [
                json.loads(line)
                for line in occurrence_path.read_text(encoding="utf-8").splitlines()
                if line
            ]
            occurrence_path.write_text(
                "".join(
                    json.dumps(row, ensure_ascii=False, allow_nan=False) + "\n"
                    for row in rows
                    if row.get("segment_id") in selected or "segment_id" not in row
                ),
                encoding="utf-8",
            )
        summary["speech_job_benchmark"] = {
            "role": args.role,
            "workers": args.workers,
            "aligner_threads": args.aligner_threads,
            "decoder_threads": args.decoder_threads
            if args.role == "candidate"
            else None,
            "batch_size": args.batch_size if args.role == "candidate" else None,
            "max_wait_ms": args.max_wait_ms if args.role == "candidate" else None,
            "batch_length_bucket_ms": (
                args.batch_length_bucket_ms if args.role == "candidate" else None
            ),
            "batch_length_buckets_seconds": (
                args.length_bucket_boundaries_seconds
                if args.role == "candidate"
                else None
            ),
            "batch_max_padded_seconds": (
                args.batch_max_padded_seconds if args.role == "candidate" else None
            ),
            "subset_size": len(selected_ids) if selected_ids else None,
            "seed": args.seed if selected_ids else None,
            "speech_job_wall_seconds": state.get("job_wall_seconds"),
            "speech_job_process_cpu_seconds": state.get("job_cpu_seconds"),
            "system_cpu_samples_percent": state["cpu_samples"],
            "peak_working_set_bytes": state.get("cpu_peak_working_set_bytes"),
            "model_load_wall_seconds": state.get("model_load_wall_seconds"),
            "runtime": state.get("runtime"),
            "queue_stats": state.get("queue_stats"),
            "stage_timing": state["stage_metrics"].summary,
        }
        summary_path.write_text(
            json.dumps(summary, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
            encoding="utf-8",
        )
        if selected_ids:
            (args.out / "selected-segments.json").write_text(
                json.dumps(selected_ids, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
        print(
            json.dumps(
                {
                    "role": args.role,
                    "speech_job_wall_seconds": state.get("job_wall_seconds"),
                    "speech_job_process_cpu_seconds": state.get("job_cpu_seconds"),
                    "selected_count": len(selected_ids),
                }
            )
        )
        return result
    finally:
        state["cpu_stop"].set()
        sampler = state.get("cpu_sampler")
        if sampler is not None:
            sampler.join()
        recognizer = state.get("recognizer")
        if recognizer is not None:
            recognizer.close()
            state["queue_stats"] = recognizer.stats


if __name__ == "__main__":
    try:
        raise SystemExit(_run(_arguments()))
    except Exception:
        import traceback

        from probe import _safe_error

        print(_safe_error(traceback.format_exc()), file=sys.stderr, flush=True)
        raise SystemExit(2)
