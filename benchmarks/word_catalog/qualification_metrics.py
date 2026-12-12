"""Numerical gates for the revised project-catalog protocol.

Counts are explicit inputs, not evidence of a formal run. This module cannot
admit a catalog. Formal freeze, isolation, source validation and manual gates
must be established separately.
"""

from __future__ import annotations

from dataclasses import dataclass

from score import wilson

RECALL_THRESHOLDS = {
    "severe": 0.95,
    "slur": 0.95,
    "strong": 0.95,
    "moderate": 0.95,
    "mild": 0.90,
    "deity": 0.95,
}
REGIONAL_THRESHOLD = 0.90
REGIONAL_SCOPES = ("us", "ca", "uk-ie", "au-nz", "za")
MIN_REPORTABLE = 40


@dataclass(frozen=True)
class Counts:
    hits: int
    total: int

    def __post_init__(self) -> None:
        if (
            type(self.hits) is not int
            or type(self.total) is not int
            or not 0 <= self.hits <= self.total
        ):
            raise ValueError("invalid metric counts")

    def proportion(self, threshold: float, *, lower_bound: bool, minimum: int = 40) -> dict:
        rate = self.hits / self.total if self.total >= minimum else None
        interval = wilson(self.hits, self.total) if rate is not None else {"low": None, "high": None}
        value = interval["low"] if lower_bound else rate
        return {
            "hits": self.hits,
            "n": self.total,
            "rate": rate,
            "wilson95": interval,
            "threshold": threshold,
            "method": "wilson95-lower" if lower_bound else "point",
            "status": "insufficient" if value is None else "pass" if value >= threshold else "fail",
        }


def recall_gates(counts: dict[str, Counts], region_counts: dict[str, Counts]) -> dict:
    """Report every required cell, including absent and insufficient ones."""
    empty = Counts(0, 0)
    return {
        "overall": {
            name: counts.get(name, empty).proportion(threshold, lower_bound=True)
            for name, threshold in RECALL_THRESHOLDS.items()
        },
        "regional": {
            name: region_counts.get(name, empty).proportion(REGIONAL_THRESHOLD, lower_bound=True)
            for name in REGIONAL_SCOPES
        },
    }


def variant_gate(counts: Counts) -> dict:
    return counts.proportion(0.95, lower_bound=True)


def contextual_gates(tp: int, fp: int, fn: int) -> dict:
    if any(type(n) is not int or n < 0 for n in (tp, fp, fn)):
        raise ValueError("invalid confusion counts")
    return {
        "recall": Counts(tp, tp + fn).proportion(0.90, lower_bound=True),
        "precision": Counts(tp, tp + fp).proportion(0.70, lower_bound=False),
    }


def severity_gates(exact: int, within_one: int, compared: int) -> dict:
    if exact > within_one:
        raise ValueError("exact matches must be within one tier")
    return {
        "exact": Counts(exact, compared).proportion(0.70, lower_bound=False, minimum=1),
        "within_one": Counts(within_one, compared).proportion(0.95, lower_bound=False, minimum=1),
    }


def false_positive_gates(
    words: Counts, sentence_hits: int, tokens: int, substring_traps: Counts
) -> dict:
    """One source only; caller must evaluate synthetic and PD separately."""
    if any(type(n) is not int or n < 0 for n in (sentence_hits, tokens)):
        raise ValueError("invalid sentence counts")
    word_rate = words.hits / words.total if words.total >= MIN_REPORTABLE else None
    sentence_rate = 1000 * sentence_hits / tokens if tokens else None
    return {
        "words": {
            "hits": words.hits, "n": words.total, "rate": word_rate,
            "wilson95": wilson(words.hits, words.total) if word_rate is not None else {"low": None, "high": None},
            "status": "insufficient" if word_rate is None else "pass" if word_rate <= 0.01 else "fail",
        },
        "sentences": {
            "hits": sentence_hits, "tokens": tokens, "rate_per_1000": sentence_rate,
            "status": "insufficient" if sentence_rate is None else "pass" if sentence_rate <= 1 else "fail",
        },
        "substring_traps": {
            "hits": substring_traps.hits, "n": substring_traps.total,
            "status": "insufficient" if not substring_traps.total else "pass" if not substring_traps.hits else "fail",
        },
    }
