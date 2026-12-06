"""Build identifier-free research results from local raw measurements."""

from __future__ import annotations

import argparse
import json
import platform
import re
from pathlib import Path
from statistics import median
from typing import Any

from aggregate import compare

ALLOWED_ENVIRONMENT = (
    "cpu",
    "logical_cores",
    "physical_cores",
    "ram_bytes",
    "python",
    "numpy",
    "onnxruntime",
    "sherpa_onnx",
    "repo_head",
)
STAGE_NAMES = ("read_verify", "prepare", "recognize", "align", "other")
PROFILE_SCALARS = (
    "clip_count",
    "audio_seconds",
    "wall_seconds",
    "signature_sha256",
    "harness_wall_seconds",
    "interpretation",
    "reference_checked",
    "reference_mismatches",
)
SCALING_FIELDS = (
    "clip_count",
    "audio_seconds",
    "outputs_bit_identical",
    "measurements",
)
SCALING_ROW_FIELDS = (
    "mode",
    "workers",
    "wall_seconds",
    "speedup_vs_sequential",
    "cpu_seconds",
    "cpu_utilisation_of_machine",
    "outputs_bit_identical_to_sequential",
    "clips",
)
RESAMPLE_FIELDS = (
    "candidate",
    "signature_sha256",
    "synthetic_rates",
    "synthetic_durations_seconds",
    "corpus_clip_count",
    "measurements",
    "downstream_identity",
)
RESAMPLE_ROW_FIELDS = (
    "population",
    "source_rate",
    "duration_or_bucket",
    "clips",
    "median_speedup",
    "fraction_bit_identical",
    "max_abs_difference_float32",
    "median_production_seconds_per_audio_second",
    "median_candidate_seconds_per_audio_second",
)
BATCHING_FIELDS = (
    "exploratory_only",
    "recognition",
    "alignment_zero_padding",
)
RECOGNITION_FIELDS = (
    "grouping",
    "batch_size",
    "recognition_stage_seconds",
    "transcript_identity_count",
    "token_identity_count",
    "clips_compared",
    "token_timestamp_max_difference_seconds",
    "timestamp_comparisons_available",
)
ALIGNMENT_FIELDS = (
    "batch_size",
    "alignment_stage_seconds",
    "clips_changed",
    "clips_compared",
    "max_abs_start_end_difference_seconds",
)


def select(source: dict[str, Any], fields: tuple[str, ...]) -> dict[str, Any]:
    """Copy explicitly allowed fields only."""
    return {key: source[key] for key in fields if key in source}


def round_published(value: Any, field: str = "") -> Any:
    """Round published measurements according to their units."""
    if isinstance(value, dict):
        return {
            key: round_published(child, f"{field}.{key}")
            for key, child in value.items()
        }
    if isinstance(value, list):
        return [round_published(child, field) for child in value]
    if not isinstance(value, float):
        return value
    if "difference" in field:
        return float(f"{value:.12g}")
    if "seconds_per_audio_second" in field or "per_second_cost" in field:
        return round(value, 5)
    if "speedup" in field or "cold_to_warm_wall_ratio" in field:
        return round(value, 3)
    if field.endswith("mb_per_second"):
        return round(value, 1)
    if field.endswith(".rtf") or field == "rtf" or "throughput" in field:
        return float(f"{value:.4g}")
    if "utilisation" in field or "fraction" in field or field.endswith(".share"):
        return round(value, 3)
    if field.endswith("_gib") or "standby_cache_gib" in field:
        return round(value, 2)
    if "seconds" in field:
        return round(value, 3)
    return value


def read_json(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError("Expected a JSON object")
    return value


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    return [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def slim_env(value: dict[str, Any]) -> dict[str, Any]:
    return select(value, ALLOWED_ENVIRONMENT)


def sweep_row(row: dict[str, Any], baseline: float) -> dict[str, Any]:
    config = row.get("config", {})
    wall = row.get("wall_seconds")
    aborted = row.get("aborted", False)
    purge = row.get("purge_evidence")
    selected_audio_bytes = row.get("selected_audio_bytes")
    standby_bytes = row.get("standby_cache_bytes_at_start")
    cold_window_valid = None
    cold_window_note = None
    if row.get("cache_state_label") == "cold":
        if not row.get("purge_after_scan"):
            cold_window_valid = False
            cold_window_note = "audio re-warmed by the pre-window scan"
        elif not isinstance(purge, dict) or purge.get("success") is not True:
            cold_window_valid = False
            cold_window_note = "post-scan purge was not recorded as successful"
        elif selected_audio_bytes is not None and standby_bytes is not None:
            # This is a plausibility bound only, not proof that audio was cold.
            cold_window_valid = standby_bytes < 0.5 * selected_audio_bytes + 2 * 1024**3
        else:
            cold_window_valid = False
    return {
        "config_id": row.get("config_id"),
        "prepare": config.get("prepare", "production"),
        "mode": config.get("mode"),
        "workers": config.get("workers"),
        "intra_threads": config.get("intra_threads"),
        "clip_count": row.get(
            "clip_count", row.get("partial", {}).get("clip_count", 0)
        ),
        "audio_seconds": row.get("audio_seconds"),
        "wall_seconds": wall,
        "rtf": row.get("rtf"),
        "throughput_audio_seconds_per_second": row.get(
            "throughput_audio_seconds_per_second"
        ),
        "speedup_vs_production_sequential_t4": (
            baseline / wall if wall and baseline else None
        ),
        "machine_cpu_utilisation": row.get("machine_cpu_utilisation"),
        "peak_working_set_gib": (
            row["peak_working_set_bytes"] / 1024**3
            if row.get("peak_working_set_bytes") is not None
            else None
        ),
        "standby_cache_gib_at_start": (
            row["standby_cache_bytes_at_start"] / 1024**3
            if row.get("standby_cache_bytes_at_start") is not None
            else None
        ),
        "cache_state_label": row.get("cache_state_label"),
        "purge_after_scan": row.get("purge_after_scan"),
        "purge_evidence": (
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
            if purge is not None
            else None
        ),
        "selected_audio_gib": (
            selected_audio_bytes / 1024**3 if selected_audio_bytes is not None else None
        ),
        "cold_window_valid": cold_window_valid,
        "cold_window_note": cold_window_note,
        "run_digest": row.get("run_digest", "")[:12] or None,
        "assessment_kind_counts": select(
            row.get("assessment_kind_counts", {}),
            (
                "speech-recognized",
                "no-speech-recognized",
                "failed",
                "stale-source",
            ),
        ),
        "failures": row.get("failures", aborted),
        "status": row.get("status", "completed"),
        **(
            {
                "cause": row.get("cause")
                or (
                    row.get("errors", [""])[0]
                    if row.get("status") == "aborted-memory" and row.get("errors")
                    else ""
                )
            }
            if row.get("status") == "aborted-memory"
            and row.get("config", {}).get("mode") == "shared"
            else {}
        ),
        "assessment_count_total": sum(
            select(
                row.get("assessment_kind_counts", {}),
                (
                    "speech-recognized",
                    "no-speech-recognized",
                    "failed",
                    "stale-source",
                ),
            ).values()
        ),
        "reference_checked": row.get("reference_checked", 0),
        "reference_mismatches": row.get("reference_mismatches", 0),
    }


def sweep_set(
    paths: list[Path], include_superseded: bool = False
) -> list[dict[str, Any]]:
    records = [
        (input_index, row)
        for input_index, path in enumerate(paths)
        for row in read_jsonl(path)
    ]
    completed_by_input: dict[str, set[int]] = {}
    for input_index, row in records:
        if row.get("status") == "completed" and not row.get("aborted"):
            config_key = json.dumps(
                row.get("config", {}), sort_keys=True, separators=(",", ":")
            )
            completed_by_input.setdefault(config_key, set()).add(input_index)
    records = [
        row
        for input_index, row in records
        if include_superseded
        or not (
            row.get("status") == "aborted-memory"
            and row.get("config", {}).get("mode") == "shared"
            and any(
                completed_input != input_index
                for completed_input in completed_by_input.get(
                    json.dumps(
                        row.get("config", {}),
                        sort_keys=True,
                        separators=(",", ":"),
                    ),
                    set(),
                )
            )
        )
    ]
    baseline = next(
        (
            row["wall_seconds"]
            for row in records
            if not row.get("aborted")
            and row.get("config", {}).get("prepare", "production") == "production"
            and row.get("config", {}).get("mode") == "sequential"
            and row.get("config", {}).get("intra_threads") == 4
        ),
        None,
    )
    rows = [sweep_row(row, baseline) for row in records]
    counts: dict[str, int] = {}
    for row in rows:
        config_id = row.get("config_id")
        if config_id is not None:
            counts[config_id] = counts.get(config_id, 0) + 1
    indexes: dict[str, int] = {}
    for row in rows:
        config_id = row.get("config_id")
        row["repeat_count"] = counts.get(config_id, 1)
        if config_id is not None:
            indexes[config_id] = indexes.get(config_id, 0) + 1
            row["repeat_index"] = indexes[config_id]
        else:
            row["repeat_index"] = 1
    return rows


def repeat_summary(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    grouped: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        config_id = row.get("config_id")
        if config_id is not None and row["repeat_count"] > 1:
            grouped.setdefault(config_id, []).append(row)
    summary = []
    for config_id, repeats in grouped.items():
        walls = [row["wall_seconds"] for row in repeats]
        measured_walls = [value for value in walls if isinstance(value, int | float)]
        center = median(measured_walls) if measured_walls else None
        summary.append(
            {
                "config_id": config_id,
                "prepare": repeats[0]["prepare"],
                "mode": repeats[0]["mode"],
                "workers": repeats[0]["workers"],
                "intra_threads": repeats[0]["intra_threads"],
                "repeat_count": len(repeats),
                "wall_seconds": walls,
                "relative_spread_percent": (
                    (max(measured_walls) - min(measured_walls)) / center * 100
                    if center
                    else None
                ),
            }
        )
    return summary


REFERENCE_VERIFICATION_FIELDS = (
    "dataset",
    "mode",
    "workers",
    "intra_threads",
    "prepare",
    "clip_count",
    "reference_checked",
    "reference_mismatches",
    "run_digest",
    "status",
)


def reference_verification_rows(
    inputs: tuple[tuple[Path, str, int], ...],
) -> list[dict[str, Any]]:
    """Build an allow-listed summary for reference-equivalence runs."""
    rows: list[dict[str, Any]] = []
    for path, dataset, expected_clip_count in inputs:
        records = read_jsonl(path)
        if len(records) != (1 if dataset == "real-full" else 3):
            raise ValueError(f"Unexpected reference-verification run count: {dataset}")
        for record in records:
            config = record.get("config", {})
            if (
                record.get("clip_count") != expected_clip_count
                or record.get("reference_checked") != expected_clip_count
            ):
                raise ValueError(
                    f"Reference-verification coverage incomplete: {dataset}"
                )
            rows.append(
                {
                    "dataset": dataset,
                    "mode": config.get("mode"),
                    "workers": config.get("workers"),
                    "intra_threads": config.get("intra_threads"),
                    "prepare": config.get("prepare", "production"),
                    "clip_count": record.get("clip_count"),
                    "reference_checked": record.get("reference_checked"),
                    "reference_mismatches": record.get("reference_mismatches"),
                    "run_digest": record.get("run_digest", "")[:12] or None,
                    "status": record.get("status", "unknown"),
                }
            )
    return rows


def reference_verification_markdown(rows: list[dict[str, Any]]) -> str:
    columns = REFERENCE_VERIFICATION_FIELDS
    lines = [
        "# Reference verification",
        "",
        "| " + " | ".join(columns) + " |",
        "| " + " | ".join("---" for _ in columns) + " |",
    ]
    lines.extend(
        "| " + " | ".join(str(row.get(key, "")) for key in columns) + " |"
        for row in rows
    )
    return "\n".join(lines) + "\n"


def profile(value: dict[str, Any], overhead: dict[str, Any]) -> dict[str, Any]:
    result = select(value, PROFILE_SCALARS)
    result["stages"] = {
        stage: select(
            value.get("stages", {}).get(stage, {}),
            (
                "total_seconds",
                "share",
                "mean_seconds",
                "p50_seconds",
                "p95_seconds",
                "rtf",
            ),
        )
        for stage in STAGE_NAMES
    }
    result["duration_buckets"] = {
        name: {
            "clip_count": row.get("clip_count"),
            "fixed_overhead_seconds": row.get("fixed_overhead_seconds"),
            "per_second_cost_seconds": select(
                row.get("per_second_cost_seconds", {}),
                ("prepare", "recognize", "align"),
            ),
        }
        for name, row in value.get("duration_buckets", {}).items()
    }
    result["linear_fits"] = {
        name: select(
            value.get("linear_fits", {}).get(name) or {},
            (
                "fixed_seconds",
                "seconds_per_audio_second",
            ),
        )
        for name in ("recognize", "align")
    }
    result["prepare_breakdown_by_rate"] = [
        {
            "source_rate": key.split("Hz/", 1)[0],
            "duration_bucket": key.split("Hz/", 1)[1],
            **select(
                row,
                (
                    "clips",
                    "decode_convert_float_seconds",
                    "mono_mix_seconds",
                    "resample_seconds",
                ),
            ),
        }
        for key, row in value.get("prepare_breakdown_by_rate_and_duration", {}).items()
    ]
    if "job_crosscheck" in value:
        result["job_crosscheck"] = select(
            value["job_crosscheck"],
            (
                "job_wall_seconds",
                "pipeline_factory_seconds",
                "validation_seconds",
                "harness_stage_sum_seconds_including_read_verify",
                "job_wall_minus_factory_minus_harness_stages_seconds",
                "job_wall_minus_factory_minus_harness_stages_per_clip_seconds",
                "job_wall_minus_factory_seconds",
                "harness_wall_seconds_including_read_verify",
                "adjusted_job_vs_harness_wall_seconds",
                "adjusted_job_vs_harness_wall_per_clip_seconds",
                "adjusted_job_to_harness_wall_ratio",
                "clip_count",
            ),
        )
    result["job_overhead_attribution"] = {
        "clip_count": overhead.get("clip_count"),
        "audio_seconds": overhead.get("audio_seconds"),
        "harness_wall_seconds": overhead.get("harness_wall_seconds"),
        "harness_stage_sums_seconds": select(
            overhead.get("harness_stage_sums_seconds", {}), STAGE_NAMES
        ),
        "normal_job": select(
            overhead.get("normal_job", {}),
            (
                "job_wall_seconds",
                "pipeline_factory_seconds",
                "validation_seconds",
                "progress_report_seconds",
                "progress_report_calls",
                "gc_pause_seconds",
                "harness_stage_sum_seconds",
                "job_minus_factory_minus_harness_stages_seconds",
            ),
        ),
        "profiled_job": select(
            overhead.get("profiled_job", {}),
            (
                "job_wall_seconds",
                "pipeline_factory_seconds",
                "validation_seconds",
                "progress_report_seconds",
                "progress_report_calls",
                "gc_pause_seconds",
                "harness_stage_sum_seconds",
                "job_minus_factory_minus_harness_stages_seconds",
            ),
        ),
        "per_clip_attribution": [
            {
                **select(
                    row,
                    (
                        "cause",
                        "calls",
                        "total_seconds",
                        "seconds_per_clip",
                        "self_seconds",
                        "cumulative_seconds",
                        "cumulative_seconds_per_clip",
                    ),
                ),
                "cause": row.get("cause", "").replace("/", "and"),
            }
            for row in overhead.get("per_clip_attribution", [])
        ],
    }
    result["environment"] = slim_env(value.get("environment", {}))
    return result


def experiment(value: dict[str, Any], kind: str) -> dict[str, Any]:
    if kind == "scaling":
        result = select(value, SCALING_FIELDS)
        result["measurements"] = [
            select(row, SCALING_ROW_FIELDS) for row in value.get("measurements", [])
        ]
        return result
    if kind == "resample":
        result = select(value, RESAMPLE_FIELDS)
        result["measurements"] = [
            select(row, RESAMPLE_ROW_FIELDS) for row in value.get("measurements", [])
        ]
        result["downstream_identity"] = select(
            value.get("downstream_identity", {}),
            (
                "clip_count_compared",
                "identical_assessment_count",
                "identical_words_count",
                "byte_identical_timing_count",
                "max_timing_difference_seconds",
                "digest_equal",
            ),
        )
        return result
    return {
        "exploratory_only": value.get("exploratory_only"),
        "recognition": [
            {
                **select(row, RECOGNITION_FIELDS),
                "grouping": {"scan": 0, "duration": 1}.get(row.get("grouping")),
            }
            for row in value.get("recognition", [])
        ],
        "alignment_zero_padding": [
            select(row, ALIGNMENT_FIELDS)
            for row in value.get("alignment_zero_padding", [])
        ],
    }


def assert_private(path: Path, text: str, deny_list: Path | None) -> None:
    parsed: Any
    if path.suffix == ".json":
        parsed = json.loads(text)
    elif path.suffix == ".md":
        parsed = [
            cell.strip()
            for line in text.splitlines()
            if line.startswith("|")
            for cell in line.strip("|").split("|")
            if cell.strip()
        ]
    else:
        parsed = text
    strings: list[str] = []

    def collect(value: Any) -> None:
        if isinstance(value, str):
            strings.append(value)
        elif isinstance(value, dict):
            for child in value.values():
                collect(child)
        elif isinstance(value, list):
            for child in value:
                collect(child)

    collect(parsed)
    strings = [
        value
        for value in strings
        if not (
            isinstance(value, str)
            and (
                value in {"True", "False", "None"}
                or re.fullmatch(r"-?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?", value)
            )
        )
    ]
    if any(re.search(r"[A-Za-z]:[\\/]|[\\/]", value) for value in strings):
        raise ValueError(f"Path separator in output: {path.name}")
    if deny_list is not None:
        denied = (
            entry
            for entry in deny_list.read_text(encoding="utf-8").splitlines()
            if entry
        )
        if any(entry in value for entry in denied for value in strings):
            raise ValueError(f"Denied identifier in output: {path.name}")


def write(path: Path, value: Any, deny_list: Path | None) -> None:
    value = round_published(value)
    text = json.dumps(value, indent=2, ensure_ascii=False, allow_nan=False) + "\n"
    assert_private(path, text, deny_list)
    path.write_text(text, encoding="utf-8")


def markdown_table(title: str, rows: list[dict[str, Any]]) -> str:
    columns = (
        "prepare",
        "mode",
        "workers",
        "intra_threads",
        "clip_count",
        "audio_seconds",
        "wall_seconds",
        "rtf",
        "throughput_audio_seconds_per_second",
        "speedup_vs_production_sequential_t4",
        "machine_cpu_utilisation",
        "peak_working_set_gib",
        "standby_cache_gib_at_start",
        "cache_state_label",
        "run_digest",
        "assessment_count_total",
        "failures",
        "identity_statement",
        "repeat_index",
        "repeat_count",
        "reference_checked",
        "reference_mismatches",
    )
    lines = [
        f"# {title}",
        "",
        "| " + " | ".join(columns) + " |",
        "| " + " | ".join("---" for _ in columns) + " |",
    ]
    lines.extend(
        "| "
        + " | ".join(
            (
                f"{row.get(key)} (cause: {row['cause']})"
                if key == "failures" and row.get("cause")
                else str(
                    round_published(row.get(key), key)
                    if row.get(key) is not None
                    else ""
                )
            )
            for key in columns
        )
        + " |"
        for row in rows
    )
    repeated = repeat_summary(rows)
    if repeated:
        lines.extend(
            [
                "",
                "## Repeated configurations",
                "",
                "| config_id | prepare | mode | workers | intra_threads | wall_seconds | relative_spread_percent |",
                "| --- | --- | --- | ---: | ---: | --- | ---: |",
            ]
        )
        lines.extend(
            "| "
            + " | ".join(
                str(row[key])
                for key in (
                    "config_id",
                    "prepare",
                    "mode",
                    "workers",
                    "intra_threads",
                    "wall_seconds",
                    "relative_spread_percent",
                )
            )
            + " |"
            for row in repeated
        )
    return "\n".join(lines) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--raw-real-production", type=Path, nargs="+", required=True)
    parser.add_argument("--raw-real-candidate", type=Path, nargs="+", required=True)
    parser.add_argument("--raw-synthetic", type=Path, nargs="+", required=True)
    parser.add_argument("--raw-real-full", type=Path, required=True)
    parser.add_argument("--full-run-records", type=Path, nargs=4, required=True)
    parser.add_argument("--profile-real", type=Path, required=True)
    parser.add_argument("--profile-synthetic", type=Path, required=True)
    parser.add_argument("--overhead-real", type=Path, required=True)
    parser.add_argument("--overhead-synthetic", type=Path, required=True)
    parser.add_argument("--scaling-real", type=Path, required=True)
    parser.add_argument("--scaling-synthetic", type=Path, required=True)
    parser.add_argument("--resample-real", type=Path, required=True)
    parser.add_argument("--resample-synthetic", type=Path, required=True)
    parser.add_argument("--batching-real", type=Path, required=True)
    parser.add_argument("--batching-synthetic", type=Path, required=True)
    parser.add_argument("--reference-verification-synthetic", type=Path, required=True)
    parser.add_argument(
        "--reference-verification-real-sample", type=Path, required=True
    )
    parser.add_argument("--reference-verification-real-full", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--deny-list", type=Path)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)

    verification_rows = reference_verification_rows(
        (
            (args.reference_verification_synthetic, "synthetic", 320),
            (args.reference_verification_real_sample, "real-sample", 600),
            (args.reference_verification_real_full, "real-full", 14380),
        )
    )
    real_rows = sweep_set(args.raw_real_production + args.raw_real_candidate)
    synthetic_rows = sweep_set(args.raw_synthetic)
    for label, rows in (("real", real_rows), ("synthetic", synthetic_rows)):
        write(
            args.out / f"{label}-sweeps.json",
            {"measurements": rows, "repeat_summary": repeat_summary(rows)},
            args.deny_list,
        )
        text = markdown_table(f"{label.title()} sweeps", rows)
        assert_private(args.out / f"{label}-sweeps.md", text, args.deny_list)
        (args.out / f"{label}-sweeps.md").write_text(text, encoding="utf-8")

    full_records = [read_json(path) for path in args.full_run_records]
    full_records.extend([])  # The raw JSONL is an independent input consistency check.
    if len(read_jsonl(args.raw_real_full)) != 4:
        raise ValueError("Expected four full-installation run records")
    base = full_records[0]
    full = []
    for row in full_records:
        identity = select(
            compare(base, row),
            (
                "clip_count_compared",
                "identical_assessment_count",
                "identical_words_count",
                "byte_identical_timing_count",
                "max_timing_difference_seconds",
                "digest_equal",
            ),
        )
        full.append(
            {
                "clip_count": row.get("clip_count"),
                "audio_seconds": row.get("audio_seconds"),
                "wall_seconds": row.get("wall_seconds"),
                "rtf": row.get("rtf"),
                "throughput_audio_seconds_per_second": row.get(
                    "throughput_audio_seconds_per_second"
                ),
                "speedup_vs_sequential": base.get("wall_seconds", 0)
                / row["wall_seconds"]
                if row.get("wall_seconds")
                else None,
                "machine_cpu_utilisation": row.get("machine_cpu_utilisation"),
                "peak_working_set_gib": row.get("peak_working_set_bytes", 0) / 1024**3,
                "run_digest": row.get("run_digest", "")[:12],
                "identity_vs_baseline": identity,
                "identity_statement": (
                    "assessment words timings "
                    f"{identity.get('identical_assessment_count')} and "
                    f"{identity.get('identical_words_count')} and "
                    f"{identity.get('byte_identical_timing_count')} of "
                    f"{identity.get('clip_count_compared')}"
                ),
            }
        )
    write(args.out / "real-full-runs.json", full, args.deny_list)
    full_md = markdown_table(
        "Real full-installation runs",
        [
            {
                "prepare": "production" if index < 2 else "candidate",
                "mode": ("sequential", "processes", "shared", "shared")[index],
                "workers": (1, 6, 12, 8)[index],
                "intra_threads": (4, 2, 4, 2)[index],
                **row,
            }
            for index, row in enumerate(full)
        ],
    )
    assert_private(args.out / "real-full-runs.md", full_md, args.deny_list)
    (args.out / "real-full-runs.md").write_text(full_md, encoding="utf-8")

    for name, profile_path, overhead_path in (
        ("profile-real.json", args.profile_real, args.overhead_real),
        ("profile-synthetic.json", args.profile_synthetic, args.overhead_synthetic),
    ):
        write(
            args.out / name,
            profile(read_json(profile_path), read_json(overhead_path)),
            args.deny_list,
        )
    for label in ("real", "synthetic"):
        for name, path, kind in (
            (
                f"prepare-scaling-{label}.json",
                getattr(args, f"scaling_{label}"),
                "scaling",
            ),
            (
                f"resample-candidate-{label}.json",
                getattr(args, f"resample_{label}"),
                "resample",
            ),
            (f"batching-{label}.json", getattr(args, f"batching_{label}"), "batching"),
        ):
            write(args.out / name, experiment(read_json(path), kind), args.deny_list)
    write(
        args.out / "reference-verification.json",
        [select(row, REFERENCE_VERIFICATION_FIELDS) for row in verification_rows],
        args.deny_list,
    )
    verification_md = reference_verification_markdown(verification_rows)
    assert_private(
        args.out / "reference-verification.md", verification_md, args.deny_list
    )
    (args.out / "reference-verification.md").write_text(
        verification_md, encoding="utf-8"
    )
    env = slim_env(full_records[0].get("environment", {}))
    env["os_family"] = platform.system()
    env["os_version"] = platform.release()
    write(args.out / "environment.json", env, args.deny_list)


if __name__ == "__main__":
    main()
