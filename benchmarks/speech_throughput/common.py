"""Shared mechanics for the local speech-throughput research harness."""

from __future__ import annotations

import hashlib
import json
import random
import subprocess
import threading
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import psutil

from muteinous.core.audio.resample import prepare_analysis_audio
from muteinous.core.speech.analysis import (
    SpeechAssessment,
    SpeechAssessmentKind,
    analyze_clip,
)
from muteinous.core.speech.limits import bound_recognition
from muteinous.core.speech.stages import ClipAnalysisError
from muteinous.infrastructure.inference.devices import Automatic
from muteinous.infrastructure.inference.models import ModelStore
from muteinous.infrastructure.inference.pipeline import (
    CPU_ENGINE,
    SpeechPlan,
    build_speech_pipeline,
    plan_speech_analysis,
    speech_capacities,
)
from muteinous.infrastructure.jobs.queue import JobQueue, JobState
from muteinous.infrastructure.sources.fingerprints import (
    SourceHasher,
    open_stable_source,
)
from muteinous.infrastructure.sources.paths import source_path
from muteinous.infrastructure.sources.scheduled import (
    source_verification_capacities,
)
from muteinous.infrastructure.storage.scan_persistence import ProvisionalNamespace
from muteinous.models.segment import SegmentKey
from muteinous.plugins.video_games.formats.audio.supported import AUDIO_FORMATS
from muteinous.plugins.video_games.scanning.job import submit_scan


@dataclass(frozen=True)
class WorkItem:
    index: int
    segment_id: str
    asset_id: str
    fingerprint: str
    format_id: str
    pcm: dict[str, Any]
    path: str
    root: str = ""

    @property
    def duration(self) -> float:
        return self.pcm["frames"] / self.pcm["rate"]


def scan_root(root: Path) -> tuple[list[WorkItem], float]:
    """Inventory and scan a standalone WAV tree through the production path."""
    root = root.resolve()
    namespace = ProvisionalNamespace("speech-throughput", "local-corpus")

    def original(_provider: str, _source: str, path: Path) -> str | None:
        return None if path.is_dir() else "source root is unavailable"

    def validate(plan: Any) -> str | None:
        from muteinous.plugins.video_games.scanning.job import validate_scan_plan

        return validate_scan_plan(plan, original)

    queue = JobQueue(
        source_verification_capacities(speech_capacities({"cpu": 1})), validate
    )
    try:
        job_id = submit_scan(
            queue,
            namespace=namespace,
            root=root,
            check_original=original,
            formats=AUDIO_FORMATS,
        )
        if not queue.drain(3600) or queue.snapshot(job_id).state != JobState.COMPLETED:
            raise RuntimeError(f"Production scan failed: {queue.snapshot(job_id)}")
        scan = queue.snapshot(job_id).result
        items: list[WorkItem] = []
        for segment in scan.segments:
            metadata = scan.audio[segment.id]
            for asset in sorted(scan.dependencies[segment.id]):
                relative = str(asset)
                items.append(
                    WorkItem(
                        len(items),
                        segment.id,
                        relative,
                        str(scan.fingerprints[asset]),
                        segment.id.split(":", 1)[0],
                        asdict(metadata.pcm),
                        str(root / Path(relative)),
                        str(root),
                    )
                )
        return items, sum(item.duration for item in items)
    finally:
        queue.close()


def sampled(items: list[WorkItem], count: int | None, seed: int = 1) -> list[WorkItem]:
    if count is None or count >= len(items):
        return list(items)
    if count < 0:
        raise ValueError("sample must be nonnegative")
    selected = set(random.Random(seed).sample(range(len(items)), count))
    return [item for item in items if item.index in selected]


def build_pipeline(
    models_root: Path, threads: int, scratch: Path
) -> tuple[Any, SpeechPlan]:
    store = ModelStore(models_root)
    plan = plan_speech_analysis(Automatic(), store, whisper_tool=None)
    if plan.engine != CPU_ENGINE:
        raise RuntimeError("Expected CPU speech plan")
    pipeline = build_speech_pipeline(
        plan, store, whisper_tool=None, scratch_dir=scratch, threads=threads
    )
    return pipeline, plan


def _canonical_clip(record: dict[str, Any]) -> bytes:
    value = {
        "assessment_kind": record["assessment_kind"],
        "detail": record["detail"],
        "bounded_output": record["bounded_output"],
        "transcript": record["transcript"],
        "words": [
            [word["text"], repr(word["start"]), repr(word["end"])]
            for word in record["words"]
        ],
    }
    return json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode()


def clip_digest(record: dict[str, Any]) -> str:
    return hashlib.sha256(_canonical_clip(record)).hexdigest()


def run_digest(records: list[dict[str, Any]]) -> str:
    """Digest ordered scan indices, independent of worker completion order."""
    ordered = sorted(records, key=lambda item: item["index"])
    payload = b"\n".join(
        str(item["index"]).encode() + b":" + _canonical_clip(item) for item in ordered
    )
    return hashlib.sha256(payload).hexdigest()


def analyze_occurrence(
    item: WorkItem,
    pipeline: Any,
    *,
    verify_reference: bool = False,
    prepare_audio: Any = prepare_analysis_audio,
) -> dict[str, Any]:
    times = {
        key: 0.0 for key in ("read_verify", "prepare", "recognize", "align", "other")
    }
    started = time.perf_counter()
    hasher = SourceHasher()
    fmt = next(value for value in AUDIO_FORMATS if value.id == item.format_id)
    try:
        path = source_path(Path(item.root), Path(item.asset_id))
        with open_stable_source(path) as (stream, size):
            reader = fmt.open(
                stream, size, observe=hasher.update, cancelled=lambda: False
            )
            blocks = tuple(reader.blocks())
            if hasher.bytes_read != size:
                raise ValueError("Incomplete source fingerprint")
        try:
            source_path(Path(item.root), Path(item.asset_id))
        except OSError:
            assessment = SpeechAssessment(
                SpeechAssessmentKind.STALE_SOURCE, "Source path changed"
            )
            result = None
            times["read_verify"] = time.perf_counter() - started
            return {
                "index": item.index,
                "duration": item.duration,
                "assessment_kind": assessment.kind.value,
                "detail": assessment.detail,
                "bounded_output": assessment.bounded_output,
                "transcript": None,
                "words": [],
                "stages": times,
                "clip_digest": "",
            }
        if hasher.fingerprint() != item.fingerprint or asdict(reader.info) != item.pcm:
            assessment = SpeechAssessment(
                SpeechAssessmentKind.STALE_SOURCE, "Source evidence changed"
            )
            result = None
            times["read_verify"] = time.perf_counter() - started
        else:
            times["read_verify"] = time.perf_counter() - started
            started = time.perf_counter()
            samples = prepare_audio(reader.info, blocks)
            times["prepare"] = time.perf_counter() - started
            started = time.perf_counter()
            if item.duration > pipeline.max_clip_seconds:
                assessment, result = analyze_clip(
                    SegmentKey("local-corpus", item.segment_id),
                    samples,
                    item.duration,
                    pipeline,
                    lambda: False,
                )
                times["other"] += time.perf_counter() - started
            elif not samples.any():
                assessment, result = analyze_clip(
                    SegmentKey("local-corpus", item.segment_id),
                    samples,
                    item.duration,
                    pipeline,
                    lambda: False,
                )
                times["other"] += time.perf_counter() - started
            elif not pipeline.gate.has_speech(samples):
                assessment, result = analyze_clip(
                    SegmentKey("local-corpus", item.segment_id),
                    samples,
                    item.duration,
                    pipeline,
                    lambda: False,
                )
                times["other"] += time.perf_counter() - started
            else:
                times["other"] += time.perf_counter() - started
                started = time.perf_counter()
                try:
                    recognition = pipeline.recognizer.recognize(samples, lambda: False)
                    times["recognize"] = time.perf_counter() - started
                    recognition_error = None
                except ClipAnalysisError as error:
                    recognition_error = error
                    recognition = None
                if recognition_error is not None:
                    assessment, result = (
                        SpeechAssessment(
                            SpeechAssessmentKind.FAILED, str(recognition_error)
                        ),
                        None,
                    )
                else:
                    started = time.perf_counter()
                    bounded, was_bounded = bound_recognition(recognition, item.duration)
                    times["other"] += time.perf_counter() - started
                    if not bounded.words:
                        started = time.perf_counter()
                        if bounded.transcript:
                            assessment, result = (
                                SpeechAssessment(
                                    SpeechAssessmentKind.FAILED,
                                    "Recognizer returned transcript without recognized words",
                                    was_bounded,
                                ),
                                None,
                            )
                        else:
                            try:
                                from muteinous.models.speech import SpeechAnalysisResult

                                result = SpeechAnalysisResult(
                                    SegmentKey("local-corpus", item.segment_id),
                                    "",
                                    (),
                                    item.duration,
                                )
                                assessment = SpeechAssessment(
                                    SpeechAssessmentKind.NO_SPEECH_RECOGNIZED,
                                    bounded_output=was_bounded,
                                )
                            except ValueError as error:
                                assessment, result = (
                                    SpeechAssessment(
                                        SpeechAssessmentKind.FAILED,
                                        str(error),
                                        was_bounded,
                                    ),
                                    None,
                                )
                        times["other"] += time.perf_counter() - started
                    else:
                        started = time.perf_counter()
                        try:
                            aligned = pipeline.aligner.align(
                                samples, bounded.words, lambda: False
                            )
                        except ClipAnalysisError as error:
                            aligned = None
                            align_error = error
                        else:
                            align_error = None
                        times["align"] = time.perf_counter() - started
                        started = time.perf_counter()
                        if align_error is not None:
                            assessment, result = (
                                SpeechAssessment(
                                    SpeechAssessmentKind.FAILED,
                                    str(align_error),
                                    was_bounded,
                                ),
                                None,
                            )
                        elif tuple(word.text for word in aligned) != bounded.words:
                            assessment, result = (
                                SpeechAssessment(
                                    SpeechAssessmentKind.FAILED,
                                    "Aligner output words differ from recognition",
                                    was_bounded,
                                ),
                                None,
                            )
                        else:
                            try:
                                from muteinous.models.speech import SpeechAnalysisResult

                                result = SpeechAnalysisResult(
                                    SegmentKey("local-corpus", item.segment_id),
                                    bounded.transcript,
                                    tuple(aligned),
                                    item.duration,
                                )
                                assessment = SpeechAssessment(
                                    SpeechAssessmentKind.SPEECH_RECOGNIZED,
                                    bounded_output=was_bounded,
                                )
                            except (ValueError, TypeError) as error:
                                assessment, result = (
                                    SpeechAssessment(
                                        SpeechAssessmentKind.FAILED,
                                        str(error),
                                        was_bounded,
                                    ),
                                    None,
                                )
                        times["other"] += time.perf_counter() - started
                # Keep instrumentation faithful: the measured path delegates identical
                # primitives in the same order; the reference call is used only to
                # verify the first encountered clip's semantics, not to time work.
                if verify_reference:
                    reference = analyze_clip(
                        SegmentKey("local-corpus", item.segment_id),
                        samples,
                        item.duration,
                        pipeline,
                        lambda: False,
                    )
                    if reference != (assessment, result):
                        raise AssertionError(
                            "Piecewise analysis differs from analyze_clip"
                        )
    except Exception as error:
        assessment = SpeechAssessment(
            SpeechAssessmentKind.FAILED, f"{type(error).__name__}: {error}"
        )
        result = None
        times["read_verify"] = max(times["read_verify"], time.perf_counter() - started)
    words = (
        []
        if result is None
        else [
            {"text": word.text, "start": word.start, "end": word.end}
            for word in result.words
        ]
    )
    record = {
        "index": item.index,
        "duration": item.duration,
        "assessment_kind": assessment.kind.value,
        "detail": assessment.detail,
        "bounded_output": assessment.bounded_output,
        "transcript": None if result is None else result.transcript,
        "words": words,
        "stages": times,
        "clip_digest": "",
    }
    record["clip_digest"] = clip_digest(record)
    return record


def memory_projection(
    workers: int,
    max_memory_gb: float,
    per_pipeline_gb: float = 2.6,
    *,
    mode: str = "threads",
    intra_threads: int = 1,
    per_worker_thread_gb: float = 0.1,
) -> float:
    if mode == "shared":
        projected = (
            per_pipeline_gb + 1.0 + workers * intra_threads * per_worker_thread_gb
        )
    else:
        projected = workers * per_pipeline_gb + 1.0
    if projected > max_memory_gb:
        raise ValueError(
            f"Projected memory {projected:.1f} GB exceeds limit {max_memory_gb:.1f} GB"
        )
    return projected


def available_memory_bytes() -> int:
    return psutil.virtual_memory().available


def current_process_cpu_times() -> tuple[float, float]:
    times = psutil.Process().cpu_times()
    return times.user, times.system


def cpu_time_delta(before: tuple[float, float], after: tuple[float, float]) -> float:
    """Return the user+system CPU seconds consumed inside a measured window."""
    return max(0.0, (after[0] - before[0]) + (after[1] - before[1]))


def bounded_utilisation(busy_seconds: float, wall_seconds: float) -> float | None:
    """Return measured busy wall seconds / wall, clamped for clock-boundary noise."""
    if wall_seconds <= 0:
        return None
    return min(1.0, max(0.0, busy_seconds / wall_seconds))


def process_metrics() -> dict[str, float]:
    process = psutil.Process()
    cpu = process.cpu_times()
    memory = process.memory_info()
    return {
        "cpu_seconds": cpu.user + cpu.system,
        "peak_working_set_bytes": float(getattr(memory, "peak_wset", memory.rss)),
    }


def environment() -> dict[str, Any]:
    try:
        head = subprocess.run(
            ["git", "rev-parse", "HEAD"], capture_output=True, text=True, check=True
        ).stdout.strip()
        status = subprocess.run(
            ["git", "status", "--short"], capture_output=True, text=True, check=True
        ).stdout
    except OSError, subprocess.CalledProcessError:
        head, status = "unavailable", "unavailable"
    import numpy
    import onnxruntime
    import sherpa_onnx

    return {
        "cpu": platform_cpu(),
        "logical_cores": psutil.cpu_count(),
        "physical_cores": psutil.cpu_count(logical=False),
        "ram_bytes": psutil.virtual_memory().total,
        "python": __import__("platform").python_version(),
        "numpy": numpy.__version__,
        "onnxruntime": onnxruntime.__version__,
        "sherpa_onnx": getattr(sherpa_onnx, "__version__", "unknown"),
        "repo_head": head,
        "git_clean": status == "",
    }


def platform_cpu() -> str:
    import platform

    return platform.processor() or "unknown"


class ResourceSampler:
    """Sample process-tree working set and machine CPU over an interval."""

    def __init__(self, interval: float = 0.5) -> None:
        self.interval = interval
        self.peak_bytes = 0
        self.stop = threading.Event()
        self.thread = threading.Thread(target=self._sample, daemon=True)
        self.cpu_start = psutil.cpu_times()
        self.cpu_end = self.cpu_start

    def _sample(self) -> None:
        root = psutil.Process()
        while not self.stop.wait(self.interval):
            total = 0
            try:
                for process in [root, *root.children(recursive=True)]:
                    try:
                        info = process.memory_info()
                        total += getattr(info, "peak_wset", info.rss)
                    except psutil.Error:
                        continue
            except psutil.Error:
                pass
            self.peak_bytes = max(self.peak_bytes, total)
            self.cpu_end = psutil.cpu_times()

    def start(self) -> None:
        self.thread.start()

    def mark_started(self) -> None:
        self.cpu_start = psutil.cpu_times()

    def finish(self) -> dict[str, Any]:
        self.cpu_end = psutil.cpu_times()
        self.stop.set()
        self.thread.join()
        deltas = {
            key: getattr(self.cpu_end, key) - getattr(self.cpu_start, key)
            for key in self.cpu_start._fields
        }
        total = sum(deltas.values())
        busy = total - deltas.get("idle", 0.0)
        return {
            "peak_working_set_bytes": self.peak_bytes,
            "machine_cpu_seconds": total,
            "machine_cpu_utilisation": busy / total if total else None,
        }
