"""Local session routing, resume, and save-integrity contracts."""

from __future__ import annotations

import contextlib
import io
import json
import tempfile
import unittest
from argparse import Namespace
from pathlib import Path

from interface_state import Conflict, Sessions
from listen_cuts import prepare
from test_listen_cuts import fixture


class SessionTests(unittest.TestCase):
    def test_annotation_drafts_and_correction(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            fixture(root)
            config = root / "config.json"
            config.write_text(json.dumps({
                "schema": 1,
                "sessions": [{"kind": "annotation", "dataset": str(root / "dataset")}],
            }), encoding="utf-8")
            dataset = root / "dataset"
            dataset.mkdir()
            (root / "manifest.json").replace(dataset / "manifest.json")
            (root / "clips").replace(dataset / "clips")
            state = root / "state"
            session = Sessions(config, state).get(0)
            view = session.view(0)
            values = view["values"]
            values.update(
                content="speech", language="english", speaker="unknown",
                overlap="unknown", transcript="Hello",
                words=[{
                    "text": "Hello", "start": None, "end": None,
                    "filler": False, "uncertain": True, "alternatives": [],
                }],
            )
            complete = session.save(0, {
                "revision": view["revision"], "status": "complete", "values": values,
            })
            self.assertEqual(session.status(0)["status"], "complete")
            with self.assertRaises(Conflict):
                session.save(0, {
                    "revision": "", "status": "draft", "values": values,
                })
            session.save(0, {
                "revision": complete["revision"], "status": "skipped", "values": values,
            })
            session.set_cursor(0)
            reopened = Sessions(config, state).get(0)
            self.assertEqual(reopened.view(0)["status"], "skipped")
            record, _ = reopened.record(0)
            self.assertEqual(record["status"], "draft")
            self.assertEqual(reopened.cursor(), 0)

    def test_mixed_queue_routes_colliding_ids_privately(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            manifest, clips, hyp, annotations = fixture(root)
            args = Namespace(
                manifest=manifest, clips_dir=clips, hypotheses=hyp,
                annotations=annotations, mode="asr", out=root / "run-a",
                targets_per_clip=1, seed=3, head_ms=0, tail_ms=0,
                min_letters=3, limit_clips=None, paired_with=None,
            )
            with contextlib.redirect_stdout(io.StringIO()):
                first = prepare(args)
                args.paired_with = args.out
                args.out = root / "run-b"
                second = prepare(args)
            config = root / "config.json"
            config.write_text(json.dumps({
                "schema": 1, "sessions": [{
                    "kind": "listening", "seed": 19,
                    "runs": [str(root / "run-a"), str(root / "run-b")],
                }],
            }), encoding="utf-8")
            state = root / "state"
            session = Sessions(config, state).get(0)
            queue = session.queue.copy()
            for i in range(2):
                view = session.view(i)
                self.assertNotIn("run_id", json.dumps(view))
                self.assertNotIn("cut_start", json.dumps(view))
                self.assertNotIn("run-a", json.dumps(session.public()))
                values = view["values"]
                values.update(residue="none", neighbor_damage="unknown")
                session.save(i, {
                    "revision": view["revision"], "status": "complete",
                    "values": values,
                })
            actual = [
                json.loads((state / "session-1" / f"run-{run}" /
                            "judgments" / "i0001.json").read_text(encoding="utf-8"))
                for run in (1, 2)
            ]
            self.assertEqual(
                [record["run_id"] for record in actual],
                [first["run_id"], second["run_id"]],
            )
            self.assertEqual(Sessions(config, state).get(0).queue, queue)
            self.assertFalse((root / "run-a" / "judgments").exists())


if __name__ == "__main__":
    unittest.main()
