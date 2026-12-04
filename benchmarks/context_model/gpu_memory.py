"""Sample AMD WebGPU memory counters through Windows PDH."""
from __future__ import annotations

import ctypes
import argparse
import json
import threading
import time
from pathlib import Path

from workspace import configure_workspace

LUID = "0x00000000_0x0001581D"
INTERVAL_SECONDS = 0.5
PDH_FMT_LARGE = 0x00000400
PDH_CSTATUS_VALID_DATA = 0
PDH_CSTATUS_NEW_DATA = 1


class _CounterValueUnion(ctypes.Union):
    _fields_ = [
        ("long_value", ctypes.c_long),
        ("double_value", ctypes.c_double),
        ("large_value", ctypes.c_longlong),
        ("ansi_string", ctypes.c_char_p),
        ("wide_string", ctypes.c_wchar_p),
    ]


class _CounterValue(ctypes.Structure):
    _fields_ = [("status", ctypes.c_ulong), ("value", _CounterValueUnion)]


class _PdhQuery:
    def __init__(self, paths):
        self.pdh = ctypes.WinDLL("pdh", use_last_error=True)
        self.query = ctypes.c_void_p()
        self.counters = {}
        self.pdh.PdhOpenQueryW.argtypes = [
            ctypes.c_wchar_p, ctypes.c_size_t, ctypes.POINTER(ctypes.c_void_p)
        ]
        self.pdh.PdhOpenQueryW.restype = ctypes.c_ulong
        self.pdh.PdhAddCounterW.argtypes = [
            ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_size_t,
            ctypes.POINTER(ctypes.c_void_p)
        ]
        self.pdh.PdhAddCounterW.restype = ctypes.c_ulong
        self.pdh.PdhCollectQueryData.argtypes = [ctypes.c_void_p]
        self.pdh.PdhCollectQueryData.restype = ctypes.c_ulong
        self.pdh.PdhGetFormattedCounterValue.argtypes = [
            ctypes.c_void_p, ctypes.c_ulong, ctypes.POINTER(ctypes.c_ulong),
            ctypes.POINTER(_CounterValue)
        ]
        self.pdh.PdhGetFormattedCounterValue.restype = ctypes.c_ulong
        self.pdh.PdhCloseQuery.argtypes = [ctypes.c_void_p]
        self.pdh.PdhCloseQuery.restype = ctypes.c_ulong
        self._check(self.pdh.PdhOpenQueryW(None, 0, ctypes.byref(self.query)), "PdhOpenQueryW")
        try:
            for name, path in paths.items():
                counter = ctypes.c_void_p()
                status = self.pdh.PdhAddCounterW(
                    self.query, path, 0, ctypes.byref(counter)
                )
                self._check(status, f"PdhAddCounterW({path})")
                self.counters[name] = counter
            self.initial_sample = self.collect()
        except Exception:
            self.close()
            raise

    @staticmethod
    def _check(status, operation):
        if status != 0:
            raise OSError(f"{operation} failed with PDH status 0x{status:08X}")

    def collect(self):
        self._check(self.pdh.PdhCollectQueryData(self.query), "PdhCollectQueryData")
        result = {}
        for name, counter in self.counters.items():
            kind = ctypes.c_ulong()
            value = _CounterValue()
            status = self.pdh.PdhGetFormattedCounterValue(
                counter, PDH_FMT_LARGE, ctypes.byref(kind), ctypes.byref(value)
            )
            if status != 0:
                continue
            if value.status not in (PDH_CSTATUS_VALID_DATA, PDH_CSTATUS_NEW_DATA):
                continue
            result[name] = int(value.value.large_value)
        return result

    def close(self):
        if self.query:
            self.pdh.PdhCloseQuery(self.query)
            self.query = ctypes.c_void_p()


class GpuMemorySampler:
    def __init__(self, interval_s=INTERVAL_SECONDS):
        self.pid = __import__("os").getpid()
        self.interval_s = interval_s
        self.adapter_rows = []
        self.process_rows = []
        self.errors = []
        self._stop = threading.Event()
        self._lock = threading.Lock()
        self._threads = []
        self._queries = []
        self.process_started = False

    @staticmethod
    def _adapter_paths():
        return {
            "adapter_dedicated": (
                rf"\GPU Adapter Memory(luid_{LUID}_phys_0)\Dedicated Usage"
            )
        }

    def start(self):
        self._start_sampler(self._adapter_paths(), self.adapter_rows)
        return self

    def begin_process(self):
        if self.process_started:
            return self
        self.process_started = True
        prefix = rf"\GPU Process Memory(pid_{self.pid}_luid_{LUID}_phys_0)"
        paths = {
            "process_dedicated": prefix + r"\Dedicated Usage",
            "process_shared": prefix + r"\Shared Usage",
            **self._adapter_paths(),
        }
        self._start_sampler(paths, self.process_rows)
        return self

    def _start_sampler(self, paths, target):
        ready = threading.Event()

        def poll():
            query = None
            try:
                query = _PdhQuery(paths)
                with self._lock:
                    self._queries.append(query)
                    if query.initial_sample:
                        target.append(query.initial_sample)
                ready.set()
                while not self._stop.is_set():
                    if self._stop.wait(self.interval_s):
                        break
                    sample = query.collect()
                    if sample:
                        with self._lock:
                            target.append(sample)
            except Exception as exc:
                with self._lock:
                    self.errors.append(f"{type(exc).__name__}: {exc}")
                ready.set()
            finally:
                if query is not None:
                    query.close()

        thread = threading.Thread(target=poll, daemon=True)
        thread.start()
        self._threads.append(thread)
        # Ensure the adapter baseline is sampled before model loading; for the
        # per-process query, ensure counters are opened before warm-up begins.
        ready.wait(timeout=10)

    def finish(self):
        self._stop.set()
        for thread in self._threads:
            thread.join(timeout=10)
        with self._lock:
            adapter_rows = list(self.adapter_rows)
            process_rows = list(self.process_rows)
            errors = list(self.errors)
        proc_dedicated = [
            row["process_dedicated"] for row in process_rows
            if "process_dedicated" in row
        ]
        proc_shared = [
            row["process_shared"] for row in process_rows
            if "process_shared" in row
        ]
        adapter_values = [
            row["adapter_dedicated"]
            for row in adapter_rows + process_rows
            if "adapter_dedicated" in row
        ]
        baseline = next(
            (row["adapter_dedicated"] for row in adapter_rows
             if "adapter_dedicated" in row),
            None,
        )
        if not proc_dedicated or not proc_shared or not adapter_values:
            return {
                "status": "unavailable",
                "reason": (
                    f"sampled {len(process_rows)} process and {len(adapter_rows)} "
                    f"adapter rows for PID={self.pid}, LUID={LUID}; found "
                    f"{len(proc_dedicated)} dedicated, {len(proc_shared)} shared, "
                    f"{len(adapter_values)} adapter values; errors={errors}"
                ),
                "samples": len(process_rows),
                "adapter_samples_before_load": len(adapter_rows),
                "method": "Windows PDH API via ctypes, 0.5-second polling",
            }
        return {
            "status": "measured",
            "peak_gpu_dedicated_mb": max(proc_dedicated) / 1048576,
            "peak_gpu_shared_mb": max(proc_shared) / 1048576,
            "samples": len(process_rows),
            "adapter_samples_before_load": len(adapter_rows),
            "method": "Windows PDH API via ctypes, 0.5-second polling; matched process PID and adapter LUID",
            "adapter_dedicated_before_load_mb": (
                baseline / 1048576 if baseline is not None else None
            ),
            "adapter_dedicated_peak_mb": max(adapter_values) / 1048576,
            "adapter_dedicated_after_load_mb": (
                process_rows[0]["adapter_dedicated"] / 1048576
                if process_rows and "adapter_dedicated" in process_rows[0]
                else None
            ),
        }


def main() -> int:
    """Run a short standalone sampler smoke check on Windows."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace")
    parser.add_argument("--duration", type=float, default=5.0)
    args = parser.parse_args()
    if args.duration <= 0:
        parser.error("--duration must be positive")
    workspace = configure_workspace(args.workspace)
    sampler = GpuMemorySampler().start().begin_process()
    try:
        time.sleep(args.duration)
    finally:
        result = sampler.finish()
    output = workspace / "runs" / "gpu-memory-sampler.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
