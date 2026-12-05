"""Publishable aggregate generation and run comparison."""

from __future__ import annotations

import argparse
import json
import re
import sqlite3
import tempfile
from pathlib import Path
from typing import Any

SPEEDUP_BASELINE_HEADER = "# Speedup baseline: production sequential, T=4"


def compare(baseline: dict[str, Any], other: dict[str, Any]) -> dict[str, Any]:
    if (
        "clips" not in baseline
        and "clips_file" in baseline
        and "clips" not in other
        and "clips_file" in other
    ):
        return compare_streams(
            Path(baseline["clips_file"]),
            Path(other["clips_file"]),
            baseline.get("run_digest"),
            other.get("run_digest"),
        )
    if "clips" not in baseline or "clips" not in other:
        return {
            "clip_count_compared": 0,
            "identical_assessment_count": 0,
            "identical_words_count": 0,
            "byte_identical_timing_count": 0,
            "max_timing_difference_seconds": 0.0,
            "digest_equal": bool(
                baseline.get("run_digest")
                and baseline.get("run_digest") == other.get("run_digest")
            ),
        }
    left = {row["index"]: row for row in baseline.get("clips", [])}
    right = {row["index"]: row for row in other.get("clips", [])}
    keys = sorted(left.keys() & right.keys())
    same_assessment = same_words = exact_timings = 0
    maximum = 0.0
    for key in keys:
        a, b = left[key], right[key]
        same_assessment += (a["assessment_kind"], a["detail"], a["bounded_output"]) == (
            b["assessment_kind"],
            b["detail"],
            b["bounded_output"],
        )
        same_words += [word["text"] for word in a["words"]] == [
            word["text"] for word in b["words"]
        ]
        timings_a = [(word["start"], word["end"]) for word in a["words"]]
        timings_b = [(word["start"], word["end"]) for word in b["words"]]
        exact_timings += timings_a == timings_b
        for first, second in zip(timings_a, timings_b):
            for x, y in zip(first, second):
                if x is not None and y is not None:
                    maximum = max(maximum, abs(x - y))
    return {
        "clip_count_compared": len(keys),
        "identical_assessment_count": same_assessment,
        "identical_words_count": same_words,
        "byte_identical_timing_count": exact_timings,
        "max_timing_difference_seconds": maximum,
        "digest_equal": baseline.get("run_digest") == other.get("run_digest"),
    }


def compare_streams(
    baseline_path: Path,
    other_path: Path,
    baseline_digest: str | None = None,
    other_digest: str | None = None,
) -> dict[str, Any]:
    """Compare completion-order JSONL clips using a disk-backed index."""
    with tempfile.TemporaryDirectory() as directory:
        database = sqlite3.connect(Path(directory) / "compare.sqlite")
        database.execute(
            "CREATE TABLE clips (side INTEGER, idx INTEGER, row TEXT, "
            "PRIMARY KEY (side, idx))"
        )
        for side, path in enumerate((baseline_path, other_path)):
            with path.open(encoding="utf-8") as stream:
                for line in stream:
                    if line.strip():
                        row = json.loads(line)
                        database.execute(
                            "INSERT INTO clips VALUES (?, ?, ?)",
                            (side, row["index"], json.dumps(row)),
                        )
        database.commit()
        counts = [0, 0, 0]
        maximum = 0.0
        query = """
            SELECT left.row, right.row
            FROM clips AS left
            JOIN clips AS right ON left.idx = right.idx
            WHERE left.side = 0 AND right.side = 1
            ORDER BY left.idx
        """
        for left_json, right_json in database.execute(query):
            left, right = json.loads(left_json), json.loads(right_json)
            counts[0] += (
                left["assessment_kind"],
                left["detail"],
                left["bounded_output"],
            ) == (
                right["assessment_kind"],
                right["detail"],
                right["bounded_output"],
            )
            counts[1] += [word["text"] for word in left["words"]] == [
                word["text"] for word in right["words"]
            ]
            left_times = [(word["start"], word["end"]) for word in left["words"]]
            right_times = [(word["start"], word["end"]) for word in right["words"]]
            counts[2] += left_times == right_times
            for first, second in zip(left_times, right_times):
                for x, y in zip(first, second):
                    if x is not None and y is not None:
                        maximum = max(maximum, abs(x - y))
        compared = database.execute(
            "SELECT COUNT(*) FROM clips AS left JOIN clips AS right "
            "ON left.idx = right.idx WHERE left.side = 0 AND right.side = 1"
        ).fetchone()[0]
        database.close()
    return {
        "clip_count_compared": compared,
        "identical_assessment_count": counts[0],
        "identical_words_count": counts[1],
        "byte_identical_timing_count": counts[2],
        "max_timing_difference_seconds": maximum,
        "digest_equal": baseline_digest == other_digest,
    }


def aggregate(lines: list[dict[str, Any]]) -> list[dict[str, Any]]:
    baseline = next(
        (
            row
            for row in lines
            if row.get("config", {}).get("prepare", "production") == "production"
            and row.get("config", {}).get("mode") == "sequential"
            and row.get("config", {}).get("intra_threads") == 4
            and not row.get("aborted")
        ),
        None,
    )
    output = []
    for row in lines:
        prepare = row.get("config", {}).get("prepare", "production")
        identity = None if baseline is None else compare(baseline, row)
        output.append(
            {
                "config_id": row.get("config_id"),
                "mode": row.get("config", {}).get("mode"),
                "workers": row.get("config", {}).get("workers"),
                "intra_threads": row.get("config", {}).get("intra_threads"),
                "prepare": prepare,
                "wall_seconds": row.get("wall_seconds"),
                "rtf": row.get("rtf"),
                "speedup_vs_sequential_t4": None
                if not baseline or not row.get("wall_seconds")
                else baseline.get("wall_seconds", 0) / row["wall_seconds"],
                "cpu_utilisation": row.get("process_cpu_utilisation"),
                "peak_working_set_bytes": row.get("peak_working_set_bytes"),
                "stage_busy_seconds": row.get("stage_busy_seconds"),
                "identity_vs_baseline": identity,
            }
        )
    return output


def no_identifiers(text: str, deny_list: Path | None) -> bool:
    if re.search(r"[A-Za-z]:[\\/]|[\\/]", text):
        return False
    if deny_list is not None:
        denied = [
            line for line in deny_list.read_text(encoding="utf-8").splitlines() if line
        ]
        if any(value in text for value in denied):
            return False
    return True


def main() -> None:
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command", required=True)
    build = sub.add_parser("aggregate")
    build.add_argument("--raw", required=True, type=Path)
    build.add_argument("--out", required=True, type=Path)
    build.add_argument("--check-no-identifiers", action="store_true")
    build.add_argument("--deny-list", type=Path)
    cmp = sub.add_parser("compare")
    cmp.add_argument("--baseline", required=True, type=Path)
    cmp.add_argument("--other", required=True, type=Path)
    cmp.add_argument("--baseline-index", type=int)
    cmp.add_argument("--other-index", type=int)
    args = parser.parse_args()
    if args.command == "compare":
        left = _read_run_indexed(args.baseline, args.baseline_index)
        right = _read_run_indexed(args.other, args.other_index)
        for row, path in ((left, args.baseline), (right, args.other)):
            if row.get("clips_file"):
                clips_path = Path(row["clips_file"])
                if not clips_path.is_absolute():
                    row["clips_file"] = str(path.parent / clips_path)
        print(json.dumps(compare(left, right), indent=2))
        return
    rows = [
        json.loads(line)
        for line in args.raw.read_text(encoding="utf-8").splitlines()
        if line
    ]
    public = aggregate(rows)
    payload = json.dumps(public, indent=2, ensure_ascii=False) + "\n"
    if args.check_no_identifiers and not no_identifiers(payload, args.deny_list):
        raise SystemExit("Aggregate contains a path or denied identifier")
    args.out.write_text(payload, encoding="utf-8")
    md = [
        "| Config | Mode | Workers | Threads | Prepare | Wall s | RTF | Speedup | Peak bytes |",
        "|---|---|---:|---:|---|---:|---:|---:|---:|",
    ]
    for row in public:
        md.append(
            f"| {row['config_id']} | {row['mode']} | {row['workers']} | {row['intra_threads']} | {row['prepare']} | {row['wall_seconds']} | {row['rtf']} | {row['speedup_vs_sequential_t4']} | {row['peak_working_set_bytes']} |"
        )
    header = SPEEDUP_BASELINE_HEADER + "\n\n"
    md[0] = (
        "| Config | Mode | Workers | Threads | Prepare | Wall s | RTF | "
        "Speedup vs production sequential T=4 | Peak bytes |"
    )
    args.out.with_suffix(".md").write_text(
        header + "\n".join(md) + "\n", encoding="utf-8"
    )


def _read_run(path: Path) -> dict[str, Any]:
    text = path.read_text(encoding="utf-8")
    try:
        row = json.loads(text)
    except json.JSONDecodeError:
        rows = [json.loads(line) for line in text.splitlines() if line.strip()]
        if len(rows) != 1:
            raise ValueError("Compare input JSONL must contain exactly one run")
        row = rows[0]
    if isinstance(row, list):
        if len(row) != 1:
            raise ValueError("Compare input must identify exactly one run")
        row = row[0]
    if not isinstance(row, dict):
        raise ValueError("Compare input must contain a run object")
    return row


def _read_run_indexed(path: Path, index: int | None) -> dict[str, Any]:
    """Read a run record or select one from a runs JSONL file."""
    if index is None:
        return _read_run(path)
    rows = [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    try:
        row = rows[index]
    except IndexError as error:
        raise ValueError("Compare run index is outside the JSONL file") from error
    if not isinstance(row, dict):
        raise ValueError("Compare input must contain a run object")
    return row


if __name__ == "__main__":
    main()
