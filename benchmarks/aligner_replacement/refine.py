"""Offline scoring of fixed word-boundary refinement rules against human marks."""

from __future__ import annotations

import argparse
import csv
import json
import math
import statistics
import sys
import wave
from pathlib import Path
from typing import Any

import numpy as np
from evaluate import load_wav, normalize_word, privacy_check

LOCAL_HEADER = "local-only; do not publish without maintainer approval"
ALIGNERS = ("wav2vec2", "nemo_int8")
RULES = ("R0", "R1", "R2", "R3", "R4")
BEFORE_GRID_MS = (0, 50, 100, 150)
AFTER_GRID_MS = (0, 50, 100, 150, 200, 300)
SPLIT_MARGIN_PAIRS = ((0, 0), (50, 0), (100, 0), (150, 0), (150, 200), (150, 300))
SPLIT_NAMES = ("last_word", "mid_line")
TOLERANCE_SECONDS = 0.010
SAMPLE_RATE = 16000
FRAME_SAMPLES = 160
HOP_SAMPLES = 80


def _percentile(values: list[float], fraction: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    return ordered[max(0, math.ceil(fraction * len(ordered)) - 1)]


def _rounded(value: float | None) -> float | None:
    return None if value is None else round(value, 3)


def rms_frames(samples: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Return 10 ms RMS values and frame-center times at 5 ms hops."""
    values = np.asarray(samples, dtype=np.float64)
    if values.ndim != 1 or not np.isfinite(values).all():
        raise ValueError("energy input must be finite mono audio")
    if len(values) < FRAME_SAMPLES:
        return np.empty(0, dtype=np.float64), np.empty(0, dtype=np.float64)
    windows = np.lib.stride_tricks.sliding_window_view(values, FRAME_SAMPLES)[
        ::HOP_SAMPLES
    ]
    rms = np.sqrt(np.mean(np.square(windows), axis=1))
    centers = (
        np.arange(len(rms), dtype=np.float64) * HOP_SAMPLES + FRAME_SAMPLES / 2
    ) / SAMPLE_RATE
    return rms, centers


def _timed(span: Any, duration: float) -> bool:
    return (
        isinstance(span, (tuple, list))
        and len(span) == 2
        and all(
            isinstance(value, (int, float))
            and not isinstance(value, bool)
            and math.isfinite(float(value))
            for value in span
        )
        and 0 <= float(span[0]) < float(span[1]) <= duration
    )


def _neighbour_bounds(
    spans: list[tuple[float, float] | None], target_index: int, duration: float
) -> tuple[float, float]:
    previous = next(
        (
            spans[index][1]
            for index in range(target_index - 1, -1, -1)
            if spans[index] is not None
        ),
        0.0,
    )
    following = next(
        (
            spans[index][0]
            for index in range(target_index + 1, len(spans))
            if spans[index] is not None
        ),
        duration,
    )
    return float(previous), float(following)


def refinement_rules(
    spans: list[tuple[float, float] | None],
    target_index: int,
    duration: float,
    rms: np.ndarray,
    frame_centers: np.ndarray,
) -> dict[str, tuple[float, float]]:
    """Apply R0-R4 to one timed target and its complete aligned word sequence."""
    raw = spans[target_index]
    if raw is None or not _timed(raw, duration):
        raise ValueError("target span must be timed and within clip bounds")
    raw_start, raw_end = map(float, raw)
    previous_end, next_start = _neighbour_bounds(spans, target_index, duration)
    r1 = (raw_start, min(duration, next_start))
    r2 = (max(0.0, previous_end), min(duration, next_start))

    if not len(rms):
        return {
            "R0": (raw_start, raw_end),
            "R1": r1,
            "R2": r2,
            "R3": (
                min(raw_start, max(0.0, previous_end - 0.100)),
                max(raw_end, min(duration, next_start + 0.100)),
            ),
            "R4": (raw_start, raw_end),
        }

    inside = (frame_centers >= raw_start) & (frame_centers <= raw_end)
    if not inside.any():
        inside = (frame_centers + FRAME_SAMPLES / (2 * SAMPLE_RATE) >= raw_start) & (
            frame_centers - FRAME_SAMPLES / (2 * SAMPLE_RATE) <= raw_end
        )
    raw_median = float(np.median(rms[inside])) if inside.any() else 0.0
    noise_floor = float(np.percentile(rms, 5))
    threshold = max(0.1 * raw_median, 2.0 * noise_floor)

    # R3 extends outward to the first quiet frame, subject to neighbor limits.
    r3_start_limit = max(0.0, previous_end - 0.100)
    r3_end_limit = min(duration, next_start + 0.100)
    r3_start = r3_start_limit
    for energy, center in zip(rms[::-1], frame_centers[::-1], strict=True):
        if center >= raw_start:
            continue
        if center < r3_start_limit:
            break
        if energy < threshold:
            r3_start = max(r3_start_limit, float(center))
            break
    r3_end = r3_end_limit
    for energy, center in zip(rms, frame_centers, strict=True):
        if center < raw_end:
            continue
        if center > r3_end_limit:
            break
        if energy < threshold:
            r3_end = min(r3_end_limit, float(center))
            break
    r3 = (min(raw_start, r3_start), max(raw_end, r3_end))

    # R4 begins at the R2 limits and trims only quiet frames, never raw audio.
    r4_start_limit = min(raw_start, max(0.0, previous_end))
    r4_end_limit = max(raw_end, min(duration, next_start))
    r4_start = raw_start
    for energy, center in zip(rms, frame_centers, strict=True):
        if center < r4_start_limit:
            continue
        if center >= raw_start:
            break
        if energy >= threshold:
            r4_start = float(center)
            break
    r4_end = raw_end
    for energy, center in zip(rms[::-1], frame_centers[::-1], strict=True):
        if center > r4_end_limit:
            continue
        if center <= raw_end:
            break
        if energy >= threshold:
            r4_end = float(center)
            break
    r4 = (
        min(raw_start, max(r4_start_limit, r4_start)),
        max(raw_end, min(r4_end_limit, r4_end)),
    )
    return {
        "R0": (raw_start, raw_end),
        "R1": r1,
        "R2": r2,
        "R3": r3,
        "R4": r4,
    }


def _cover_and_extra(
    span: tuple[float, float],
    human: tuple[float, float],
    duration: float,
    before_ms: int = 0,
    after_ms: int = 0,
) -> tuple[bool, float, float, float]:
    start = max(0.0, span[0] - before_ms / 1000)
    end = min(duration, span[1] + after_ms / 1000)
    covered = (
        start <= human[0] + TOLERANCE_SECONDS and end >= human[1] - TOLERANCE_SECONDS
    )
    before_extra = max(0.0, min(end, human[0]) - start)
    after_extra = max(0.0, end - max(start, human[1]))
    return (
        covered,
        before_extra * 1000,
        after_extra * 1000,
        (before_extra + after_extra) * 1000,
    )


def score_rows(
    rows: list[dict[str, Any]],
) -> dict[str, Any]:
    """Return aggregate base, margin-grid, and budget metrics."""
    result: dict[str, Any] = {}
    for aligner in ALIGNERS:
        by_rule: dict[str, Any] = {}
        for rule in RULES:
            selected = [row for row in rows if aligner in row["rules"]]
            predictions = [row for row in selected]
            before_shortfall = [
                max(0.0, row["rules"][aligner][rule][0] - row["human"][0]) * 1000
                for row in predictions
            ]
            after_shortfall = [
                max(0.0, row["human"][1] - row["rules"][aligner][rule][1]) * 1000
                for row in predictions
            ]
            base_covered = []
            base_before = []
            base_after = []
            for row in predictions:
                covered, before, after, _total = _cover_and_extra(
                    row["rules"][aligner][rule],
                    row["human"],
                    row["duration"],
                )
                base_covered.append(covered)
                base_before.append(before)
                base_after.append(after)

            margin_grid: list[dict[str, Any]] = []
            for before_ms in BEFORE_GRID_MS:
                for after_ms in AFTER_GRID_MS:
                    covered_values = []
                    extras = []
                    for row in predictions:
                        covered, _before, _after, total = _cover_and_extra(
                            row["rules"][aligner][rule],
                            row["human"],
                            row["duration"],
                            before_ms,
                            after_ms,
                        )
                        covered_values.append(covered)
                        extras.append(total)
                    margin_grid.append(
                        {
                            "before_ms": before_ms,
                            "after_ms": after_ms,
                            "covered_count": sum(covered_values),
                            "coverage": (
                                sum(covered_values) / len(covered_values)
                                if covered_values
                                else None
                            ),
                            "extra_median_ms": _rounded(
                                statistics.median(extras) if extras else None
                            ),
                            "extra_p90_ms": _rounded(_percentile(extras, 0.90)),
                        }
                    )
            recommended: dict[str, Any] = {}
            for percentage in (90, 95):
                qualifying = [
                    point
                    for point in margin_grid
                    if point["coverage"] is not None
                    and point["coverage"] >= percentage / 100
                ]
                if not qualifying:
                    recommended[str(percentage)] = "none in grid"
                else:
                    choice = min(
                        qualifying,
                        key=lambda point: (
                            point["before_ms"] + point["after_ms"],
                            point["before_ms"],
                            point["after_ms"],
                        ),
                    )
                    recommended[str(percentage)] = choice
            by_rule[rule] = {
                "n": len(predictions),
                "covered_count": sum(base_covered),
                "coverage": (
                    sum(base_covered) / len(base_covered) if base_covered else None
                ),
                "start_shortfall_ms": {
                    "median": _rounded(statistics.median(before_shortfall))
                    if before_shortfall
                    else None,
                    "p90": _rounded(_percentile(before_shortfall, 0.90)),
                },
                "end_shortfall_ms": {
                    "median": _rounded(statistics.median(after_shortfall))
                    if after_shortfall
                    else None,
                    "p90": _rounded(_percentile(after_shortfall, 0.90)),
                },
                "extra_before_ms": {
                    "median": _rounded(statistics.median(base_before))
                    if base_before
                    else None,
                    "p90": _rounded(_percentile(base_before, 0.90)),
                },
                "extra_after_ms": {
                    "median": _rounded(statistics.median(base_after))
                    if base_after
                    else None,
                    "p90": _rounded(_percentile(base_after, 0.90)),
                },
                "margin_grid": margin_grid,
                "cheapest_coverage_pairs": recommended,
            }
        result[aligner] = by_rule
    budgets: dict[str, Any] = {}
    for aligner in ALIGNERS:
        budgets[aligner] = {}
        for rule in RULES:
            budgets[aligner][rule] = {}
            points = result[aligner][rule]["margin_grid"]
            for budget in (100, 200, 300):
                affordable = [
                    point
                    for point in points
                    if point["extra_median_ms"] is not None
                    and point["extra_median_ms"] <= budget
                ]
                best = max(
                    affordable,
                    key=lambda point: (
                        point["coverage"],
                        -(point["before_ms"] + point["after_ms"]),
                    ),
                    default=None,
                )
                budgets[aligner][rule][str(budget)] = (
                    {
                        "covered_count": best["covered_count"],
                        "coverage": best["coverage"],
                        "before_ms": best["before_ms"],
                        "after_ms": best["after_ms"],
                        "extra_median_ms": best["extra_median_ms"],
                        "extra_p90_ms": best["extra_p90_ms"],
                    }
                    if best is not None
                    else None
                )
    splits: dict[str, Any] = {}
    for aligner in ALIGNERS:
        splits[aligner] = {}
        for rule in RULES:
            splits[aligner][rule] = {}
            for margin_before, margin_after in SPLIT_MARGIN_PAIRS:
                margin_key = f"{margin_before}/{margin_after}"
                splits[aligner][rule][margin_key] = {}
                for split_name in SPLIT_NAMES:
                    last_word = split_name == "last_word"
                    subset = [
                        row
                        for row in rows
                        if aligner in row["rules"]
                        and row.get("last_word_target") is last_word
                    ]
                    covered_values = []
                    extras = []
                    for row in subset:
                        covered, _before, _after, total = _cover_and_extra(
                            row["rules"][aligner][rule],
                            row["human"],
                            row["duration"],
                            margin_before,
                            margin_after,
                        )
                        covered_values.append(covered)
                        extras.append(total)
                    splits[aligner][rule][margin_key][split_name] = {
                        "n": len(subset),
                        "covered_count": sum(covered_values),
                        "extra_median_ms": _rounded(
                            statistics.median(extras) if extras else None
                        ),
                    }
    return {
        "rules": result,
        "extra_audio_budgets": budgets,
        "last_word_split": splits,
    }


def _target_occurrence(
    words: tuple[str, ...],
    outputs: dict[str, tuple[Any, ...]],
    target_word: str,
    expected_spans: dict[str, list[float]],
) -> tuple[int | None, dict[str, float | None]]:
    target = normalize_word(target_word)
    candidates = [
        index for index, word in enumerate(words) if normalize_word(word) == target
    ]
    errors: dict[str, float | None] = {aligner: None for aligner in ALIGNERS}
    if not candidates:
        return None, errors

    def timing_error(index: int, aligner: str) -> float:
        timing = outputs[aligner][index]
        start, end = getattr(timing, "start", None), getattr(timing, "end", None)
        expected = expected_spans.get(aligner)
        if start is None or end is None or expected is None:
            return math.inf
        return max(abs(float(start) - expected[0]), abs(float(end) - expected[1]))

    chosen = min(
        candidates,
        key=lambda index: (
            sum(timing_error(index, aligner) for aligner in ALIGNERS),
            index,
        ),
    )
    for aligner in ALIGNERS:
        error = timing_error(chosen, aligner)
        errors[aligner] = error if math.isfinite(error) else None
    return chosen, errors


def run_refinement(
    out: Path,
    models_root: Path,
    nemo_dir: Path,
    marks_path: Path | None = None,
    threads: int = 4,
) -> dict[str, Any]:
    """Rerun production recognition/alignment then score only aggregate results."""
    from evaluate import backend_views

    from muteinous.infrastructure.inference.manifest import (
        PARAKEET_TDT_0_6B_V2_INT8,
        WAV2VEC2_BASE_960H_ONNX,
    )
    from muteinous.infrastructure.inference.models import ModelStore
    from muteinous.infrastructure.inference.nemo_ctc import NemoCtcAligner
    from muteinous.infrastructure.inference.parakeet import ParakeetRecognizer
    from muteinous.infrastructure.inference.wav2vec2 import Wav2Vec2Aligner

    key = json.loads((out / "key.json").read_text(encoding="utf-8"))
    marks_source = marks_path or out / "marks.final.json"
    marks = json.loads(marks_source.read_text(encoding="utf-8"))
    if not isinstance(marks, dict):
        raise ValueError("marks.final.json must be keyed by item")
    sheet_by_item: dict[str, str] = {}
    with (out / "sheet.csv").open(newline="", encoding="utf-8-sig") as stream:
        for row in csv.DictReader(stream):
            sheet_by_item.setdefault(row["item"], row["target_word"])
    items = key.get("items")
    if not isinstance(items, list) or len(items) != 30:
        raise ValueError("Expected exactly 30 key items")
    if set(marks) != {item["item"] for item in items}:
        raise ValueError("Final human marks must cover all 30 key items")

    store = ModelStore(models_root)
    views = backend_views(nemo_dir, nemo_dir)
    wav2vec2 = Wav2Vec2Aligner(
        store.resolve_active(WAV2VEC2_BASE_960H_ONNX), threads=threads
    )
    nemo = NemoCtcAligner(views["nemo-int8"], threads=threads)
    parakeet = ParakeetRecognizer(
        store.resolve_active(PARAKEET_TDT_0_6B_V2_INT8), threads=threads
    )
    aligners = {"wav2vec2": wav2vec2, "nemo_int8": nemo}

    score_rows_data: list[dict[str, Any]] = []
    mismatch_counts = {aligner: 0 for aligner in ALIGNERS}
    key_error_ms: dict[str, list[float]] = {aligner: [] for aligner in ALIGNERS}
    failures: dict[str, int] = {}
    unmatched = untimed_targets = 0
    target_occurrences = 0
    last_word_targets = 0
    human_lengths: list[float] = []
    for item in items:
        item_id = item["item"]
        target_word = item.get("target_word")
        sheet_word = sheet_by_item.get(item_id)
        if not isinstance(target_word, str) or sheet_word != target_word:
            failures["target_metadata_mismatch"] = (
                failures.get("target_metadata_mismatch", 0) + 1
            )
            continue
        mark = marks[item_id]
        start, end = mark.get("start"), mark.get("end")
        if (
            mark.get("skip") is True
            or isinstance(start, bool)
            or isinstance(end, bool)
            or not isinstance(start, (int, float))
            or not isinstance(end, (int, float))
            or not math.isfinite(float(start))
            or not math.isfinite(float(end))
            or not 0 <= float(start) < float(end)
        ):
            failures["invalid_or_skipped_mark"] = (
                failures.get("invalid_or_skipped_mark", 0) + 1
            )
            continue
        human = (float(start), float(end))
        path = out / "items" / item_id / "original.wav"
        try:
            samples, duration = load_wav(path)
            if human[1] > duration:
                raise ValueError("mark exceeds audio duration")
            recognition = parakeet.recognize(samples, lambda: False)
            words = tuple(recognition.transcript.split())
            outputs = {
                name: aligner.align(samples, words, lambda: False)
                for name, aligner in aligners.items()
            }
        except Exception as error:
            name = type(error).__name__
            failures[name] = failures.get(name, 0) + 1
            continue
        expected_spans = item.get("spans", {})
        target_index, errors = _target_occurrence(
            words, outputs, target_word, expected_spans
        )
        if target_index is None:
            unmatched += 1
            for aligner in ALIGNERS:
                mismatch_counts[aligner] += 1
            continue
        target_occurrences += 1
        last_word_targets += target_index == len(words) - 1
        human_lengths.append((human[1] - human[0]) * 1000)
        raw_spans: dict[str, tuple[float, float] | None] = {}
        for aligner in ALIGNERS:
            timing = outputs[aligner][target_index]
            raw_start = getattr(timing, "start", None)
            raw_end = getattr(timing, "end", None)
            if raw_start is None or raw_end is None:
                raw_spans[aligner] = None
                mismatch_counts[aligner] += 1
                continue
            span = (float(raw_start), float(raw_end))
            raw_spans[aligner] = span
            expected = expected_spans.get(aligner)
            difference = errors[aligner]
            if expected is None or difference is None:
                mismatch_counts[aligner] += 1
                continue
            key_error_ms[aligner].append(difference * 1000)
            if difference > 0.001:
                mismatch_counts[aligner] += 1
        if any(span is None for span in raw_spans.values()):
            untimed_targets += 1
            continue
        for aligner in ALIGNERS:
            timing_spans = [
                (
                    float(timing.start),
                    float(timing.end),
                )
                if getattr(timing, "start", None) is not None
                and getattr(timing, "end", None) is not None
                else None
                for timing in outputs[aligner]
            ]
            rms, frame_centers = rms_frames(samples)
            rule_spans = refinement_rules(
                timing_spans, target_index, duration, rms, frame_centers
            )
            score_rows_data.append(
                {
                    "aligner": aligner,
                    "human": human,
                    "duration": duration,
                    "last_word_target": target_index == len(words) - 1,
                    "rules": {aligner: rule_spans},
                }
            )

    scoring = score_rows(score_rows_data)
    bins = {
        "under_250_ms": sum(length < 250 for length in human_lengths),
        "250_to_499_ms": sum(250 <= length < 500 for length in human_lengths),
        "500_to_749_ms": sum(500 <= length < 750 for length in human_lengths),
        "750_to_999_ms": sum(750 <= length < 1000 for length in human_lengths),
        "1000_ms_or_more": sum(length >= 1000 for length in human_lengths),
    }
    return {
        "publication": LOCAL_HEADER,
        "items": len(items),
        "human_marked_items": len(marks),
        "target_occurrences_found": target_occurrences,
        "target_occurrences_unmatched": unmatched,
        "target_occurrences_untimed": untimed_targets,
        "key_span_reproduction": {
            aligner: {
                "mismatched_target_spans_over_1ms": mismatch_counts[aligner],
                "matched_target_spans": len(key_error_ms[aligner]),
                "absolute_boundary_error_ms_median": _rounded(
                    statistics.median(key_error_ms[aligner])
                    if key_error_ms[aligner]
                    else None
                ),
                "absolute_boundary_error_ms_p90": _rounded(
                    _percentile(key_error_ms[aligner], 0.90)
                ),
            }
            for aligner in ALIGNERS
        },
        "failures_by_type": failures,
        "human_word_length_ms": {
            "n": len(human_lengths),
            "median": _rounded(statistics.median(human_lengths))
            if human_lengths
            else None,
            "p90": _rounded(_percentile(human_lengths, 0.90)),
            "min": _rounded(min(human_lengths)) if human_lengths else None,
            "max": _rounded(max(human_lengths)) if human_lengths else None,
            "bins": bins,
        },
        "last_word_targets": last_word_targets,
        "scoring": scoring,
        "rule_notes": {
            "tolerance_ms": TOLERANCE_SECONDS * 1000,
            "rms_frame_ms": FRAME_SAMPLES * 1000 / SAMPLE_RATE,
            "rms_hop_ms": HOP_SAMPLES * 1000 / SAMPLE_RATE,
            "threshold": "max(0.1 * raw-span median RMS, 2 * clip 5th-percentile RMS)",
            "frame_time": "RMS frames are represented at their center times",
            "R1_definition": "end at next timed word start, else clip end",
            "R2_definition": "previous timed word end to R1 end, clip-bounded",
            "R3_definition": "quiet-point extension with 100 ms neighbor limits",
            "R4_definition": "R2 limits trimmed across quiet frames, never inside raw",
            "nemo_alternative_end": (
                "Equivalent to R1: the next word's first aligned token frame is "
                "the next timed word start; no duplicate rule scored."
            ),
        },
    }


def _fmt(value: float | int | None) -> str:
    return "—" if value is None else f"{value:.1f}"


def render_markdown(summary: dict[str, Any]) -> str:
    lines = [
        LOCAL_HEADER,
        "",
        (
            f"Re-aligned target occurrences: {summary['target_occurrences_found']} / "
            f"{summary['items']}; unmatched: {summary['target_occurrences_unmatched']}; "
            f"untimed: {summary['target_occurrences_untimed']}."
        ),
        (
            "Span reproduction mismatches (>1 ms): "
            + "; ".join(
                f"{aligner} {summary['key_span_reproduction'][aligner]['mismatched_target_spans_over_1ms']}"
                for aligner in ALIGNERS
            )
            + ". NeMo's raw target span is the `nemo_int8` result above."
        ),
        "",
        "### Human-reference and alignment checks",
        "",
        "| Measure | Result |",
        "|---|---:|",
        f"| Human word length median / p90 / min / max (ms) | "
        f"{_fmt(summary['human_word_length_ms']['median'])} / "
        f"{_fmt(summary['human_word_length_ms']['p90'])} / "
        f"{_fmt(summary['human_word_length_ms']['min'])} / "
        f"{_fmt(summary['human_word_length_ms']['max'])} |",
        f"| Targets that are last recognized word | "
        f"{summary['last_word_targets']} / {summary['target_occurrences_found']} |",
        "",
        "Human length bins (ms): "
        + ", ".join(
            f"{name}={count}"
            for name, count in summary["human_word_length_ms"]["bins"].items()
        )
        + ".",
        "",
        "### Base-rule scores (no added margins)",
        "",
        "| Aligner | Rule | n | Fully covered | Start shortfall med/p90 ms | "
        "End shortfall med/p90 ms | Extra before med/p90 ms | Extra after med/p90 ms |",
        "|---|---|---:|---:|---:|---:|---:|---:|",
    ]
    for aligner in ALIGNERS:
        for rule in RULES:
            row = summary["scoring"]["rules"][aligner][rule]
            lines.append(
                f"| {aligner} | {rule} | {row['n']} | "
                f"{row['covered_count']} ({_fmt(row['coverage'] * 100 if row['coverage'] is not None else None)}%) | "
                f"{_fmt(row['start_shortfall_ms']['median'])}/{_fmt(row['start_shortfall_ms']['p90'])} | "
                f"{_fmt(row['end_shortfall_ms']['median'])}/{_fmt(row['end_shortfall_ms']['p90'])} | "
                f"{_fmt(row['extra_before_ms']['median'])}/{_fmt(row['extra_before_ms']['p90'])} | "
                f"{_fmt(row['extra_after_ms']['median'])}/{_fmt(row['extra_after_ms']['p90'])} |"
            )
    lines.extend(
        [
            "",
            "### Corrected R3 coverage and budget results",
            "",
            "| Aligner | Base coverage | Cheapest 90% pair | Cheapest 95% pair | "
            "100 ms budget | 200 ms budget | 300 ms budget |",
            "|---|---:|---:|---:|---:|---:|---:|",
        ]
    )
    for aligner in ALIGNERS:
        rule = summary["scoring"]["rules"][aligner]["R3"]
        choices = rule["cheapest_coverage_pairs"]
        choice_text = []
        for target in ("90", "95"):
            choice = choices[target]
            if choice == "none in grid":
                choice_text.append("none")
            else:
                choice_text.append(
                    f"{choice['before_ms']}/{choice['after_ms']} "
                    f"({choice['covered_count']}/{rule['n']})"
                )
        budget_text = []
        for budget in (100, 200, 300):
            choice = summary["scoring"]["extra_audio_budgets"][aligner]["R3"][
                str(budget)
            ]
            if choice is None:
                budget_text.append("none")
            else:
                budget_text.append(
                    f"{choice['before_ms']}/{choice['after_ms']}: "
                    f"{choice['covered_count']}/{rule['n']}, "
                    f"{_fmt(choice['extra_median_ms'])} ms med "
                    f"({_fmt(choice['extra_p90_ms'])} p90)"
                )
        lines.append(
            f"| {aligner} | {rule['covered_count']}/{rule['n']} "
            f"({_fmt(rule['coverage'] * 100 if rule['coverage'] is not None else None)}%) | {choice_text[0]} | "
            f"{choice_text[1]} | " + " | ".join(budget_text) + " |"
        )
    lines.extend(
        [
            "",
            "### Last-word vs mid-line target split",
            "",
            "| Aligner | Rule | Margins before/after ms | Group | n | Covered | "
            "Median extra audio ms |",
            "|---|---|---:|---|---:|---:|---:|",
        ]
    )
    for aligner in ALIGNERS:
        for rule in RULES:
            for before_ms, after_ms in SPLIT_MARGIN_PAIRS:
                margin_key = f"{before_ms}/{after_ms}"
                for split_name, label in (
                    ("last_word", "LAST recognized word of line"),
                    ("mid_line", "MID-LINE"),
                ):
                    group = summary["scoring"]["last_word_split"][aligner][rule][
                        margin_key
                    ][split_name]
                    lines.append(
                        f"| {aligner} | {rule} | {margin_key} | {label} | "
                        f"{group['n']} | {group['covered_count']} | "
                        f"{_fmt(group['extra_median_ms'])} |"
                    )
    lines.extend(
        [
            "",
            "### Margin-grid coverage (%)",
            "",
            "| Aligner | Rule | Before ms \\ After ms | "
            + " | ".join(str(value) for value in AFTER_GRID_MS)
            + " |",
            "|---|---|---:|" + "|".join("---:" for _ in AFTER_GRID_MS) + "|",
        ]
    )
    for aligner in ALIGNERS:
        for rule in RULES:
            points = {
                (point["before_ms"], point["after_ms"]): point
                for point in summary["scoring"]["rules"][aligner][rule]["margin_grid"]
            }
            for before_ms in BEFORE_GRID_MS:
                values = []
                for after_ms in AFTER_GRID_MS:
                    point = points[(before_ms, after_ms)]
                    coverage = point["coverage"]
                    values.append("—" if coverage is None else f"{100 * coverage:.1f}%")
                lines.append(
                    f"| {aligner} | {rule} | {before_ms} | " + " | ".join(values) + " |"
                )
    lines.extend(
        [
            "",
            "### Cheapest margins reaching target coverage",
            "",
            "| Aligner | Rule | Target | Before / after ms | Covered | "
            "Extra audio median / p90 ms |",
            "|---|---|---:|---:|---:|---:|",
        ]
    )
    for aligner in ALIGNERS:
        for rule in RULES:
            for target in ("90", "95"):
                choice = summary["scoring"]["rules"][aligner][rule][
                    "cheapest_coverage_pairs"
                ][target]
                if choice == "none in grid":
                    lines.append(
                        f"| {aligner} | {rule} | {target}% | none in grid | — | — |"
                    )
                else:
                    lines.append(
                        f"| {aligner} | {rule} | {target}% | "
                        f"{choice['before_ms']} / {choice['after_ms']} | "
                        f"{choice['covered_count']} ({100 * choice['coverage']:.1f}%) | "
                        f"{_fmt(choice['extra_median_ms'])} / {_fmt(choice['extra_p90_ms'])} |"
                    )
    lines.extend(
        [
            "",
            "### Head-to-head coverage at matched median-extra-audio budgets",
            "",
            "| Aligner | Rule | Median extra budget ms | Best coverage | "
            "Before / after ms | Actual extra median / p90 ms |",
            "|---|---|---:|---:|---:|---:|",
        ]
    )
    for aligner in ALIGNERS:
        for rule in RULES:
            for budget in (100, 200, 300):
                best = summary["scoring"]["extra_audio_budgets"][aligner][rule][
                    str(budget)
                ]
                if best is None:
                    lines.append(f"| {aligner} | {rule} | {budget} | none | — | — |")
                else:
                    lines.append(
                        f"| {aligner} | {rule} | {budget} | "
                        f"{best['covered_count']} ({100 * best['coverage']:.1f}%) | "
                        f"{best['before_ms']} / {best['after_ms']} | "
                        f"{_fmt(best['extra_median_ms'])} / {_fmt(best['extra_p90_ms'])} |"
                    )
    lines.extend(
        [
            "",
            "Alternative NeMo end convention: the next word's first CTC token frame "
            "is its aligned start, so using that boundary for the preceding end is "
            "equivalent to R1; it is not scored twice.",
            "",
            "Rule frame conventions and thresholds are recorded in refine-summary.json.",
            "Extra audio outside a human span is not a measure of neighboring-word damage.",
        ]
    )
    return "\n".join(lines) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--models-root", type=Path, required=True)
    parser.add_argument("--nemo-dir", type=Path, required=True)
    parser.add_argument("--marks", type=Path)
    parser.add_argument("--threads", type=int, default=4)
    args = parser.parse_args()
    summary = run_refinement(
        args.out, args.models_root, args.nemo_dir, args.marks, args.threads
    )
    encoded = json.dumps(summary, indent=2, ensure_ascii=True) + "\n"
    markdown = render_markdown(summary)
    if not privacy_check(encoded) or not privacy_check(markdown):
        raise ValueError("Refinement summary failed the privacy check")
    (args.out / "refine-summary.json").write_text(encoded, encoding="utf-8")
    (args.out / "refine-summary.md").write_text(markdown, encoding="utf-8")
    print(markdown, end="")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, wave.Error) as error:
        print(f"error: {error}", file=sys.stderr)
        raise SystemExit(1) from error
