"""Bounded whisper.cpp CLI wrapper.

Placement is inferred from whisper.cpp log output, a fragile and unqualified
signal that should be revisited if the upstream logging contract changes.
"""

from __future__ import annotations

import hashlib
import json
import re
import tempfile
import wave
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from muteinous.core.speech.stages import (
    AnalysisCancelled,
    Cancelled,
    Recognition,
    Samples,
)

from .execution import ExecutionOutcome, run_process
from .models import ResolvedModel
from .wav2vec2 import PlacementError

HELP_FLAGS = (
    "--model",
    "--file",
    "--language",
    "--output-json",
    "--output-file",
    "--max-context",
    "--device",
)


class WhisperToolError(RuntimeError):
    """The whisper.cpp tool failed, timed out, or was cancelled."""


@dataclass(frozen=True, slots=True)
class ValidatedWhisperTool:
    command_prefix: tuple[str, ...]
    executable_sha256: str
    device_count: int


def _successful(outcome: ExecutionOutcome, phase: str) -> None:
    if outcome.cancelled:
        raise AnalysisCancelled(f"whisper.cpp {phase} cancelled")
    if outcome.timed_out:
        raise WhisperToolError(f"whisper.cpp {phase} timed out")
    if outcome.launch_error is not None or outcome.exit_code != 0:
        raise WhisperToolError(f"whisper.cpp {phase} failed")


def _wav(path: Path, samples: Samples) -> None:
    values = np.clip(np.asarray(samples, dtype=np.float32), -1, 1)
    pcm = np.rint(values * 32767).astype("<i2")
    with wave.open(str(path), "wb") as output:
        output.setnchannels(1)
        output.setsampwidth(2)
        output.setframerate(16000)
        output.writeframes(pcm.tobytes())


def probe_whisper_tool(
    command_prefix: Sequence[str],
    executable: Path,
    model: ResolvedModel,
    scratch: Path,
    cancelled: Cancelled,
) -> ValidatedWhisperTool:
    hasher = hashlib.sha256()
    with executable.open("rb") as stream:
        while chunk := stream.read(1024 * 1024):
            hasher.update(chunk)
    prefix = tuple(command_prefix)
    help_result = run_process(
        (*prefix, "--help"),
        cwd=scratch,
        cancelled=cancelled,
        timeout=15,
        output_limit=256_000,
    )
    _successful(help_result, "help probe")
    help_text = (help_result.stdout + help_result.stderr).decode(
        "utf-8", errors="replace"
    )
    if any(flag not in help_text for flag in HELP_FLAGS):
        raise WhisperToolError("whisper.cpp help lacks required CLI flags")
    wav_path = scratch / "whisper-probe.wav"
    _wav(wav_path, np.zeros(16000, dtype=np.float32))
    try:
        outcome = run_process(
            (
                *prefix,
                "--model",
                str(model.files[0]),
                "--file",
                str(wav_path),
                "--language",
                "en",
                "--device",
                "0",
            ),
            cwd=scratch,
            cancelled=cancelled,
            timeout=90,
            output_limit=256_000,
        )
        _successful(outcome, "Vulkan probe")
        logs = outcome.stderr.decode("utf-8", errors="replace")
        if "whisper_backend_init_gpu: no GPU found" in logs:
            raise PlacementError("whisper.cpp fell back because no GPU was found")
        devices = [
            int(index)
            for index, _name in re.findall(r"ggml_vulkan: (\d+) = (.+)", logs)
        ]
        if not devices:
            raise PlacementError("whisper.cpp did not enumerate Vulkan devices")
        return ValidatedWhisperTool(prefix, hasher.hexdigest(), len(devices))
    finally:
        wav_path.unlink(missing_ok=True)


class WhisperCppRecognizer:
    max_clip_seconds = 120.0

    def __init__(
        self,
        tool: ValidatedWhisperTool,
        model: ResolvedModel,
        device_id: int,
        scratch_dir: Path,
        threads: int,
    ) -> None:
        self.tool, self.model, self.device_id, self.scratch_dir, self.threads = (
            tool,
            model,
            device_id,
            scratch_dir,
            threads,
        )
        self.identity = {
            "engine": "whisper.cpp-vulkan",
            "version": "1.9.6",
            "tool_sha256": tool.executable_sha256,
            "model": model.manifest.model_id,
            "revision": model.manifest.revision,
            "precision": "q5_0",
            "language": "en",
            "decoding": {"max_context": 0, "gpu": True},
        }

    def recognize(self, samples: Samples, cancelled: Cancelled) -> Recognition:
        if cancelled():
            raise AnalysisCancelled("whisper.cpp recognition cancelled")
        with tempfile.TemporaryDirectory(
            prefix="speech-", dir=self.scratch_dir
        ) as directory:
            scratch = Path(directory)
            audio, output = scratch / "input.wav", scratch / "result"
            _wav(audio, samples)
            outcome = run_process(
                (
                    *self.tool.command_prefix,
                    "--model",
                    str(self.model.files[0]),
                    "--file",
                    str(audio),
                    "--language",
                    "en",
                    "--device",
                    str(self.device_id),
                    "--threads",
                    str(self.threads),
                    "--max-context",
                    "0",
                    "--output-json",
                    "--output-file",
                    str(output),
                ),
                cwd=scratch,
                cancelled=cancelled,
                timeout=max(90, len(samples) / 16000 * 4),
                output_limit=256_000,
            )
            _successful(outcome, "recognition")
            expected = (
                rf"whisper_backend_init_gpu: using Vulkan{self.device_id} backend"
            )
            if (
                re.search(expected, outcome.stderr.decode("utf-8", errors="replace"))
                is None
            ):
                raise PlacementError(
                    "whisper.cpp did not use the selected Vulkan device"
                )
            data = json.loads(output.with_suffix(".json").read_text(encoding="utf-8"))
            transcript = " ".join(
                str(segment.get("text", "")) for segment in data["transcription"]
            ).strip()
            return Recognition(transcript, tuple(transcript.split()))
