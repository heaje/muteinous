"""Contracts for the v2 human-reference interface records."""

from __future__ import annotations

import unittest

from listen_cuts import _cell, validate_judgment
from schema import overlap_classification, speaker_classification, validate_annotation
from test_schema import annotation


class InterfaceContracts(unittest.TestCase):
    def test_unknown_classifications_are_not_guessed(self) -> None:
        record = annotation(schema=2, speaker="unknown", overlap="unknown")
        del record["speaker_count"]
        validate_annotation(record, 1.0, True)
        self.assertEqual(speaker_classification(record), "unknown")
        self.assertEqual(overlap_classification(record), "unknown")
        record["speaker"] = None
        with self.assertRaises(ValueError):
            validate_annotation(record, 1.0, True)
        record["status"] = "draft"
        validate_annotation(record, 1.0, False)
        self.assertEqual(speaker_classification(annotation()), "one")
        self.assertEqual(overlap_classification(annotation()), "no")

    def test_uncertain_listening_denominators_are_independent(self) -> None:
        item = {"item_id": "i0001", "clip_duration": 2.0}
        records = []
        for residue, damage in (
            ("unknown", "before"),
            ("none", "unknown"),
            ("none", "no"),
            ("start", "no"),
        ):
            result = {
                "schema": 2,
                "item_id": "i0001",
                "run_id": "r",
                "status": "complete",
                "residue": residue,
                "neighbor_damage": damage,
                "note": "",
                "judged_at": "now",
                "human_boundary": None,
            }
            validate_judgment(result, item, "r")
            records.append((item, result))
        cell = _cell(records)
        self.assertEqual(cell["clean_cut_denominator"], 2)
        self.assertEqual(cell["residual_denominator"], 3)
        self.assertEqual(cell["neighbor_damage_denominator"], 3)
        self.assertEqual(cell["uncertain_either"], 2)
        self.assertEqual(cell["clean_cut_rate"], 0.5)
        self.assertAlmostEqual(cell["residual_rate"], 1 / 3)
        self.assertAlmostEqual(cell["neighbor_damage_rate"], 1 / 3)
        self.assertIsNone(_cell([])["clean_cut_rate"])

    def test_optional_boundary_and_draft(self) -> None:
        item = {"item_id": "i0001", "clip_duration": 2.0}
        result = {
            "schema": 2,
            "item_id": "i0001",
            "run_id": "r",
            "status": "draft",
            "residue": None,
            "neighbor_damage": None,
            "note": "",
            "judged_at": "now",
            "human_boundary": {"start": 0.1, "end": 1.5},
        }
        validate_judgment(result, item, "r")
        with self.assertRaises(ValueError):
            validate_judgment(result, item, "wrong")
        result["human_boundary"] = {"start": 1.5, "end": 2.5}
        with self.assertRaises(ValueError):
            validate_judgment(result, item, "r")
        result["human_boundary"] = None
        result["status"] = "complete"
        with self.assertRaises(ValueError):
            validate_judgment(result, item, "r")


if __name__ == "__main__":
    unittest.main()
