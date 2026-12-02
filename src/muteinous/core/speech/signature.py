"""Deterministic speech-analysis validity identity."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from typing import Any

from .stages import Aligner, Recognizer, SpeechGate


@dataclass(frozen=True, slots=True)
class AnalysisSignature:
    canonical_json: str
    sha256: str


def analysis_signature(
    recognizer: Recognizer,
    aligner: Aligner,
    gate: SpeechGate,
    *,
    limits: dict[str, Any],
    audio_preparation: dict[str, Any],
) -> AnalysisSignature:
    payload = {
        "recognizer": dict(recognizer.identity),
        "aligner": dict(aligner.identity),
        "gate": dict(gate.identity),
        "limits": limits,
        "audio_preparation": audio_preparation,
        "effective_language": recognizer.identity.get("language"),
    }
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    return AnalysisSignature(canonical, hashlib.sha256(canonical.encode()).hexdigest())
