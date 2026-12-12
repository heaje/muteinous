"""Conservative paired target selection across separate listening runs."""

from __future__ import annotations

import contextlib
import io
import json
import tempfile
import unittest
from argparse import Namespace
from pathlib import Path

from listen_cuts import prepare
from test_listen_cuts import fixture


class PairedCutsTests(unittest.TestCase):
    def test_intersection_excludes_unplaced_counterpart_before_sampling(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            manifest, clips, hypotheses, annotations = fixture(root)
            other = root / "other.jsonl"
            record = json.loads(hypotheses.read_text(encoding="utf-8"))
            record["words"][0]["start"] = None
            record["words"][0]["end"] = None
            other.write_text(json.dumps(record) + "\n", encoding="utf-8")
            args = Namespace(
                manifest=manifest, clips_dir=clips, hypotheses=hypotheses,
                annotations=annotations, mode="asr", out=root / "first",
                seed=3, targets_per_clip=10, min_letters=3,
                head_ms=0, tail_ms=0, limit_clips=None,
                paired_with=None, paired_hypotheses=[other],
            )
            with contextlib.redirect_stdout(io.StringIO()):
                first = prepare(args)
                self.assertTrue(first["items"])
                self.assertNotIn(0, {i["word_index"] for i in first["items"]})
                args.paired_hypotheses = None
                args.paired_with = args.out
                args.hypotheses = other
                args.out = root / "second"
                second = prepare(args)
            self.assertEqual(
                {i["word_index"] for i in first["items"]},
                {i["word_index"] for i in second["items"]},
            )

    def test_same_occurrences_or_explicit_refusal(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            manifest, clips, hypotheses, annotations = fixture(root)
            args = Namespace(
                manifest=manifest,
                clips_dir=clips,
                hypotheses=hypotheses,
                annotations=annotations,
                mode="asr",
                out=root / "first",
                seed=3,
                targets_per_clip=2,
                min_letters=3,
                head_ms=0,
                tail_ms=0,
                limit_clips=None,
                paired_with=None,
            )
            with contextlib.redirect_stdout(io.StringIO()):
                first = prepare(args)
                args.paired_with = args.out
                args.out = root / "second"
                args.seed = 9
                second = prepare(args)
            self.assertEqual(
                {(i["clip_id"], i["word_index"]) for i in first["items"]},
                {(i["clip_id"], i["word_index"]) for i in second["items"]},
            )
            record = json.loads(hypotheses.read_text(encoding="utf-8"))
            record["words"][0]["word"] = "different"
            hypotheses.write_text(json.dumps(record) + "\n", encoding="utf-8")
            args.out = root / "third"
            with self.assertRaises(ValueError):
                prepare(args)
            args.paired_with = None
            args.min_letters = 2
            with self.assertRaises(ValueError):
                prepare(args)
            self.assertFalse(args.out.exists())


if __name__ == "__main__":
    unittest.main()
