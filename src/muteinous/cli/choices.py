from __future__ import annotations

import argparse

from muteinous.workflow.choices import ChoiceRequest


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
