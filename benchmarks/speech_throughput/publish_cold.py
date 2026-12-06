"""Publish allow-listed cold-cache measurements without rebuilding other results."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from aggregate import compare
from publish import assert_private, round_published, sweep_row

STAGES = ("read_verify", "prepare", "recognize", "align", "other")


def read_runs(path: Path) -> list[dict[str, Any]]:
    return [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def clip_path(run: dict[str, Any], records_path: Path) -> Path:
    value = run.get("clips_file")
    if not isinstance(value, str) or not value:
        raise ValueError("Run record does not identify a clip-results file")
    result = Path(value)
    return result if result.is_absolute() else records_path.parent / result


def identity_counts(baseline: dict[str, Any], run: dict[str, Any]) -> dict[str, Any]:
    identity = compare(baseline, run)
    return {
        "clip_count_compared": identity["clip_count_compared"],
        "identical_assessment_count": identity["identical_assessment_count"],
        "identical_words_count": identity["identical_words_count"],
        "byte_identical_timing_count": identity["byte_identical_timing_count"],
        "digest_equal": identity["digest_equal"],
    }


def validate_warm_full_candidate(
    record: dict[str, Any], aggregate: dict[str, Any]
) -> None:
    expected_config = {
        "mode": "shared",
        "workers": 12,
        "intra_threads": 4,
        "prepare": "candidate",
    }
    config = record.get("config", {})
    if any(config.get(key) != value for key, value in expected_config.items()):
        raise ValueError(
            "Warm full record index 2 is not the expected candidate shared 12x4 run"
        )
    if (
        aggregate.get("clip_count") != record.get("clip_count")
        or round(aggregate.get("wall_seconds", 0), 3)
        != round(record.get("wall_seconds", 0), 3)
        or record.get("clip_count") != 14380
    ):
        raise ValueError(
            "Warm full aggregate index 2 does not match the expected full candidate run"
        )


def validate_run_validity(run: dict[str, Any], expected: bool) -> None:
    actual = sweep_row(run, None)["cold_window_valid"]
    if actual is not expected:
        raise ValueError(
            f"Unexpected cold-window validity for {run.get('config_id')}: "
            f"expected {expected}, got {actual}"
        )


def run_row(
    run: dict[str, Any],
    records_path: Path,
    label: str,
    warm_reference: dict[str, Any],
    warm_reference_path: Path,
    warm_wall_seconds: float,
    extra_identity: tuple[dict[str, Any], Path] | None = None,
) -> dict[str, Any]:
    source = dict(run)
    source["clips_file"] = str(clip_path(run, records_path))
    row = sweep_row(source, None)
    stages = {name: run.get("stage_busy_seconds", {}).get(name) for name in STAGES}
    stage_total = sum(
        value for value in stages.values() if isinstance(value, int | float)
    )
    baseline = {
        "clips_file": str(clip_path(warm_reference, warm_reference_path)),
        "run_digest": warm_reference.get("run_digest"),
    }
    current = {
        "clips_file": source["clips_file"],
        "run_digest": run.get("run_digest"),
    }
    output = {
        "label": label,
        "cold_window_valid": row["cold_window_valid"],
        "cold_window_note": row["cold_window_note"],
        "mode": run.get("config", {}).get("mode"),
        "workers": run.get("config", {}).get("workers"),
        "intra_threads": run.get("config", {}).get("intra_threads"),
        "prepare": run.get("config", {}).get("prepare", "production"),
        "clip_count": run.get("clip_count"),
        "audio_seconds": run.get("audio_seconds"),
        "wall_seconds": run.get("wall_seconds"),
        "rtf": run.get("rtf"),
        "peak_working_set_gib": (
            run["peak_working_set_bytes"] / 1024**3
            if run.get("peak_working_set_bytes") is not None
            else None
        ),
        "standby_cache_gib_at_start": (
            run["standby_cache_bytes_at_start"] / 1024**3
            if run.get("standby_cache_bytes_at_start") is not None
            else None
        ),
        "selected_audio_gib": (
            run["selected_audio_bytes"] / 1024**3
            if run.get("selected_audio_bytes") is not None
            else None
        ),
        "purge_evidence": row["purge_evidence"],
        "machine_cpu_utilisation": run.get("machine_cpu_utilisation"),
        "process_cpu_utilisation": run.get("process_cpu_utilisation"),
        "window_cpu_utilisation_of_machine": run.get("machine_cpu_utilisation"),
        "stage_busy_seconds": stages,
        "read_verify_share": (
            round(stages["read_verify"] / stage_total, 3) if stage_total else None
        ),
        "run_digest": (run.get("run_digest") or "")[:12] or None,
        "identity_vs_warm_reference": identity_counts(baseline, current),
        "warm_reference_wall_seconds": warm_wall_seconds,
        "cold_to_warm_wall_ratio": (
            run["wall_seconds"] / warm_wall_seconds if warm_wall_seconds else None
        ),
    }
    if extra_identity is not None:
        extra_run, extra_path = extra_identity
        extra = {
            "clips_file": str(clip_path(extra_run, extra_path)),
            "run_digest": extra_run.get("run_digest"),
        }
        output["identity_vs_warm_production_baseline"] = identity_counts(extra, current)
    return output


def probe_summary(
    probe_paths: tuple[Path, Path], purge_paths: tuple[Path, Path]
) -> dict[str, Any]:
    def read_probe(path: Path) -> dict[str, Any]:
        raw = path.read_bytes()
        encoding = "utf-16" if raw.startswith((b"\xff\xfe", b"\xfe\xff")) else "utf-8"
        value = json.loads(raw.decode(encoding))
        if not isinstance(value, dict):
            raise ValueError("Probe input must be an object")
        return value

    probes = [read_probe(path) for path in probe_paths]
    purges = [read_probe(path) for path in purge_paths]
    return {
        "probes": [
            {
                "files": probe.get("files"),
                "bytes": probe.get("bytes"),
                "first_mb_per_second": probe.get("first_mb_per_second"),
                "second_mb_per_second": probe.get("second_mb_per_second"),
                "first_to_second_seconds_ratio": probe.get(
                    "first_to_second_seconds_ratio"
                ),
            }
            for probe in probes
        ],
        "purges": [
            {
                "before_standby_cache_gib": (
                    purge["before_standby_cache_bytes"] / 1024**3
                    if purge.get("before_standby_cache_bytes") is not None
                    else None
                ),
                "after_standby_cache_gib": (
                    purge["after_standby_cache_bytes"] / 1024**3
                    if purge.get("after_standby_cache_bytes") is not None
                    else None
                ),
                "success": purge.get("success"),
            }
            for purge in purges
        ],
    }


def markdown(payload: dict[str, Any]) -> str:
    columns = (
        "label",
        "cold_window_valid",
        "cold_window_note",
        "mode",
        "workers",
        "intra_threads",
        "prepare",
        "clip_count",
        "audio_seconds",
        "wall_seconds",
        "rtf",
        "peak_working_set_gib",
        "standby_cache_gib_at_start",
        "selected_audio_gib",
        "purge_evidence",
        "machine_cpu_utilisation",
        "process_cpu_utilisation",
        "window_cpu_utilisation_of_machine",
        "stage_busy_seconds",
        "read_verify_share",
        "run_digest",
        "warm_reference_wall_seconds",
        "cold_to_warm_wall_ratio",
        "identity_vs_warm_reference",
        "identity_vs_warm_production_baseline",
    )
    lines = [
        "# Cold-cache results",
        "",
        "| " + " | ".join(columns) + " |",
        "| " + " | ".join("---" for _ in columns) + " |",
    ]
    for row in payload["runs"]:
        lines.append(
            "| "
            + " | ".join(
                json.dumps(row.get(column), ensure_ascii=False, separators=(",", ":"))
                if isinstance(row.get(column), dict)
                else str(row.get(column, ""))
                for column in columns
            )
            + " |"
        )
    lines.extend(["", "## Cold-read probes", ""])
    for index, probe in enumerate(payload["probes"]["probes"], start=1):
        lines.append(
            f"- Probe {index}: {probe['files']} files, {probe['bytes']} bytes; "
            f"first/second read {probe['first_mb_per_second']} / "
            f"{probe['second_mb_per_second']} MB/s; seconds ratio "
            f"{probe['first_to_second_seconds_ratio']}."
        )
    for index, purge in enumerate(payload["probes"]["purges"], start=1):
        lines.append(
            f"- Purge {index}: standby {purge['before_standby_cache_gib']} GiB "
            f"to {purge['after_standby_cache_gib']} GiB; success {purge['success']}."
        )
    return "\n".join(lines) + "\n"


def publish(args: argparse.Namespace) -> None:
    valid = read_runs(args.valid_runs)
    superseded = read_runs(args.superseded_runs)
    if len(valid) != 2 or len(superseded) != 2:
        raise ValueError("Expected two valid and two superseded cold runs")

    warm_sample_records = read_runs(args.warm_sample_runs)
    warm_sample = next(
        record
        for record in warm_sample_records
        if record.get("config_id") == valid[0].get("config_id")
    )
    full_records = read_runs(args.warm_full_records)
    warm_full_baseline, warm_full_candidate = full_records[0], full_records[2]
    warm_sweep = json.loads(args.warm_sweeps.read_text(encoding="utf-8"))
    warm_sample_wall = next(
        row["wall_seconds"]
        for row in warm_sweep["measurements"]
        if row.get("mode") == "sequential"
        and row.get("prepare", "production") == "production"
        and row.get("intra_threads") == 4
        and row.get("clip_count") == 600
    )
    warm_full_aggregates = json.loads(
        args.warm_full_results.read_text(encoding="utf-8")
    )
    warm_full_aggregate = warm_full_aggregates[2]
    validate_warm_full_candidate(warm_full_candidate, warm_full_aggregate)
    warm_full_wall = warm_full_aggregate["wall_seconds"]
    warm_full_busy = warm_full_candidate["stage_busy_seconds"]
    warm_full_read_verify_busy = warm_full_busy["read_verify"]

    for labelled_runs, expected in ((valid, True), (superseded, False)):
        for run in labelled_runs:
            validate_run_validity(run, expected)

    runs = [
        run_row(
            valid[0],
            args.valid_runs,
            "cold-sequential-600",
            warm_sample,
            args.warm_sample_runs,
            warm_sample_wall,
        ),
        run_row(
            valid[1],
            args.valid_runs,
            "cold-candidate-shared-full",
            warm_full_candidate,
            args.warm_full_records,
            warm_full_wall,
            (warm_full_baseline, args.warm_full_records),
        ),
        run_row(
            superseded[0],
            args.superseded_runs,
            "superseded-cold-sequential-600",
            warm_sample,
            args.warm_sample_runs,
            warm_sample_wall,
        ),
        run_row(
            superseded[1],
            args.superseded_runs,
            "superseded-cold-candidate-shared-full",
            warm_full_candidate,
            args.warm_full_records,
            warm_full_wall,
            (warm_full_baseline, args.warm_full_records),
        ),
    ]
    payload = {
        "runs": round_published(runs),
        "probes": round_published(
            probe_summary((args.probe_1, args.probe_2), (args.purge_1, args.purge_2))
        ),
        "warm_full_candidate_read_verify_stage_busy_seconds": round_published(
            warm_full_read_verify_busy
        ),
    }
    args.out.mkdir(parents=True, exist_ok=True)
    json_text = (
        json.dumps(payload, indent=2, ensure_ascii=False, allow_nan=False) + "\n"
    )
    assert_private(args.out / "cold-cache.json", json_text, args.deny_list)
    md_text = markdown(payload)
    assert_private(args.out / "cold-cache.md", md_text, args.deny_list)
    (args.out / "cold-cache.json").write_text(json_text, encoding="utf-8", newline="\n")
    (args.out / "cold-cache.md").write_text(md_text, encoding="utf-8", newline="\n")


def main() -> None:
    parser = argparse.ArgumentParser()
    for option in (
        "valid-runs",
        "superseded-runs",
        "warm-sample-runs",
        "warm-full-records",
        "warm-sweeps",
        "warm-full-results",
        "probe-1",
        "probe-2",
        "purge-1",
        "purge-2",
        "out",
        "deny-list",
    ):
        parser.add_argument(f"--{option}", type=Path, required=True)
    args = parser.parse_args()
    publish(args)


if __name__ == "__main__":
    main()
