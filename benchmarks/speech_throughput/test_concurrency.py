from __future__ import annotations

import subprocess
import unittest
from pathlib import Path
from types import SimpleNamespace

from common import WorkItem, _canonical_clip
from concurrency_test import (
    aggregate_scenario,
    compare_records,
    plan_scenarios,
    run_isolated,
    self_check,
)
from publish import assert_private
from publish_concurrency import markdown, publication


def clip(transcript: str) -> dict[str, object]:
    return {
        "assessment_kind": "speech-recognized",
        "detail": None,
        "bounded_output": False,
        "transcript": transcript,
        "words": [],
    }


class ConcurrencyContractTests(unittest.TestCase):
    def test_comparator_detects_changed_and_missing_results(self) -> None:
        reference = {0: _canonical_clip(clip("a")), 1: _canonical_clip(clip("b"))}
        self.assertEqual(
            compare_records(reference, [(0, clip("a")), (1, clip("b"))]), 0
        )
        self.assertEqual(compare_records(reference, [(0, clip("changed"))]), 2)

    def test_scenario_planner_is_seeded_and_repeats_change_order(self) -> None:
        items = [
            WorkItem(
                i,
                str(i),
                str(i),
                "fp",
                "wav",
                {"rate": 10, "frames": (i + 1) * 10},
                str(i),
            )
            for i in range(8)
        ]
        first = plan_scenarios(items, 18, 2)
        self.assertEqual(first, plan_scenarios(items, 18, 2))
        self.assertNotEqual(first[0]["order"], first[15]["order"])
        self.assertEqual(
            {row["workers"] for row in first if row["kind"] == "all-different"},
            {2, 4, 8, 12, 16, 24},
        )
        self.assertEqual(
            sum(row["kind"] == "same-clip" for row in first[:15]),
            6,
        )

    def test_explicit_timeout_and_native_crash_classification(self) -> None:
        scenario = {
            "kind": "same-clip",
            "workers": 8,
            "intra_threads": 2,
            "repetition": 1,
            "seed": 1,
            "order": [0],
        }

        def timed_out(*_args: object, **_kwargs: object) -> None:
            raise subprocess.TimeoutExpired("child", 1)

        timeout = run_isolated(
            Path("x"),
            Path("y"),
            Path("z"),
            scenario,
            [],
            {},
            1,
            process_runner=timed_out,
        )
        crash = run_isolated(
            Path("x"),
            Path("y"),
            Path("z"),
            scenario,
            [],
            {},
            1,
            process_runner=lambda *_args, **_kwargs: SimpleNamespace(returncode=-11),
        )
        self.assertEqual(timeout["status"], "timeout")
        self.assertEqual(crash["status"], "crash")
        self.assertEqual(crash["exit_code"], -11)

    def test_negative_self_check_detects_both_injected_faults(self) -> None:
        result = self_check()
        self.assertTrue(result["passed"])
        self.assertGreater(result["perturbed_mismatches"], 0)
        self.assertGreater(result["mutable_buffer_mismatches"], 0)

    def test_aggregation_and_publication_drop_identifiers_and_pass_privacy(
        self,
    ) -> None:
        raw = {
            "schema_version": 1,
            "clip_count": 4,
            "repeat_count": 1,
            "scenario_count": 1,
            "wall_seconds": 1.23456,
            "private_path": "C:" + chr(92) + "private" + chr(92) + "clip.wav",
            "environment": {"cpu": "safe", "secret": "private"},
            "scenarios": [
                {
                    "kind": "all-different",
                    "workers": 2,
                    "intra_threads": 2,
                    "repetition": 1,
                    "seed": 1,
                    "wall_seconds": 0.2,
                    "status": "completed",
                    "passed": True,
                    "mismatches": 0,
                    "exception_counts": {},
                    "exit_code": 0,
                    "transcript": "secret words",
                    "path": "private",
                }
            ],
        }
        value = publication(raw)
        self.assertNotIn("private_path", value)
        self.assertNotIn("secret", value["environment"])
        self.assertNotIn("transcript", value["scenarios"][0])
        text = markdown(value)
        assert_private(
            Path("concurrent-call-test.json"), __import__("json").dumps(value), None
        )
        assert_private(Path("concurrent-call-test.md"), text, None)
        with self.assertRaises(ValueError):
            assert_private(
                Path("bad.json"),
                '{"path":"C:' + chr(92) + chr(92) + 'private"}',
                None,
            )

    def test_scenario_aggregation_keeps_only_summary_fields(self) -> None:
        scenario = {
            "kind": "same-clip",
            "workers": 8,
            "intra_threads": 2,
            "repetition": 1,
            "seed": 3,
            "order": [1],
            "path": "private",
        }
        row = aggregate_scenario(
            scenario,
            {
                "status": "completed",
                "passed": True,
                "mismatches": 0,
                "wall_seconds": 2.0,
                "exception_counts": {},
                "exit_code": 0,
            },
        )
        self.assertNotIn("order", row)
        self.assertNotIn("path", row)
        self.assertTrue(row["passed"])


if __name__ == "__main__":
    unittest.main()
