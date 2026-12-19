from __future__ import annotations

import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from interface_state import Sessions, preflight
from schema import fingerprint, load_manifest
from test_listen_cuts import fixture


class AssistedDiagnosticTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.dataset = self.root / "dataset"
        self.dataset.mkdir()
        fixture(self.dataset)
        manifest = load_manifest(self.dataset / "manifest.json")
        self.dataset_id = fingerprint(manifest)
        self.predictions = self.root / "predictions"
        self.predictions.mkdir()
        rows = []
        for clip in manifest["clips"]:
            rows.append({
                "schema": 1,
                "clip_id": clip["clip_id"],
                "dataset_fingerprint": self.dataset_id,
                "source_sha256": clip["source_sha256"].lower(),
                "mode": "asr",
                "assessment_kind": "speech-recognized",
                "words": [
                    {"word": "synthetic", "start": 0.2, "end": 0.5},
                    {"word": "sample", "start": 0.6, "end": 0.9},
                ],
            })
        hypotheses = self.predictions / "hypotheses.jsonl"
        hypotheses.write_text(
            "".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8"
        )
        self.run = self.predictions / "run.json"
        self.run.write_text(json.dumps({
            "schema": 1,
            "dataset_fingerprint": self.dataset_id,
            "hypotheses_id": hashlib.sha256(hypotheses.read_bytes()).hexdigest(),
            "mode": "asr",
            "model_identities": {
                "recognizer": {"model": "synthetic"},
                "aligner": {"model": "synthetic-aligner"},
            },
        }), encoding="utf-8")
        self.config = self.root / "assisted.json"
        self.config.write_text(json.dumps({
            "schema": 1,
            "sessions": [{
                "kind": "assisted-diagnostic",
                "dataset": str(self.dataset),
                "hypotheses": str(hypotheses),
                "run_metadata": str(self.run),
            }],
        }), encoding="utf-8")
        self.state = self.root / "assisted-state"

    def test_proposal_and_human_corrections_are_separate_and_resume(self) -> None:
        sessions = Sessions(self.config, self.state)
        session = sessions.get(0)
        draft = session.view(0)
        self.assertEqual(draft["proposal"]["words"][0]["word"], "synthetic")
        self.assertIn("aligner identity concealed", draft["proposal"]["source"])
        self.assertEqual(draft["values"]["corrections"][0], {
            "text": "synthetic", "start": 0.2, "end": 0.5,
        })
        values = draft["values"]
        values["corrections"][0] = {"text": "corrected", "start": 0.21, "end": 0.51}
        saved = session.save(0, {
            "revision": draft["revision"], "status": "complete", "values": values,
        })
        self.assertEqual(saved["proposal"]["words"][0]["word"], "synthetic")
        self.assertEqual(saved["values"]["corrections"][0]["text"], "corrected")
        record = json.loads(session.record_path(0).read_text(encoding="utf-8"))
        self.assertTrue(record["assisted"])
        self.assertNotIn("words", record)
        self.assertEqual(record["corrections"][0]["text"], "corrected")
        reopened = Sessions(self.config, self.state).get(0).view(0)
        self.assertEqual(reopened["proposal"]["words"][0]["word"], "synthetic")
        self.assertEqual(reopened["values"]["corrections"][0]["start"], 0.21)

    def test_skip_and_prediction_binding_refusal(self) -> None:
        session = Sessions(self.config, self.state).get(0)
        draft = session.view(0)
        values = draft["values"]
        values["skip_reason"] = "non-english"
        skipped = session.save(0, {
            "revision": draft["revision"], "status": "skipped", "values": values,
        })
        self.assertEqual(skipped["status"], "skipped")

        run = json.loads(self.run.read_text(encoding="utf-8"))
        run["dataset_fingerprint"] = "0" * 64
        self.run.write_text(json.dumps(run), encoding="utf-8")
        with self.assertRaises(ValueError):
            preflight(self.config, self.root / "other-state")


if __name__ == "__main__":
    unittest.main()
