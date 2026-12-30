"""CLI parsing and persistence for contextual occurrence choices."""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from pathlib import Path

from muteinous.core.filtering.judgment import ModelDecision
from muteinous.core.filtering.overrides import (
    ContextualOverride,
    OccurrenceBinding,
    OverrideApplication,
    apply_overrides,
    contextual_override,
)
from muteinous.core.filtering.results import FilteringEvaluation
from muteinous.infrastructure.persistence.contextual_overrides import (
    load_overrides,
    update_overrides,
)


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


def _choice_id(value: str) -> str:
    if len(value) != 12 or any(
        character not in "0123456789abcdef" for character in value
    ):
        raise argparse.ArgumentTypeError(
            "ID must be 12 lowercase hexadecimal characters"
        )
    return value


def add_choice_arguments(parser: argparse.ArgumentParser) -> None:
    """Register repeatable choice arguments and reject cross-option conflicts."""
    parser.add_argument("--censor", type=_choice_id, action="append", default=[])
    parser.add_argument("--keep", type=_choice_id, action="append", default=[])
    parser.add_argument("--reset", type=_choice_id, action="append", default=[])


def choice_request(
    args: argparse.Namespace, parser: argparse.ArgumentParser
) -> ChoiceRequest:
    request = ChoiceRequest(
        tuple(dict.fromkeys(args.censor)),
        tuple(dict.fromkeys(args.keep)),
        tuple(dict.fromkeys(args.reset)),
    )
    groups = (set(request.censor), set(request.keep), set(request.reset))
    if any(
        groups[left] & groups[right]
        for left in range(3)
        for right in range(left + 1, 3)
    ):
        parser.error("the same ID cannot be used with different choice options")
    return request


def load_and_reset(
    root: Path,
    content_id: str,
    request: ChoiceRequest,
) -> tuple[tuple[ContextualOverride, ...], bool, bool]:
    """Load records and apply requested resets; return records/saved/error."""
    records = load_overrides(root)
    removals: list[OccurrenceBinding] = []
    missing = False
    for identifier in request.reset:
        matches = tuple(
            item
            for item in records
            if item.binding.content_id == content_id
            and item.binding.input_sha256.startswith(identifier)
        )
        if not matches:
            print(f"No contextual choice found for reset ID {identifier}.")
            missing = True
            continue
        removals.extend(item.binding for item in matches)
    if removals:
        records = update_overrides(root, remove=tuple(removals))
    return records, bool(removals), missing


def save_requested(
    root: Path,
    evaluation: FilteringEvaluation,
    request: ChoiceRequest,
    records: tuple[ContextualOverride, ...],
) -> tuple[tuple[ContextualOverride, ...], bool, bool]:
    """Persist requested choices that match current model decisions."""
    additions: list[ContextualOverride] = []
    missing = False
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
            print(f"No current model decision found for choice ID {identifier}.")
            missing = True
            continue
        for item in matches:
            additions.append(
                contextual_override(evaluation.result, item, censor=censor)
            )
    if additions:
        records = update_overrides(root, add=tuple(additions))
    changed = bool(additions)
    return records, changed, missing


def apply_and_report(
    evaluation: FilteringEvaluation,
    records: tuple[ContextualOverride, ...],
) -> OverrideApplication:
    application = apply_overrides(evaluation, records)
    for inactive in application.inactive:
        identifier = inactive.binding.input_sha256[:12]
        print(
            f"Choice {identifier} segment={inactive.binding.segment_id} "
            f"entry={inactive.entry_id} {'censor' if inactive.censor else 'keep'} not applied; "
            f"sound, transcript, or word settings differ; use --reset {identifier}."
        )
    for applied in application.occurrences:
        if applied.override is not None and applied.saved.input_sha256 is not None:
            print(
                f"Choice {applied.saved.input_sha256[:12]} "
                f"{'censor' if applied.override.censor else 'keep'} applied."
            )
    return application
