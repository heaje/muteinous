"""Narrow contracts shared by speech-analysis stages."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any, Protocol, TypeAlias

import numpy as np
from numpy.typing import NDArray

from muteinous.models.speech import WordTiming

ANALYSIS_RATE = 16000
Samples: TypeAlias = NDArray[np.float32]
Cancelled: TypeAlias = Callable[[], bool]
Identity: TypeAlias = Mapping[str, Any]


class AnalysisCancelled(Exception):
    """A cooperative speech-analysis operation was cancelled."""


class ClipAnalysisError(Exception):
    """A provider failure attributable to the current audio clip."""


@dataclass(frozen=True, slots=True)
class Recognition:
    transcript: str
    words: tuple[str, ...]


class Recognizer(Protocol):
    identity: Identity
    max_clip_seconds: float

    def recognize(self, samples: Samples, cancelled: Cancelled) -> Recognition: ...


class Aligner(Protocol):
    identity: Identity
    max_clip_seconds: float

    def align(
        self, samples: Samples, words: tuple[str, ...], cancelled: Cancelled
    ) -> tuple[WordTiming, ...]: ...


class SpeechGate(Protocol):
    identity: Identity

    def has_speech(self, samples: Samples) -> bool: ...


class NoOpGate:
    identity: Identity = {"gate": "none"}

    def has_speech(self, samples: Samples) -> bool:
        return True
