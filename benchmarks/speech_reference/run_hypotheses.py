"""Run the locally installed speech pipeline against a private clip manifest."""

from __future__ import annotations

import argparse
import concurrent.futures
import ctypes
import hashlib
import json
import os
import platform
import re
import sys
import threading
import time
import wave
from pathlib import Path
from typing import Any, Callable

import numpy as np
from schema import clip_binding, fingerprint, load_annotation, load_manifest
from record_lock import record_lock

from muteinous.core.audio.pcm import BLOCK_FRAMES, PCMFormat
from muteinous.core.audio.resample import PREPARATION_IDENTITY, prepare_analysis_audio
from muteinous.core.speech.analysis import SpeechAssessmentKind, analyze_clip
from muteinous.infrastructure.inference.models import ModelStore
from muteinous.infrastructure.inference.pipeline import (
    AlignerBackend,
    build_speech_pipeline,
    plan_speech_analysis,
)
from muteinous.infrastructure.inference.manifest import (
    ModelFile,
    ModelManifest,
    ModelSettings,
)
from muteinous.infrastructure.inference.models import ResolvedModel
from muteinous.models.segment import SegmentKey

_REPRESENTATIONS = {1: "u8", 2: "s16", 3: "s24", 4: "s32"}
_CLIP_ID = re.compile(r"c\d{4,}\Z")
_REPO_ROOT = Path(__file__).resolve().parents[2]
_FAILED = "clip-processing-error"
_SOURCE_IDENTITY_MISMATCH = "source-identity-mismatch"
_LOCAL = threading.local()


class _SourceIdentityMismatch(ValueError):
    pass


def _arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--models-root", type=Path, required=True)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--clips-dir", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--mode", choices=("asr", "reference-aligned"), required=True)
    parser.add_argument(
        "--aligner-backend",
        choices=("wav2vec2", "nemo_int8"),
        default="wav2vec2",
    )
    parser.add_argument("--nemo-dir", type=Path)
    parser.add_argument("--annotations", type=Path)
    parser.add_argument("--threads", type=int, default=1)
    parser.add_argument("--workers", type=int, default=1)
    args = parser.parse_args()
    if args.threads < 1 or args.workers < 1:
        parser.error("--threads and --workers must be positive")
    if args.mode == "reference-aligned" and args.annotations is None:
        parser.error("--annotations is required for reference-aligned mode")
    if args.aligner_backend == "nemo_int8" and args.nemo_dir is None:
        parser.error("--nemo-dir is required for the nemo_int8 aligner backend")
    return args


def _nemo_backend(directory: Path) -> tuple[AlignerBackend, ResolvedModel]:
    """Build the local research candidate view used by the aligner comparison harness."""
    selected = (
        directory / "model.int8.onnx",
        directory / "tokens.txt",
        directory / "bpe.vocab",
    )
    files = tuple(
        ModelFile(path.name, path.name, max(1, path.stat().st_size), "0" * 64)
        for path in selected
    )
    manifest = ModelManifest(
        "research-nemo-int8",
        "aligner",
        "research-local",
        "local/research",
        "local",
        files,
        "research-only",
        ModelSettings(precision="int8"),
    )
    resolved = ResolvedModel(manifest, directory, selected)
    from muteinous.infrastructure.inference.nemo_ctc import (
        NemoCtcAligner,
        nemo_ctc_identity,
    )

    return (
        AlignerBackend(
            manifest,
            lambda model: nemo_ctc_identity(model, "int8"),
            lambda model, threads: NemoCtcAligner(model, threads=threads),
        ),
        resolved,
    )


class _ResearchModelStore:
    """Use the installed Parakeet store and a caller-supplied local candidate."""

    def __init__(self, installed: ModelStore, candidate: ResolvedModel):
        self.installed = installed
        self.candidate = candidate

    def check_active(self, manifest: ModelManifest) -> str | None:
        if manifest.model_id == self.candidate.manifest.model_id:
            return None
        return self.installed.check_active(manifest)

    def resolve_active(self, manifest: ModelManifest) -> ResolvedModel:
        if manifest.model_id == self.candidate.manifest.model_id:
            return self.candidate
        return self.installed.resolve_active(manifest)


def _build_selected_pipeline(args: argparse.Namespace) -> Any:
    store = ModelStore(args.models_root)
    if getattr(args, "aligner_backend", "wav2vec2") == "wav2vec2":
        plan = plan_speech_analysis(store)
        return build_speech_pipeline(plan, store, threads=args.threads)
    backend, candidate = _nemo_backend(args.nemo_dir)
    research_store = _ResearchModelStore(store, candidate)
    plan = plan_speech_analysis(research_store, aligner_backend=backend)
    return build_speech_pipeline(
        plan, research_store, threads=args.threads, aligner_backend=backend
    )


def _wav_samples(path: Path) -> tuple[np.ndarray, PCMFormat]:
    with wave.open(str(path), "rb") as source:
        channels, rate, width, frames = (
            source.getnchannels(),
            source.getframerate(),
            source.getsampwidth(),
            source.getnframes(),
        )
        if source.getcomptype() != "NONE":
            raise ValueError("compressed WAV")
        if width not in _REPRESENTATIONS:
            raise ValueError("unsupported PCM width")
        info = PCMFormat(rate, channels, _REPRESENTATIONS[width], frames)
        blocks: list[bytes] = []
        count = 0
        while count < frames:
            data = source.readframes(min(BLOCK_FRAMES, frames - count))
            if not data:
                raise ValueError("truncated WAV")
            blocks.append(data)
            count += len(data) // info.frame_bytes
    return prepare_analysis_audio(info, blocks), info


def _memory_peak_bytes() -> int | None:
    if os.name != "nt":
        return None
    from ctypes import wintypes

    class Counters(ctypes.Structure):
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

    psapi, kernel = ctypes.WinDLL("Psapi.dll"), ctypes.WinDLL("Kernel32.dll")
    kernel.GetCurrentProcess.restype = wintypes.HANDLE
    psapi.GetProcessMemoryInfo.argtypes = [
        wintypes.HANDLE,
        ctypes.POINTER(Counters),
        wintypes.DWORD,
    ]
    psapi.GetProcessMemoryInfo.restype = wintypes.BOOL
    counters = Counters()
    counters.cb = ctypes.sizeof(counters)
    return (
        int(counters.PeakWorkingSetSize)
        if psapi.GetProcessMemoryInfo(
            kernel.GetCurrentProcess(), ctypes.byref(counters), counters.cb
        )
        else None
    )


class _TimedStage:
    def __init__(self, stage: Any, name: str):
        self._stage, self._name = stage, name

    def __getattr__(self, name: str) -> Any:
        return getattr(self._stage, name)

    def recognize(self, *args: Any) -> Any:
        return self._call("recognition_seconds", self._stage.recognize, *args)

    def align(self, *args: Any) -> Any:
        return self._call("alignment_seconds", self._stage.align, *args)

    @staticmethod
    def _call(key: str, function: Callable[..., Any], *args: Any) -> Any:
        started = time.perf_counter()
        result = function(*args)
        # A stage that raises leaves its timing unset. A stage that completed keeps its
        # timing even when a later stage of the same clip fails.
        previous = getattr(_LOCAL, key, None) or 0.0
        setattr(_LOCAL, key, previous + time.perf_counter() - started)
        return result


class _TimedPipeline:
    def __init__(self, pipeline: Any):
        self.base = pipeline
        self.recognizer = _TimedStage(pipeline.recognizer, "recognizer")
        self.aligner = _TimedStage(pipeline.aligner, "aligner")

    def __getattr__(self, name: str) -> Any:
        return getattr(self.base, name)


def _record(
    clip: dict[str, Any], args: argparse.Namespace, pipeline: Any, dataset: str
) -> dict[str, Any] | None:
    clip_id = clip["clip_id"]
    if not isinstance(clip_id, str) or not _CLIP_ID.fullmatch(clip_id):
        raise ValueError("invalid clip id")
    started = time.perf_counter()
    # Null: this clip had no completed call of the stage (never reached, or it raised).
    _LOCAL.recognition_seconds = _LOCAL.alignment_seconds = None
    binding = {
        "dataset_fingerprint": dataset,
        "source_sha256": clip["source_sha256"].lower(),
    }
    reference_id: dict[str, str] = {}
    try:
        path = args.clips_dir / f"{clip_id}.wav"
        with path.open("rb") as source:
            if hashlib.file_digest(source, "sha256").hexdigest() != binding["source_sha256"]:
                raise _SourceIdentityMismatch("clip audio identity mismatch")
        samples, info = _wav_samples(path)
        duration = info.frames / info.rate
        words: list[dict[str, Any]] = []
        transcript: str | None = None
        bounded = False
        if args.mode == "asr":
            assessment, result = analyze_clip(
                SegmentKey("speech-reference", clip_id),
                samples,
                duration,
                pipeline,
                lambda: False,
            )
            kind = assessment.kind.value
            bounded = assessment.bounded_output
            transcript = None if result is None else result.transcript
            if result is not None:
                words = [
                    {"word": w.text, "start": w.start, "end": w.end}
                    for w in result.words
                ]
        else:
            annotation = load_annotation(args.annotations / f"{clip_id}.json", duration)
            if annotation["clip_id"] != clip_id:
                raise ValueError("annotation id mismatch")
            clip_binding(annotation, clip, dataset)
            reference_id["reference_fingerprint"] = fingerprint(annotation)
            if (
                annotation["status"] != "complete"
                or annotation["content"] != "speech"
                or annotation["language"] != "english"
            ):
                return None
            reference = annotation["words"]
            if duration > pipeline.aligner.max_clip_seconds:
                kind = SpeechAssessmentKind.NOT_ASSESSED.value
                words = []
                transcript = ""
            else:
                if getattr(args, "aligner_backend", "wav2vec2") == "nemo_int8":
                    from muteinous.infrastructure.inference.nemo_ctc import (
                        normalize_word,
                    )
                else:
                    from muteinous.infrastructure.inference.wav2vec2 import (
                        normalize_word,
                    )

                aligned_input = tuple(
                    normalize_word(word["text"]) or "" for word in reference
                )
                if any(not word for word in aligned_input):
                    raise ValueError("unsupported reference word")
                aligned = pipeline.aligner.align(samples, aligned_input, lambda: False)
                if len(aligned) != len(reference):
                    raise ValueError("aligner word count mismatch")
                kind = SpeechAssessmentKind.SPEECH_RECOGNIZED.value
                transcript = " ".join(word["text"] for word in reference)
                words = [
                    {"word": original["text"], "start": timing.start, "end": timing.end}
                    for original, timing in zip(reference, aligned, strict=True)
                ]
        return {
            "schema": 1,
            "clip_id": clip_id,
            **binding,
            **reference_id,
            "mode": args.mode,
            "assessment_kind": kind,
            "transcript": transcript,
            "words": words,
            "bounded_output": bounded,
            "duration_seconds": duration,
            "recognition_seconds": _LOCAL.recognition_seconds,
            "alignment_seconds": _LOCAL.alignment_seconds,
            "elapsed_seconds": time.perf_counter() - started,
        }
    except Exception as error:
        record = {
            "schema": 1,
            "clip_id": clip_id,
            **reference_id,
            "mode": args.mode,
            "assessment_kind": SpeechAssessmentKind.FAILED.value,
            "transcript": None,
            "words": [],
            "bounded_output": False,
            "duration_seconds": None,
            "recognition_seconds": _LOCAL.recognition_seconds,
            "alignment_seconds": _LOCAL.alignment_seconds,
            "elapsed_seconds": time.perf_counter() - started,
            "failure_code": (
                _SOURCE_IDENTITY_MISMATCH
                if isinstance(error, _SourceIdentityMismatch) else _FAILED
            ),
        }
        if not isinstance(error, _SourceIdentityMismatch):
            record.update(binding)
        return record


def _run_unlocked(
    args: argparse.Namespace,
    pipeline_factory: Callable[[argparse.Namespace], Any] | None = None,
) -> int:
    clips_dir = args.clips_dir.resolve()
    output = args.out.resolve()
    protected = [clips_dir, _REPO_ROOT, args.manifest.resolve()]
    if args.annotations is not None:
        protected.append(args.annotations.resolve())
    if any(output.is_relative_to(path) or path.is_relative_to(output) for path in protected):
        raise ValueError("--out must be disjoint from repository and inputs")
    if output.exists() and (not output.is_dir() or any(output.iterdir())):
        raise ValueError("use a new empty hypothesis output directory")
    manifest = load_manifest(args.manifest)
    dataset = fingerprint(manifest)
    for clip in manifest["clips"]:
        path = clips_dir / f"{clip['clip_id']}.wav"
        with path.open("rb") as source:
            if hashlib.file_digest(source, "sha256").hexdigest() != clip["source_sha256"].lower():
                raise ValueError("clip audio identity mismatch")
    output.mkdir(parents=True, exist_ok=True)
    if pipeline_factory is None:
        pipeline = _build_selected_pipeline(args)
    else:
        pipeline = pipeline_factory(args)
    timed = _TimedPipeline(pipeline)
    started = time.perf_counter()
    clips = manifest["clips"]
    if args.workers == 1:
        records = [_record(clip, args, timed, dataset) for clip in clips]
    else:
        with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as pool:
            records = list(pool.map(lambda clip: _record(clip, args, timed, dataset), clips))
    records = [record for record in records if record is not None]
    with (output / "hypotheses.jsonl").open("x", encoding="utf-8") as destination:
        for record in records:
            destination.write(json.dumps(record, ensure_ascii=False, allow_nan=False) + "\n")
    run_record = {
        "schema": 1,
        "dataset_fingerprint": dataset,
        "hypotheses_id": hashlib.sha256((output / "hypotheses.jsonl").read_bytes()).hexdigest(),
        "mode": args.mode,
        "peak_working_set_bytes": _memory_peak_bytes(),
        "total_wall_seconds": time.perf_counter() - started,
        "workers": args.workers,
        "threads": args.threads,
        "platform": platform.platform(),
        "preparation_identity": PREPARATION_IDENTITY,
        "model_identities": {
            "recognizer": dict(pipeline.recognizer.identity),
            "aligner": dict(pipeline.aligner.identity),
        },
        "aligner_backend": getattr(args, "aligner_backend", "wav2vec2"),
    }
    with (output / "run.json").open("x", encoding="utf-8") as destination:
        destination.write(json.dumps(run_record, indent=2, allow_nan=False) + "\n")
    counts: dict[str, int] = {}
    for record in records:
        counts[record["assessment_kind"]] = counts.get(record["assessment_kind"], 0) + 1
    print(json.dumps({"counts": counts}, sort_keys=True))
    return 0


def run(
    args: argparse.Namespace,
    pipeline_factory: Callable[[argparse.Namespace], Any] | None = None,
) -> int:
    if args.mode != "reference-aligned":
        return _run_unlocked(args, pipeline_factory)
    with record_lock(args.annotations):
        return _run_unlocked(args, pipeline_factory)


if __name__ == "__main__":
    try:
        sys.exit(run(_arguments()))
    except Exception:
        print("hypothesis run failed", file=sys.stderr)
        sys.exit(2)
