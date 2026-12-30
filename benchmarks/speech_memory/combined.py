"""Measure combined speech and context-judge memory on Windows."""

from __future__ import annotations

import argparse
import concurrent.futures
import hashlib
import importlib.metadata
import json
import math
import os
import platform
import random
import socket
import subprocess
import sys
import threading
import time
import wave
import winreg
from collections import Counter
from pathlib import Path
from typing import Any, cast

import numpy as np
import psutil  # type: ignore[import-untyped]

from muteinous.core.audio.resample import ANALYSIS_RATE
from muteinous.core.filtering.judgment import JudgeIdentity, JudgeRequest
from muteinous.core.filtering.matching import Match, Occurrence
from muteinous.core.speech.analysis import analyze_clip
from muteinous.infrastructure.inference.context_judge import ManagedJudgeProvider
from muteinous.infrastructure.inference.manifest import (
    PARAKEET_TDT_0_6B_V2_INT8,
    WAV2VEC2_BASE_960H_ONNX,
)
from muteinous.infrastructure.inference.models import ModelStore
from muteinous.infrastructure.inference.phi4_mini import (
    DECISION_THRESHOLD,
    Phi4MiniJudge,
    phi4_mini_adapter,
)
from muteinous.infrastructure.inference.phi4_mini import MANIFEST as JUDGE_MANIFEST
from muteinous.infrastructure.inference.pipeline import (
    build_speech_pipeline,
    plan_speech_analysis,
)
from muteinous.models.segment import SegmentKey

_FEW_SHOT = {"dev-deity-001", "dev-mild-001", "dev-slur-001", "dev-mild-002"}
_LINES = (
    "The lantern is ready, Captain. Meet me beside the old stone bridge.",
    "We found the silver key beneath the northern watchtower.",
    "Hold the eastern gate while the river rises.",
    "The map marks a quiet path through the cedar forest.",
    "Bring two warm meals to the travelers at sunrise.",
)


def _blocked(*_args: Any, **_kwargs: Any) -> None:
    raise RuntimeError("network access blocked during offline benchmark")


def _block_network() -> None:
    setattr(socket.socket, "connect", _blocked)
    setattr(socket.socket, "connect_ex", _blocked)
    setattr(socket, "create_connection", _blocked)


def _request(row: dict[str, Any]) -> JudgeRequest:
    start, end = row["span"]
    occurrence = Occurrence(
        SegmentKey("combined-benchmark", row["id"]),
        "text",
        start,
        end,
        row["id"],
        row["id"],
        Match(row["id"], row["id"], start, end, start, end, (), True, False),
    )
    return JudgeRequest(
        occurrence, row["text"], start, end, (row["category"],), None, None, None
    )


def _quantiles(values: list[float]) -> dict[str, float | None]:
    ordered = sorted(values)
    if not ordered:
        return {"p50": None, "p95": None, "max": None}
    return {
        "p50": ordered[math.ceil(0.5 * len(ordered)) - 1],
        "p95": ordered[math.ceil(0.95 * len(ordered)) - 1],
        "max": ordered[-1],
    }


def _write_voice(path: Path) -> None:
    script = (
        "Add-Type -AssemblyName System.Speech; "
        "$s=New-Object System.Speech.Synthesis.SpeechSynthesizer; "
        "$f=[System.Speech.AudioFormat.SpeechAudioFormatInfo]::new(16000, "
        "[System.Speech.AudioFormat.AudioBitsPerSample]::Sixteen, "
        "[System.Speech.AudioFormat.AudioChannel]::Mono); "
        "$s.SetOutputToWaveFile($env:I110_WAV, $f); "
        f"$s.Speak('{' '.join(_LINES)}'); $s.Dispose()"
    )
    environment = os.environ.copy()
    environment["I110_WAV"] = str(path)
    result = subprocess.run(
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script],
        env=environment,
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode or not path.is_file():
        raise RuntimeError(
            "Windows System.Speech voice generation failed or is unavailable"
        )
    with wave.open(str(path), "rb") as audio:
        if (
            audio.getframerate() != ANALYSIS_RATE
            or audio.getsampwidth() != 2
            or audio.getnchannels() != 1
        ):
            raise RuntimeError("System.Speech did not produce 16 kHz mono 16-bit audio")


def _read_voice(path: Path) -> np.ndarray:
    with wave.open(str(path), "rb") as audio:
        pcm = np.frombuffer(audio.readframes(audio.getnframes()), dtype="<i2")
    return pcm.astype(np.float32) / 32768.0


def _sentence_fill(text: str, length: int) -> str:
    value = (text + " ") * (length // (len(text) + 1) + 2)
    return value[:length]


def _judge_requests(
    quick: bool, seed: int
) -> tuple[list[JudgeRequest], list[JudgeRequest]]:
    corpus = (
        Path(__file__).resolve().parents[2]
        / "tests"
        / "fixtures"
        / "context_eval"
        / "corpus.jsonl"
    )
    rows = [
        json.loads(line)
        for line in corpus.read_text(encoding="utf-8").splitlines()
        if line
    ]
    rows = [row for row in rows if row["id"] not in _FEW_SHOT]
    random.Random(seed).shuffle(rows)
    typical = [_request(row) for row in rows[: 5 if quick else 100]]
    maximum = []
    for index in range(2 if quick else 20):
        left = _sentence_fill("The scout crosses the quiet valley.", 195)
        right = _sentence_fill("A distant bell rings beyond the hills.", 198)
        context = left + " target " + right
        context = context[:400].ljust(400, " ")
        start = context.index("target")
        row = {
            "id": f"maximum-{index}",
            "span": [start, start + 6],
            "text": context,
            "category": "profanity-mild",
        }
        maximum.append(
            JudgeRequest(
                _request(row).occurrence,
                context,
                start,
                start + 6,
                ("profanity-mild",),
                _sentence_fill("Earlier, the travelers follow the old road.", 200),
                _sentence_fill("At dusk, they reach a sheltered village.", 200),
                None,
            )
        )
    return typical, maximum


class _Child:
    def __init__(self, args: argparse.Namespace) -> None:
        self.args = args
        self.pipeline: Any = None
        self.judge: Any = None
        self.source: np.ndarray | None = None
        self.typical, self.maximum = _judge_requests(args.quick, args.seed)
        self.loop_stop = threading.Event()
        self.loop_thread: threading.Thread | None = None
        self.loop_latencies: list[float] = []
        self.loop_error: str | None = None

    def _load_speech(self) -> dict[str, Any]:
        start = time.perf_counter()
        store = ModelStore(self.args.speech_models_root)
        plan = plan_speech_analysis(store)
        self.pipeline = build_speech_pipeline(plan, store, threads=1)
        self.source = _read_voice(self.args.wav)
        return {
            "load_seconds": time.perf_counter() - start,
            "providers": self.pipeline.aligner.session.get_providers(),
        }

    def _load_judge(self) -> dict[str, Any]:
        store = ModelStore(self.args.judge_models_root)
        adapter = phi4_mini_adapter(0.5)
        verify_start = time.perf_counter()
        store.resolve_active(adapter.manifest)
        verify_seconds = time.perf_counter() - verify_start
        load_start = time.perf_counter()
        if self.args.judge_threads is None:
            self.judge = ManagedJudgeProvider(store, adapter).require_judge()
        else:
            from tokenizers import Tokenizer

            from muteinous.infrastructure.inference.runtime import load_onnxruntime

            resolved = store.resolve_active(adapter.manifest)
            tokenizer = Tokenizer.from_file(
                str(resolved.directory / "tokenizer.json")
            ).compile()
            ort = load_onnxruntime()
            options = ort.SessionOptions()
            options.intra_op_num_threads = self.args.judge_threads
            options.inter_op_num_threads = 1
            session = ort.InferenceSession(
                str(resolved.directory / "model.onnx"),
                sess_options=options,
                providers=["CPUExecutionProvider"],
            )
            identity = JudgeIdentity(
                JUDGE_MANIFEST.model_id,
                JUDGE_MANIFEST.revision,
                "censor-yes-no",
                "issue-93-v3-app-1",
                "yes-no-first-token-softmax",
                DECISION_THRESHOLD,
                0.5,
            )
            self.judge = Phi4MiniJudge(tokenizer, session, identity)
        return {
            "verify_seconds": verify_seconds,
            "load_seconds": time.perf_counter() - load_start,
            "providers": (
                self.judge.session.get_providers()
                if hasattr(self.judge, "session")
                else None
            ),
            "threads": self.args.judge_threads,
        }

    def _speech(self, quick: bool, mode: str) -> dict[str, Any]:
        assert self.pipeline is not None and self.source is not None
        source = self.source
        rng = random.Random(self.args.seed)
        lengths = (
            [2, 5, 8, 10]
            if quick
            else [
                1,
                2,
                3,
                5,
                8,
                10,
                12,
                15,
                18,
                20,
                4,
                7,
                9,
                11,
                14,
                16,
                19,
                6,
                13,
                17,
                30,
                45,
                60,
                1,
                5,
                10,
                20,
                30,
                2,
                8,
                15,
                45,
                60,
                3,
                12,
                18,
                30,
                60,
                6,
                45,
            ]
        )
        rng.shuffle(lengths)
        rounds = 1 if quick else 3
        stress_length = 20 if quick else 60
        outcomes: list[tuple[int, float, int, str]] = []
        counts: Counter[str] = Counter()
        guard = threading.Lock()

        def run_clip(length: int, barrier: threading.Barrier | None = None) -> None:
            count = length * ANALYSIS_RATE
            samples = np.resize(source, count).astype(np.float32, copy=False)
            if barrier is not None:
                barrier.wait()
            start = time.perf_counter()
            assessment, analysis = analyze_clip(
                SegmentKey("benchmark", f"{length}-{threading.get_ident()}"),
                samples,
                float(length),
                self.pipeline,
                lambda: False,
            )
            elapsed = time.perf_counter() - start
            words = 0 if analysis is None else len(analysis.words)
            with guard:
                outcomes.append((length, elapsed, words, assessment.kind.value))
                counts[assessment.kind.value] += 1
                counts["words"] += words

        def speech_all() -> None:
            with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
                list(pool.map(run_clip, lengths))
                for _ in range(rounds):
                    barrier = threading.Barrier(2)
                    futures = [
                        pool.submit(run_clip, stress_length, barrier) for _ in range(2)
                    ]
                    for future in futures:
                        future.result()

        start = time.perf_counter()
        judge_latencies: list[float] = []
        judge_calls = 0
        if mode == "concurrent-single":
            assert self.judge is not None
            with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
                speech_future = pool.submit(speech_all)
                while not speech_future.done():
                    request = self.typical[judge_calls % len(self.typical)]
                    tick = time.perf_counter()
                    self.judge.judge(request, lambda: False)
                    judge_latencies.append(time.perf_counter() - tick)
                    judge_calls += 1
                while judge_calls < 20:
                    request = self.typical[judge_calls % len(self.typical)]
                    tick = time.perf_counter()
                    self.judge.judge(request, lambda: False)
                    judge_latencies.append(time.perf_counter() - tick)
                    judge_calls += 1
                speech_future.result()
        else:
            speech_all()
        wall = time.perf_counter() - start
        by_length = {
            str(length): _quantiles(
                [elapsed for size, elapsed, _, _ in outcomes if size == length]
            )
            for length in sorted({row[0] for row in outcomes})
        }
        return {
            "clip_count": len(outcomes),
            "latency_seconds_by_length": by_length,
            "audio_seconds": sum(row[0] for row in outcomes),
            "wall_seconds": wall,
            "throughput_audio_seconds_per_wall_second": sum(row[0] for row in outcomes)
            / wall,
            "assessment_counts": dict(counts - Counter({"words": counts["words"]})),
            "recognized_words": counts["words"],
            "judge": {
                "calls": judge_calls,
                "latency_seconds": _quantiles(judge_latencies),
            },
        }

    def _judge(self) -> dict[str, Any]:
        assert self.judge is not None
        output = {}
        for label, requests in (
            ("typical", self.typical),
            ("max_length", self.maximum),
        ):
            latencies = []
            for request in requests:
                start = time.perf_counter()
                self.judge.judge(request, lambda: False)
                latencies.append(time.perf_counter() - start)
            output[label] = {**_quantiles(latencies), "calls": len(latencies)}
        return output

    def _start_loop(self) -> None:
        self.loop_stop.clear()
        self.loop_latencies.clear()
        self.loop_error = None

        def loop() -> None:
            while not self.loop_stop.is_set():
                try:
                    assert self.judge is not None
                    start = time.perf_counter()
                    self.judge.judge(
                        self.typical[len(self.loop_latencies) % len(self.typical)],
                        lambda: False,
                    )
                    self.loop_latencies.append(time.perf_counter() - start)
                except Exception as error:
                    self.loop_error = type(error).__name__
                    return

        self.loop_thread = threading.Thread(target=loop, daemon=True)
        self.loop_thread.start()

    def command(self, value: dict[str, Any]) -> Any:
        command = value["command"]
        if command == "load_speech":
            return self._load_speech()
        if command == "load_judge":
            return self._load_judge()
        if command == "speech":
            return self._speech(self.args.quick, "speech")
        if command == "judge":
            return self._judge()
        if command == "concurrent":
            return self._speech(self.args.quick, "concurrent-single")
        if command == "judge_loop":
            self._start_loop()
            return {"started": True}
        if command == "stop":
            self.loop_stop.set()
            if self.loop_thread is not None:
                self.loop_thread.join()
            minimum = 2 if self.args.quick else 20
            while len(self.loop_latencies) < minimum:
                assert self.judge is not None
                request = self.typical[len(self.loop_latencies) % len(self.typical)]
                start = time.perf_counter()
                self.judge.judge(request, lambda: False)
                self.loop_latencies.append(time.perf_counter() - start)
            return {
                "calls": len(self.loop_latencies),
                "latency_seconds": _quantiles(self.loop_latencies),
                "loop_error": self.loop_error,
            }
        if command == "release_speech":
            self.pipeline = None
            self.source = None
            import gc

            gc.collect()
            return {"released": True}
        if command == "release_judge":
            self.judge = None
            import gc

            gc.collect()
            return {"released": True}
        if command == "exit":
            return {"exit": True}
        raise ValueError("unknown child command")


def _child(args: argparse.Namespace) -> None:
    if args.affinity is not None:
        psutil.Process().cpu_affinity(list(range(args.affinity)))
    _block_network()
    worker = _Child(args)
    print("@@" + json.dumps({"pid": os.getpid()}), flush=True)
    for line in sys.stdin:
        try:
            result = worker.command(json.loads(line))
            print("@@" + json.dumps(result, allow_nan=False), flush=True)
            if isinstance(result, dict) and result.get("exit"):
                return
        except Exception as error:
            print(
                "@@"
                + json.dumps(
                    {"error": type(error).__name__, "message": str(error)[:200]}
                ),
                flush=True,
            )


class _Parent:
    def __init__(self, args: argparse.Namespace, out: Path, wav: Path) -> None:
        self.args = args
        self.out = out
        self.wav = wav
        self.children: dict[str, dict[str, Any]] = {}
        self.phase_data: dict[str, Any] = {}

    def _start(self, role: str) -> dict[str, Any]:
        command = [
            sys.executable,
            str(Path(__file__).resolve()),
            "child",
            "--role",
            role,
            "--speech-models-root",
            str(self.args.speech_models_root),
            "--judge-models-root",
            str(self.args.judge_models_root),
            "--wav",
            str(self.wav),
            "--seed",
            str(self.args.seed),
        ]
        if self.args.affinity is not None:
            command.extend(["--affinity", str(self.args.affinity)])
        if self.args.judge_threads is not None:
            command.extend(["--judge-threads", str(self.args.judge_threads)])
        if self.args.quick:
            command.append("--quick")
        process = subprocess.Popen(
            command,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            text=True,
            bufsize=1,
        )
        assert process.stdout is not None
        while True:
            line = process.stdout.readline()
            if not line:
                raise RuntimeError(f"{role} child exited before reporting its PID")
            if line.startswith("@@"):
                data = json.loads(line[2:])
                if "pid" in data:
                    break
        entry = {"process": process, "pid": int(data["pid"])}
        self.children[role] = entry
        return entry

    @staticmethod
    def _send(entry: dict[str, Any], command: str) -> dict[str, Any]:
        process = entry["process"]
        assert process.stdin is not None and process.stdout is not None
        process.stdin.write(json.dumps({"command": command}) + "\n")
        process.stdin.flush()
        while True:
            line = process.stdout.readline()
            if not line:
                raise RuntimeError("benchmark child exited during command")
            if line.startswith("@@"):
                result = json.loads(line[2:])
                if "error" in result:
                    raise RuntimeError(
                        f"child command failed: {result['error']}: {result['message']}"
                    )
                return cast(dict[str, Any], result)

    def _live(self) -> dict[str, psutil.Process]:
        output = {}
        for role, entry in self.children.items():
            process = entry["process"]
            if process.poll() is None:
                try:
                    output[role] = psutil.Process(entry["pid"])
                except psutil.NoSuchProcess:
                    pass
        return output

    def _phase(self, name: str, action: Any) -> Any:
        live = self._live()
        start = time.perf_counter()
        wall0 = time.time()
        cpu0 = {key: proc.cpu_times() for key, proc in live.items()}
        psutil.cpu_percent(interval=None)
        peak = {key: {"wset": 0, "private": 0} for key in live}
        peak_sum = {"wset": 0, "private": 0}
        available = [psutil.virtual_memory().available]
        done = threading.Event()

        def take_sample() -> None:
            total = {"wset": 0, "private": 0}
            for key, proc in self._live().items():
                try:
                    info = proc.memory_info()
                    wset = int(getattr(info, "wset", info.rss))
                    private = int(getattr(info, "private", info.vms))
                    peak[key]["wset"] = max(peak[key]["wset"], wset)
                    peak[key]["private"] = max(peak[key]["private"], private)
                    total["wset"] += wset
                    total["private"] += private
                except psutil.NoSuchProcess:
                    continue
            peak_sum["wset"] = max(peak_sum["wset"], total["wset"])
            peak_sum["private"] = max(peak_sum["private"], total["private"])
            available.append(psutil.virtual_memory().available)

        def sample() -> None:
            while not done.wait(0.05):
                take_sample()

        take_sample()
        sampler = threading.Thread(target=sample, daemon=True)
        sampler.start()
        result = action()
        done.set()
        sampler.join()
        wall = time.perf_counter() - start
        system1 = psutil.cpu_percent(interval=None)
        steady = {}
        cpu_seconds = {}
        for key, proc in self._live().items():
            try:
                info = proc.memory_info()
                full = proc.memory_full_info()
                steady[key] = {
                    "working_set_bytes": int(getattr(info, "wset", info.rss)),
                    "private_bytes": int(getattr(info, "private", info.vms)),
                    "uss_bytes": int(getattr(full, "uss", 0)),
                }
                before, after = cpu0[key], proc.cpu_times()
                cpu_seconds[key] = (
                    after.user + after.system - before.user - before.system
                )
            except psutil.NoSuchProcess, KeyError:
                continue
        logical = psutil.cpu_count(logical=True) or 1
        peaks = {key: values for key, values in peak.items()}
        self.phase_data[name] = {
            "wall_seconds": wall,
            "children": {
                key: {
                    "peak_working_set_bytes": peaks.get(key, {}).get("wset", 0),
                    "peak_private_bytes": peaks.get(key, {}).get("private", 0),
                    "steady": value,
                }
                for key, value in steady.items()
            },
            "peak_simultaneous_sum_working_set_bytes": peak_sum["wset"],
            "peak_simultaneous_sum_private_bytes": peak_sum["private"],
            "steady_sum": {
                field: sum(item[field] for item in steady.values())
                for field in ("working_set_bytes", "private_bytes", "uss_bytes")
            },
            "minimum_system_available_bytes": min(available),
            "steady_system_available_bytes": psutil.virtual_memory().available,
            "average_system_cpu_percent": system1,
            "process_cpu_seconds": cpu_seconds,
            "average_process_cpu_percent": sum(cpu_seconds.values())
            / max(wall, 1e-9)
            / logical
            * 100,
            "other_cpu_percent_estimate": system1
            - sum(cpu_seconds.values()) / max(wall, 1e-9) / logical * 100,
            "result": result,
            "started_unix_seconds": wall0,
        }
        return result

    def _exit(self, role: str) -> dict[str, Any]:
        entry = self.children[role]
        proc = psutil.Process(entry["pid"])
        try:
            info = proc.memory_info()
            peaks = {
                "peak_working_set_bytes": int(getattr(info, "peak_wset", 0)),
                "peak_pagefile_bytes": int(getattr(info, "peak_pagefile", 0)),
                "steady": {
                    "working_set_bytes": int(getattr(info, "wset", info.rss)),
                    "private_bytes": int(getattr(info, "private", info.vms)),
                    "uss_bytes": int(getattr(proc.memory_full_info(), "uss", 0)),
                },
            }
        except psutil.NoSuchProcess:
            peaks = {
                "peak_working_set_bytes": 0,
                "peak_pagefile_bytes": 0,
                "steady": {},
            }
        self._send(entry, "exit")
        entry["process"].wait()
        return peaks

    def run(self) -> dict[str, Any]:
        if self.args.mode == "sequential":
            child = self._start("single")
            self._phase("p0_baseline", lambda: {"imports_done": True})
            self._phase("p1_speech_loaded", lambda: self._send(child, "load_speech"))
            self._phase("p2_speech_alone", lambda: self._send(child, "speech"))
            self._phase(
                "p3_speech_released", lambda: self._send(child, "release_speech")
            )
            judge_load = self._phase(
                "p4_judge_loaded", lambda: self._send(child, "load_judge")
            )
            judge_idle = self._phase("p5_judge", lambda: self._send(child, "judge"))

            def release_judge() -> dict[str, Any]:
                self._send(child, "release_judge")
                return self._exit("single")

            peaks = self._phase("p6_all_released", release_judge)
            self.phase_data["p6_all_released"]["os_lifetime_peaks"] = peaks
            return {
                "configuration": {
                    "mode": self.args.mode,
                    "quick": self.args.quick,
                    "seed": self.args.seed,
                    "affinity": self.args.affinity,
                    "judge_threads": self.args.judge_threads,
                    "speech_workers": 2,
                    "speech_threads": 1,
                    "max_audio_in_flight_seconds": 120,
                },
                "phases": self.phase_data,
                "judge_load": judge_load,
                "judge_idle": judge_idle,
            }

        single = self.args.mode == "single"
        speech_entry = self._start("single" if single else "speech")
        judge_entry = speech_entry if single else self._start("judge")
        self._phase("p0_baseline", lambda: {"imports_done": True})
        self._phase("p1_speech_loaded", lambda: self._send(speech_entry, "load_speech"))
        quick = self.args.quick
        self._phase("p2_speech_alone", lambda: self._send(speech_entry, "speech"))
        judge_load = self._phase(
            "p3_judge_loaded", lambda: self._send(judge_entry, "load_judge")
        )
        judge_idle = self._phase(
            "p4_judge_speech_idle", lambda: self._send(judge_entry, "judge")
        )
        if single:
            concurrent = self._phase(
                "p5_concurrent", lambda: self._send(speech_entry, "concurrent")
            )
        else:
            self._send(judge_entry, "judge_loop")

            def separate_concurrent() -> dict[str, Any]:
                speech_result = self._send(speech_entry, "speech")
                loop_result = self._send(judge_entry, "stop")
                return {"speech": speech_result, "judge": loop_result}

            concurrent = self._phase("p5_concurrent", separate_concurrent)
        speech_idle = self._phase(
            "p6_speech_judge_idle", lambda: self._send(speech_entry, "speech")
        )

        def idle() -> dict[str, bool]:
            time.sleep(0.2)
            __import__("gc").collect()
            return {"collected": True}

        self._phase("p7_idle", idle)
        if single:
            self._phase(
                "p8_speech_released", lambda: self._send(speech_entry, "release_speech")
            )

            def release_all() -> dict[str, Any]:
                self._send(judge_entry, "release_judge")
                return self._exit("single")

            peaks = self._phase("p9_all_released", release_all)
            self.phase_data["p9_all_released"]["os_lifetime_peaks"] = peaks
        else:
            speech_peaks = self._phase(
                "p8_speech_released", lambda: self._exit("speech")
            )
            judge_peaks = self._phase("p9_all_released", lambda: self._exit("judge"))
            self.phase_data["p8_speech_released"]["os_lifetime_peaks"] = speech_peaks
            self.phase_data["p8_speech_released"]["children"]["speech"] = {
                "peak_working_set_bytes": speech_peaks["peak_working_set_bytes"],
                "peak_private_bytes": speech_peaks["peak_pagefile_bytes"],
                "steady": speech_peaks["steady"],
            }
            self.phase_data["p9_all_released"]["os_lifetime_peaks"] = judge_peaks
        return {
            "configuration": {
                "mode": self.args.mode,
                "quick": quick,
                "seed": self.args.seed,
                "affinity": self.args.affinity,
                "judge_threads": self.args.judge_threads,
                "speech_workers": 2,
                "speech_threads": 1,
                "max_audio_in_flight_seconds": 120,
            },
            "phases": self.phase_data,
            "judge_load": judge_load,
            "judge_idle": judge_idle,
            "concurrent": concurrent,
            "speech_judge_idle": speech_idle,
        }


def _hash_file(path: Path) -> str:
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def _metadata(args: argparse.Namespace) -> dict[str, Any]:
    packages: dict[str, str | None] = {}
    for package in (
        "onnxruntime",
        "sherpa-onnx",
        "sherpa-onnx-core",
        "tokenizers",
        "numpy",
        "psutil",
    ):
        try:
            packages[package] = importlib.metadata.version(package)
        except importlib.metadata.PackageNotFoundError:
            packages[package] = None
    model_hashes = {}
    for label, root, manifests in (
        (
            "speech",
            args.speech_models_root,
            (PARAKEET_TDT_0_6B_V2_INT8, WAV2VEC2_BASE_960H_ONNX),
        ),
        ("judge", args.judge_models_root, (JUDGE_MANIFEST,)),
    ):
        models = {}
        for manifest in manifests:
            folder = root / "models" / manifest.model_id / manifest.revision
            models[manifest.model_id] = {
                "revision": manifest.revision,
                "files": {
                    entry.local_filename: _hash_file(folder / entry.local_filename)
                    for entry in manifest.files
                },
            }
        model_hashes[label] = models
    native = {}
    for package in ("onnxruntime", "sherpa_onnx"):
        module = __import__(package)
        assert module.__file__ is not None
        package_dir = Path(module.__file__).parent
        native[package] = {
            str(path.relative_to(package_dir)): _hash_file(path)
            for path in sorted(
                (*package_dir.rglob("*.dll"), *package_dir.rglob("*.pyd"))
            )
        }
    try:
        with winreg.OpenKey(
            winreg.HKEY_LOCAL_MACHINE,
            r"HARDWARE\DESCRIPTION\System\CentralProcessor\0",
        ) as key:
            cpu_name = winreg.QueryValueEx(key, "ProcessorNameString")[0].strip()
    except OSError:
        cpu_name = platform.processor()
    return {
        "python": platform.python_version(),
        "windows_version": platform.version(),
        "cpu_name": cpu_name,
        "physical_cpu_count": psutil.cpu_count(logical=False),
        "logical_cpu_count": psutil.cpu_count(logical=True),
        "total_ram_bytes": psutil.virtual_memory().total,
        "packages": packages,
        "models": model_hashes,
        "native_binary_sha256": native,
        "git_commit": subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=Path(__file__).resolve().parents[2],
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip(),
    }


def _run(args: argparse.Namespace) -> None:
    if sys.platform != "win32":
        raise RuntimeError("combined.py is Windows-only")
    if args.affinity is not None and args.affinity < 1:
        raise ValueError("--affinity must be positive")
    if args.judge_threads is not None and args.judge_threads < 1:
        raise ValueError("--judge-threads must be positive")
    out = args.out.resolve()
    repo = Path(__file__).resolve().parents[2]
    try:
        out.relative_to(repo)
    except ValueError:
        pass
    else:
        raise ValueError("--out must resolve outside the repository")
    out.mkdir(parents=True, exist_ok=True)
    wav = out / "speech-input.wav"
    _write_voice(wav)
    parent = _Parent(args, out, wav)
    summary = parent.run()
    wav.unlink(missing_ok=True)
    summary["system"] = _metadata(args)
    released_phase = (
        "p6_all_released" if args.mode == "sequential" else "p9_all_released"
    )
    summary["phases"][released_phase]["steady_system_available_bytes"] = (
        psutil.virtual_memory().available
    )
    (out / "summary.json").write_text(
        json.dumps(summary, indent=2, ensure_ascii=False, allow_nan=False) + "\n",
        encoding="utf-8",
    )
    print(json.dumps(summary, indent=2, ensure_ascii=False, allow_nan=False))


def main() -> None:
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(dest="command", required=True)
    run = commands.add_parser("run")
    run.add_argument(
        "--mode", choices=("single", "separate", "sequential"), required=True
    )
    run.add_argument("--speech-models-root", type=Path, required=True)
    run.add_argument("--judge-models-root", type=Path, required=True)
    run.add_argument("--out", type=Path, required=True)
    run.add_argument("--affinity", type=int)
    run.add_argument("--judge-threads", type=int)
    run.add_argument("--quick", action="store_true")
    run.add_argument("--seed", type=int, default=1)
    run.set_defaults(func=_run)
    child = commands.add_parser("child", help=argparse.SUPPRESS)
    child.add_argument("--role", choices=("single", "speech", "judge"), required=True)
    child.add_argument("--speech-models-root", type=Path, required=True)
    child.add_argument("--judge-models-root", type=Path, required=True)
    child.add_argument("--wav", type=Path, required=True)
    child.add_argument("--affinity", type=int)
    child.add_argument("--judge-threads", type=int)
    child.add_argument("--quick", action="store_true")
    child.add_argument("--seed", type=int, default=1)
    child.set_defaults(func=_child)
    args = parser.parse_args()
    try:
        args.func(args)
    except Exception as error:
        print(f"{type(error).__name__}: {str(error)[:240]}", file=sys.stderr)
        raise SystemExit(2) from error


if __name__ == "__main__":
    main()
