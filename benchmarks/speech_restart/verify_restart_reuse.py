"""Local-only, aggregate-only real speech persistence experiment for #159.

This research harness takes an installed root selected by the caller from
project discovery. It does not copy installation or model files.
"""

from __future__ import annotations

import argparse
import faulthandler
import hashlib
from importlib.metadata import version
import json
import math
import os
import platform
import subprocess
import sys
import time
from collections import Counter
from pathlib import Path
from typing import Any, cast

from muteinous.core.scan import ScanResult
from muteinous.core.speech.analysis import SpeechAssessmentKind
from muteinous.core.speech.results import SpeechScanResult
from muteinous.infrastructure.inference.manifest import (
    PARAKEET_TDT_0_6B_V2_INT8,
    WAV2VEC2_BASE_960H_ONNX,
)
from muteinous.infrastructure.inference.models import ModelStore
from muteinous.infrastructure.inference.pipeline import (
    build_speech_pipeline,
    plan_speech_analysis,
)
from muteinous.infrastructure.jobs.queue import JobQueue, JobState
from muteinous.infrastructure.persistence.performance_settings import (
    PerformanceSettings,
    recommend_settings,
)
from muteinous.infrastructure.platform.hardware import detect_hardware
from muteinous.infrastructure.storage.bundles import ResultStore
from muteinous.models.speech import SpeechAnalysisResult, WordTiming
from muteinous.plugins.video_games.discovery.service import discover_installations
from muteinous.plugins.video_games.formats.audio.supported import AUDIO_FORMATS
from muteinous.plugins.video_games.scanning import job as scan_job
from muteinous.plugins.video_games.scanning.persistence import InstallationPersistence
from muteinous.plugins.video_games.scanning.speech import (
    SPEECH_BACKEND,
    submit_speech_analysis,
    validate_speech_plan,
)

REPO = Path(__file__).resolve().parents[2]
SOURCE = "issue-159-installation-a"
LIMIT = 10
DEFAULT_PHASE_TIMEOUT_SECONDS = 20 * 60
TERMINATION_TIMEOUT_SECONDS = 30
MODELS = Path(r"C:\Users\corey\AppData\Local\Temp\opencode\muteinous-models")
GIB = 1024**3


def _original(_provider: str, _source: str, root: Path) -> str | None:
    return None if root.is_dir() else "original directory is unavailable"


def _wait(queue: JobQueue, job: str, timeout: float) -> Any:
    if not queue.drain(timeout):
        raise RuntimeError("job exceeded its phase wait budget")
    snapshot = queue.snapshot(job)
    if snapshot.state != JobState.COMPLETED:
        raise RuntimeError("job incomplete")
    return snapshot.result


def _mark(data: dict[str, Any], stage: str) -> None:
    Path(data["progress"]).write_text(stage, encoding="ascii")


def _identity(root: Path, provider: str, store_path: Path) -> InstallationPersistence:
    def validate(plan: Any) -> str | None:
        if plan.backend == "installation-scan":
            return scan_job.validate_scan_plan(plan, _original)
        if plan.backend == SPEECH_BACKEND:
            return validate_speech_plan(plan, _original, lambda _plan: None)
        return "unknown job"

    queue = JobQueue(validate)
    store_path.mkdir(parents=True, exist_ok=True)
    storage = ResultStore(store_path, atomic_rename_supported=True)
    return InstallationPersistence(
        storage,
        queue,
        provider=provider,
        source_id=SOURCE,
        root=root,
        check_original=_original,
        formats=tuple(fmt for fmt in AUDIO_FORMATS if fmt.id == "wav"),
    )


def _fingerprint_entries(fingerprints: Any) -> list[tuple[str, str]]:
    return sorted((str(key), str(value)) for key, value in fingerprints.items())


def _ram_class(memory_bytes: int | None) -> str:
    if memory_bytes is None or memory_bytes <= 0:
        return "unavailable"
    gib = memory_bytes / GIB
    for limit in (8, 16, 32, 64, 128, 256):
        if gib <= limit:
            return f"up to {limit} GiB"
    return "over 256 GiB"


def _fingerprint_digest(fingerprints: Any) -> str:
    encoded = json.dumps(
        _fingerprint_entries(fingerprints), separators=(",", ":")
    ).encode()
    return hashlib.sha256(encoded).hexdigest()


def _validate_fingerprint_mappings(
    phase: str, current: Any, persisted: Any, speech: Any
) -> str:
    if dict(current) != dict(persisted) or dict(current) != dict(speech):
        raise RuntimeError(
            f"Phase {phase} source fingerprints differ across scan and speech results"
        )
    return _fingerprint_digest(current)


def _validated_speech_counts(
    phase: str, analyses: Any
) -> tuple[int, int]:
    clips = 0
    words = 0
    for analysis in analyses.values():
        if not isinstance(analysis, SpeechAnalysisResult) or not analysis.words:
            raise RuntimeError(
                f"Phase {phase} contains a recognized clip with no valid words"
            )
        previous_start = 0.0
        for word in analysis.words:
            if not isinstance(word, WordTiming) or not word.text:
                raise RuntimeError(f"Phase {phase} contains an invalid recognized word")
            if word.start is not None or word.end is not None:
                if (
                    not isinstance(word.start, float)
                    or not isinstance(word.end, float)
                    or not math.isfinite(word.start)
                    or not math.isfinite(word.end)
                    or word.start < 0
                    or word.start >= word.end
                    or word.start < previous_start
                ):
                    raise RuntimeError(
                        f"Phase {phase} contains an invalid recognized word interval"
                    )
                previous_start = word.start
            if word.alignment_score is not None and (
                not isinstance(word.alignment_score, float)
                or not math.isfinite(word.alignment_score)
            ):
                raise RuntimeError(
                    f"Phase {phase} contains an invalid alignment score"
                )
            words += 1
        clips += 1
    if clips == 0 or words == 0:
        raise RuntimeError(f"Phase {phase} produced no recognized clips or words")
    return clips, words


def _digest(scan: ScanResult, speech: SpeechScanResult) -> str:
    value = {
        "signature": speech.signature.sha256,
        "scan_config": json.dumps(
            {"schema": 1, "formats": ["wav"]}, sort_keys=True, separators=(",", ":")
        ),
        "scan_fingerprints": _fingerprint_entries(scan.fingerprints),
        "speech_fingerprints": _fingerprint_entries(speech.source_fingerprints),
        "assessments": sorted((k, v.kind.value) for k, v in speech.assessments.items()),
        "analyses": sorted(
            (k, v.transcript, [(w.text, w.start, w.end) for w in v.words])
            for k, v in speech.analyses.items()
        ),
    }
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def _run_phase(data: dict[str, Any]) -> dict[str, Any]:
    root, store_path = Path(data["root"]), Path(data["store"])
    selected = frozenset(data["selected"])
    _mark(data, "phase-start")
    original_enumerate = cast(Any, scan_job.__dict__["enumerate_candidates"])

    def bounded(root_arg: Path, context: Any, failures: Any, *, kinds: Any) -> Any:
        return [
            item
            for item in original_enumerate(root_arg, context, failures, kinds=kinds)
            if item[0].as_posix() in selected
        ]

    setattr(scan_job, "enumerate_candidates", bounded)
    owner = _identity(root, data["provider"], store_path)
    _mark(data, "identity-created")
    queue = owner.queue
    try:
        model_store = ModelStore(MODELS)
        plan = plan_speech_analysis(model_store)
        _mark(data, "models-resolved")
        hardware = detect_hardware()
        performance = PerformanceSettings(recommend_settings(hardware))
        scan_job_id = owner.start_scan(reuse=data["phase"] != "C")
        _mark(data, "scan-submitted")
        _wait(queue, scan_job_id, data["phase_timeout_seconds"])
        _mark(data, "scan-completed")
        scan = owner.publish_scan(scan_job_id)
        _mark(data, "scan-published")
        pipeline = build_speech_pipeline(plan, model_store, threads=1)
        _mark(data, "pipeline-built")
        calls: Counter[str] = Counter()
        for stage, method_name in (
            (pipeline.recognizer, "recognize"),
            (pipeline.aligner, "align"),
        ):
            original = getattr(stage, method_name)

            def counted(*args: Any, _original: Any = original, _name: str = method_name, **kwargs: Any) -> Any:
                calls[_name] += 1
                return _original(*args, **kwargs)

            setattr(stage, method_name, counted)
        speech_job_id = owner.start_speech(
            scan, plan, lambda _plan: pipeline, performance=performance, reuse=data["phase"] != "C"
        )
        execution_plan = json.loads(queue.snapshot(speech_job_id).plan.input_json)["plan"]
        _mark(data, "speech-submitted")
        _wait(queue, speech_job_id, data["phase_timeout_seconds"])
        _mark(data, "speech-completed")
        owner.publish_speech(speech_job_id)
        _mark(data, "speech-published")
        loaded = owner.persistence.load_speech(plan.signature, owner.configuration)
        if loaded is None:
            raise RuntimeError("published speech bundle did not reopen")
        stored_scan, speech = loaded
        _mark(data, "bundle-reloaded")
        recognized_clips, recognized_words = _validated_speech_counts(
            data["phase"], speech.analyses
        )
        fingerprint_digest = _validate_fingerprint_mappings(
            data["phase"],
            scan.fingerprints,
            stored_scan.fingerprints,
            speech.source_fingerprints,
        )
        return {
            "phase": data["phase"],
            "process_id": os.getpid(),
            "phase_boundary": "process start through durable reload",
            "scan_candidates": len(selected),
            "scan_success": len(scan.audio),
            "scan_failures": len(scan.failures),
            "source_fingerprints": len(scan.fingerprints),
            "scan_configuration": owner.configuration,
            "signature": plan.signature.sha256,
            "signature_canonical_json": plan.signature.canonical_json,
            "workers": execution_plan["workers"],
            "threads_per_worker": execution_plan["threads"],
            "assessments": dict(sorted(Counter(a.kind.value for a in speech.assessments.values()).items())),
            "recognized": len(speech.analyses),
            "recognized_clips": recognized_clips,
            "recognized_words": recognized_words,
            "speech_fingerprints": len(speech.source_fingerprints),
            "fingerprints_match_current_scan": True,
            "fingerprint_digest": fingerprint_digest,
            "recognizer_calls": calls["recognize"],
            "aligner_calls": calls["align"],
            "digest": _digest(stored_scan, speech),
            "wall_seconds": round(time.perf_counter() - data["started"], 3),
        }
    finally:
        queue.close()


def discover_roots() -> list[tuple[Path, str]]:
    return [
        (candidate.path, next(s for s in candidate.sources if s in {"steam", "epic"}))
        for candidate in discover_installations().candidates
        if candidate.availability == "available"
        and any(s in {"steam", "epic"} for s in candidate.sources)
    ]


def _voice_wavs(root: Path) -> list[str]:
    """Choose up to ten shortest fully decodable voice-directory WAVs."""
    wav = next(fmt for fmt in AUDIO_FORMATS if fmt.id == "wav")
    exact_names = {
        "voice",
        "vo",
        "speech",
        "bark",
        "vox",
        "chatter",
        "character",
        "npc",
        "cutscene",
    }
    prefixes = ("voice", "dialog", "line", "narrat")

    def voice_directory(relative: str) -> bool:
        components = relative.split("/")
        return any(
            component in exact_names
            or component.startswith(prefix)
            for component in components
            for prefix in prefixes
        ) or any(component in exact_names for component in components)

    candidates: list[tuple[float, str]] = []
    for directory, dirs, files in os.walk(root):
        dirs[:] = [d for d in dirs if not (Path(directory) / d).is_symlink()]
        relative_dir = Path(directory).relative_to(root).as_posix().casefold()
        if not voice_directory(relative_dir):
            continue
        for filename in files:
            path = Path(directory) / filename
            if path.suffix.casefold() == ".wav":
                try:
                    with path.open("rb") as stream:
                        reader = wav.open(stream, path.stat().st_size)
                        duration = reader.info.frames / reader.info.rate
                    if 0.3 <= duration <= 30:
                        candidates.append((duration, path.relative_to(root).as_posix()))
                except (OSError, ValueError):
                    continue
    chosen: list[str] = []
    for _, relative in sorted(candidates)[:LIMIT]:
        path = root / Path(relative)
        try:
            with path.open("rb") as stream:
                reader = wav.open(stream, path.stat().st_size)
                for _ in reader.blocks():
                    pass
            chosen.append(relative)
            if len(chosen) == LIMIT:
                break
        except (OSError, ValueError):
            continue
    return chosen


def _terminate_tree(process: subprocess.Popen[bytes], phase: str) -> None:
    """Bound termination of a phase process and its descendants on Windows."""
    try:
        subprocess.run(
            ["taskkill", "/PID", str(process.pid), "/T", "/F"],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=TERMINATION_TIMEOUT_SECONDS,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        pass
    if process.poll() is None:
        process.kill()
    try:
        process.wait(timeout=TERMINATION_TIMEOUT_SECONDS)
    except subprocess.TimeoutExpired as error:
        raise RuntimeError(
            f"Phase {phase} process did not stop after termination request"
        ) from error


def _invoke(
    phase: str,
    root: Path,
    provider: str,
    selected: list[str],
    store: Path,
    work: Path,
    timeout: float,
) -> dict[str, Any]:
    result = work / f"{phase}.json"
    log = work / f"{phase}.log"
    data = {
        "phase": phase,
        "root": str(root),
        "provider": provider,
        "selected": selected,
        "store": str(store),
        "result": str(result),
        "progress": str(work / f"{phase}.progress"),
        "phase_timeout_seconds": timeout,
        "started": time.perf_counter(),
    }
    input_path = work / f"{phase}-input.json"
    input_path.write_text(json.dumps(data), encoding="utf-8")
    result.unlink(missing_ok=True)
    with log.open("wb") as output:
        try:
            process = subprocess.Popen(
                [sys.executable, str(Path(__file__).resolve()), "_child", str(input_path)],
                stdin=subprocess.DEVNULL,
                stdout=output,
                stderr=subprocess.STDOUT,
                creationflags=getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0),
            )
        except OSError as error:
            raise RuntimeError(f"Phase {phase} could not be started") from error
        try:
            return_code = process.wait(timeout=timeout)
        except subprocess.TimeoutExpired as error:
            _terminate_tree(process, phase)
            try:
                last_stage = (work / f"{phase}.progress").read_text(encoding="ascii")
            except OSError:
                last_stage = "unknown"
            raise TimeoutError(
                f"Phase {phase} exceeded its {timeout:g}-second hard timeout at {last_stage}"
            ) from error
    if return_code != 0:
        raise RuntimeError(f"Phase {phase} exited with code {return_code}; see private phase log")
    if not result.is_file():
        raise RuntimeError(f"Phase {phase} exited without producing its result")
    return cast(dict[str, Any], json.loads(result.read_text(encoding="utf-8")))


def _revision(work: Path) -> str:
    output_path = work / "git-revision.txt"
    try:
        with output_path.open("wb") as output:
            process = subprocess.Popen(
                ["git", "rev-parse", "HEAD"],
                cwd=REPO,
                stdin=subprocess.DEVNULL,
                stdout=output,
                stderr=subprocess.DEVNULL,
            )
            try:
                return_code = process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                _terminate_tree(process, "repository revision lookup")
                raise TimeoutError("Repository revision lookup exceeded 10 seconds")
        if return_code != 0:
            raise RuntimeError("Repository revision lookup failed")
        return output_path.read_text(encoding="utf-8").strip()
    except OSError as error:
        raise RuntimeError("Repository revision lookup could not be started") from error


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path)
    parser.add_argument("--store", type=Path, default=Path(r"C:\Users\corey\muteinous-private\159\store"))
    parser.add_argument("--out", type=Path, default=Path(r"C:\Users\corey\muteinous-private\159\evidence.json"))
    parser.add_argument("--phase-timeout-seconds", type=float, default=DEFAULT_PHASE_TIMEOUT_SECONDS)
    parser.add_argument("_child", nargs="?")
    parser.add_argument("data", nargs="?")
    args = parser.parse_args()
    if args._child == "_child":
        data = json.loads(Path(args.data).read_text(encoding="utf-8"))
        faulthandler.dump_traceback_later(
            min(45.0, data["phase_timeout_seconds"] / 3), repeat=True
        )
        try:
            result = _run_phase(data)
            Path(data["result"]).write_text(json.dumps(result), encoding="utf-8")
        finally:
            faulthandler.cancel_dump_traceback_later()
        return 0
    if not 0 < args.phase_timeout_seconds <= DEFAULT_PHASE_TIMEOUT_SECONDS:
        raise ValueError(
            f"phase timeout must be greater than zero and at most {DEFAULT_PHASE_TIMEOUT_SECONDS:g} seconds"
        )
    # Verify every baseline artifact using the project's active ModelStore path.
    models = ModelStore(MODELS)
    for manifest in (PARAKEET_TDT_0_6B_V2_INT8, WAV2VEC2_BASE_960H_ONNX):
        models.resolve_active(manifest)
    choices = [(args.root, "steam")] if args.root else discover_roots()
    selected_root: Path | None = None
    selected_provider = ""
    selected_files: list[str] = []
    for root, provider in choices:
        files = _voice_wavs(root)
        if files:
            selected_root, selected_provider, selected_files = root, provider, files
            break
    if selected_root is None:
        raise RuntimeError("no installed Steam/Epic root had decodable voice-like WAVs")
    for path, description in ((args.store, "store"), (args.out, "output")):
        resolved = path.resolve()
        if resolved.is_relative_to(selected_root.resolve()):
            raise ValueError(f"{description} must be outside installation")
        if resolved.is_relative_to(REPO):
            raise ValueError(f"{description} must be outside repository")
    if args.store.exists() and any(args.store.iterdir()):
        raise ValueError("store must be absent or empty")
    args.store.mkdir(parents=True, exist_ok=True)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    work = args.out.parent / "159-work"
    work.mkdir(exist_ok=True)
    a = _invoke("A", selected_root, selected_provider, selected_files, args.store, work, args.phase_timeout_seconds)
    b = _invoke("B", selected_root, selected_provider, selected_files, args.store, work, args.phase_timeout_seconds)
    c = _invoke("C", selected_root, selected_provider, selected_files, work / "fresh-store", work, args.phase_timeout_seconds)
    hardware = detect_hardware()
    result = {
        "date": "2026-12-18", "repo_sha": _revision(work),
        "installation_label": "Installation A",
        "environment": {
            "python": platform.python_version(),
            "platform": platform.platform(),
            "os_version": platform.version(),
            "logical_cpus": hardware.logical_cpu_count,
            "physical_cpus": hardware.physical_cpu_count,
            "ram_class": _ram_class(hardware.physical_memory_bytes),
        },
        "runtime_versions": {
            "onnxruntime": version("onnxruntime"),
            "sherpa_onnx": version("sherpa-onnx"),
            "numpy": version("numpy"),
        },
        "models_verified": 6, "model_identities": {"recognizer": "Parakeet TDT 0.6B v2 int8 / sherpa-onnx 2.0.3", "aligner": "wav2vec2-base-960h ONNX / ONNX Runtime 1.32.0"},
        "model_file_hashes": [
            {"file": entry.local_filename, "sha256": entry.sha256}
            for manifest in (PARAKEET_TDT_0_6B_V2_INT8, WAV2VEC2_BASE_960H_ONNX)
            for entry in manifest.files
        ],
        "clip_count": len(selected_files), "phases": [a, b, c],
        "checks": {
            "bounded": len(selected_files) <= LIMIT,
            "restart_equal": a["digest"] == b["digest"],
            "fresh_equal": a["digest"] == c["digest"],
            "reused_without_inference": b["recognizer_calls"] == b["aligner_calls"] == 0,
            "nonempty_valid_speech_results": all(
                phase["recognized_clips"] > 0
                and phase["recognized_words"] > 0
                and phase["recognized"] == phase["recognized_clips"]
                for phase in (a, b, c)
            ),
            "fingerprints_match_scan": all(
                phase["fingerprints_match_current_scan"] for phase in (a, b, c)
            ),
            "restart_fingerprints_equal": a["fingerprint_digest"]
            == b["fingerprint_digest"],
            "fresh_fingerprints_equal": a["fingerprint_digest"]
                    == c["fingerprint_digest"],
        },
        "limits": ["No title, source path, clip identifier, transcript or raw result retained.",
                   "Persistence equality is not timing or recognition-accuracy evidence.",
                   "No atomic source snapshot or power-loss guarantee is claimed."],
    }
    if not all(result["checks"].values()):
        raise RuntimeError("Speech restart/reuse acceptance checks failed")
    args.out.write_text(json.dumps(result, sort_keys=True, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"clip_count": len(selected_files), "checks": result["checks"]}, sort_keys=True))
    return 0


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "_child":
        payload = json.loads(Path(sys.argv[2]).read_text(encoding="utf-8"))
        faulthandler.dump_traceback_later(
            min(45.0, payload["phase_timeout_seconds"] / 3), repeat=True
        )
        try:
            value = _run_phase(payload)
            Path(payload["result"]).write_text(json.dumps(value), encoding="utf-8")
        finally:
            faulthandler.cancel_dump_traceback_later()
    else:
        raise SystemExit(main())
