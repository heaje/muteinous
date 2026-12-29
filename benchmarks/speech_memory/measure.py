"""Local speech-analysis memory measurements; outputs can contain private data."""

from __future__ import annotations

import argparse
import difflib
import json
import pickle
import random
import subprocess
import sys
import threading
import time
from collections import Counter
from dataclasses import replace
from pathlib import Path
from typing import Any

import numpy as np
import psutil

from muteinous.core.audio.resample import ANALYSIS_RATE
from muteinous.core.filtering.effective import resolve
from muteinous.core.filtering.matching import Matcher
from muteinous.core.filtering.settings import GlobalSettings
from muteinous.core.filtering.word_catalog import load_word_catalog
from muteinous.core.scan import ScanResult
from muteinous.core.speech.analysis import SpeechPipeline
from muteinous.infrastructure.inference.manifest import WAV2VEC2_BASE_960H_ONNX
from muteinous.infrastructure.inference.models import ModelStore
from muteinous.infrastructure.inference.pipeline import (
    build_speech_pipeline,
    plan_speech_analysis,
)
from muteinous.infrastructure.inference.wav2vec2 import normalize_word
from muteinous.infrastructure.jobs.queue import JobQueue, JobState
from muteinous.infrastructure.persistence.performance_settings import (
    PerformanceSettings,
    recommend_settings,
)
from muteinous.infrastructure.platform.hardware import detect_hardware
from muteinous.infrastructure.platform.process_memory import peak_working_set_bytes
from muteinous.infrastructure.storage.scan_persistence import ProvisionalNamespace
from muteinous.infrastructure.tools.vgmstream import managed_decoder
from muteinous.infrastructure.tools.vgmstream_store import VgmstreamStore
from muteinous.plugins.video_games.formats.audio.supported import audio_formats
from muteinous.plugins.video_games.scanning.job import submit_scan, validate_scan_plan
from muteinous.plugins.video_games.scanning.speech import (
    submit_speech_analysis,
    validate_speech_plan,
)


def _json(path: Path, value: Any) -> None:
    path.write_text(
        json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
        encoding="utf-8",
    )


def _memory() -> tuple[int, int]:
    info = psutil.Process().memory_info()
    return int(getattr(info, "wset", info.rss)), int(
        getattr(info, "pagefile", info.vms)
    )


def _out_path(path: Path, root: Path | None = None) -> Path:
    out = path.resolve()
    repo = Path(__file__).resolve().parents[2]
    for boundary, message in (
        (repo, "--out must resolve outside the repository"),
        (root, "--out must resolve outside --root"),
    ):
        if boundary is None:
            continue
        try:
            out.relative_to(boundary.resolve())
        except ValueError:
            continue
        raise ValueError(message)
    out.mkdir(parents=True, exist_ok=True)
    return out


def _queue(original: Any) -> JobQueue:
    def validate(plan: Any) -> str | None:
        if plan.backend == "installation-scan":
            return validate_scan_plan(plan, original)
        if plan.backend == "speech-analysis":
            return validate_speech_plan(plan, original, lambda _plan: None)
        return "Unexpected benchmark job"

    return JobQueue(validate)


def _wait(queue: JobQueue, job: str) -> Any:
    if not queue.drain(24 * 60 * 60):
        raise RuntimeError(f"job timed out: {queue.snapshot(job).state}")
    snap = queue.snapshot(job)
    if snap.state != JobState.COMPLETED:
        raise RuntimeError(f"job did not complete: {snap.state}: {snap.detail}")
    return snap.result


def scan_cmd(args: argparse.Namespace) -> None:
    root = args.root.resolve()
    if not root.is_dir():
        raise ValueError("--root must be an existing directory")
    out = _out_path(args.out, root)
    store = VgmstreamStore(args.tools_root)
    decoder = managed_decoder(store.resolve)
    formats = audio_formats(decoder)

    def original(_provider: str, _source: str, path: Path) -> str | None:
        return None if path.is_dir() else "source root unavailable"

    queue = _queue(original)
    start = time.perf_counter()
    try:
        result = _wait(
            queue,
            submit_scan(
                queue,
                namespace=ProvisionalNamespace("speech-memory", "local-scan"),
                root=root,
                check_original=original,
                formats=formats,
            ),
        )
    finally:
        queue.close()
    if not isinstance(result, ScanResult):
        raise RuntimeError("scan did not return ScanResult")
    durations = sorted(meta.duration for meta in result.audio.values())

    def quantile(q: float) -> float | None:
        return float(np.quantile(durations, q)) if durations else None

    summary = {
        "clip_count": len(durations),
        "total_decoded_seconds": sum(durations),
        "duration_seconds": {
            "median": quantile(0.5),
            "p90": quantile(0.9),
            "p99": quantile(0.99),
            "max": max(durations) if durations else None,
        },
        "over_thresholds": {
            str(n): {
                "count": sum(d > n for d in durations),
                "seconds": sum(d for d in durations if d > n),
            }
            for n in (30, 60, 120, 1800)
        },
        "scan_wall_seconds": time.perf_counter() - start,
        "process_peak_working_set_bytes": peak_working_set_bytes(),
    }
    with (out / "scan.pickle").open("wb") as handle:
        pickle.dump((result, root), handle, protocol=pickle.HIGHEST_PROTOCOL)
    _json(out / "scan-summary.json", summary)
    print(json.dumps(summary))


def _filtered(
    scan: ScanResult, minimum: float | None, sample: int | None, seed: int, order: str
) -> ScanResult:
    segments = list(scan.segments)
    if minimum is not None or sample is not None:
        threshold = minimum or 0.0
        long = [s for s in segments if scan.audio[s.id].duration >= threshold]
        short = [s for s in segments if scan.audio[s.id].duration < threshold]
        chosen = {
            s.id
            for s in random.Random(seed).sample(short, min(sample or 0, len(short)))
        }
        long_ids = {s.id for s in long}
        segments = [s for s in segments if s.id in long_ids or s.id in chosen]
    if order == "longest-first":
        segments.sort(key=lambda s: scan.audio[s.id].duration, reverse=True)
    ids = {s.id for s in segments}
    return replace(
        scan,
        segments=tuple(segments),
        audio={k: v for k, v in scan.audio.items() if k in ids},
        dependencies={k: v for k, v in scan.dependencies.items() if k in ids},
        segment_language_hints={
            k: v for k, v in scan.segment_language_hints.items() if k in ids
        },
        language_portions={k: v for k, v in scan.language_portions.items() if k in ids},
    )


def run_cmd(args: argparse.Namespace) -> None:
    with args.scan.open("rb") as handle:
        scan, root = pickle.load(handle)
    if not isinstance(scan, ScanResult):
        raise ValueError("scan pickle has invalid content")
    out = _out_path(args.out, Path(root))
    scan = _filtered(scan, args.min_seconds, args.sample_below, args.seed, args.order)
    before_scan = _memory()
    store = ModelStore(args.models_root)
    plan = plan_speech_analysis(store)
    hardware = detect_hardware()
    performance = PerformanceSettings(
        recommend_settings(hardware), args.workers, args.threads
    )
    pipeline = build_speech_pipeline(plan, store, threads=args.threads)
    baseline = _memory()
    if (
        args.aligner_arena == "off"
        or args.aligner_mem_pattern == "off"
        or args.aligner_shrink
    ):
        from muteinous.infrastructure.inference.runtime import load_onnxruntime

        ort = load_onnxruntime()
        resolved = store.resolve_active(WAV2VEC2_BASE_960H_ONNX)
        model = next(path for path in resolved.files if path.name == "model.onnx")
        options = ort.SessionOptions()
        options.intra_op_num_threads = args.threads
        options.inter_op_num_threads = 1
        if args.aligner_arena == "off":
            options.enable_cpu_mem_arena = False
        if args.aligner_mem_pattern == "off":
            options.enable_mem_pattern = False
        session = ort.InferenceSession(
            str(model), sess_options=options, providers=["CPUExecutionProvider"]
        )
        session.disable_fallback()
        if args.aligner_shrink:
            run_options = ort.RunOptions()
            run_options.add_run_config_entry(
                "memory.enable_memory_arena_shrinkage", "cpu:0"
            )

            class ShrinkingSession:
                def run(self, output_names: Any, feeds: Any) -> Any:
                    return session.run(output_names, feeds, run_options)

                def __getattr__(self, name: str) -> Any:
                    return getattr(session, name)

            pipeline.aligner.session = ShrinkingSession()
        else:
            pipeline.aligner.session = session
    if args.piece_seconds is not None:
        import muteinous.core.speech.pieces as pieces

        pieces.PIECE_SECONDS = args.piece_seconds
    calls: dict[str, int] = Counter()
    active: dict[int, tuple[str, float]] = {}
    guard = threading.Lock()
    call_lock = threading.Lock()

    class Wrapper:
        def __init__(self, target: Any, stage: str) -> None:
            self.target, self.stage = target, stage
            self.identity = target.identity
            self.max_clip_seconds = target.max_clip_seconds

        def __getattr__(self, name: str) -> Any:
            return getattr(self.target, name)

        def recognize(self, samples: Any, cancelled: Any) -> Any:
            return self._call("recognize", samples, cancelled)

        def align(self, samples: Any, words: Any, cancelled: Any) -> Any:
            return self._call("align", samples, words, cancelled)

        def _call(self, method: str, samples: Any, *rest: Any) -> Any:
            serialize = args.serialize == "both" or (
                args.serialize == "recognizer" and self.stage == "rec"
            )
            context = call_lock if serialize else threading.Lock()
            with context:
                tid, length = threading.get_ident(), len(samples) / ANALYSIS_RATE
                with guard:
                    active[tid] = (self.stage, length)
                    calls[self.stage] += 1
                try:
                    return getattr(self.target, method)(samples, *rest)
                finally:
                    with guard:
                        active.pop(tid, None)

    pipeline = SpeechPipeline.create(
        Wrapper(pipeline.recognizer, "rec"),
        Wrapper(pipeline.aligner, "ali"),
        pipeline.gate,
    )
    raise_on_abort = threading.Event()
    proc = psutil.Process()
    records: list[tuple[float, int, int, int, int, int, str]] = []
    started = time.perf_counter()
    cpu_start = proc.cpu_times()
    queue = _queue(
        lambda _provider, _source, path: None if path.is_dir() else "source unavailable"
    )
    namespace = ProvisionalNamespace("speech-memory", scan.source_id)
    object.__setattr__(namespace, "content_id", scan.content_id)
    stop = threading.Event()
    completed = 0

    def sample() -> None:
        nonlocal completed
        last_report = started
        last_completed = 0
        while not stop.wait(0.2):
            try:
                snap = queue.snapshot(job)
                completed = (
                    snap.progress.overall_count.completed
                    if snap.progress.overall_count
                    else 0
                )
                mem = proc.memory_info()
                child = 0
                for child_proc in proc.children(recursive=True):
                    try:
                        child += child_proc.memory_info().rss
                    except psutil.NoSuchProcess:
                        continue
                active_text = "|".join(
                    f"{stage}:{length:.1f}" for stage, length in active.values()
                )
                elapsed = time.perf_counter() - started
                current_ws = int(getattr(mem, "wset", mem.rss))
                private = int(getattr(mem, "pagefile", mem.vms))
                records.append(
                    (
                        elapsed,
                        completed,
                        current_ws,
                        private,
                        child,
                        psutil.virtual_memory().available,
                        active_text,
                    )
                )
                if completed - last_completed >= 200 or elapsed - last_report >= 30:
                    peak_ws = max(row[2] for row in records)
                    print(
                        f"{completed}/{len(scan.segments)} clips, {elapsed:.0f}s, "
                        f"working set {current_ws / 1024**3:.2f} GiB "
                        f"(peak {peak_ws / 1024**3:.2f} GiB)",
                        file=sys.stderr,
                        flush=True,
                    )
                    last_completed, last_report = completed, elapsed
            except psutil.NoSuchProcess:
                continue
            if psutil.virtual_memory().available < args.abort_available_gib * 1024**3:
                raise_on_abort.set()
                queue.cancel(job)
                return

    sampler: threading.Thread | None = None
    try:
        job = submit_speech_analysis(
            queue,
            namespace=namespace,
            scan=scan,
            root=Path(root),
            check_original=lambda _p, _s, p: (
                None if p.is_dir() else "source unavailable"
            ),
            plan=plan,
            performance=performance,
            logical_cpu_count=hardware.logical_cpu_count,
            max_in_flight_seconds=args.in_flight,
            pipeline_factory=lambda _plan: pipeline,
            formats=audio_formats(
                managed_decoder(VgmstreamStore(args.tools_root).resolve)
            ),
        )
        sampler = threading.Thread(target=sample, daemon=True)
        sampler.start()
        try:
            speech = _wait(queue, job)
        except Exception:
            if raise_on_abort.is_set():
                raise RuntimeError(
                    "aborted: system available memory fell below configured threshold"
                )
            raise
    finally:
        stop.set()
        if sampler is not None:
            sampler.join()
        queue.close()
    if raise_on_abort.is_set():
        raise RuntimeError(
            "aborted: system available memory fell below configured threshold"
        )
    from muteinous.core.speech.results import SpeechScanResult

    if not isinstance(speech, SpeechScanResult):
        raise RuntimeError("speech job returned invalid result")
    with (out / "timeline.csv").open("w", encoding="utf-8", newline="") as f:
        f.write(
            "elapsed,completed,working_set,private_bytes,child_working_set,system_available,active\n"
        )
        for row in records:
            f.write(",".join(str(x) for x in row) + "\n")
    with (out / "results.jsonl").open("w", encoding="utf-8") as f:
        for seg, assessment in speech.assessments.items():
            analysis = speech.analyses.get(seg)
            f.write(
                json.dumps(
                    {
                        "segment_id": seg,
                        "assessment_kind": assessment.kind.value,
                        "detail": assessment.detail,
                        "transcript": None if analysis is None else analysis.transcript,
                        "words": []
                        if analysis is None
                        else [
                            {"text": w.text, "start": w.start, "end": w.end}
                            for w in analysis.words
                        ],
                    },
                    ensure_ascii=False,
                )
                + "\n"
            )
    peak_ws = max(records, key=lambda row: row[2], default=(0, 0, *_memory(), 0, 0, ""))
    peak_private = max(
        records, key=lambda row: row[3], default=(0, 0, *_memory(), 0, 0, "")
    )
    duration_values = [meta.duration for meta in scan.audio.values()]
    cpu_end = proc.cpu_times()
    summary = {
        "configuration": {
            "workers": args.workers,
            "threads": args.threads,
            "in_flight_seconds": args.in_flight,
            "piece_seconds": args.piece_seconds,
            "serialize": args.serialize,
            "order": args.order,
        },
        "memory_after_scan_load": before_scan,
        "memory_after_model_load": baseline,
        "peak_working_set_bytes": max(
            [r[2] for r in records]
            + [
                peak_working_set_bytes(),
                int(getattr(proc.memory_info(), "peak_wset", 0)),
            ]
        ),
        "peak_private_bytes": max(
            [r[3] for r in records]
            + [int(getattr(proc.memory_info(), "peak_pagefile", 0))]
        ),
        "active_at_peak_working_set": peak_ws[6],
        "completed_at_peak_working_set": peak_ws[1],
        "active_at_peak_private_bytes": peak_private[6],
        "completed_at_peak_private_bytes": peak_private[1],
        "working_set_at_end": _memory()[0],
        "peak_child_working_set": max((r[4] for r in records), default=0),
        "minimum_system_available": min(
            (r[5] for r in records), default=psutil.virtual_memory().available
        ),
        "job_wall_seconds": time.perf_counter() - started,
        "process_cpu_seconds": (cpu_end.user + cpu_end.system)
        - (cpu_start.user + cpu_start.system),
        "completed_clips": len(speech.assessments),
        "subset": {
            "clips": len(duration_values),
            "seconds": sum(duration_values),
            "clips_over_60_seconds": sum(duration > 60 for duration in duration_values),
            "clips_over_120_seconds": sum(
                duration > 120 for duration in duration_values
            ),
        },
        "assessment_counts_by_kind": dict(
            Counter(a.kind.value for a in speech.assessments.values())
        ),
        "total_words": sum(len(x.words) for x in speech.analyses.values()),
        "unaligned_words": sum(
            w.start is None or w.end is None
            for x in speech.analyses.values()
            for w in x.words
        ),
        "recognizer_calls": calls["rec"],
        "aligner_calls": calls["ali"],
    }
    _json(out / "summary.json", summary)
    print(json.dumps(summary))


def compare_cmd(args: argparse.Namespace) -> None:
    def load(path: Path) -> dict[str, dict[str, Any]]:
        with path.open(encoding="utf-8") as handle:
            rows = [json.loads(line) for line in handle]
        return {row["segment_id"]: row for row in rows}

    a, b = load(args.baseline), load(args.other)
    common = sorted(a.keys() & b.keys())
    changes = Counter(
        (a[k].get("assessment_kind"), b[k].get("assessment_kind"))
        for k in common
        if a[k].get("assessment_kind") != b[k].get("assessment_kind")
    )
    transcript_differ = 0
    word_diff = 0
    moved = 0
    words_a = words_b = 0
    catalog = load_word_catalog()
    matcher = Matcher(catalog, resolve(catalog.as_catalog(), GlobalSettings()))
    matches_a: Counter[tuple[str, str]] = Counter()
    matches_b: Counter[tuple[str, str]] = Counter()
    for key in common:
        x, y = a[key], b[key]
        tx, ty = x.get("transcript") or "", y.get("transcript") or ""
        transcript_differ += tx != ty
        wx, wy = x.get("words") or [], y.get("words") or []
        words_a += len(wx)
        words_b += len(wy)
        nx = [normalize_word(str(w.get("text", ""))) or "" for w in wx]
        ny = [normalize_word(str(w.get("text", ""))) or "" for w in wy]
        for op, first, last, second, second_last in difflib.SequenceMatcher(
            a=nx, b=ny
        ).get_opcodes():
            if op != "equal":
                word_diff += max(last - first, second_last - second)
        if tx == ty and any(
            left.get(side) is not None
            and right.get(side) is not None
            and abs(left[side] - right[side]) > 0.05
            for left, right in zip(wx, wy)
            for side in ("start", "end")
        ):
            moved += 1
        for matched in matcher.find(tx):
            matches_a[(matched.entry_id, matched.variant_id)] += 1
        for matched in matcher.find(ty):
            matches_b[(matched.entry_id, matched.variant_id)] += 1
    lost = sum((matches_a - matches_b).values())
    gained = sum((matches_b - matches_a).values())
    summary = {
        "segments_compared": len(common),
        "missing_baseline": len(b.keys() - a.keys()),
        "missing_other": len(a.keys() - b.keys()),
        "assessment_kind_changes": {f"{x}->{y}": n for (x, y), n in changes.items()},
        "transcripts_differing": transcript_differ,
        "total_words_baseline": words_a,
        "total_words_other": words_b,
        "words_differing": word_diff,
        "identical_transcript_timings_moved_over_0_05_seconds": moved,
        "catalog_matches_baseline": sum(matches_a.values()),
        "catalog_matches_other": sum(matches_b.values()),
        "catalog_matches_lost": lost,
        "catalog_matches_gained": gained,
    }
    print(json.dumps(summary))


def _micro_pipeline(args: argparse.Namespace) -> Any:
    store = ModelStore(args.models_root)
    plan = plan_speech_analysis(store)
    pipeline = build_speech_pipeline(plan, store, threads=args.threads)
    if (
        args.aligner_arena == "off"
        or args.aligner_mem_pattern == "off"
        or args.aligner_shrink
    ):
        from muteinous.infrastructure.inference.runtime import load_onnxruntime

        ort = load_onnxruntime()
        resolved = store.resolve_active(WAV2VEC2_BASE_960H_ONNX)
        model = next(path for path in resolved.files if path.name == "model.onnx")
        options = ort.SessionOptions()
        options.intra_op_num_threads = args.threads
        options.inter_op_num_threads = 1
        if args.aligner_arena == "off":
            options.enable_cpu_mem_arena = False
        if args.aligner_mem_pattern == "off":
            options.enable_mem_pattern = False
        session = ort.InferenceSession(
            str(model), sess_options=options, providers=["CPUExecutionProvider"]
        )
        session.disable_fallback()
        if args.aligner_shrink:
            run_options = ort.RunOptions()
            run_options.add_run_config_entry(
                "memory.enable_memory_arena_shrinkage", "cpu:0"
            )

            class ShrinkingSession:
                def run(self, output_names: Any, feeds: Any) -> Any:
                    return session.run(output_names, feeds, run_options)

                def __getattr__(self, name: str) -> Any:
                    return getattr(session, name)

            pipeline.aligner.session = ShrinkingSession()
        else:
            pipeline.aligner.session = session
    return pipeline


def micro_child(args: argparse.Namespace) -> None:
    out = _out_path(args.out)
    pipeline = _micro_pipeline(args)
    proc = psutil.Process()
    base = proc.memory_info()
    baseline = (getattr(base, "wset", base.rss), getattr(base, "pagefile", base.vms))
    report: dict[str, Any] = {"baseline": baseline, "configurations": []}
    rng = np.random.default_rng(args.seed)

    def sample_memory(peak: tuple[int, int]) -> tuple[int, int]:
        info = proc.memory_info()
        return (
            max(peak[0], getattr(info, "wset", info.rss)),
            max(peak[1], getattr(info, "pagefile", info.vms)),
        )

    if args.sequence:
        checkpoints = []
        peak = baseline
        started = time.perf_counter()
        for index in range(1, args.sequence + 1):
            if psutil.virtual_memory().available < args.abort_available_gib * 1024**3:
                report["skipped"] = "available memory below threshold"
                break
            length = int(rng.integers(1, 61))
            samples = rng.uniform(-0.01, 0.01, length * ANALYSIS_RATE).astype(
                np.float32
            )
            pipeline.recognizer.recognize(samples, lambda: False)
            words = ("hello", "there", "today") * max(1, round(length * 2.5 / 3))
            pipeline.aligner.align(samples, words, lambda: False)
            peak = sample_memory(peak)
            if index % max(1, args.sequence // 10) == 0 or index == args.sequence:
                info = proc.memory_info()
                checkpoints.append(
                    {
                        "clips": index,
                        "length_seconds": length,
                        "working_set": getattr(info, "wset", info.rss),
                        "private_bytes": getattr(info, "pagefile", info.vms),
                        "peak_working_set": peak[0],
                        "peak_private_bytes": peak[1],
                    }
                )
        report.update(
            {
                "sequence": args.sequence,
                "checkpoints": checkpoints,
                "wall_seconds": time.perf_counter() - started,
            }
        )
    elif args.stage:
        stage, length, concurrency = args.stage, args.length, args.concurrency_one
        if psutil.virtual_memory().available < args.abort_available_gib * 1024**3:
            report["skipped"] = "available memory below threshold"
        else:
            samples = [
                rng.standard_normal(length * ANALYSIS_RATE, dtype=np.float32) * 0.01
                for _ in range(concurrency)
            ]
            words = ("hello", "there", "today") * max(1, round(length * 2.5 / 3))
            peak = baseline
            started = time.perf_counter()

            def call(audio: np.ndarray) -> None:
                if stage == "recognize":
                    pipeline.recognizer.recognize(audio, lambda: False)
                else:
                    pipeline.aligner.align(audio, words, lambda: False)

            for _ in range(args.repeats):
                threads = [
                    threading.Thread(target=call, args=(audio,)) for audio in samples
                ]
                for thread in threads:
                    thread.start()
                while any(thread.is_alive() for thread in threads):
                    peak = sample_memory(peak)
                    for thread in threads:
                        thread.join(0.05)
            info = proc.memory_info()
            report["measurement"] = {
                "stage": stage,
                "length_seconds": length,
                "concurrency": concurrency,
                "repeats": args.repeats,
                "peak_working_set_over_baseline": peak[0] - baseline[0],
                "peak_private_over_baseline": peak[1] - baseline[1],
                "retained_working_set": getattr(info, "wset", info.rss) - baseline[0],
                "retained_private_bytes": getattr(info, "pagefile", info.vms)
                - baseline[1],
                "wall_seconds": time.perf_counter() - started,
            }
    _json(out / "micro.json", report)
    print(json.dumps(report))


def micro_cmd(args: argparse.Namespace) -> None:
    out = _out_path(args.out)
    configs = []
    if args.sequence:
        configs = [(None, None, None)]
    else:
        configs = [
            (stage, length, concurrency)
            for stage in ("recognize", "align")
            for length in args.lengths
            for concurrency in args.concurrency
        ]
    results = []
    for index, (stage, length, concurrency) in enumerate(configs):
        child_out = out / f"child-{index}"
        command = [
            sys.executable,
            str(Path(__file__).resolve()),
            "micro-child",
            "--models-root",
            str(args.models_root),
            "--out",
            str(child_out),
            "--threads",
            str(args.threads),
            "--seed",
            str(args.seed + index),
            "--abort-available-gib",
            str(args.abort_available_gib),
            "--repeats",
            str(args.repeats),
        ]
        for flag, value in (
            ("--aligner-arena", args.aligner_arena),
            ("--aligner-mem-pattern", args.aligner_mem_pattern),
        ):
            if value:
                command.extend([flag, value])
        if args.aligner_shrink:
            command.append("--aligner-shrink")
        if args.sequence:
            command.extend(["--sequence", str(args.sequence)])
        else:
            command.extend(
                [
                    "--stage",
                    stage,
                    "--length",
                    str(length),
                    "--concurrency-one",
                    str(concurrency),
                ]
            )
        completed = subprocess.run(command, check=True, capture_output=True, text=True)
        results.append(json.loads(completed.stdout))
    summary = {"runs": results}
    _json(out / "micro.json", summary)
    print(json.dumps(summary))


def main() -> None:
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("scan")
    p.add_argument("--root", type=Path, required=True)
    p.add_argument("--tools-root", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p.set_defaults(func=scan_cmd)
    p = sub.add_parser("run")
    p.add_argument("--scan", type=Path, required=True)
    p.add_argument("--models-root", type=Path, required=True)
    p.add_argument("--tools-root", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--workers", type=int, required=True)
    p.add_argument("--in-flight", type=float, required=True)
    p.add_argument("--threads", type=int, default=1)
    p.add_argument("--piece-seconds", type=float)
    p.add_argument("--aligner-arena", choices=("off",))
    p.add_argument("--aligner-mem-pattern", choices=("off",))
    p.add_argument("--aligner-shrink", action="store_true")
    p.add_argument(
        "--serialize", choices=("recognizer", "both", "none"), default="none"
    )
    p.add_argument("--min-seconds", type=float)
    p.add_argument("--sample-below", type=int)
    p.add_argument("--seed", type=int, default=1)
    p.add_argument("--order", choices=("longest-first",), default="scan")
    p.add_argument("--abort-available-gib", type=float, default=3.0)
    p.set_defaults(func=run_cmd)
    p = sub.add_parser("compare")
    p.add_argument("--baseline", type=Path, required=True)
    p.add_argument("--other", type=Path, required=True)
    p.set_defaults(func=compare_cmd)
    p = sub.add_parser("micro")
    p.add_argument("--models-root", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--lengths", type=int, nargs="+", default=[5, 10, 20, 30, 60, 120])
    p.add_argument(
        "--concurrency",
        type=lambda value: [int(x) for x in value.split(",")],
        default=[1, 2],
    )
    p.add_argument("--repeats", type=int, default=2)
    p.add_argument("--seed", type=int, default=1)
    p.add_argument("--abort-available-gib", type=float, default=3.0)
    p.add_argument("--sequence", type=int)
    p.add_argument("--threads", type=int, default=1)
    p.add_argument("--aligner-arena", choices=("off",))
    p.add_argument("--aligner-mem-pattern", choices=("off",))
    p.add_argument("--aligner-shrink", action="store_true")
    p.set_defaults(func=micro_cmd)
    p = sub.add_parser("micro-child", help=argparse.SUPPRESS)
    p.add_argument("--models-root", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--stage", choices=("recognize", "align"))
    p.add_argument("--length", type=int, default=5)
    p.add_argument("--concurrency-one", type=int, default=1)
    p.add_argument("--sequence", type=int)
    p.add_argument("--repeats", type=int, default=2)
    p.add_argument("--seed", type=int, default=1)
    p.add_argument("--threads", type=int, default=1)
    p.add_argument("--abort-available-gib", type=float, default=3.0)
    p.add_argument("--aligner-arena", choices=("off",))
    p.add_argument("--aligner-mem-pattern", choices=("off",))
    p.add_argument("--aligner-shrink", action="store_true")
    p.set_defaults(func=micro_child)
    args = parser.parse_args()
    try:
        args.func(args)
    except Exception as error:
        print(f"{type(error).__name__}: {str(error)[:240]}", file=sys.stderr)
        raise SystemExit(2) from error


if __name__ == "__main__":
    main()
