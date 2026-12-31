"""Typed observations emitted by workflow operations."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum
from typing import TypeAlias

from muteinous.core.filtering.judgment import JudgeIdentity, JudgeSetupBlocker
from muteinous.core.filtering.overrides import OverrideApplication
from muteinous.core.scan import ScanResult
from muteinous.infrastructure.jobs.queue import JobSnapshot


class ProblemKind(StrEnum):
    DECODER_UNAVAILABLE = "decoder-unavailable"
    RESULTS_UNAVAILABLE = "results-unavailable"
    KEY_NOT_SAVED = "key-not-saved"
    SCAN_RESULTS_UNREADABLE = "scan-results-unreadable"
    SCAN_NOT_SAVED = "scan-not-saved"
    SPEECH_NOT_RUN = "speech-not-run"
    SPEECH_JOB_FAILED = "speech-job-failed"
    SPEECH_RESULTS_UNREADABLE = "speech-results-unreadable"
    SAVED_RESULTS_OUTDATED = "saved-results-outdated"
    SPEECH_NOT_SAVED = "speech-not-saved"
    CHOICE_STORE_UNAVAILABLE = "choice-store-unavailable"
    CHOICES_UNREADABLE = "choices-unreadable"
    RESET_ID_MISSING = "reset-id-missing"
    RESET_FAILED = "reset-failed"
    FILTERING_UNREADABLE = "filtering-unreadable"
    FILTERING_NOT_SAVED = "filtering-not-saved"
    FILTERING_JOB_FAILED = "filtering-job-failed"
    CHOICE_ID_MISSING = "choice-id-missing"
    CHOICE_NOT_SAVED = "choice-not-saved"
    CHOICE_NOT_EVALUATED = "choice-not-evaluated"
    REVIEW_OUTDATED = "review-outdated"
    EDIT_BASIS_UNREADABLE = "edit-basis-unreadable"
    EDIT_BASIS_NOT_SAVED = "edit-basis-not-saved"
    GAME_STAMP_UNAVAILABLE = "game-stamp-unavailable"


@dataclass(frozen=True, slots=True)
class Problem:
    kind: ProblemKind
    detail: str = ""

    @property
    def failed(self) -> bool:
        return self.kind not in {
            ProblemKind.DECODER_UNAVAILABLE,
            ProblemKind.KEY_NOT_SAVED,
            ProblemKind.SCAN_RESULTS_UNREADABLE,
            ProblemKind.SPEECH_RESULTS_UNREADABLE,
            ProblemKind.SAVED_RESULTS_OUTDATED,
            ProblemKind.FILTERING_UNREADABLE,
            ProblemKind.EDIT_BASIS_UNREADABLE,
        }


@dataclass(frozen=True, slots=True)
class JobProgress:
    snapshot: JobSnapshot
    final: bool


@dataclass(frozen=True, slots=True)
class ScanFinished:
    scan: ScanResult


@dataclass(frozen=True, slots=True)
class WorkerNote:
    note: str


@dataclass(frozen=True, slots=True)
class SpeechFinished:
    reused: int
    recognized: int
    without_transcript: int


@dataclass(frozen=True, slots=True)
class JudgeReady:
    identity: JudgeIdentity


@dataclass(frozen=True, slots=True)
class JudgeUnavailable:
    blocker: JudgeSetupBlocker | None
    detail: str


@dataclass(frozen=True, slots=True)
class ChoicesApplied:
    application: OverrideApplication


@dataclass(frozen=True, slots=True)
class FilteringFinished:
    reused: int
    judged: int
    applied: int
    not_applied: int


Event: TypeAlias = (
    Problem
    | JobProgress
    | ScanFinished
    | WorkerNote
    | SpeechFinished
    | JudgeReady
    | JudgeUnavailable
    | ChoicesApplied
    | FilteringFinished
)
Observer: TypeAlias = Callable[[Event], None]
