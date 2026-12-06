"""Publish only allow-listed concurrency-test aggregates."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from publish import assert_private, round_published, slim_env

SCENARIO_FIELDS = (
    "kind",
    "workers",
    "intra_threads",
    "repetition",
    "seed",
    "wall_seconds",
    "status",
    "passed",
    "mismatches",
    "exception_counts",
    "exit_code",
)
TOP_FIELDS = (
    "schema_version",
    "clip_count",
    "repeat_count",
    "scenario_count",
    "wall_seconds",
    "localisation_possible",
    "localisation_note",
)


def publication(raw: dict[str, Any]) -> dict[str, Any]:
    return {
        **{key: raw[key] for key in TOP_FIELDS if key in raw},
        "scenarios": [
            {key: row[key] for key in SCENARIO_FIELDS if key in row}
            for row in raw.get("scenarios", [])
        ],
        "environment": slim_env(raw.get("environment", {})),
    }


def markdown(value: dict[str, Any]) -> str:
    columns = (
        "kind",
        "workers",
        "intra_threads",
        "repetition",
        "status",
        "passed",
        "mismatches",
        "wall_seconds",
        "exit_code",
    )
    lines = [
        "# Controlled concurrent-call test",
        "",
        "Passing is evidence, not proof of thread safety; a single failure is conclusive.",
        "",
        "| " + " | ".join(columns) + " |",
        "| " + " | ".join("---" for _ in columns) + " |",
    ]
    lines.extend(
        "| " + " | ".join(str(row.get(column, "")) for column in columns) + " |"
        for row in value["scenarios"]
    )
    return "\n".join(lines) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--raw", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--deny-list", type=Path)
    args = parser.parse_args()
    raw = json.loads(args.raw.read_text(encoding="utf-8"))
    value = round_published(publication(raw))
    args.out.mkdir(parents=True, exist_ok=True)
    json_text = json.dumps(value, indent=2, ensure_ascii=False, allow_nan=False) + "\n"
    json_path = args.out / "concurrent-call-test.json"
    md_path = args.out / "concurrent-call-test.md"
    assert_private(json_path, json_text, args.deny_list)
    md_text = markdown(value)
    assert_private(md_path, md_text, args.deny_list)
    json_path.write_text(json_text, encoding="utf-8")
    md_path.write_text(md_text, encoding="utf-8")


if __name__ == "__main__":
    main()
