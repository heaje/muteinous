"""Write aggregate transcript and word-timing agreement for two local runs."""

from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path
from typing import Any

from probe import _wer


def _arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", required=True, type=Path)
    parser.add_argument("--candidate", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    return parser.parse_args()


def _rows(directory: Path) -> dict[str, dict[str, Any]]:
    result = {}
    for line in (
        (directory / "occurrences.jsonl").read_text(encoding="utf-8").splitlines()
    ):
        if not line:
            continue
        row = json.loads(line)
        if "segment_id" in row:
            result[row["segment_id"]] = row
    return result


def _edit_count(left: str, right: str) -> int:
    expected, actual = left.split(), right.split()
    prior = list(range(len(actual) + 1))
    for index, word in enumerate(expected, 1):
        current = [index]
        for offset, candidate in enumerate(actual, 1):
            current.append(
                min(
                    current[-1] + 1,
                    prior[offset] + 1,
                    prior[offset - 1] + (word != candidate),
                )
            )
        prior = current
    return prior[-1]


def _run(args: argparse.Namespace) -> int:
    baseline, candidate = _rows(args.baseline), _rows(args.candidate)
    common = sorted(baseline.keys() & candidate.keys())
    baseline_summary = json.loads(
        (args.baseline / "summary.json").read_text(encoding="utf-8")
    )
    candidate_summary = json.loads(
        (args.candidate / "summary.json").read_text(encoding="utf-8")
    )
    per_clip = [
        {
            "id": key,
            "exact_transcript_match": baseline[key].get("transcript")
            == candidate[key].get("transcript"),
            "word_edit_count": _edit_count(
                baseline[key].get("transcript") or "",
                candidate[key].get("transcript") or "",
            ),
            "word_error_rate": _wer(
                baseline[key].get("transcript") or "",
                candidate[key].get("transcript") or "",
            ),
            "baseline_assessment": baseline[key].get("assessment_kind"),
            "candidate_assessment": candidate[key].get("assessment_kind"),
            "baseline_word_count": baseline[key].get("word_count", 0),
            "candidate_word_count": candidate[key].get("word_count", 0),
            "baseline_unaligned_words": baseline[key].get("unaligned_word_count", 0),
            "candidate_unaligned_words": candidate[key].get("unaligned_word_count", 0),
        }
        for key in common
    ]
    summary = {
        "clips_compared": len(common),
        "exact_transcript_matches": sum(
            row["exact_transcript_match"] for row in per_clip
        ),
        "mean_word_edit_count_per_clip": (
            sum(row["word_edit_count"] for row in per_clip) / len(per_clip)
            if per_clip
            else None
        ),
        "mean_word_error_rate": (
            sum(row["word_error_rate"] for row in per_clip) / len(per_clip)
            if per_clip
            else None
        ),
        "baseline_assessment_counts": baseline_summary["speech"][
            "assessment_counts_by_kind"
        ],
        "candidate_assessment_counts": candidate_summary["speech"][
            "assessment_counts_by_kind"
        ],
        "baseline_word_count": sum(row["baseline_word_count"] for row in per_clip),
        "candidate_word_count": sum(row["candidate_word_count"] for row in per_clip),
        "baseline_unaligned_words": sum(
            row["baseline_unaligned_words"] for row in per_clip
        ),
        "candidate_unaligned_words": sum(
            row["candidate_unaligned_words"] for row in per_clip
        ),
        "assessment_disagreements": dict(
            sorted(
                Counter(
                    f"{row['baseline_assessment']} -> {row['candidate_assessment']}"
                    for row in per_clip
                    if row["baseline_assessment"] != row["candidate_assessment"]
                ).items()
            )
        ),
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(
        json.dumps(summary, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
        encoding="utf-8",
    )
    print(json.dumps(summary))
    return 0


if __name__ == "__main__":
    raise SystemExit(_run(_arguments()))
