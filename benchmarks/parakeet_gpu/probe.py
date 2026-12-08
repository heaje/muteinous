"""Synthetic Parakeet CPU/WebGPU measurement harness."""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import threading
import time
import wave
from collections import Counter
from pathlib import Path
from typing import Any

import numpy as np
import psutil

RATE = 16_000
SHORTS = (
    "A careful listener hears every word.",
    "The small blue boat crossed the harbor.",
    "Please bring the green folder tomorrow.",
    "Neighbors gathered near the station.",
    "The measurement records accurate timing.",
    "The curious student asked another question.",
    "A bright morning makes the garden peaceful.",
    "The train arrives before the clock strikes nine.",
)
MEDIUM = (
    "This recording measures ordinary speech recognition with a continuous "
    "passage. The speaker describes a quiet town, a busy market, and a river "
    "that runs beside the old station. Clear sentences and familiar words make "
    "the reference repeatable.",
    "On Tuesday morning, Jordan visited the railway station with a notebook. "
    "A conductor explained that the next train would leave at half past nine. "
    "They discussed a bridge, a quiet river, and the route through green fields.",
)


class CandidateParakeetRecognizer:
    """Adapt onnx-asr text results to the production recognizer protocol."""

    max_clip_seconds = 120.0
    identity = {"recognizer": "onnx-asr-nemo-parakeet-tdt-0.6b-v2-research"}

    def __init__(self, model: Any) -> None:
        self.model = model

    def recognize(self, samples: np.ndarray, cancelled: Any) -> Any:
        from muteinous.core.speech.stages import (
            AnalysisCancelled,
            ClipAnalysisError,
            Recognition,
        )

        if cancelled():
            raise AnalysisCancelled("recognition cancelled")
        try:
            transcript = str(
                self.model.recognize(
                    np.asarray(samples, dtype=np.float32), sample_rate=RATE
                )
            ).strip()
        except Exception as error:
            raise ClipAnalysisError("onnx-asr recognition failed") from error
        if cancelled():
            raise AnalysisCancelled("recognition cancelled")
        return Recognition(transcript, tuple(transcript.split()))


def _args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--models", required=True, type=Path)
    parser.add_argument("--baseline-models", required=True, type=Path)
    parser.add_argument("--baseline-python", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument(
        "--mode",
        choices=("all", "candidate", "placement", "baseline"),
        default="all",
    )
    parser.add_argument(
        "--placement", choices=("gpu", "cpu", "gpu-cpu-decoder"), default="gpu"
    )
    parser.add_argument("--run-kind", choices=("timed", "placement"), default="timed")
    parser.add_argument("--adapter-index", type=int, default=0)
    parser.add_argument("--count", type=int, default=240)
    parser.add_argument("--threads", type=int, default=4)
    parser.add_argument("--worker-output", type=Path)
    parser.add_argument("--ready-file", type=Path)
    return parser.parse_args()


def _synthesize(out: Path, count: int) -> list[dict[str, Any]]:
    audio_dir = out / "audio"
    audio_dir.mkdir(parents=True, exist_ok=True)
    corpus = [
        {"id": f"short-{i:03}", "text": SHORTS[i % len(SHORTS)]} for i in range(count)
    ]
    # Repeat actual spoken material to target a short-clip mean near 2.65 s.
    for item in corpus:
        duration_target = 2.65
        estimate = len(item["text"].split()) / 2.7
        item["text"] = " ".join(
            [item["text"]] * max(1, round(duration_target / estimate))
        )
    corpus.extend(
        {
            "id": f"long-{i}",
            "text": " ".join([MEDIUM[i % len(MEDIUM)]] * 2),
        }
        for i in range(3)
    )
    corpus_path = out / "sapi-corpus.json"
    corpus_path.write_text(json.dumps(corpus), encoding="utf-8")
    ps_path = out / "synthesize.ps1"
    ps_path.write_text(
        """
param([string]$Corpus, [string]$Output)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Speech
$items = Get-Content -Raw -Encoding UTF8 $Corpus | ConvertFrom-Json
$synth = New-Object System.Speech.Synthesis.SpeechSynthesizer
$synth.Rate = 0
$synth.Volume = 100
foreach ($item in $items) {
  $synth.SetOutputToWaveFile((Join-Path $Output ($item.id + '.wav')),
    [System.Speech.AudioFormat.SpeechAudioFormatInfo]::new(
      16000, [System.Speech.AudioFormat.AudioBitsPerSample]::Sixteen,
      [System.Speech.AudioFormat.AudioChannel]::Mono))
  $synth.Speak($item.text)
  $synth.SetOutputToNull()
}
$synth.Dispose()
""".strip(),
        encoding="utf-8",
    )
    result = subprocess.run(
        [
            "powershell.exe",
            "-NoProfile",
            "-NonInteractive",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(ps_path),
            "-Corpus",
            str(corpus_path),
            "-Output",
            str(audio_dir),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode:
        raise RuntimeError(f"SAPI synthesis failed: {result.stderr.strip()}")
    clips: list[dict[str, Any]] = []
    for item in corpus:
        with wave.open(str(audio_dir / f"{item['id']}.wav"), "rb") as stream:
            if (
                stream.getframerate() != RATE
                or stream.getnchannels() != 1
                or stream.getsampwidth() != 2
            ):
                raise RuntimeError("SAPI returned an unexpected WAV format")
            samples = np.frombuffer(stream.readframes(stream.getnframes()), dtype="<i2")
        clips.append(
            {
                "id": item["id"],
                "samples": samples.astype(np.float32) / 32768.0,
                "reference": item["text"],
                "duration": len(samples) / RATE,
            }
        )
    return clips


def _gpu_device(ort: Any, webgpu: Any) -> tuple[Any, dict[str, Any]]:
    devices = [
        device
        for device in ort.get_ep_devices()
        if device.ep_name == webgpu.get_ep_name()
    ]
    records = []
    for device in devices:
        hardware = device.device
        fields = {
            "type": _json_value(getattr(hardware, "type", None)),
            "vendor": _json_value(getattr(hardware, "vendor", None)),
            "vendor_id": _json_value(getattr(hardware, "vendor_id", None)),
            "device_id": _json_value(getattr(hardware, "device_id", None)),
            "metadata": _json_value(getattr(hardware, "metadata", None)),
        }
        records.append((device, fields))
    selected = next(
        (
            item
            for item in records
            if str(item[1]["vendor_id"]).lower() in {"4098", "0x1002"}
            and "7900 xt" in json.dumps(item[1]["metadata"], default=str).casefold()
        ),
        None,
    )
    if selected is None:
        raise RuntimeError("No RX 7900 XT WebGPU hardware device (vendor 0x1002) found")
    return selected[0], selected[1]


def _json_value(value: Any) -> Any:
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, dict) or hasattr(value, "items"):
        return {str(key): _json_value(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_value(item) for item in value]
    return str(value)


def _provider_setup(
    placement: str, adapter_index: int, out: Path, profile: bool
) -> tuple[Any, list[str], dict[str, Any]]:
    import onnxruntime as ort

    options = ort.SessionOptions()
    options.enable_profiling = profile
    if profile:
        options.profile_file_prefix = str(out / f"ort-profile-{placement}")
    options.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
    options.intra_op_num_threads = 4
    options.inter_op_num_threads = 1
    if placement == "cpu":
        return options, ["CPUExecutionProvider"], {"placement": "cpu"}
    import onnxruntime_ep_webgpu as webgpu

    ort.register_execution_provider_library("webgpu", webgpu.get_library_path())
    device, metadata = _gpu_device(ort, webgpu)
    options.add_provider_for_devices([device], {"adapterIndex": str(adapter_index)})
    return (
        options,
        [webgpu.get_ep_name(), "CPUExecutionProvider"],
        {"placement": placement, "adapter_index": adapter_index, "device": metadata},
    )


def _read_profile(session: Any, graph: str, out: Path) -> dict[str, Any]:
    profile_path = Path(session.end_profiling())
    events = json.loads(profile_path.read_text(encoding="utf-8"))
    counts: Counter[tuple[str, str]] = Counter()
    for event in events:
        if event.get("cat") != "Node":
            continue
        args = event.get("args", {})
        counts[
            (str(args.get("provider", "unknown")), str(args.get("op_name", "unknown")))
        ] += 1
    return {
        "graph": graph,
        "node_events": sum(counts.values()),
        "provider_op_counts": [
            {"provider": provider, "op_type": op_type, "nodes": count}
            for (provider, op_type), count in sorted(counts.items())
        ],
        "profile_file": str(profile_path),
    }


def _recognizer(
    args: argparse.Namespace, out: Path, profile: bool
) -> tuple[Any, dict[str, Any]]:
    import onnxruntime as ort
    from onnx_asr import load_model

    options, providers, placement = _provider_setup(
        args.placement, args.adapter_index, out, profile
    )
    model = load_model(
        "nemo-parakeet-tdt-0.6b-v2",
        path=args.models,
        quantization=None,
        sess_options=options,
        providers=providers,
        preprocessor_config={"use_numpy_preprocessors": True},
    )
    asr = model.asr
    encoder = asr._encoder
    decoder = asr._decoder_joint
    if args.placement == "gpu-cpu-decoder":
        cpu_options = ort.SessionOptions()
        cpu_options.enable_profiling = profile
        if profile:
            cpu_options.profile_file_prefix = str(
                out / f"decoder-cpu-profile-{args.placement}"
            )
        asr._decoder_joint = ort.InferenceSession(
            str(args.models / "decoder_joint-model.onnx"),
            sess_options=cpu_options,
            providers=["CPUExecutionProvider"],
        )
        decoder = asr._decoder_joint
    return model, {
        **placement,
        "onnxruntime_version": ort.__version__,
        "available_providers": ort.get_available_providers(),
        "encoder_providers": encoder.get_providers(),
        "decoder_providers": decoder.get_providers(),
        "encoder_profile": encoder if profile else None,
        "decoder_profile": decoder if profile else None,
    }


def _wer(reference: str, hypothesis: str) -> float:
    def tokenize(value: str) -> list[str]:
        return re.findall(r"[^\W_]+", value.casefold())

    left, right = tokenize(reference), tokenize(hypothesis)
    previous = list(range(len(right) + 1))
    for i, expected in enumerate(left, 1):
        current = [i]
        for j, actual in enumerate(right, 1):
            current.append(
                min(
                    current[-1] + 1,
                    previous[j] + 1,
                    previous[j - 1] + (expected != actual),
                )
            )
        previous = current
    return previous[-1] / max(1, len(left))


def _safe_error(text: str) -> str:
    redacted = re.sub(
        r"""(?i)[A-Z]:\\[^\r\n"']*?(?:onnxruntime|sherpa[-_]onnx)[^\r\n"']*?\.(?:dll|pyd|py)(?=["'\s():,;]|$)""",
        "[runtime binary path redacted]",
        text,
    )
    return re.sub(
        r"""(?i)(?:[A-Z]:\\|\\\\)[^\r\n"']*?\.(?:dll|pyd|py)(?=["'\s():,;]|$)""",
        "[module path redacted]",
        redacted,
    )


def _candidate_worker(args: argparse.Namespace) -> dict[str, Any]:
    args.out.mkdir(parents=True, exist_ok=True)
    clips = _load_clips(args.out / "audio")
    started = time.perf_counter()
    process = psutil.Process()
    cpu_start = process.cpu_times()
    profile = args.run_kind == "placement"
    model, runtime = _recognizer(args, args.out, profile)
    recognizer = CandidateParakeetRecognizer(model)
    cold_load = time.perf_counter() - started
    if profile:
        clips = clips[:12]
    first = clips[0]
    first_started = time.perf_counter()
    recognizer.recognize(first["samples"], lambda: False)
    cold_first = time.perf_counter() - first_started
    first_shape = (len(first["samples"]) + RATE // 100 - 1) // (RATE // 100)
    if args.ready_file is not None:
        args.ready_file.write_text("ready", encoding="utf-8")
    records = _measure(
        model,
        recognizer,
        clips,
        {first_shape},
        include_batches=not profile,
    )
    cpu_end = process.cpu_times()
    profiles = []
    if profile:
        profiles = [
            _read_profile(runtime["encoder_profile"], "encoder", args.out),
            _read_profile(runtime["decoder_profile"], "decoder", args.out),
        ]
    runtime.pop("encoder_profile", None)
    runtime.pop("decoder_profile", None)
    worker_wall = time.perf_counter() - started
    runtime.update(
        {
            "run_kind": args.run_kind,
            "clip_count": len(clips),
            "model_load_wall_seconds": cold_load,
            "first_run_wall_seconds": cold_first,
            "first_run_feature_frames_10ms": first_shape,
            "warm": records,
            "profile": profiles,
            "total_wall_seconds": worker_wall,
            "process_cpu_seconds": cpu_end.user
            + cpu_end.system
            - cpu_start.user
            - cpu_start.system,
            "peak_working_set_bytes": process.memory_info().peak_wset,
        }
    )
    return runtime


def _measure(
    model: Any,
    recognizer: CandidateParakeetRecognizer,
    clips: list[dict[str, Any]],
    warmed_shapes: set[int] | None = None,
    include_batches: bool = True,
) -> list[dict[str, Any]]:
    results = []
    seen_shapes = set() if warmed_shapes is None else set(warmed_shapes)
    # Each clip is measured sequentially, then in duration-bucketed batches.
    for clip in clips:
        shape = (len(clip["samples"]) + RATE // 100 - 1) // (RATE // 100)
        cpu_before = psutil.Process().cpu_times()
        started = time.perf_counter()
        hypothesis = recognizer.recognize(clip["samples"], lambda: False).transcript
        elapsed = time.perf_counter() - started
        cpu_after = psutil.Process().cpu_times()
        results.append(
            {
                "id": clip["id"],
                "duration_seconds": clip["duration"],
                "wall_seconds": elapsed,
                "cpu_seconds": cpu_after.user
                + cpu_after.system
                - cpu_before.user
                - cpu_before.system,
                "transcript": hypothesis,
                "wer": _wer(clip["reference"], hypothesis),
                "feature_frames_10ms": shape,
                "first_clip_for_shape": shape not in seen_shapes,
            }
        )
        seen_shapes.add(shape)
    batch_runs = []
    if include_batches:
        order = sorted(clips, key=lambda clip: clip["duration"])
        sequential_by_id = {row["id"]: row["transcript"] for row in results}
        for batch_size in (1, 4, 8, 16, 32):
            total = 0.0
            cpu_before = psutil.Process().cpu_times()
            batched: dict[str, str] = {}
            for offset in range(0, len(order), batch_size):
                batch = order[offset : offset + batch_size]
                started = time.perf_counter()
                hypotheses = model.recognize(
                    [clip["samples"] for clip in batch], sample_rate=RATE
                )
                total += time.perf_counter() - started
                if isinstance(hypotheses, str):
                    hypotheses = [hypotheses]
                else:
                    hypotheses = list(hypotheses)
                if len(hypotheses) != len(batch):
                    raise RuntimeError(
                        "Batched recognition returned a different number of transcripts"
                    )
                batched.update(
                    {
                        clip["id"]: str(text).strip()
                        for clip, text in zip(batch, hypotheses, strict=True)
                    }
                )
            cpu_after = psutil.Process().cpu_times()
            comparisons = [
                {
                    "id": clip["id"],
                    "transcript": batched[clip["id"]],
                    "differs_from_sequential": (
                        batched[clip["id"]] != sequential_by_id[clip["id"]]
                    ),
                    "wer_vs_sequential": _wer(
                        sequential_by_id[clip["id"]], batched[clip["id"]]
                    ),
                }
                for clip in clips
            ]
            batch_runs.append(
                {
                    "batch_size": batch_size,
                    "length_bucketing": True,
                    "wall_seconds": total,
                    "ms_per_clip": 1000 * total / len(clips),
                    "process_cpu_seconds": (
                        cpu_after.user
                        + cpu_after.system
                        - cpu_before.user
                        - cpu_before.system
                    ),
                    "differing_transcript_count": sum(
                        item["differs_from_sequential"] for item in comparisons
                    ),
                    "mean_wer_vs_sequential": float(
                        np.mean([item["wer_vs_sequential"] for item in comparisons])
                    ),
                    "per_clip": comparisons,
                }
            )
    shape_groups: dict[int, list[dict[str, Any]]] = {}
    for row in results:
        shape_groups.setdefault(row["feature_frames_10ms"], []).append(row)
    shape_costs = []
    for shape, rows_for_shape in sorted(shape_groups.items()):
        first_rows = [row for row in rows_for_shape if row["first_clip_for_shape"]]
        repeat_rows = [row for row in rows_for_shape if not row["first_clip_for_shape"]]
        first_wall = (
            float(np.mean([row["wall_seconds"] for row in first_rows]))
            if first_rows
            else None
        )
        repeat_wall = (
            float(np.mean([row["wall_seconds"] for row in repeat_rows]))
            if repeat_rows
            else None
        )
        shape_costs.append(
            {
                "feature_frames_10ms": shape,
                "first_run_count": len(first_rows),
                "repeat_count": len(repeat_rows),
                "first_run_mean_wall_seconds": first_wall,
                "repeat_mean_wall_seconds": repeat_wall,
                "estimated_first_shape_overhead_seconds": (
                    max(0.0, first_wall - repeat_wall)
                    if first_wall is not None and repeat_wall is not None
                    else None
                ),
            }
        )
    return [
        {
            "sequential": results,
            "batch_runs": batch_runs,
            "shape_costs": shape_costs,
            "mean_clip_seconds": float(np.mean([item["duration"] for item in clips])),
            "mean_sequential_ms_per_clip": float(
                1000 * np.mean([item["wall_seconds"] for item in results])
            ),
            "sequential_total_wall_seconds": float(
                sum(item["wall_seconds"] for item in results)
            ),
        }
    ]


def _load_clips(audio_dir: Path) -> list[dict[str, Any]]:
    corpus = json.loads((audio_dir.parent / "sapi-corpus.json").read_text("utf-8"))
    clips = []
    for item in corpus:
        with wave.open(str(audio_dir / f"{item['id']}.wav"), "rb") as source:
            samples = np.frombuffer(source.readframes(source.getnframes()), dtype="<i2")
        clips.append(
            {
                "id": item["id"],
                "samples": samples.astype(np.float32) / 32768.0,
                "reference": item["text"],
                "duration": len(samples) / RATE,
            }
        )
    return clips


def _baseline_worker(args: argparse.Namespace) -> dict[str, Any]:
    from muteinous.infrastructure.inference.manifest import PARAKEET_TDT_0_6B_V2_INT8
    from muteinous.infrastructure.inference.models import ModelStore
    from muteinous.infrastructure.inference.parakeet import ParakeetRecognizer

    clips = _load_clips(args.out / "audio")
    started = time.perf_counter()
    worker_started = started
    process = psutil.Process()
    cpu_start = process.cpu_times()
    resolved = ModelStore(args.baseline_models).resolve_active(
        PARAKEET_TDT_0_6B_V2_INT8
    )
    recognizer = ParakeetRecognizer(resolved, threads=args.threads)
    cold_load = time.perf_counter() - started
    first_started = time.perf_counter()
    recognizer.recognize(clips[0]["samples"], lambda: False)
    cold_first = time.perf_counter() - first_started
    warm = _measure_sherpa(recognizer, clips)
    cpu_end = process.cpu_times()
    return {
        "model_load_wall_seconds": cold_load,
        "first_run_wall_seconds": cold_first,
        "warm": warm,
        "clip_count": len(clips),
        "total_wall_seconds": time.perf_counter() - worker_started,
        "mean_sequential_ms_per_clip": float(
            1000 * np.mean([item["wall_seconds"] for item in warm])
        ),
        "sequential_total_wall_seconds": float(
            sum(item["wall_seconds"] for item in warm)
        ),
        "process_cpu_seconds": cpu_end.user
        + cpu_end.system
        - cpu_start.user
        - cpu_start.system,
        "peak_working_set_bytes": process.memory_info().peak_wset,
    }


def _measure_sherpa(
    recognizer: Any, clips: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    rows = []
    for clip in clips:
        cpu_before = psutil.Process().cpu_times()
        started = time.perf_counter()
        result = recognizer.recognize(clip["samples"], lambda: False)
        elapsed = time.perf_counter() - started
        cpu_after = psutil.Process().cpu_times()
        rows.append(
            {
                "id": clip["id"],
                "duration_seconds": clip["duration"],
                "wall_seconds": elapsed,
                "cpu_seconds": cpu_after.user
                + cpu_after.system
                - cpu_before.user
                - cpu_before.system,
                "transcript": result.transcript,
                "wer": _wer(clip["reference"], result.transcript),
            }
        )
    return rows


def _sample_gpu(pid: int) -> dict[str, Any]:
    if os.name != "nt":
        return {"available": False}
    script = f"""
$targetPid = {pid}
$instancePattern = "pid_${{targetPid}}_"
$paths = @(
  '\\GPU Process Memory(*)\\Dedicated Usage',
  '\\GPU Engine(*)\\Utilization Percentage'
)
$counters = Get-Counter -Counter $paths -ErrorAction Stop
$samples = @($counters.CounterSamples |
  Where-Object {{
    $_.InstanceName -like "*$instancePattern*" -or $_.Path -like "*$instancePattern*"
  }} |
  ForEach-Object {{
  [pscustomobject]@{{
    Path=$_.Path;InstanceName=$_.InstanceName;CookedValue=$_.CookedValue
  }}
}})
$samples | ConvertTo-Json -Depth 5 -Compress
"""
    try:
        completed = subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script],
            capture_output=True,
            text=True,
            check=False,
        )
    except OSError:
        return {"available": False, "error": "GPU counter query could not start"}
    if completed.returncode:
        return {"available": False, "error": _safe_error(completed.stderr.strip())}
    parsed = _parse_counter_output(completed.stdout)
    if parsed is None:
        return {"available": False, "error": "GPU counter query returned no sample"}
    if isinstance(parsed, dict):
        parsed = [parsed]
    if not parsed:
        return {
            "available": False,
            "error": "no process-specific GPU counter instances were sampled",
        }
    return {"available": True, "samples": parsed}


def _parse_counter_output(output: str) -> Any | None:
    if not output.strip():
        return None
    try:
        return json.loads(output)
    except json.JSONDecodeError:
        return None


def _rx7900xt_evidence(samples: list[dict[str, Any]]) -> dict[str, Any]:
    observed: list[dict[str, Any]] = []
    for sample in samples:
        if not sample.get("available"):
            continue
        counters = sample.get("samples", [])
        if isinstance(counters, dict):
            counters = [counters]
        memory = [
            float(counter.get("CookedValue", 0))
            for counter in counters
            if "gpu process memory" in str(counter.get("Path", "")).casefold()
            and "dedicated usage" in str(counter.get("Path", "")).casefold()
        ]
        compute = [
            float(counter.get("CookedValue", 0))
            for counter in counters
            if "gpu engine" in str(counter.get("Path", "")).casefold()
        ]
        observed.append(
            {
                "adapter": "AMD Radeon RX 7900 XT (single-GPU system)",
                "dedicated_bytes": max(memory, default=0),
                "engine_utilization_percent": max(compute, default=0),
            }
        )
    verified = any(
        item["dedicated_bytes"] > 0 or item["engine_utilization_percent"] > 0
        for item in observed
    )
    return {"verified": verified, "observations": observed}


def _compare_runs(
    candidate: dict[str, Any], baseline: dict[str, Any]
) -> dict[str, Any]:
    candidate_clips = candidate["warm"][0]["sequential"]
    baseline_clips = baseline["warm"]
    baseline_by_id = {clip["id"]: clip for clip in baseline_clips}
    comparisons = [
        {
            "id": clip["id"],
            "exact_agreement": clip["transcript"]
            == baseline_by_id[clip["id"]]["transcript"],
            "baseline_relative_wer": _wer(
                baseline_by_id[clip["id"]]["transcript"], clip["transcript"]
            ),
        }
        for clip in candidate_clips
        if clip["id"] in baseline_by_id
    ]
    return {
        "clips_compared": len(comparisons),
        "exact_agreement_count": sum(item["exact_agreement"] for item in comparisons),
        "mean_baseline_relative_wer": float(
            np.mean([item["baseline_relative_wer"] for item in comparisons])
        )
        if comparisons
        else None,
        "per_clip": comparisons,
    }


def _drain_log(stream: Any, path: Path) -> None:
    with path.open("w", encoding="utf-8") as destination:
        for line in iter(stream.readline, ""):
            destination.write(_safe_error(line))


def _run_child(
    command: list[str],
    name: str,
    logs_dir: Path,
    ready_file: Path | None = None,
) -> tuple[int, dict[str, Any] | None]:
    logs_dir.mkdir(parents=True, exist_ok=True)
    stdout_path = logs_dir / f"{name}.stdout.log"
    stderr_path = logs_dir / f"{name}.stderr.log"
    process = subprocess.Popen(
        command,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
        bufsize=1,
    )
    assert process.stdout is not None
    assert process.stderr is not None
    readers = [
        threading.Thread(
            target=_drain_log, args=(process.stdout, stdout_path), daemon=True
        ),
        threading.Thread(
            target=_drain_log, args=(process.stderr, stderr_path), daemon=True
        ),
    ]
    for reader in readers:
        reader.start()
    counter_sample: dict[str, Any] | None = None
    if ready_file is not None:
        while process.poll() is None and not ready_file.exists():
            time.sleep(0.1)
        if ready_file.exists() and process.poll() is None:
            counter_sample = _sample_gpu(process.pid)
        else:
            counter_sample = {
                "available": False,
                "error": "placement worker did not reach its sampling point",
            }
    return_code = process.wait()
    for reader in readers:
        reader.join()
    return return_code, counter_sample


def _parent(args: argparse.Namespace) -> int:
    args.out.mkdir(parents=True, exist_ok=True)
    clips = _synthesize(args.out, args.count)
    durations = [clip["duration"] for clip in clips]
    if not clips:
        raise ValueError("No synthetic clips were generated")
    runs_dir = args.out / "runs"
    logs_dir = args.out / "logs"
    runs_dir.mkdir(exist_ok=True)
    child_base = [
        "--models",
        str(args.models),
        "--baseline-models",
        str(args.baseline_models),
        "--baseline-python",
        str(args.baseline_python),
        "--out",
        str(args.out),
        "--adapter-index",
        str(args.adapter_index),
        "--threads",
        str(args.threads),
    ]
    rows: dict[str, Any] = {
        "synthetic_clips": len(clips),
        "mean_clip_seconds": float(np.mean(durations)),
        "long_clip_seconds": [duration for duration in durations if duration >= 10],
        "runs": {},
    }
    placements = ("gpu", "gpu-cpu-decoder") if args.mode == "all" else (args.placement,)
    if args.mode in ("candidate", "placement", "all"):
        candidate_rows: dict[str, Any] = {}
        for placement in placements:
            candidate_rows[placement] = {}
            run_kinds = (
                ("placement",) if args.mode == "placement" else ("timed", "placement")
            )
            for run_kind in run_kinds:
                output = runs_dir / f"{placement}-{run_kind}.json"
                ready_file = runs_dir / f"{placement}-placement.ready"
                if run_kind == "placement":
                    ready_file.unlink(missing_ok=True)
                command = [
                    sys.executable,
                    str(Path(__file__).resolve()),
                    *child_base,
                    "--placement",
                    placement,
                    "--mode",
                    "candidate",
                    "--run-kind",
                    run_kind,
                    "--worker-output",
                    str(output),
                ]
                if run_kind == "placement":
                    command.extend(["--ready-file", str(ready_file)])
                name = f"{placement}-{run_kind}"
                return_code, counter_sample = _run_child(
                    command,
                    name,
                    logs_dir,
                    ready_file if run_kind == "placement" else None,
                )
                if return_code:
                    raise RuntimeError(
                        f"{name} worker failed; inspect its sanitized log under --out"
                    )
                run_result = json.loads(output.read_text(encoding="utf-8"))
                if run_kind == "placement":
                    samples = [] if counter_sample is None else [counter_sample]
                    evidence = _rx7900xt_evidence(samples)
                    webgpu_nodes = sum(
                        node["nodes"]
                        for graph in run_result["profile"]
                        for node in graph["provider_op_counts"]
                        if node["provider"] == "WebGpuExecutionProvider"
                    )
                    run_result["gpu_counter_sample"] = counter_sample
                    run_result["rx_7900_xt_counter_evidence"] = evidence
                    run_result["webgpu_profile_node_count"] = webgpu_nodes
                    run_result["gpu_placement_confirmed"] = (
                        evidence["verified"] and webgpu_nodes > 0
                    )
                candidate_rows[placement][run_kind] = run_result
            candidate_rows[placement]["candidate_vs_baseline"] = None
        rows["runs"]["candidates"] = candidate_rows
    if args.mode in ("baseline", "all"):
        output = runs_dir / "baseline.json"
        command = [
            str(args.baseline_python),
            str(Path(__file__).resolve()),
            *child_base,
            "--placement",
            "cpu",
            "--mode",
            "baseline",
            "--worker-output",
            str(output),
        ]
        return_code, _ = _run_child(command, "baseline", logs_dir)
        if return_code:
            raise RuntimeError(
                "baseline worker failed; inspect its sanitized log under --out"
            )
        rows["runs"]["baseline"] = json.loads(output.read_text(encoding="utf-8"))
    if "candidates" in rows["runs"] and "baseline" in rows["runs"]:
        for placement, candidate_rows in rows["runs"]["candidates"].items():
            comparison = _compare_runs(
                candidate_rows["timed"], rows["runs"]["baseline"]
            )
            candidate_rows["candidate_vs_baseline"] = comparison
    (args.out / "summary.json").write_text(
        json.dumps(rows, indent=2, allow_nan=False), encoding="utf-8"
    )
    print(
        json.dumps(
            {
                "clips": len(clips),
                "mean_clip_seconds": rows["mean_clip_seconds"],
                "placements": list(placements)
                if args.mode in ("candidate", "placement", "all")
                else [],
                "baseline": "baseline" in rows["runs"],
            }
        )
    )
    return 0


def main() -> int:
    args = _args()
    if args.mode == "candidate" and args.worker_output is not None:
        result = _candidate_worker(args)
        args.worker_output.write_text(
            json.dumps(result, allow_nan=False), encoding="utf-8"
        )
        return 0
    if args.mode == "baseline" and args.worker_output is not None:
        result = _baseline_worker(args)
        args.worker_output.write_text(
            json.dumps(result, allow_nan=False), encoding="utf-8"
        )
        return 0
    return _parent(args)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as error:
        print(
            _safe_error(f"{type(error).__name__}: {error}"),
            file=sys.stderr,
        )
        sys.exit(2)
