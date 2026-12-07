"""End-to-end, local CPU speech qualification for the pinned W4 models.

WER uses case-folded alphanumeric tokens; punctuation is discarded and numeric
strings are compared as written (the SAPI-generated reference is never expanded).
"""

from __future__ import annotations

import argparse
import ctypes
import json
import os
import re
import struct
import sys
import time
import wave
from collections.abc import Sequence
from pathlib import Path
from statistics import median
from typing import Any, cast

import numpy as np
from numpy.typing import NDArray

from muteinous.core.audio.pcm import BLOCK_FRAMES, PCMFormat
from muteinous.core.audio.resample import prepare_analysis_audio
from muteinous.core.scan import ScanResult
from muteinous.core.speech.analysis import SpeechAssessmentKind
from muteinous.core.speech.results import SpeechScanResult, speech_coverage
from muteinous.core.speech.stages import Recognition
from muteinous.infrastructure.inference.devices import Automatic
from muteinous.infrastructure.inference.execution import run_process
from muteinous.infrastructure.inference.manifest import (
    PARAKEET_TDT_0_6B_V2_INT8,
    WAV2VEC2_BASE_960H_ONNX,
    ModelManifest,
)
from muteinous.infrastructure.inference.models import (
    ActivationApproval,
    DownloadApproval,
    ModelStore,
)
from muteinous.infrastructure.inference.pipeline import (
    CPU_ENGINE,
    build_speech_pipeline,
    plan_speech_analysis,
)
from muteinous.infrastructure.jobs.queue import JobQueue, JobState
from muteinous.infrastructure.persistence.performance_settings import (
    PerformanceSettings,
    recommend_settings,
    resolve_workers,
)
from muteinous.infrastructure.platform.hardware import detect_hardware
from muteinous.infrastructure.sources.scheduled import validate_source_plan
from muteinous.infrastructure.storage.scan_persistence import ProvisionalNamespace
from muteinous.models.speech import SpeechAnalysisResult, WordTiming
from muteinous.plugins.video_games.scanning.job import (
    submit_scan,
    validate_scan_plan,
)
from muteinous.plugins.video_games.scanning.speech import (
    submit_speech_analysis,
    validate_speech_plan,
)

RATE = 16000
NATIVE_RATES = (22050, 44100)
SHORT = (
    "The quick brown fox jumps over the lazy dog.",
    "Please don't forget the well-known story about Ada Lovelace.",
    "Mira bought 1,250 blue notebooks for 42 students.",
    "At sunrise, the quiet harbor welcomed a small sailing boat.",
    "Could you bring the red folder to the library tomorrow?",
    'Dr. Chen said, "A careful test is worth a thousand guesses."',
)
MEDIUM = (
    "This is a longer passage for measuring ordinary recognition and alignment. "
    "The speaker walks through a familiar town, notices a bright market, and "
    "describes the sounds of people talking beside a fountain. Every sentence "
    "has clear punctuation, while names, numbers, and contractions remain part "
    "of the reference. The purpose is to exercise a continuous recording rather "
    "than a collection of isolated words.",
    "On Tuesday morning, Jordan visited the old railway station with a notebook. "
    "A conductor explained that the next train would leave at half past nine. "
    "They discussed a well-known bridge, a quiet river, and the 42-mile route. "
    "Jordan wrote down each detail, then thanked the conductor before boarding. "
    "The journey was calm, and the windows showed green fields in the distance.",
)
LONG_SENTENCE = (
    "Local speech recognition can be measured with a repeatable recording. "
    "The words in this sentence are clear, and the timing reference follows "
    "the synthesizer's reported word positions. "
)
TOO_LONG_SENTENCE = (
    "This deliberately extended recording checks the qualified duration limit. "
)


def _arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--models-root", required=True, type=Path)
    parser.add_argument("--work", required=True, type=Path)
    parser.add_argument("--approve-download", action="store_true")
    parser.add_argument("--threads", type=int, default=4)
    args = parser.parse_args()
    if args.threads <= 0:
        parser.error("--threads must be positive")
    return args


def _write_sapi_script(work: Path, corpus_file: Path) -> Path:
    script = work / "synthesize.ps1"
    script.write_text(
        r"""
param([string]$Corpus, [string]$Output)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Speech
$clips = Get-Content -Raw -Encoding UTF8 $Corpus | ConvertFrom-Json
$synth = New-Object System.Speech.Synthesis.SpeechSynthesizer
$synth.SetOutputToNull()
$synth.Rate = 0
$synth.Volume = 100
foreach ($clip in $clips) {
    $words = [System.Collections.Generic.List[object]]::new()
    $handler = [System.EventHandler[System.Speech.Synthesis.SpeakProgressEventArgs]]{
        param($sender, $event)
        $words.Add(@{ text = $event.Text; start_seconds = $event.AudioPosition.TotalSeconds })
    }
    $synth.add_SpeakProgress($handler)
    $synth.SetOutputToWaveFile((Join-Path $Output ($clip.id + '.wav')),
        [System.Speech.AudioFormat.SpeechAudioFormatInfo]::new(
            16000, [System.Speech.AudioFormat.AudioBitsPerSample]::Sixteen,
            [System.Speech.AudioFormat.AudioChannel]::Mono))
    $synth.Speak($clip.text)
    $synth.SetOutputToNull()
    $synth.remove_SpeakProgress($handler)
    [IO.File]::WriteAllText((Join-Path $Output ($clip.id + '.json')),
        (ConvertTo-Json -InputObject @($words) -Depth 4),
        [Text.UTF8Encoding]::new($false))
}
$synth.Dispose()
""".strip(),
        encoding="utf-8",
    )
    corpus_file.write_text(
        json.dumps(
            [{"id": f"short-{i + 1:02}", "text": text} for i, text in enumerate(SHORT)]
            + [{"id": f"medium-{i + 1}", "text": text} for i, text in enumerate(MEDIUM)]
            + [
                {"id": "long-window", "text": LONG_SENTENCE * 8},
                {"id": "over-limit", "text": TOO_LONG_SENTENCE * 70},
            ]
        ),
        encoding="utf-8",
    )
    return script


def _synthesize(work: Path) -> tuple[dict[str, dict[str, Any]], list[dict[str, Any]]]:
    clips_dir = work / "audio"
    clips_dir.mkdir(parents=True, exist_ok=True)
    corpus_file = work / "corpus.json"
    script = _write_sapi_script(work, corpus_file)
    outcome = run_process(
        [
            "powershell.exe",
            "-NoProfile",
            "-NonInteractive",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(script),
            "-Corpus",
            str(corpus_file),
            "-Output",
            str(clips_dir),
        ],
        cwd=work,
        timeout=1200,
    )
    if outcome.launch_error or outcome.exit_code != 0:
        raise RuntimeError(
            "BLOCKED: Windows SAPI synthesis unavailable: "
            f"{outcome.launch_error or outcome.stderr.decode(errors='replace')}"
        )
    references: dict[str, dict[str, Any]] = {}
    clips: list[dict[str, Any]] = []
    for wav_path in sorted(clips_dir.glob("*.wav")):
        with wave.open(str(wav_path), "rb") as source:
            if (
                source.getframerate() != RATE
                or source.getnchannels() != 1
                or source.getsampwidth() != 2
            ):
                raise RuntimeError(f"SAPI produced unexpected WAV format: {wav_path}")
            raw = source.readframes(source.getnframes())
        audio = np.frombuffer(raw, dtype="<i2").copy()
        timing_value = json.loads(wav_path.with_suffix(".json").read_text("utf-8-sig"))
        words = cast(list[dict[str, Any]], timing_value)
        text = json.loads(corpus_file.read_text(encoding="utf-8"))
        clip_text = next(item["text"] for item in text if item["id"] == wav_path.stem)
        references[wav_path.stem] = {
            "text": clip_text,
            "words": words,
        }
        clips.append(
            {
                "id": wav_path.stem,
                "samples": audio,
                "reference": references[wav_path.stem],
                "native_rate": NATIVE_RATES[len(clips) % len(NATIVE_RATES)],
            }
        )
    silence = np.zeros(RATE * 3, dtype=np.int16)
    noise = np.random.default_rng(54).normal(0, 1800, RATE * 4)
    noise = np.clip(noise, -32768, 32767).astype(np.int16)
    for name, audio in (("silence", silence), ("white-noise", noise)):
        references[name] = {"text": "", "words": []}
        clips.append(
            {
                "id": name,
                "samples": audio,
                "reference": references[name],
                "native_rate": NATIVE_RATES[len(clips) % len(NATIVE_RATES)],
            }
        )
    if len(clips) != 12:
        raise RuntimeError(f"Expected 12 clips, generated {len(clips)}")
    long_duration = (
        len(
            cast(
                NDArray[np.int16],
                next(clip["samples"] for clip in clips if clip["id"] == "long-window"),
            )
        )
        / RATE
    )
    if not 60 <= long_duration <= 100:
        raise RuntimeError(
            f"Long-window clip must be 60–100 seconds, got {long_duration:.1f}"
        )
    return references, clips


def _resample_linear(mono: NDArray[np.int16], native_rate: int) -> NDArray[np.int16]:
    if native_rate == RATE:
        return mono
    output_frames = round(len(mono) * native_rate / RATE)
    source_times = np.arange(len(mono), dtype=np.float64) / RATE
    target_times = np.arange(output_frames, dtype=np.float64) / native_rate
    converted = np.interp(target_times, source_times, mono.astype(np.float64))
    return np.clip(np.rint(converted), -32768, 32767).astype(np.int16)


def _write_ast(path: Path, mono: NDArray[np.int16], native_rate: int) -> None:
    mono = _resample_linear(mono, native_rate)
    frames = len(mono)
    if not frames or frames > 0xFFFFFFFF // 4:
        raise ValueError("Unsupported synthetic AST length")
    plane = mono.astype(">i2", copy=False).tobytes()
    block = b"BLCK" + struct.pack(">I", frames * 2) + bytes(24) + plane + plane
    header = struct.pack(
        ">4sI4H5I",
        b"STRM",
        len(block),
        1,
        16,
        2,
        0,
        native_rate,
        frames,
        0,
        frames,
        frames * 2,
    )
    path.write_bytes(header + bytes(4) + b"\x7f" + bytes(23) + block)


def _timing_reference_gate(
    mono: NDArray[np.int16], words: Sequence[dict[str, Any]]
) -> dict[str, Any]:
    if not words:
        return {"status": "not-applicable", "reason": "no reference words"}
    window_frames = round(RATE * 0.020)
    rms = np.array(
        [
            np.sqrt(
                np.mean(mono[start : start + window_frames].astype(np.float64) ** 2)
            )
            for start in range(0, len(mono), window_frames)
        ]
    )
    peak = float(rms.max(initial=0.0))
    threshold = max(200.0, peak * 0.05)
    active = rms >= threshold
    active_indices = np.flatnonzero(active)
    regions: list[list[float]] = []
    for raw_index in active_indices:
        index = int(raw_index)
        start = index * window_frames / RATE
        end = int(min((index + 1) * window_frames, len(mono))) / RATE
        if regions and start - regions[-1][1] <= 0.100:
            regions[-1][1] = end
        else:
            regions.append([start, end])
    starts = [float(word["start_seconds"]) for word in words]
    reason: str | None = None
    if not regions:
        reason = "no active audio region"
    elif any(
        not any(
            start >= begin - 0.100 and start <= end + 0.100 for begin, end in regions
        )
        for start in starts
    ):
        reason = "one or more reference word starts are outside active audio"
    elif starts[-1] >= regions[-1][1]:
        reason = "last reference word start does not precede final active region end"
    return {
        "status": "trusted" if reason is None else "untrusted",
        "reason": reason,
        "rms_window_ms": 20,
        "activity_threshold_rms": threshold,
        "active_regions_seconds": regions,
    }


def _prepare_audio(mono: NDArray[np.int16]) -> NDArray[np.float32]:
    stereo = np.repeat(mono[:, None], 2, axis=1).astype("<i2")
    blocks = [
        stereo[offset : offset + BLOCK_FRAMES].tobytes()
        for offset in range(0, len(mono), BLOCK_FRAMES)
    ]
    return prepare_analysis_audio(PCMFormat(RATE, 2, "s16", len(mono), 3), blocks)


def _tokens(text: str) -> list[str]:
    return re.findall(r"[^\W_]+(?:['’][^\W_]+)?", text.casefold(), flags=re.UNICODE)


def _wer(reference: Sequence[str], hypothesis: Sequence[str]) -> float:
    previous = list(range(len(hypothesis) + 1))
    for i, expected in enumerate(reference, 1):
        current = [i]
        for j, actual in enumerate(hypothesis, 1):
            current.append(
                min(
                    current[-1] + 1,
                    previous[j] + 1,
                    previous[j - 1] + (expected != actual),
                )
            )
        previous = current
    return previous[-1] / max(1, len(reference))


def _alignment_errors(
    reference: Sequence[dict[str, Any]], aligned: Sequence[WordTiming]
) -> tuple[list[float], int, int]:
    expected = [(str(item["text"]), float(item["start_seconds"])) for item in reference]
    actual = [(word.text, word.start) for word in aligned]
    i = j = 0
    errors: list[float] = []
    while i < len(expected) and j < len(actual):
        if _tokens(expected[i][0]) == _tokens(actual[j][0]):
            actual_start = actual[j][1]
            if _tokens(actual[j][0]) and actual_start is not None:
                errors.append(abs(expected[i][1] - actual_start) * 1000)
            i += 1
            j += 1
        elif _tokens(expected[i][0]) in [
            _tokens(actual[k][0]) for k in range(j + 1, min(len(actual), j + 4))
        ]:
            j += 1
        else:
            i += 1
    aligned_count = sum(
        word.start is not None and word.end is not None for word in aligned
    )
    return errors, aligned_count, len(aligned) - aligned_count


def _memory_and_dlls() -> tuple[int | None, list[str]]:
    if os.name != "nt":
        return None, []
    from ctypes import wintypes

    class PROCESS_MEMORY_COUNTERS(ctypes.Structure):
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
        ctypes.POINTER(PROCESS_MEMORY_COUNTERS),
        wintypes.DWORD,
    ]
    psapi.GetProcessMemoryInfo.restype = wintypes.BOOL
    psapi.EnumProcessModules.argtypes = [
        wintypes.HANDLE,
        ctypes.POINTER(wintypes.HMODULE),
        wintypes.DWORD,
        ctypes.POINTER(wintypes.DWORD),
    ]
    psapi.EnumProcessModules.restype = wintypes.BOOL
    psapi.GetModuleFileNameExW.argtypes = [
        wintypes.HANDLE,
        wintypes.HMODULE,
        wintypes.LPWSTR,
        wintypes.DWORD,
    ]
    psapi.GetModuleFileNameExW.restype = wintypes.DWORD
    counters = PROCESS_MEMORY_COUNTERS()
    counters.cb = ctypes.sizeof(counters)
    peak: int | None = None
    if psapi.GetProcessMemoryInfo(
        kernel.GetCurrentProcess(), ctypes.byref(counters), counters.cb
    ):
        peak = int(counters.PeakWorkingSetSize)
    modules = (wintypes.HMODULE * 4096)()
    needed = wintypes.DWORD()
    dlls: list[str] = []
    if psapi.EnumProcessModules(
        kernel.GetCurrentProcess(),
        modules,
        ctypes.sizeof(modules),
        ctypes.byref(needed),
    ):
        for module in modules[: needed.value // ctypes.sizeof(wintypes.HMODULE)]:
            buffer = ctypes.create_unicode_buffer(32768)
            if psapi.GetModuleFileNameExW(
                kernel.GetCurrentProcess(), module, buffer, len(buffer)
            ):
                if Path(buffer.value).name.casefold().startswith("onnxruntime"):
                    dlls.append(buffer.value)
    return peak, sorted(set(dlls))


def _ensure_models(
    store: ModelStore, manifests: Sequence[ModelManifest], approve: bool
) -> tuple[list[dict[str, Any]], bool]:
    records: list[dict[str, Any]] = []
    missing: list[tuple[ModelManifest, Any]] = []
    for manifest in manifests:
        request = store.request(manifest)
        record: dict[str, Any] = {
            "request": request.__dict__
            if hasattr(request, "__dict__")
            else {
                "model_id": request.model_id,
                "revision": request.revision,
                "purpose": request.purpose,
                "files": list(request.files),
                "total_bytes": request.total_bytes,
                "source_host": request.source_host,
                "license_id": request.license_id,
                "artifact_key": request.artifact_key,
            }
        }
        reason = store.check_active(manifest)
        record["initial_active_check"] = reason
        if reason is not None:
            missing.append((manifest, request))
        records.append(record)
    if missing and not approve:
        print(json.dumps([record["request"] for record in records], indent=2))
        return records, False
    for manifest, request in missing:
        record = next(
            item for item in records if item["request"]["model_id"] == manifest.model_id
        )
        started = time.perf_counter()
        store.download(manifest, DownloadApproval(request.artifact_key))
        record["download_seconds"] = time.perf_counter() - started
        record["download_verified"] = True
        store.activate(
            manifest, ActivationApproval(manifest.model_id, manifest.revision)
        )
        started = time.perf_counter()
        store.resolve_active(manifest)
        record["verify_and_resolve_seconds"] = time.perf_counter() - started
    for record, manifest in zip(records, manifests, strict=True):
        fresh = ModelStore(store.root)
        started = time.perf_counter()
        resolved = fresh.resolve_active(manifest)
        record["fresh_offline_resolve_seconds"] = time.perf_counter() - started
        record["fresh_offline_resolved_files"] = [path.name for path in resolved.files]
        record["verified"] = True
    return records, True


def _run(args: argparse.Namespace) -> int:
    args.work.mkdir(parents=True, exist_ok=True)
    store = ModelStore(args.models_root)
    manifests = (PARAKEET_TDT_0_6B_V2_INT8, WAV2VEC2_BASE_960H_ONNX)
    model_records, ready = _ensure_models(store, manifests, args.approve_download)
    if not ready:
        print(
            "Models missing; rerun with --approve-download to authorize pinned downloads."
        )
        return 2
    _, clips = _synthesize(args.work)
    plan = plan_speech_analysis(Automatic(), store, whisper_tool=None)
    if plan.engine != CPU_ENGINE:
        raise RuntimeError(f"Plan resolved to unexpected engine: {plan.engine}")
    hardware = detect_hardware()
    performance = PerformanceSettings(
        recommend_settings(hardware),
        worker_override=1,
        threads_override=args.threads,
    )
    resolved = resolve_workers(performance, len(clips), hardware.logical_cpu_count)
    installation = args.work / "installation"
    installation.mkdir(exist_ok=True)
    for clip in clips:
        _write_ast(
            installation / f"{clip['id']}.ast",
            clip["samples"],
            int(clip["native_rate"]),
        )
    pipeline = build_speech_pipeline(
        plan,
        store,
        whisper_tool=None,
        scratch_dir=args.work,
        threads=resolved.threads_per_worker,
    )
    import onnxruntime as ort  # type: ignore[import-untyped]
    import sherpa_onnx  # type: ignore[import-untyped]

    providers = ort.get_available_providers()
    aligner_providers = list(pipeline.aligner.session.get_providers())  # type: ignore[attr-defined]
    evidence: dict[str, Any] = {
        "models": model_records,
        "plan_engine": plan.engine,
        "workers": resolved.workers,
        "threads": resolved.threads_per_worker,
        "onnxruntime_version": ort.__version__,
        "onnxruntime_available_providers": providers,
        "aligner_session_providers": aligner_providers,
        "sherpa_onnx_version": getattr(sherpa_onnx, "__version__", "unknown"),
        "sherpa_provider": "cpu",
        "same_process": True,
        "clips": [],
    }

    def original(_provider: str, _source: str, root: Path) -> str | None:
        return None if root.is_dir() else "missing"

    def validate(job_plan: Any) -> str | None:
        if job_plan.backend == "installation-scan":
            return validate_scan_plan(job_plan, original)
        if job_plan.backend == "speech-analysis":
            return validate_speech_plan(job_plan, original, lambda _plan: None)
        return validate_source_plan(job_plan, original)

    queue = JobQueue(validate)
    try:
        namespace = ProvisionalNamespace("video-games", "qualification-installation")
        scan_id = submit_scan(
            queue, namespace=namespace, root=installation, check_original=original
        )
        if not queue.drain(3600) or queue.snapshot(scan_id).state != JobState.COMPLETED:
            raise RuntimeError(f"Scan job did not complete: {queue.snapshot(scan_id)}")
        scan_result = queue.snapshot(scan_id).result
        if not isinstance(scan_result, ScanResult):
            raise RuntimeError("Scan job returned no result")
        scan = scan_result
        speech_id = submit_speech_analysis(
            queue,
            namespace=namespace,
            scan=scan,
            root=installation,
            check_original=original,
            plan=plan,
            performance=performance,
            logical_cpu_count=hardware.logical_cpu_count,
            pipeline_factory=lambda _plan: pipeline,
            models_available=lambda _plan: None,
        )
        if (
            not queue.drain(7200)
            or queue.snapshot(speech_id).state != JobState.COMPLETED
        ):
            raise RuntimeError(
                f"Speech job did not complete: {queue.snapshot(speech_id)}"
            )
        result = queue.snapshot(speech_id).result
        if not isinstance(result, SpeechScanResult):
            raise RuntimeError("Speech job returned an unexpected result")
    finally:
        queue.close()
    result_by_key: dict[str, SpeechAnalysisResult] = dict(result.analyses)
    for clip in clips:
        name = str(clip["id"])
        samples_i16 = cast(NDArray[np.int16], clip["samples"])
        samples = _prepare_audio(samples_i16)
        assessment = result.assessments[f"ast:{name}.ast"]
        analysis = result_by_key.get(f"ast:{name}.ast")
        recognition_s = alignment_s = 0.0
        recognition: Recognition | None = None
        aligned: tuple[WordTiming, ...] = ()
        if samples.any() and len(samples) / 16000 <= pipeline.max_clip_seconds:
            started = time.perf_counter()
            recognition = pipeline.recognizer.recognize(samples, lambda: False)
            recognition_s = time.perf_counter() - started
            started = time.perf_counter()
            if recognition.words:
                aligned = pipeline.aligner.align(
                    samples, recognition.words, lambda: False
                )
            alignment_s = time.perf_counter() - started
        reference = cast(dict[str, Any], clip["reference"])
        timing_gate = _timing_reference_gate(samples_i16, reference["words"])
        hyp = [] if recognition is None else _tokens(recognition.transcript)
        ref = _tokens(str(reference["text"]))
        if timing_gate["status"] == "trusted":
            errors, aligned_count, unaligned_count = _alignment_errors(
                cast(list[dict[str, Any]], reference["words"]), aligned
            )
        else:
            errors, aligned_count, unaligned_count = [], 0, len(aligned)
        duration = len(samples_i16) / RATE
        evidence["clips"].append(
            {
                "id": name,
                "duration_seconds": duration,
                "native_rate": clip["native_rate"],
                "timing_reference": timing_gate,
                "assessment": assessment.kind.value,
                "assessment_detail": assessment.detail,
                "bounded_output": assessment.bounded_output,
                "reference_word_timings": reference["words"],
                "transcript": None if recognition is None else recognition.transcript,
                "wer": None if not ref else _wer(ref, hyp),
                "aligned_words": aligned_count,
                "unaligned_words": unaligned_count,
                "start_error_ms": {
                    "median": median(errors) if errors else None,
                    "p90": float(np.percentile(errors, 90)) if errors else None,
                    "max": max(errors) if errors else None,
                },
                "recognition_seconds": recognition_s,
                "alignment_seconds": alignment_s,
                "recognition_rtf": recognition_s / duration if duration else None,
                "alignment_rtf": alignment_s / duration if duration else None,
                "job_transcript": None if analysis is None else analysis.transcript,
            }
        )
    peak, dlls = _memory_and_dlls()
    evidence["peak_working_set_bytes"] = peak
    evidence["onnxruntime_dll_paths"] = dlls
    evidence["speech_coverage"] = dict(speech_coverage(scan, result))
    evidence["job_state"] = "Completed"
    evidence["thread_determinism"] = _determinism(
        plan, store, args.work, clips, args.threads
    )
    evidence_path = args.work / "evidence.json"
    evidence_path.write_text(json.dumps(evidence, indent=2), encoding="utf-8")
    print(
        "clip | seconds | assessment | WER | start-error ms (median/p90/max) | recog/alignment RTF"
    )
    for item in evidence["clips"]:
        err = item["start_error_ms"]
        print(
            f"{item['id']} | {item['duration_seconds']:.1f} | {item['assessment']} | "
            f"{item['wer'] if item['wer'] is not None else '—'} | "
            f"{err['median']}/{err['p90']}/{err['max']} | "
            f"{item['recognition_rtf']}/{item['alignment_rtf']}"
        )
    print("timing reference | native rate Hz | start-error ms (median/p90/max)")
    for item in evidence["clips"]:
        gate = item["timing_reference"]
        err = item["start_error_ms"]
        reason = f" ({gate['reason']})" if gate["reason"] else ""
        print(
            f"{item['id']} | {item['native_rate']} | {gate['status']}{reason} | "
            f"{err['median']}/{err['p90']}/{err['max']}"
        )
    print(f"Evidence: {evidence_path}")
    if any(
        item["assessment"]
        in {SpeechAssessmentKind.FAILED.value, SpeechAssessmentKind.STALE_SOURCE.value}
        for item in evidence["clips"]
    ):
        return 1
    return 0


def _determinism(
    plan: Any,
    store: ModelStore,
    work: Path,
    clips: Sequence[dict[str, Any]],
    threads: int,
) -> dict[str, Any]:
    outputs: list[dict[str, Any]] = []
    for clip in clips[:2]:
        audio = cast(NDArray[np.int16], clip["samples"])
        samples = _prepare_audio(audio)
        records: list[tuple[tuple[str, ...], tuple[tuple[float, float], ...]]] = []
        for count in (1, threads):
            temporary = build_speech_pipeline(
                plan,
                store,
                whisper_tool=None,
                scratch_dir=work,
                threads=count,
            )
            recognized = temporary.recognizer.recognize(samples, lambda: False)
            aligned = (
                temporary.aligner.align(samples, recognized.words, lambda: False)
                if recognized.words
                else ()
            )
            records.append(
                (
                    recognized.words,
                    tuple(
                        (word.start, word.end)
                        for word in aligned
                        if word.start is not None and word.end is not None
                    ),
                )
            )
        outputs.append(
            {
                "clip": clip["id"],
                "identical": records[0] == records[1],
                "single_thread": records[0],
                "default_threads": records[1],
            }
        )
    return {"clips": outputs, "differences_reported_not_gated": True}


if __name__ == "__main__":
    try:
        sys.exit(_run(_arguments()))
    except RuntimeError as error:
        print(str(error), file=sys.stderr)
        sys.exit(2)
