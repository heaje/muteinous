"""Workflow persistence for requested contextual occurrence choices."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from muteinous.core.filtering.judgment import ModelDecision
from muteinous.core.filtering.overrides import (
    ContextualOverride,
    OccurrenceBinding,
    contextual_override,
)
from muteinous.core.filtering.results import FilteringEvaluation
from muteinous.infrastructure.persistence.contextual_overrides import (
    load_overrides,
    update_overrides,
)
from muteinous.workflow.events import Problem, ProblemKind


@dataclass(frozen=True, slots=True)
class ChoiceRequest:
    censor: tuple[str, ...]
    keep: tuple[str, ...]
    reset: tuple[str, ...]

    @property
    def changes(self) -> bool:
        return bool(self.censor or self.keep or self.reset)

    @property
    def needs_evaluation(self) -> bool:
        return bool(self.censor or self.keep)


def load_and_reset(
    root: Path,
    content_id: str,
    request: ChoiceRequest,
    report: Callable[[Problem], None] = lambda _problem: None,
) -> tuple[tuple[ContextualOverride, ...], bool]:
    """Load records and apply requested resets; return records and save status."""
    records = load_overrides(root)
    removals: list[OccurrenceBinding] = []
    for identifier in request.reset:
        matches = tuple(
            item
            for item in records
            if item.binding.content_id == content_id
            and item.binding.input_sha256.startswith(identifier)
        )
        if not matches:
            report(Problem(ProblemKind.RESET_ID_MISSING, identifier))
            continue
        removals.extend(item.binding for item in matches)
    if removals:
        records = update_overrides(root, remove=tuple(removals))
    return records, bool(removals)


def save_requested(
    root: Path,
    evaluation: FilteringEvaluation,
    request: ChoiceRequest,
    records: tuple[ContextualOverride, ...],
    report: Callable[[Problem], None] = lambda _problem: None,
) -> tuple[tuple[ContextualOverride, ...], bool]:
    """Persist requested choices that match current model decisions."""
    additions: list[ContextualOverride] = []
    for identifier, censor in (
        *((identifier, True) for identifier in request.censor),
        *((identifier, False) for identifier in request.keep),
    ):
        matches = tuple(
            item
            for item in evaluation.result.occurrences
            if item.input_sha256 is not None
            and item.input_sha256.startswith(identifier)
            and isinstance(item.outcome, ModelDecision)
        )
        if not matches:
            report(Problem(ProblemKind.CHOICE_ID_MISSING, identifier))
            continue
        for item in matches:
            additions.append(
                contextual_override(evaluation.result, item, censor=censor)
            )
    if additions:
        records = update_overrides(root, add=tuple(additions))
    changed = bool(additions)
    return records, changed
