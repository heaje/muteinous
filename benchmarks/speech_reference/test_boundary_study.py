from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from interface_state import Sessions
from test_listen_cuts import fixture


class BoundaryStudyTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.dataset = self.root / "dataset"
        self.dataset.mkdir()
        fixture(self.dataset)
        self.config = self.root / "config.json"
        self.config.write_text(json.dumps({"schema": 1, "sessions": [
            {"kind": "boundary-study", "dataset": str(self.dataset)}
        ]}), encoding="utf-8")
        self.state = self.root / "study-state"

    def test_private_independent_draft_complete_skip_and_reopen(self) -> None:
        session = Sessions(self.config, self.state).get(0)
        view = session.view(0)
        values = view["values"]
        values["left"] = {"text": "well", "start": 0.05, "end": 0.15, "state": "marked"}
        values["target"] = {"text": "alpha", "start": 0.2, "end": 0.4, "state": "marked"}
        values["right"] = {"text": "", "start": None, "end": None, "state": "absent"}
        with self.assertRaisesRegex(ValueError, "timed target"):
            session.save(0, {"revision": view["revision"], "status": "complete", "values": {
                **values, "target": {**values["target"], "start": None, "end": None},
            }})
        saved = session.save(0, {
            "revision": view["revision"], "status": "draft", "values": values,
        })
        record_path = self.state / "session-1" / "boundary-study" / "c0001.json"
        record = json.loads(record_path.read_text(encoding="utf-8"))
        self.assertEqual(record["version"], 1)
        self.assertEqual(record["status"], "draft")
        self.assertFalse((self.state / "session-1" / "annotations").exists())
        reopened = Sessions(self.config, self.state).get(0)
        self.assertEqual(reopened.view(0)["values"]["target"]["text"], "alpha")
        completed = reopened.save(0, {
            "revision": saved["revision"], "status": "complete", "values": values,
        })
        self.assertEqual(completed["status"], "complete")
        skipped = reopened.save(0, {
            "revision": completed["revision"], "status": "skipped",
            "values": {**values, "skip_reason": "non-english"},
        })
        self.assertEqual(skipped["status"], "skipped")
        record = json.loads(record_path.read_text(encoding="utf-8"))
        self.assertEqual(record["status"], "skipped")
        self.assertEqual(record["skip_reason"], "non-english")

    def test_invalid_time_and_incomplete_neighbor_are_refused(self) -> None:
        session = Sessions(self.config, self.state).get(0)
        view = session.view(0)
        values = view["values"]
        values["target"] = {"text": "alpha", "start": 0.2, "end": 1.1, "state": "marked"}
        values["left"] = {"text": "", "start": None, "end": None, "state": "marked"}
        values["right"] = {"text": "", "start": None, "end": None, "state": "uncertain"}
        with self.assertRaisesRegex(ValueError, "invalid word boundaries"):
            session.save(0, {"revision": view["revision"], "status": "draft", "values": values})
        values["target"] = {"text": "alpha", "start": 0.2, "end": 0.4, "state": "marked"}
        with self.assertRaisesRegex(ValueError, "neighbor words"):
            session.save(0, {"revision": view["revision"], "status": "complete", "values": values})

    def test_state_must_be_disjoint_from_dataset(self) -> None:
        with self.assertRaises(ValueError):
            Sessions(self.config, self.dataset / "state")


if __name__ == "__main__":
    unittest.main()
