"""Repeatable CPU timing for the frozen context-model evaluation harness."""
from __future__ import annotations

import argparse
import ctypes
import ctypes.wintypes as wt
import datetime
import json
import os
import platform
import statistics
import subprocess
import sys
import time
from pathlib import Path
from workspace import configure_workspace, workspace_root

import evalcore
from gpu_memory import GpuMemorySampler


ROOT = workspace_root()

WARMUP_DECISIONS = 20
TIMED_DECISIONS = 200
REPEATS = 3
THREAD_ENV = (
    "OMP_NUM_THREADS",
    "OMP_DYNAMIC",
    "ORT_INTRA_OP_NUM_THREADS",
    "ORT_INTER_OP_NUM_THREADS",
    "MKL_NUM_THREADS",
    "OPENBLAS_NUM_THREADS",
)


def memory_status():
    class MEMORYSTATUSEX(ctypes.Structure):
        _fields_ = [
            ("dwLength", wt.DWORD),
            ("dwMemoryLoad", wt.DWORD),
            ("ullTotalPhys", ctypes.c_ulonglong),
            ("ullAvailPhys", ctypes.c_ulonglong),
            ("ullTotalPageFile", ctypes.c_ulonglong),
            ("ullAvailPageFile", ctypes.c_ulonglong),
            ("ullTotalVirtual", ctypes.c_ulonglong),
            ("ullAvailVirtual", ctypes.c_ulonglong),
            ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
        ]

    status = MEMORYSTATUSEX()
    status.dwLength = ctypes.sizeof(status)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.GlobalMemoryStatusEx.argtypes = [ctypes.POINTER(MEMORYSTATUSEX)]
    kernel.GlobalMemoryStatusEx.restype = wt.BOOL
    if not kernel.GlobalMemoryStatusEx(ctypes.byref(status)):
        raise ctypes.WinError(ctypes.get_last_error())
    return {
        "total_physical_bytes": int(status.ullTotalPhys),
        "available_physical_bytes": int(status.ullAvailPhys),
        "load_percent": int(status.dwMemoryLoad),
    }


def process_peak_memory():
    class PMCEX(ctypes.Structure):
        _fields_ = [
            ("cb", wt.DWORD),
            ("PageFaultCount", wt.DWORD),
            ("PeakWorkingSetSize", ctypes.c_size_t),
            ("WorkingSetSize", ctypes.c_size_t),
            ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
            ("QuotaPagedPoolUsage", ctypes.c_size_t),
            ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
            ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
            ("PagefileUsage", ctypes.c_size_t),
            ("PeakPagefileUsage", ctypes.c_size_t),
        ]

    psapi = ctypes.WinDLL("psapi", use_last_error=True)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.GetCurrentProcess.restype = wt.HANDLE
    psapi.GetProcessMemoryInfo.argtypes = [
        wt.HANDLE,
        ctypes.POINTER(PMCEX),
        wt.DWORD,
    ]
    psapi.GetProcessMemoryInfo.restype = wt.BOOL
    counters = PMCEX()
    counters.cb = ctypes.sizeof(counters)
    if not psapi.GetProcessMemoryInfo(
        kernel.GetCurrentProcess(), ctypes.byref(counters), counters.cb
    ):
        raise ctypes.WinError(ctypes.get_last_error())
    return {
        "peak_working_set_bytes": int(counters.PeakWorkingSetSize),
        "peak_working_set_mb": counters.PeakWorkingSetSize / 1048576,
        "peak_working_set_gb": counters.PeakWorkingSetSize / 1073741824,
        "peak_pagefile_bytes": int(counters.PeakPagefileUsage),
        "peak_pagefile_mb": counters.PeakPagefileUsage / 1048576,
    }


def machine_info():
    return {
        "platform": platform.platform(),
        "system": platform.system(),
        "release": platform.release(),
        "processor": platform.processor(),
        "architecture": platform.machine(),
        "logical_cpu_count": os.cpu_count(),
        "memory": memory_status(),
    }


def thread_settings(route, ep="cpu"):
    return {
        "environment": {name: os.environ.get(name) for name in THREAD_ENV},
        "onnxruntime_intra_op": "runtime default",
        "onnxruntime_inter_op": "runtime default",
        "onnxruntime_execution_mode": "ORT_SEQUENTIAL default",
        "provider": "WebGpuExecutionProvider with CPU fallback" if ep=="webgpu" else "CPUExecutionProvider",
        "route": route,
    }


def providers_for(adapter):
    if hasattr(adapter, "sess"):
        return {"session": adapter.sess.get_providers()}
    if hasattr(adapter, "session"):
        return {"session": adapter.session.get_providers()}
    if hasattr(adapter, "embed") and hasattr(adapter, "decoder"):
        return {
            "embed": adapter.embed.get_providers(),
            "decoder": adapter.decoder.get_providers(),
        }
    # GenAIAdapter clears configured providers before adding CPUExecutionProvider.
    return {"configured": ["CPUExecutionProvider"]}


def percentile_summary(values):
    import numpy as np

    p50, p95, p99, maximum = np.percentile(
        values, [50, 95, 99, 100], method="linear"
    )
    return {
        "p50_s": float(p50),
        "p95_s": float(p95),
        "p99_s": float(p99),
        "max_s": float(maximum),
    }


def token_summary(values):
    import numpy as np

    return {
        "minimum": int(min(values)),
        "p50": float(np.percentile(values, 50, method="linear")),
        "p95": float(np.percentile(values, 95, method="linear")),
        "maximum": int(max(values)),
    }


def run_repeat(model, route, repeat_index, output_dir, ep="cpu"):
    corpus = evalcore.load_corpus()
    dev_rows = [
        row
        for row in corpus
        if row["split"] == "dev" and row["id"] not in evalcore.FEW_SHOT
    ]
    if not dev_rows:
        raise RuntimeError("no non-few-shot DEV items available for performance inputs")
    messages = [evalcore.build_messages(row, corpus) for row in dev_rows]

    sampler = GpuMemorySampler().start() if ep=="webgpu" else None
    load_started = time.perf_counter()
    adapter = evalcore.make_adapter(model, route, ep)
    load_time_s = time.perf_counter() - load_started
    if sampler is not None:
        sampler.begin_process()
    providers = providers_for(adapter)
    provider_lists = [
        value for value in providers.values() if isinstance(value, list)
    ]
    if not provider_lists:
        raise RuntimeError(f"no session provider list available: {providers}")
    if ep=="cpu" and any(provider != ["CPUExecutionProvider"] for provider in provider_lists):
        raise RuntimeError(f"expected CPUExecutionProvider only, got {providers}")
    if ep=="webgpu" and any("WebGpuExecutionProvider" not in provider for provider in provider_lists):
        raise RuntimeError(f"expected WebGpuExecutionProvider with CPU fallback, got {providers}")

    for index in range(WARMUP_DECISIONS):
        adapter.score(messages[index % len(messages)])

    latencies = []
    token_lengths = []
    item_ids = []
    for index in range(TIMED_DECISIONS):
        row_index = (WARMUP_DECISIONS + index) % len(dev_rows)
        started = time.perf_counter()
        result = adapter.score(messages[row_index])
        latencies.append(time.perf_counter() - started)
        token_lengths.append(int(result["n_prompt_tokens"]))
        item_ids.append(dev_rows[row_index]["id"])

    timing = percentile_summary(latencies)
    record = {
        "repeat": repeat_index,
        "started_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "model": model,
        "route": route,
        "split": "dev",
        "prompt_version": evalcore.PROMPT_VERSION,
        "warmup_decisions": WARMUP_DECISIONS,
        "timed_decisions": TIMED_DECISIONS,
        "unique_dev_items": len(dev_rows),
        "item_ids": item_ids,
        "latencies_s": latencies,
        "latency": timing,
        "load_time_s": load_time_s,
        "prompt_tokens": token_summary(token_lengths),
        "providers": providers,
        "thread_settings": thread_settings(route, ep),
        "machine": machine_info(),
        "memory": process_peak_memory(),
        "gpu_memory": sampler.finish() if sampler is not None else None,
        "nothing_else_heavy_ran": True,
        "operator_note": (
            "Models were run sequentially; no other evaluation/model workload "
            "was started concurrently."
        ),
    }
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / f"repeat-{repeat_index}.json").write_text(
        json.dumps(record, indent=2, allow_nan=False) + "\n", encoding="utf-8"
    )


def aggregate_model(model, route, output_dir, repeats, errors, ep="cpu"):
    successful = [row for row in repeats if row is not None]

    def min_median_max(values):
        if not values:
            return {"min": None, "median": None, "max": None}
        return {
            "min": min(values),
            "median": statistics.median(values),
            "max": max(values),
        }

    p95s = [row["latency"]["p95_s"] for row in successful]
    working_sets = [
        row["memory"]["peak_working_set_gb"] for row in successful
    ]
    document = {
        "model": model,
        "route": route,
        "execution_provider": ep,
        "split": "dev",
        "prompt_version": evalcore.PROMPT_VERSION,
        "warmup_decisions_per_repeat": WARMUP_DECISIONS,
        "timed_decisions_per_repeat": TIMED_DECISIONS,
        "requested_repeats": REPEATS,
        "completed_repeats": len(successful),
        "repeats": successful,
        "errors": errors,
        "summary": {
            "p50_latency_s": min_median_max(
                [row["latency"]["p50_s"] for row in successful]
            ),
            "p95_latency_s": min_median_max(p95s),
            "p99_latency_s": min_median_max(
                [row["latency"]["p99_s"] for row in successful]
            ),
            "max_latency_s": min_median_max(
                [row["latency"]["max_s"] for row in successful]
            ),
            "load_time_s": min_median_max(
                [row["load_time_s"] for row in successful]
            ),
            "peak_working_set_gb": min_median_max(working_sets),
            "peak_pagefile_mb": min_median_max(
                [row["memory"]["peak_pagefile_mb"] for row in successful]
            ),
        },
        # These are the conservative values consumed by score.py decision gates.
        "p95_latency_s": max(p95s) if p95s else None,
        "peak_working_set_gb": max(working_sets) if working_sets else None,
    }
    gpu_runs=[row.get("gpu_memory") for row in successful if row.get("gpu_memory")]
    document["gpu_memory"]={
        "peak_gpu_dedicated_mb":max((row.get("peak_gpu_dedicated_mb") for row in gpu_runs if row.get("peak_gpu_dedicated_mb") is not None),default=None),
        "peak_gpu_shared_mb":max((row.get("peak_gpu_shared_mb") for row in gpu_runs if row.get("peak_gpu_shared_mb") is not None),default=None),
        "samples":[row.get("samples") for row in gpu_runs],
        "method":next((row.get("method") for row in gpu_runs if row.get("method")), "unavailable"),
        "repeats":gpu_runs,
    }
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "perf.json").write_text(
        json.dumps(document, indent=2, allow_nan=False) + "\n", encoding="utf-8"
    )
    return document


def run_model(model, route, output_dir, ep="cpu"):
    output_dir.mkdir(parents=True, exist_ok=True)
    repeats = []
    errors = []
    for repeat_index in range(1, REPEATS + 1):
        command = [
            sys.executable,
            str(Path(__file__).resolve()),
            "--model",
            model,
            "--route",
            route,
            "--ep",
            ep,
            "--out",
            str(output_dir),
            "--worker",
            "--repeat-index",
            str(repeat_index),
            "--workspace",
            str(ROOT),
        ]
        result = subprocess.run(
            command, cwd=ROOT, capture_output=True, text=True, check=False
        )
        path = output_dir / f"repeat-{repeat_index}.json"
        if result.returncode == 0 and path.is_file():
            repeats.append(json.loads(path.read_text(encoding="utf-8")))
        else:
            repeats.append(None)
            error = result.stderr.strip() or result.stdout.strip()
            errors.append(
                {
                    "repeat": repeat_index,
                    "returncode": result.returncode,
                    "error": error or "worker failed without diagnostic output",
                }
            )
    document = aggregate_model(model, route, output_dir, repeats, errors, ep)
    print(json.dumps(document["summary"], separators=(",", ":")))
    if errors:
        for error in errors:
            print(
                f"repeat {error['repeat']} failed: {error['error']}",
                file=sys.stderr,
            )
        return 1
    return 0


def combine():
    combined = {}
    for model in evalcore.MODELS:
        path = ROOT / "runs" / f"perf-{model}" / "perf.json"
        if not path.is_file():
            raise FileNotFoundError(f"missing model performance file: {path}")
        document = json.loads(path.read_text(encoding="utf-8"))
        combined[model] = {
            "p95_latency_s": document["p95_latency_s"],
            "peak_working_set_gb": document["peak_working_set_gb"],
            "repeats": [
                {
                    "repeat": row["repeat"],
                    "p50_latency_s": row["latency"]["p50_s"],
                    "p95_latency_s": row["latency"]["p95_s"],
                    "p99_latency_s": row["latency"]["p99_s"],
                    "max_latency_s": row["latency"]["max_s"],
                    "load_time_s": row["load_time_s"],
                    "peak_working_set_gb": row["memory"][
                        "peak_working_set_gb"
                    ],
                    "peak_pagefile_mb": row["memory"]["peak_pagefile_mb"],
                }
                for row in document["repeats"]
            ],
            "completed_repeats": document["completed_repeats"],
            "errors": document["errors"],
        }
    path = ROOT / "perf.json"
    path.write_text(
        json.dumps(combined, indent=2, allow_nan=False) + "\n", encoding="utf-8"
    )
    print(str(path))

def combine_gpu():
    combined={}
    for model in ("aion-2.3b","phi4mini","smollm3-3b"):
        arm=f"{model}-gpu"
        path=ROOT/"runs"/f"perf-{arm}"/"perf.json"
        doc=json.loads(path.read_text(encoding="utf-8"))
        combined[arm]={
            "p95_latency_s":doc.get("p95_latency_s"),
            "peak_working_set_gb":doc.get("peak_working_set_gb"),
            "peak_gpu_dedicated_mb":doc.get("gpu_memory",{}).get("peak_gpu_dedicated_mb"),
            "peak_gpu_shared_mb":doc.get("gpu_memory",{}).get("peak_gpu_shared_mb"),
            "gpu_memory":doc.get("gpu_memory",{}),
            "repeats":[
                {
                    "repeat":row["repeat"],
                    "p50_latency_s":row["latency"]["p50_s"],
                    "p95_latency_s":row["latency"]["p95_s"],
                    "p99_latency_s":row["latency"]["p99_s"],
                    "max_latency_s":row["latency"]["max_s"],
                    "load_time_s":row["load_time_s"],
                    "peak_working_set_gb":row["memory"]["peak_working_set_gb"],
                    "peak_pagefile_mb":row["memory"]["peak_pagefile_mb"],
                    "gpu_memory":row.get("gpu_memory"),
                } for row in doc.get("repeats",[])
            ],
            "completed_repeats":doc.get("completed_repeats",0),
            "errors":doc.get("errors",[]),
        }
    path=ROOT/"perf-gpu.json"
    path.write_text(json.dumps(combined,indent=2,allow_nan=False)+"\n",encoding="utf-8")
    print(str(path))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace")
    parser.add_argument("--model", choices=evalcore.ARMS)
    parser.add_argument("--route", choices=("onnxruntime", "genai"))
    parser.add_argument("--ep", choices=("cpu", "webgpu"), default="cpu")
    parser.add_argument("--out")
    parser.add_argument("--worker", action="store_true")
    parser.add_argument("--repeat-index", type=int)
    parser.add_argument("--combine", action="store_true")
    parser.add_argument("--combine-gpu", action="store_true")
    args = parser.parse_args()
    global ROOT
    ROOT = configure_workspace(args.workspace)
    try:
        if args.combine:
            combine()
            return 0
        if args.combine_gpu:
            combine_gpu()
            return 0
        if not args.model or not args.out:
            raise ValueError("--model, --route, and --out are required")
        route = args.route or ("onnxruntime" if args.model == "phi4mini-ort" else evalcore.DEFAULT_ROUTE[evalcore.ARM_MODEL.get(args.model,args.model)])
        output_dir = Path(args.out)
        if not output_dir.is_absolute():
            output_dir = ROOT / output_dir
        if args.worker:
            if args.repeat_index not in range(1, REPEATS + 1):
                raise ValueError("--repeat-index must be from 1 through 3")
            run_repeat(args.model, route, args.repeat_index, output_dir, args.ep)
            return 0
        if args.ep=="webgpu" and route!="onnxruntime":
            raise ValueError("WebGPU requires --route onnxruntime")
        return run_model(args.model, route, output_dir, args.ep)
    except (OSError, ValueError, RuntimeError, KeyError) as error:
        print(f"error: {type(error).__name__}: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
