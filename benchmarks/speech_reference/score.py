"""Private-data speech scorer.

Tokens are case-folded Unicode alphanumeric runs, optionally including one
internal apostrophe; punctuation and underscores are discarded. Reference
annotation and hypothesis words are normalized to token lists; lists must
match exactly (including declared alternatives). Numeric strings are compared
as written; v1 does not expand digits into spelled-out number words. Vocal-effort
and sound-under-speech strata are not measured by this scorer in v1.
Fillers (``filler=true``) are ordinary scored reference words.

Sensitivity WER (``metrics.sensitivity_wer``) is a separate aggregate over all
complete English speech clips in ASR mode. A skipped (``gate-skipped``), silent or
failed result counts as deletions of its certain reference words; recognized
results use the headline alignment. ``not-assessed`` (over the clip limit) is
explicitly not scored. Uncertain words are excluded from its denominator.
Held-out ASR scoring raises ``ValueError`` when an eligible complete English speech
clip (120 s or less) has no hypothesis; pilot and reference-aligned coverage stay
descriptive.

Edit distance is word-level Levenshtein with deterministic backtrace; corpus
rates sum error/word counts rather than averaging clip rates. Uncertain
reference words are zero-cost wildcards and excluded from the WER denominator.
WER substitutions, deletions and insertions come only from recognition-eligible
English speech alignments; hypothesis words from non-speech or non-English clips
are reported separately as ``nonrecognition_insertions`` and never enter the WER
numerator or denominator.
Timing summaries use matched words only and are provisional differences from
one annotator's marks.

Duration coverage includes every scored record, including reference-aligned
not-assessed and failed records. Resource timing includes only measured elapsed
and stage durations supplied by records; excluded records do not contribute
WER or word-timing errors, and absent stage measurements are not inferred.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import subprocess
import sys
from collections import Counter, defaultdict
from pathlib import Path
from statistics import mean
from typing import Any

from schema import (
    clip_binding,
    fingerprint,
    load_annotation,
    load_manifest,
    overlap_classification,
    reference_binding,
    run_binding,
    speaker_classification,
)
from record_lock import record_lock

# Version of the aggregate output only (not annotation or run records). Schema 2
# reports alignment insertions separately from nonrecognition insertions, excludes
# legacy non-speech overlap flags from overlap strata, and refuses non-applicable
# successful reference-aligned records. Schema 1 aggregates on disk are not comparable.
AGGREGATE_SCHEMA = 2
# Frozen protocol scope: clips over this many seconds are not assessed (120 s).
PROTOCOL_ASSESSED_MAX_SECONDS = 120
TOKEN_RE = re.compile(r"[^\W_]+(?:['’][^\W_]+)?", re.UNICODE)
CLIP_ID_RE = re.compile(r"^c\d{4,}$")
FILLERS = frozenset(
    {"mm", "mhm", "hmm", "uh", "um", "yeah", "yes", "okay", "ok", "ah", "oh", "huh"}
)
FILLER_TOKENS = frozenset((filler,) for filler in FILLERS)
RUN_MODES = frozenset({"asr", "reference-aligned"})
# Sensitivity WER scope (criteria freeze, 2026-12-17). Kinds outside these sets
# are not part of the ASR contract and fail closed for English speech clips.
SENSITIVITY_RECOGNIZED_KINDS = frozenset({"speech-recognized", "no-speech-recognized"})
SENSITIVITY_DELETION_KINDS = frozenset({"gate-skipped", "silent", "failed"})
SENSITIVITY_KIND_FIELDS = (
    "speech-recognized",
    "no-speech-recognized",
    "gate-skipped",
    "silent",
    "failed",
)
SENSITIVITY_EXCLUSION_FIELDS = (
    "missing_hypothesis",
    "reference_aligned",
    "not_assessed",
    "non_speech_or_non_english",
)
RUN_FIELDS = (
    "peak_working_set_bytes",
    "total_wall_seconds",
    "workers",
    "threads",
    "platform",
    "preparation_identity",
    "model_identities",
)
FREE_TEXT_FIELDS = frozenset(
    {"label", "protocol_revision", "platform", "preparation_identity"}
)
FREE_TEXT_RE = re.compile(r"^[A-Za-z0-9._+-]{1,64}$")


def tokens(text: str) -> list[str]:
    return TOKEN_RE.findall(text.casefold())


def _normalize_hypotheses(words: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Normalize hypothesis words while retaining source indices for timing."""
    normalized = []
    for index, word in enumerate(words):
        if "_tokens" in word and "_original_index" in word:
            normalized.append(word)
            continue
        word_tokens = tokens(str(word["word"]))
        if word_tokens:
            normalized.append(
                {**word, "_tokens": word_tokens, "_original_index": index}
            )
    return normalized


def _compatible(ref: dict[str, Any], hyp_tokens: list[str]) -> bool:
    return hyp_tokens == ref["tokens"] or hyp_tokens in ref["alternatives"]


def _alignment(
    reference: list[dict[str, Any]], hypothesis: list[dict[str, Any]]
) -> tuple[dict[str, int], list[tuple[int, int]]]:
    """Return S/D/I counts and the exact-match pair indexes."""
    hypothesis = _normalize_hypotheses(hypothesis)
    n, m = len(reference), len(hypothesis)
    dp = [[0] * (m + 1) for _ in range(n + 1)]
    back = [[None] * (m + 1) for _ in range(n + 1)]
    for i in range(1, n + 1):
        dp[i][0], back[i][0] = (
            dp[i - 1][0] + (0 if reference[i - 1]["uncertain"] else 1),
            "D",
        )
    for j in range(1, m + 1):
        dp[0][j], back[0][j] = dp[0][j - 1] + 1, "I"
    for i in range(1, n + 1):
        for j in range(1, m + 1):
            r, h = reference[i - 1], hypothesis[j - 1]["_tokens"]
            match = r["uncertain"] or _compatible(r, h)
            choices = [
                (dp[i - 1][j - 1] + (not match), "M" if match else "S"),
                (dp[i - 1][j] + (not r["uncertain"]), "D"),
                (dp[i][j - 1] + 1, "I"),
            ]
            # Tie order is match/substitution, deletion, insertion.
            dp[i][j], back[i][j] = min(choices, key=lambda item: item[0])
    counts = {"substitutions": 0, "deletions": 0, "insertions": 0}
    pairs: list[tuple[int, int]] = []
    i, j = n, m
    while i or j:
        op = back[i][j]
        if op in ("M", "S"):
            if op == "S":
                counts["substitutions"] += 1
            else:
                pairs.append((i - 1, j - 1))
            i -= 1
            j -= 1
        elif op == "D":
            if not reference[i - 1]["uncertain"]:
                counts["deletions"] += 1
            i -= 1
        else:
            counts["insertions"] += 1
            j -= 1
    pairs.reverse()
    return counts, pairs


def _percentile(values: list[float], percentile: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    position = (len(ordered) - 1) * percentile / 100
    low = math.floor(position)
    high = math.ceil(position)
    return ordered[low] + (ordered[high] - ordered[low]) * (position - low)


def _distribution(values: list[float]) -> dict[str, float | None]:
    return {
        "median": _percentile(values, 50),
        "p90": _percentile(values, 90),
        "p95": _percentile(values, 95),
        "max": max(values) if values else None,
    }


def _summary(
    refs: list[dict[str, Any]],
    hyps: list[dict[str, Any]],
    pairs: list[tuple[int, int]] | None,
    mode: str,
    duration: float,
    aligned_hypothesis_count: int | None = None,
    hypothesis_population_count: int | None = None,
    normalized_hypothesis_indices: list[int] | None = None,
) -> dict[str, Any]:
    if mode == "reference-aligned" and len(refs) != (
        len(hyps) if aligned_hypothesis_count is None else aligned_hypothesis_count
    ):
        return {"mode_error": True}
    if pairs is None:
        pairs = [(i, i) for i in range(len(refs))]
    timed: list[tuple[int, int, float, float]] = []
    for ri, hi in pairs:
        r, h = refs[ri], hyps[hi]
        if (
            r["start"] is not None
            and r["end"] is not None
            and h.get("start") is not None
            and h.get("end") is not None
        ):
            timed.append((ri, hi, float(h["start"]), float(h["end"])))
    unplaced = 0
    # Interpolate contiguous matched words with absent timestamps between the
    # neighbouring matched reference words' boundaries, using clip edges when absent.
    if pairs:
        ordered = [(ri, hi) for ri, hi in pairs]
        idx = 0
        while idx < len(ordered):
            ri, hi = ordered[idx]
            h = hyps[hi]
            if h.get("start") is not None and h.get("end") is not None:
                idx += 1
                continue
            end_idx = idx
            while end_idx < len(ordered) and (
                hyps[ordered[end_idx][1]].get("start") is None
                or hyps[ordered[end_idx][1]].get("end") is None
            ):
                end_idx += 1
            prev_ref = refs[ordered[idx - 1][0]] if idx else None
            prev_end = (
                float(prev_ref["end"])
                if prev_ref is not None and prev_ref["end"] is not None
                else 0.0
            )
            next_ref = refs[ordered[end_idx][0]] if end_idx < len(ordered) else None
            next_start = (
                float(next_ref["start"])
                if next_ref is not None and next_ref["start"] is not None
                else duration
            )
            count = end_idx - idx
            width = max(0.0, next_start - prev_end) / count
            for k in range(idx, end_idx):
                r_index, h_index = ordered[k]
                start = prev_end + width * (k - idx)
                end = prev_end + width * (k - idx + 1)
                timed.append((r_index, h_index, start, end))
                unplaced += 1
            idx = end_idx
    timed.sort()
    starts, ends, mids, asym = [], [], [], []
    within = {50: 0, 100: 0, 150: 0}
    for position, (ri, hi, start, end) in enumerate(timed):
        ref = refs[ri]
        rs, re_ = float(ref["start"]), float(ref["end"])
        starts.append(abs(start - rs) * 1000)
        ends.append(abs(end - re_) * 1000)
        mids.append(abs((start + end - rs - re_) / 2) * 1000)
        for threshold in within:
            if abs(start - rs) * 1000 <= threshold:
                within[threshold] += 1
            if abs(end - re_) * 1000 <= threshold:
                within[threshold] += 1
        prev_end = (
            float(refs[ri - 1]["end"])
            if ri and refs[ri - 1]["end"] is not None
            else 0.0
        )
        next_start = (
            float(refs[ri + 1]["start"])
            if ri + 1 < len(refs) and refs[ri + 1]["start"] is not None
            else duration
        )
        start_lower = min(prev_end, rs)
        end_upper = max(next_start, re_)
        start_dist = max(start_lower - start, start - rs, 0.0)
        end_dist = max(re_ - end, end - end_upper, 0.0)
        asym.append(max(start_dist, end_dist) * 1000)
    total_hyp = (
        len(hyps)
        if hypothesis_population_count is None
        else hypothesis_population_count
    )
    population_indices = (
        list(range(len(hyps)))
        if normalized_hypothesis_indices is None
        else normalized_hypothesis_indices
    )
    unaligned_words = sum(
        hyps[index].get("start") is None or hyps[index].get("end") is None
        for index in population_indices
    )
    return {
        "mode_error": False,
        "matched_words": len(pairs),
        "timed_words": len(timed),
        "unplaced_matched_words": unplaced,
        "unplaced_share": unplaced / len(pairs) if pairs else None,
        "start_error_ms": _distribution(starts),
        "end_error_ms": _distribution(ends),
        "midpoint_error_ms": _distribution(mids),
        "_start_values": starts,
        "_end_values": ends,
        "_midpoint_values": mids,
        "within_boundary_ms": {
            str(t): count / (2 * len(timed)) if timed else None
            for t, count in within.items()
        },
        "asymmetric_error_ms": {
            "above_25_ms": sum(v > 25 for v in asym) / len(asym) if asym else None,
            "above_50_ms": sum(v > 50 for v in asym) / len(asym) if asym else None,
            "above_300_ms": sum(v > 300 for v in asym) / len(asym) if asym else None,
            "mean": mean(asym) if asym else None,
        },
        "_asymmetric_values": asym,
        "_within_boundary_counts": within,
        "unaligned_hypothesis_word_share": unaligned_words / total_hyp
        if total_hyp
        else None,
        "_unaligned_hypothesis_words": unaligned_words,
        "_hypothesis_words": total_hyp,
        "_unplaced_words": unplaced,
        "_matched_words": len(pairs),
        "out_of_order_timed_words": sum(
            hyps[a[1]]["start"] > hyps[b[1]]["start"]
            for a, b in zip(
                [
                    (i, j)
                    for i, j in enumerate(range(len(hyps)))
                    if j in population_indices and hyps[j].get("start") is not None
                ],
                [
                    (i, j)
                    for i, j in enumerate(range(len(hyps)))
                    if j in population_indices and hyps[j].get("start") is not None
                ][1:],
            )
        ),
    }


def _cell() -> dict[str, Any]:
    return {
        "n_clips": 0,
        "n_words": 0,
        "hypothesis_words": 0,
        "nonrecognition_insertions": 0,
        "wer_applicable": False,
        "counts": {"substitutions": 0, "deletions": 0, "insertions": 0},
    }


def _wer_cell(cell: dict[str, Any]) -> None:
    errors = sum(cell["counts"].values())
    # Matches the WER numerator: alignment insertions only. Non-recognition
    # hypothesis words stay in ``nonrecognition_insertions``.
    cell["insertions"] = cell["counts"]["insertions"]
    cell["wer"] = (
        errors / cell["n_words"] if cell["wer_applicable"] and cell["n_words"] else None
    )
    cell["small_n"] = cell["n_clips"] < 5


def _sensitivity_cell() -> dict[str, Any]:
    return {
        "n_clips": 0,
        "reference_words": 0,
        "uncertain_words_excluded": 0,
        "substitutions": 0,
        "deletions": 0,
        "insertions": 0,
        "clips_by_kind": dict.fromkeys(SENSITIVITY_KIND_FIELDS, 0),
        "excluded": dict.fromkeys(SENSITIVITY_EXCLUSION_FIELDS, 0),
    }


def _add_sensitivity(
    cell: dict[str, Any],
    ref: list[dict[str, Any]],
    hyp: dict[str, Any],
    recognized_counts: dict[str, int],
    english_speech: bool,
) -> None:
    """Add one clip to the sensitivity cell, or count why it is not scored."""
    if not english_speech:
        cell["excluded"]["non_speech_or_non_english"] += 1
        return
    if hyp["mode"] != "asr":
        cell["excluded"]["reference_aligned"] += 1
        return
    kind = hyp["assessment_kind"]
    if kind == "not-assessed":
        cell["excluded"]["not_assessed"] += 1
        return
    certain = sum(not word["uncertain"] for word in ref)
    if kind in SENSITIVITY_RECOGNIZED_KINDS:
        counts = recognized_counts
    elif kind in SENSITIVITY_DELETION_KINDS:
        # Skipped, silent and failed results carry no hypothesis words; any words
        # would be silently unused by the deletion rule, so they are refused.
        if hyp.get("words"):
            raise ValueError("skipped hypothesis record carries words")
        counts = {"substitutions": 0, "deletions": certain, "insertions": 0}
    else:
        raise ValueError("unknown assessment kind for English speech")
    cell["n_clips"] += 1
    cell["clips_by_kind"][kind] += 1
    cell["reference_words"] += certain
    cell["uncertain_words_excluded"] += len(ref) - certain
    for key in ("substitutions", "deletions", "insertions"):
        cell[key] += counts[key]


def _sensitivity_output(cell: dict[str, Any]) -> dict[str, Any]:
    denominator = cell["reference_words"]
    errors = cell["substitutions"] + cell["deletions"] + cell["insertions"]
    return {
        **cell,
        "rate": errors / denominator if denominator else None,
        "small_n": cell["n_clips"] < 5,
    }


def _bound_run_mode(metadata: dict[str, Any] | None, bound: bool) -> str | None:
    """Mode stated by run metadata bound to its hypotheses file.

    Unbound metadata is ignored. An absent ``mode`` key keeps the historical
    record-derived behavior. An explicit value must be a known mode string, so
    null, lists and unknown strings are refused.
    """
    if not bound or metadata is None or "mode" not in metadata:
        return None
    mode = metadata["mode"]
    if not isinstance(mode, str) or mode not in RUN_MODES:
        raise ValueError("invalid run mode")
    return mode


def _read_hypothesis_records(path: Path) -> list[dict[str, Any]]:
    """Parse hypothesis JSONL. Errors name no input content."""
    try:
        with path.open(encoding="utf-8") as source:
            lines = list(source)
    except UnicodeError:
        raise ValueError("invalid hypothesis file") from None
    records = []
    for line in lines:
        if not line.strip():
            continue
        try:
            record = json.loads(line)
        except json.JSONDecodeError:
            raise ValueError("invalid hypothesis record") from None
        if not isinstance(record, dict) or not isinstance(record.get("clip_id"), str):
            raise ValueError("invalid hypothesis record")
        records.append(record)
    return records


def _score_unlocked(
    manifest: dict[str, Any],
    annotations_dir: Path,
    hypotheses_path: Path,
    label: str,
    protocol_revision: str,
    run_metadata: dict[str, Any] | None = None,
    hypotheses_b: Path | None = None,
) -> dict[str, Any]:
    dataset = fingerprint(manifest)
    required = label == "held-out"
    run_bound = run_binding(
        run_metadata, dataset, hashlib.sha256(hypotheses_path.read_bytes()).hexdigest(),
        required=required,
    )
    verified = run_bound
    # A run.json bound to this exact hypotheses file states the mode of the whole file,
    # including an empty file that has no records to inspect.
    run_mode = _bound_run_mode(run_metadata, run_bound)
    clips_by_id = {clip["clip_id"]: clip for clip in manifest["clips"]}
    hyps = {}
    for obj in _read_hypothesis_records(hypotheses_path):
        mode = obj.get("mode")
        if obj.get("schema") != 1 or not isinstance(mode, str) or mode not in RUN_MODES:
            raise ValueError("invalid hypothesis record")
        # A bound run.json fixes the mode of every record in its hypotheses file.
        if run_mode is not None and mode != run_mode:
            raise ValueError("hypothesis mode does not match bound run")
        # The runner writes failed records without words; any words are invalid.
        if obj.get("assessment_kind") == "failed" and obj.get("words"):
            raise ValueError("invalid failed hypothesis record")
        if obj["clip_id"] in hyps:
            raise ValueError("duplicate hypothesis clip")
        clip = clips_by_id.get(obj["clip_id"])
        if clip is None:
            if required or "dataset_fingerprint" in obj or "source_sha256" in obj:
                raise ValueError("hypothesis clip not in manifest")
            verified = False
        else:
            verified &= clip_binding(obj, clip, dataset, required=required)
        hyps[obj["clip_id"]] = obj
    annotation_records = {}
    counts: Counter[str] = Counter()
    for clip in manifest["clips"]:
        path = annotations_dir / f"{clip['clip_id']}.json"
        if not path.exists():
            counts["missing_annotations"] += 1
            continue
        annotation = load_annotation(path, clip["duration_seconds"])
        if annotation["clip_id"] != clip["clip_id"]:
            raise ValueError("annotation clip id does not match manifest")
        if annotation["status"] != "complete":
            counts["draft_annotations"] += 1
            continue
        # Only complete annotations are scored, so only they must be schema 2 when held-out.
        if required and annotation["schema"] != 2:
            raise ValueError("held-out scoring requires schema 2 annotations")
        verified &= clip_binding(annotation, clip, dataset, required=required)
        annotation_records[clip["clip_id"]] = (clip, annotation)
    scored = []
    hypothesis_modes = {record["mode"] for record in hyps.values()}
    # A held-out run has one mode. A bound run.json without a mode cannot fix it, so mixed
    # records are refused; otherwise a reference-aligned record could satisfy presence for
    # an eligible clip and drop it silently from ASR WER.
    if required and len(hypothesis_modes) > 1:
        raise ValueError("held-out hypotheses mix run modes")
    reference_only = (
        run_mode == "reference-aligned"
        if run_mode is not None
        else hypothesis_modes == {"reference-aligned"}
    )
    sensitivity = _sensitivity_cell()
    for clip_id, (clip, ann) in annotation_records.items():
        if clip_id not in hyps:
            eligible_english = ann["content"] == "speech" and ann["language"] == "english"
            if eligible_english:
                sensitivity["excluded"]["missing_hypothesis"] += 1
            # Held-out ASR scoring fails closed: every complete English speech clip in the
            # 120 s scope needs a hypothesis, so the denominators cover the whole eligible set.
            # Pilot and reference-aligned coverage stay descriptive.
            if (
                required
                and not reference_only
                and eligible_english
                and float(clip["duration_seconds"]) <= PROTOCOL_ASSESSED_MAX_SECONDS
            ):
                raise ValueError(
                    "held-out ASR scoring requires a hypothesis for each eligible English speech clip"
                )
            if reference_only and (
                ann["content"] != "speech" or ann["language"] != "english"
            ):
                counts["not_applicable"] += 1
            else:
                counts["missing_hypothesis"] += 1
            continue
        hypothesis = hyps[clip_id]
        non_applicable = ann["content"] != "speech" or ann["language"] != "english"
        if hypothesis["mode"] == "reference-aligned" and non_applicable:
            # The runner emits reference-aligned records only for complete English speech.
            # Its one exception is a failed record, written when audio fails to decode before
            # eligibility is checked: that is coverage, not a recognition result. Failed
            # records carry no words (refused at load), so they add no metrics.
            if hypothesis["assessment_kind"] != "failed":
                raise ValueError("reference-aligned hypothesis for non-applicable clip")
        if hypothesis["mode"] == "reference-aligned":
            verified &= reference_binding(
                hypothesis, ann,
                required=required and hypothesis["assessment_kind"] != "failed",
            )
        scored.append((clip, ann, hypothesis))
    # Annotation-complete clips are the scored universe; missing hypotheses
    # are covered explicitly, and only available hypotheses contribute metrics.
    scored_ids = {clip["clip_id"] for clip, _, _ in scored}
    assessment_kinds_by_mode: dict[str, Counter[str]] = defaultdict(Counter)
    for _, ann, hyp in scored:
        counts["assessment:" + str(hyp["assessment_kind"])] += 1
        assessment_kinds_by_mode[hyp["mode"]][hyp["assessment_kind"]] += 1
        counts["bounded_output"] += bool(hyp["bounded_output"])
    wer_counts = Counter()
    uncertain_count = uncertain_matched = exact = fully_missed = 0
    wer_reference_words = recognition_clips = 0
    nonrecognition_insertions_total = 0
    recognition_excluded: Counter[str] = Counter()
    non_speech_records = unsupported_language_records = reference_aligned_records = 0
    stratum_data: dict[str, dict[str, Any]] = defaultdict(_cell)
    proper_errors = proper_words = 0
    timing: dict[str, list[dict[str, Any]]] = defaultdict(list)
    timing_not_annotated: Counter[str] = Counter()
    language_stats = {
        "unsupported_speech_clips": 0,
        "speech_recognized": 0,
        "mean_words": None,
    }
    unsupported_words = []
    nonspeech: dict[str, dict[str, int]] = defaultdict(
        lambda: {"clips": 0, "false_positives": 0, "filler_only": 0}
    )
    silence_total = silence_recalled = 0
    resources: dict[str, list[float]] = defaultdict(list)
    buckets: dict[str, list[float]] = defaultdict(list)
    durations = {"under_1": 0, "over_120": 0, "over_120_not_assessed": 0}
    for clip, ann, hyp in scored:
        dur = float(clip["duration_seconds"])
        ref = []
        for word in ann["words"]:
            ts = tokens(word["text"])
            alternatives = [tokens(a) for a in word["alternatives"]]
            ref.append(
                {
                    "tokens": ts,
                    "alternatives": alternatives,
                    "uncertain": word["uncertain"],
                    "start": word.get("start"),
                    "end": word.get("end"),
                    "has_alternatives": bool(word["alternatives"]),
                }
            )
        raw_hs = hyp.get("words") or []
        hs = _normalize_hypotheses(raw_hs)
        h_tokens = [item["_tokens"] for item in hs]
        english_speech = ann["content"] == "speech" and ann["language"] == "english"
        recognition_eligible = (
            english_speech
            and hyp["mode"] == "asr"
            and hyp["assessment_kind"] in {"speech-recognized", "no-speech-recognized"}
        )
        if hyp["mode"] == "reference-aligned":
            reference_aligned_records += 1
        elif ann["content"] == "non-speech":
            non_speech_records += 1
        elif ann["language"] != "english":
            unsupported_language_records += 1
        elif not recognition_eligible:
            recognition_excluded[hyp["assessment_kind"]] += 1
        rc = {"substitutions": 0, "deletions": 0, "insertions": 0}
        pairs: list[tuple[int, int]] = []
        if recognition_eligible:
            rc, pairs = _alignment(ref, hs)
            wer_counts.update(rc)
            count_words = sum(not w["uncertain"] for w in ref)
            wer_reference_words += count_words
            recognition_clips += 1
            uncertain_count += sum(w["uncertain"] for w in ref)
            paired_refs = {ri for ri, _ in pairs}
            uncertain_matched += sum(
                w["uncertain"] and i in paired_refs for i, w in enumerate(ref)
            )
            exact += len(ref) == len(hs) and all(
                r["uncertain"] or _compatible(r, h) for r, h in zip(ref, h_tokens)
            )
            if not hs:
                fully_missed += 1
        else:
            count_words = 0
        if not english_speech:
            nonrecognition_insertions_total += len(hs)
        _add_sensitivity(sensitivity, ref, hyp, rc, english_speech)
        clip_strata = ["all-scored"]
        content_language = (
            ("non-speech:" + str(ann["non_speech_kind"]))
            if ann["content"] == "non-speech"
            else (
                ann["language"] + "-speech"
                if ann["language"] == "english"
                else ann["language"]
            )
        )
        clip_strata.append(content_language)
        speaker = speaker_classification(ann)
        overlap = overlap_classification(ann)
        if overlap == "yes":
            clip_strata.append("overlap")
        elif overlap == "unknown":
            clip_strata.append("unknown-overlap")
        if speaker == "multiple":
            clip_strata.append("multi-speaker")
        elif speaker == "unknown":
            clip_strata.append("unknown-speaker")
        if dur < 1:
            clip_strata.append("bark")
        if dur >= 10:
            clip_strata.append("long")
        if dur > 120:
            clip_strata.append("over-120-s")
        if any(w["has_alternatives"] for w in ref):
            clip_strata.append("has-alternatives")
        if english_speech and speaker == "one" and overlap == "no":
            clip_strata.append("clean-single-speaker")
        for name in clip_strata:
            cell = stratum_data[name]
            cell["n_clips"] += 1
            cell["hypothesis_words"] += len(hs)
            if recognition_eligible:
                cell["n_words"] += count_words
                for key in rc:
                    cell["counts"][key] += rc[key]
                cell["wer_applicable"] = True
            elif ann["content"] != "speech" or ann["language"] != "english":
                cell["nonrecognition_insertions"] += len(hs)
        if recognition_eligible:
            paired_by_ref = dict(pairs)
            for i, r in enumerate(ref):
                if r["has_alternatives"] and not r["uncertain"]:
                    proper_words += 1
                    proper_errors += int(
                        i not in paired_by_ref
                        or not _compatible(r, hs[paired_by_ref[i]]["_tokens"])
                    )
            timing_pairs = [
                (ri, hs[hi]["_original_index"])
                for ri, hi in pairs
                if not ref[ri]["uncertain"]
            ]
            timing_complete = bool(
                [word for word in ref if not word["uncertain"]]
            ) and all(
                word.get("start") is not None and word.get("end") is not None
                for word in ref
                if not word["uncertain"]
            )
            if timing_complete:
                timing["asr"].append(
                    _summary(
                        ref,
                        raw_hs,
                        timing_pairs,
                        "asr",
                        dur,
                        hypothesis_population_count=len(hs),
                        normalized_hypothesis_indices=[
                            item["_original_index"] for item in hs
                        ],
                    )
                )
            else:
                timing_not_annotated["asr"] += 1
                timing["asr"].append(
                    {
                        "mode_error": False,
                        "timing_eligible": False,
                        "_unaligned_hypothesis_words": sum(
                            item.get("start") is None or item.get("end") is None
                            for item in hs
                        ),
                        "_hypothesis_words": len(hs),
                        "out_of_order_timed_words": 0,
                        "_unplaced_words": 0,
                        "_matched_words": 0,
                    }
                )
        elif english_speech and hyp["mode"] == "reference-aligned":
            if hyp["assessment_kind"] in {"not-assessed", "failed"}:
                pass
            else:
                if len(ref) == len(hs):
                    timing_pairs = [
                        (i, hs[i]["_original_index"])
                        for i, word in enumerate(ref)
                        if not word["uncertain"]
                    ]
                else:
                    timing_pairs = []
                timing_complete = bool(
                    [word for word in ref if not word["uncertain"]]
                ) and all(
                    word.get("start") is not None and word.get("end") is not None
                    for word in ref
                    if not word["uncertain"]
                )
                if timing_complete:
                    timing["reference-aligned"].append(
                        _summary(
                            ref,
                            raw_hs,
                            timing_pairs,
                            "reference-aligned",
                            dur,
                            aligned_hypothesis_count=len(hs),
                        )
                    )
                else:
                    timing_not_annotated["reference-aligned"] += 1
                    timing["reference-aligned"].append(
                        {
                            "mode_error": len(ref) != len(hs),
                            "timing_eligible": False,
                            "_unaligned_hypothesis_words": sum(
                                item.get("start") is None or item.get("end") is None
                                for item in hs
                            ),
                            "_hypothesis_words": len(hs),
                            "out_of_order_timed_words": 0,
                            "_unplaced_words": 0,
                            "_matched_words": 0,
                        }
                    )
        if (
            hyp["mode"] == "asr"
            and ann["content"] == "speech"
            and ann["language"]
            in {
                "unsupported",
                "mixed",
                "unknown",
            }
            and hyp["assessment_kind"] != "not-assessed"
        ):
            language_stats["unsupported_speech_clips"] += 1
            language_stats["speech_recognized"] += (
                hyp["assessment_kind"] == "speech-recognized"
            )
            unsupported_words.append(len(hs))
        if (
            hyp["mode"] == "asr"
            and ann["content"] == "non-speech"
            and hyp["assessment_kind"] != "not-assessed"
        ):
            kind = str(ann["non_speech_kind"])
            cell = nonspeech[kind]
            cell["clips"] += 1
            cell["false_positives"] += hyp["assessment_kind"] == "speech-recognized"
            cell["filler_only"] += bool(h_tokens) and all(
                tuple(word_tokens) in FILLER_TOKENS for word_tokens in h_tokens
            )
            if kind == "silence":
                silence_total += 1
                silence_recalled += hyp["assessment_kind"] in {
                    "silent",
                    "no-speech-recognized",
                }
        if dur < 1:
            durations["under_1"] += 1
        if dur > 120:
            durations["over_120"] += 1
            durations["over_120_not_assessed"] += (
                hyp["assessment_kind"] == "not-assessed"
            )
        rtf = (
            float(hyp["elapsed_seconds"]) / dur
            if dur and hyp["elapsed_seconds"] is not None
            else None
        )
        if rtf is not None:
            resources["overall"].append(rtf)
            bucket = (
                "under_1"
                if dur < 1
                else "1-3"
                if dur < 3
                else "3-10"
                if dur < 10
                else "10-plus"
            )
            buckets[bucket].append(rtf)
            for stage in ("recognition", "alignment"):
                seconds = hyp.get(stage + "_seconds")
                if seconds is not None:
                    resources[stage].append(float(seconds) / dur)
    for cell in stratum_data.values():
        _wer_cell(cell)
    language_stats["speech_recognized_rate"] = (
        language_stats["speech_recognized"] / language_stats["unsupported_speech_clips"]
        if language_stats["unsupported_speech_clips"]
        else None
    )
    language_stats["mean_words"] = (
        mean(unsupported_words) if unsupported_words else None
    )
    timing_out = {}
    for mode, entries in timing.items():
        eligible_entries = [
            entry
            for entry in entries
            if not entry["mode_error"] and entry.get("timing_eligible", True)
        ]
        valid_entries = [entry for entry in entries if not entry["mode_error"]]
        timing_out[mode] = {
            "clips": len(entries),
            "timing_eligible_clips": len(eligible_entries),
            "mode_errors": sum(e["mode_error"] for e in entries),
            "mode_error_clips": sum(e["mode_error"] for e in entries),
            "timing_not_annotated": timing_not_annotated[mode],
            "words": sum(e.get("timed_words", 0) for e in eligible_entries),
        }
        if not eligible_entries:
            timing_out[mode]["status"] = "no human timing reference annotated"
        for field, private_field in (
            ("start_error_ms", "_start_values"),
            ("end_error_ms", "_end_values"),
            ("midpoint_error_ms", "_midpoint_values"),
        ):
            values = [
                value for entry in eligible_entries for value in entry[private_field]
            ]
            timing_out[mode][field] = _distribution(values)
        boundary_counts = {
            threshold: sum(
                entry["_within_boundary_counts"][threshold]
                for entry in eligible_entries
            )
            for threshold in (50, 100, 150)
        }
        boundary_denominator = 2 * timing_out[mode]["words"]
        timing_out[mode]["within_boundary_ms"] = {
            str(threshold): count / boundary_denominator
            if boundary_denominator
            else None
            for threshold, count in boundary_counts.items()
        }
        asymmetric = [
            value for entry in eligible_entries for value in entry["_asymmetric_values"]
        ]
        timing_out[mode]["asymmetric_error_ms"] = {
            "above_25_ms": sum(value > 25 for value in asymmetric) / len(asymmetric)
            if asymmetric
            else None,
            "above_50_ms": sum(value > 50 for value in asymmetric) / len(asymmetric)
            if asymmetric
            else None,
            "above_300_ms": sum(value > 300 for value in asymmetric) / len(asymmetric)
            if asymmetric
            else None,
            "mean": mean(asymmetric) if asymmetric else None,
        }
        unaligned_words = sum(e["_unaligned_hypothesis_words"] for e in valid_entries)
        hypothesis_words = sum(e["_hypothesis_words"] for e in valid_entries)
        timing_out[mode]["unaligned_hypothesis_word_share"] = (
            unaligned_words / hypothesis_words if hypothesis_words else None
        )
        timing_out[mode]["out_of_order_timed_words"] = sum(
            e["out_of_order_timed_words"] for e in valid_entries
        )
        unplaced_words = sum(e["_unplaced_words"] for e in valid_entries)
        matched_words = sum(e["_matched_words"] for e in valid_entries)
        timing_out[mode]["unplaced_share"] = (
            unplaced_words / matched_words if matched_words else None
        )
    if not any(
        entry.get("timing_eligible", True) and not entry["mode_error"]
        for entries in timing.values()
        for entry in entries
    ):
        timing_out["status"] = "no human timing reference annotated"
    determinism = None
    if hypotheses_b:
        second_metadata_path = hypotheses_b.parent / "run.json"
        second_metadata = None
        if second_metadata_path.is_file():
            second_metadata = json.loads(second_metadata_path.read_text(encoding="utf-8"))
            if not isinstance(second_metadata, dict):
                raise ValueError("invalid comparison run metadata")
        second_bound = run_binding(
            second_metadata,
            dataset,
            hashlib.sha256(hypotheses_b.read_bytes()).hexdigest(),
            required=required,
        )
        verified &= second_bound
        second_mode = _bound_run_mode(second_metadata, second_bound)
        # Determinism compares like with like: two bound runs must share a mode.
        if run_mode is not None and second_mode is not None and run_mode != second_mode:
            raise ValueError("comparison run mode does not match")
        second = {}
        for record in _read_hypothesis_records(hypotheses_b):
            cid = record["clip_id"]
            mode = record.get("mode")
            if not isinstance(mode, str) or mode not in RUN_MODES:
                raise ValueError("invalid hypothesis record")
            if second_mode is not None and mode != second_mode:
                raise ValueError("comparison hypothesis mode does not match bound run")
            if cid in second:
                raise ValueError("duplicate comparison hypothesis clip")
            clip = clips_by_id.get(cid)
            if clip is None:
                if required or "dataset_fingerprint" in record or "source_sha256" in record:
                    raise ValueError("comparison hypothesis clip not in manifest")
                verified = False
            else:
                verified &= clip_binding(record, clip, dataset, required=required)
            if record.get("mode") == "reference-aligned" and cid in annotation_records:
                verified &= reference_binding(
                    record, annotation_records[cid][1],
                    required=required and record["assessment_kind"] != "failed",
                )
            second[cid] = record
        common = scored_ids & second.keys()
        identical = 0
        max_diff = 0.0
        for cid in common:
            a, b = hyps[cid], second[cid]
            # Determinism compares like with like. Modes are checked per compared clip
            # whether or not the runs are bound, so ASR is never compared with reference-aligned.
            if a["mode"] != b["mode"]:
                raise ValueError("comparison hypothesis mode does not match primary")
            identical += a.get("transcript") == b.get("transcript") and a.get(
                "words"
            ) == b.get("words")
            for wa, wb in zip(a.get("words", []), b.get("words", [])):
                for edge in ("start", "end"):
                    if wa.get(edge) is not None and wb.get(edge) is not None:
                        max_diff = max(max_diff, abs(wa[edge] - wb[edge]) * 1000)
        determinism = {
            "common_clips": len(common),
            "identical_transcripts_and_words": identical,
            "max_absolute_word_timing_difference_ms": max_diff,
        }
    output = {
        "schema": AGGREGATE_SCHEMA,
        "label": label,
        "protocol_revision": protocol_revision,
        "single_annotator_provisional_timing": True,
        "source_identities_verified": verified,
        "counts": {
            "complete_annotations": len(annotation_records),
            "draft_annotations": counts["draft_annotations"],
            "missing_annotations": counts["missing_annotations"],
            "scored": len(scored),
            "missing_hypothesis": counts["missing_hypothesis"],
            "not_applicable": counts["not_applicable"],
            "assessment_kinds": {
                k.removeprefix("assessment:"): v
                for k, v in counts.items()
                if k.startswith("assessment:")
            },
            "assessment_kinds_by_mode": {
                mode: dict(kinds) for mode, kinds in assessment_kinds_by_mode.items()
            },
            "recognition_excluded": dict(recognition_excluded),
            "non_speech_records": non_speech_records,
            "unsupported_language_records": unsupported_language_records,
            "reference_aligned_records": reference_aligned_records,
            "bounded_output": counts["bounded_output"],
            "under_1_s": durations["under_1"],
            "over_120_s": durations["over_120"],
            "over_120_s_not_assessed": durations["over_120_not_assessed"],
        },
        "metrics": {
            "wer": {
                "substitutions": wer_counts["substitutions"],
                "deletions": wer_counts["deletions"],
                "insertions": wer_counts["insertions"],
                "nonrecognition_insertions": nonrecognition_insertions_total,
                "reference_words": wer_reference_words,
                "rate": sum(wer_counts.values()) / wer_reference_words
                if wer_reference_words
                else None,
                "uncertain_words": uncertain_count,
                "uncertain_matched": uncertain_matched,
            },
            "sensitivity_wer": _sensitivity_output(sensitivity),
            "strata": dict(stratum_data),
            "proper_noun_error_rate": proper_errors / proper_words
            if proper_words
            else None,
            "proper_noun_words": proper_words,
            "exact_line_rate": exact / recognition_clips if recognition_clips else None,
            "fully_missed_english_lines": fully_missed,
            "timing": timing_out,
            "unsupported_language": language_stats,
            "non_speech": {
                k: {
                    "clips": v["clips"],
                    "false_positive_rate": v["false_positives"] / v["clips"],
                    "filler_only": v["filler_only"],
                }
                for k, v in nonspeech.items()
            },
            "silence_recall": silence_recalled / silence_total
            if silence_total
            else None,
            "resources": {
                "rtf": {
                    k: _distribution(v)
                    for k, v in {"overall": resources["overall"], **buckets}.items()
                },
                "recognition_rtf_median": _percentile(resources["recognition"], 50),
                "alignment_rtf_median": _percentile(resources["alignment"], 50),
                **{key: run_metadata[key] for key in RUN_FIELDS if run_metadata and key in run_metadata},
            },
            "determinism": determinism,
        },
    }
    return output


def score(
    manifest: dict[str, Any], annotations_dir: Path, hypotheses_path: Path,
    label: str, protocol_revision: str, run_metadata: dict[str, Any] | None = None,
    hypotheses_b: Path | None = None,
) -> dict[str, Any]:
    with record_lock(annotations_dir):
        return _score_unlocked(
            manifest, annotations_dir, hypotheses_path, label, protocol_revision,
            run_metadata, hypotheses_b,
        )


def _privacy_check(value: Any, key: str = "") -> None:
    """Narrow aggregate backstop: reject obvious IDs and path-bearing strings."""
    if key == "model_identities" and isinstance(value, dict):
        if any(
            isinstance(model, str) and CLIP_ID_RE.fullmatch(model)
            for model in value.values()
        ):
            raise ValueError("privacy backstop rejected model identity")
        return
    if isinstance(value, dict):
        for child_key, child in value.items():
            _privacy_check(child, str(child_key))
    elif isinstance(value, list):
        for child in value:
            _privacy_check(child, key)
    elif isinstance(value, str) and key not in FREE_TEXT_FIELDS:
        if CLIP_ID_RE.fullmatch(value) or "/" in value or "\\" in value:
            raise ValueError("privacy backstop rejected aggregate string")


def _validate_free_text(value: str, name: str) -> None:
    if not FREE_TEXT_RE.fullmatch(value):
        raise ValueError(f"{name} must match [A-Za-z0-9._+-]{{1,64}}")


def _repository_root() -> Path:
    try:
        result = subprocess.run(
            ["git", "rev-parse", "--show-toplevel"],
            check=True,
            capture_output=True,
            text=True,
        )
        return Path(result.stdout.strip()).resolve()
    except OSError, subprocess.CalledProcessError:
        return Path(__file__).resolve().parents[2]


def _inside(path: Path, root: Path) -> bool:
    try:
        path.resolve().relative_to(root)
        return True
    except ValueError:
        return False


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--manifest", required=True, type=Path)
    parser.add_argument("--annotations", required=True, type=Path)
    parser.add_argument("--hypotheses", required=True, type=Path)
    parser.add_argument("--run-json", type=Path)
    parser.add_argument("--label", required=True, choices=("pilot", "held-out"))
    parser.add_argument("--protocol-revision", required=True)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--markdown", type=Path)
    parser.add_argument("--hypotheses-b", type=Path)
    args = parser.parse_args(argv)
    for name in ("label", "protocol_revision"):
        try:
            _validate_free_text(getattr(args, name), name.replace("_", "-"))
        except ValueError as error:
            parser.error(str(error))
    roots = {_repository_root(), Path(__file__).resolve().parents[2]}
    outputs = [args.out] + ([args.markdown] if args.markdown else [])
    if any(_inside(path, root) for path in outputs for root in roots):
        parser.error("output paths must be outside the repository root")
    protected = [args.manifest, args.annotations, args.hypotheses]
    protected.extend(path for path in (args.run_json, args.hypotheses_b) if path)
    resolved = [path.resolve() for path in outputs]
    if len(set(resolved)) != len(resolved):
        parser.error("aggregate outputs must be distinct")
    if any(_inside(path, root.resolve()) or _inside(root, path.resolve())
           for path in outputs for root in protected):
        parser.error("aggregate outputs must be disjoint from inputs")
    if any(path.exists() or path.is_symlink() for path in outputs):
        parser.error("use new aggregate output files")
    manifest = load_manifest(args.manifest)
    run_meta = None
    if args.run_json:
        raw = json.loads(args.run_json.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            raise ValueError("invalid run metadata")
        run_meta = raw
        for name in ("platform", "preparation_identity"):
            value = run_meta.get(name)
            if isinstance(value, str):
                try:
                    _validate_free_text(value, name.replace("_", "-"))
                except ValueError as error:
                    parser.error(str(error))
    with record_lock(args.annotations):
        aggregate = _score_unlocked(
            manifest,
            args.annotations,
            args.hypotheses,
            args.label,
            args.protocol_revision,
            run_meta,
            args.hypotheses_b,
        )
        _privacy_check(aggregate)
        args.out.parent.mkdir(parents=True, exist_ok=True)
        with args.out.open("x", encoding="utf-8") as destination:
            destination.write(json.dumps(aggregate, indent=2, allow_nan=False) + "\n")
        if args.markdown:
            args.markdown.parent.mkdir(parents=True, exist_ok=True)
            with args.markdown.open("x", encoding="utf-8") as destination:
                destination.write(
                    "# Speech qualification aggregate\n\nTiming values are differences from one annotator's marks, report-only and provisional.\n\n```json\n"
                    + json.dumps(aggregate, indent=2, allow_nan=False)
                    + "\n```\n"
                )
    print(json.dumps({"counts": aggregate["counts"]}, sort_keys=True))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except OSError as error:
        print(type(error).__name__, file=sys.stderr)
        sys.exit(2)
    except (ValueError, json.JSONDecodeError) as error:
        print(str(error), file=sys.stderr)
        sys.exit(2)
