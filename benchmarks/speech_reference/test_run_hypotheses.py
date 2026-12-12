from __future__ import annotations

import contextlib
import hashlib
import io
import json
import tempfile
import unittest
import wave
from argparse import Namespace
from pathlib import Path

import numpy as np
from run_hypotheses import run

from muteinous.core.speech.stages import Recognition
from muteinous.models.speech import WordTiming


class FakeRecognizer:
    identity = {"model": "fake-recognizer"}
    max_clip_seconds = 120.0

    def recognize(self, samples, cancelled):
        return Recognition("hello world", ("hello", "world"))


class FakeAligner:
    identity = {"model": "fake-aligner"}
    max_clip_seconds = 1.0

    def __init__(self):
        self.calls = []

    def align(self, samples, words, cancelled):
        self.calls.append(words)
        return tuple(
            WordTiming(word, 0.1 + index * 0.1, 0.15 + index * 0.1)
            if index == 0
            else WordTiming(word)
            for index, word in enumerate(words)
        )


class FakePipeline:
    def __init__(self):
        self.recognizer = FakeRecognizer()
        self.aligner = FakeAligner()
        self.gate = type("Gate", (), {"has_speech": lambda self, samples: True})()
        self.max_clip_seconds = 1.0


class RunHypothesesTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.clips = self.root / "clips"
        self.clips.mkdir()
        self.out = self.root / "private-output"
        self.annotations = self.root / "annotations"
        self.annotations.mkdir()
        self.pipeline = FakePipeline()

    def tearDown(self):
        self.temp.cleanup()

    def write_wav(self, clip_id, seconds=0.5):
        frames = int(16000 * seconds)
        with wave.open(str(self.clips / f"{clip_id}.wav"), "wb") as output:
            output.setnchannels(1)
            output.setsampwidth(2)
            output.setframerate(16000)
            output.writeframes((np.ones(frames, dtype="<i2") * 100).tobytes())

    def annotation(
        self, clip_id, *, status="complete", content="speech", language="english"
    ):
        return {
            "schema": 1,
            "clip_id": clip_id,
            "status": status,
            "content": content,
            "language": language,
            "non_speech_kind": None,
            "speaker_count": 1,
            "overlap": False,
            "overlap_spans": [],
            "quality_note": "",
            "words": [
                {
                    "text": "Hello,",
                    "start": 0.1,
                    "end": 0.2,
                    "uncertain": False,
                    "filler": False,
                    "alternatives": [],
                },
                {
                    "text": "world!",
                    "start": 0.2,
                    "end": 0.3,
                    "uncertain": False,
                    "filler": False,
                    "alternatives": [],
                },
            ],
            "annotated_at": "2026-12-09T00:00:00+00:00",
        }

    def setup_manifest(self, ids, duration=0.5):
        for clip_id in ids:
            self.write_wav(clip_id, duration)
        manifest = {
            "schema": 1,
            "seed": 1,
            "created": "2026-12-09T00:00:00+00:00",
            "roots": {"private": str(self.root)},
            "clips": [
                {
                    "clip_id": clip_id,
                    "root": "private",
                    "source_relative_path": clip_id,
                    "group": "test",
                    "source_sha256": hashlib.sha256((self.clips / f"{clip_id}.wav").read_bytes()).hexdigest(),
                    "duration_seconds": duration,
                    "sample_rate": 16000,
                    "channels": 1,
                    "bits": 16,
                }
                for clip_id in ids
            ],
        }
        self.manifest = self.root / "manifest.json"
        self.manifest.write_text(json.dumps(manifest), encoding="utf-8")

    def args(self, mode="asr", workers=1):
        return Namespace(
            models_root=self.root,
            manifest=self.manifest,
            clips_dir=self.clips,
            out=self.out,
            mode=mode,
            annotations=self.annotations,
            threads=1,
            workers=workers,
        )

    def execute(self, args):
        return run(args, lambda _: self.pipeline)

    def records(self):
        return [
            json.loads(line)
            for line in (self.out / "hypotheses.jsonl").read_text().splitlines()
        ]

    def test_asr_record_shape_and_output_does_not_expose_content_on_console(self):
        self.setup_manifest(["c0001"])
        stdout = io.StringIO()
        with contextlib.redirect_stdout(stdout):
            self.execute(self.args())
        record = self.records()[0]
        self.assertEqual(record["assessment_kind"], "speech-recognized")
        self.assertEqual(record["transcript"], "hello world")
        self.assertEqual(record["words"][0]["word"], "hello")
        metadata = json.loads((self.out / "run.json").read_text(encoding="utf-8"))
        self.assertEqual(record["dataset_fingerprint"], metadata["dataset_fingerprint"])
        self.assertEqual(record["source_sha256"], hashlib.sha256((self.clips / "c0001.wav").read_bytes()).hexdigest())
        self.assertEqual(metadata["hypotheses_id"], hashlib.sha256((self.out / "hypotheses.jsonl").read_bytes()).hexdigest())
        self.assertTrue(
            {"recognition_seconds", "alignment_seconds", "elapsed_seconds"}
            <= record.keys()
        )
        self.assertNotIn("hello", stdout.getvalue())
        self.assertNotIn(str(self.root), stdout.getvalue())

    def test_reference_alignment_filters_clips_and_preserves_mapping(self):
        ids = ["c0001", "c0002", "c0003"]
        self.setup_manifest(ids)
        (self.annotations / "c0001.json").write_text(
            json.dumps(self.annotation("c0001"))
        )
        (self.annotations / "c0002.json").write_text(
            json.dumps(self.annotation("c0002", status="draft"))
        )
        (self.annotations / "c0003.json").write_text(
            json.dumps(self.annotation("c0003", language="unsupported"))
        )
        self.execute(self.args("reference-aligned"))
        rows = self.records()
        self.assertEqual([row["clip_id"] for row in rows], ["c0001"])
        self.assertEqual(self.pipeline.aligner.calls, [("hello", "world")])
        self.assertEqual(
            [word["word"] for word in rows[0]["words"]], ["Hello,", "world!"]
        )
        self.assertIsNone(rows[0]["words"][1]["start"])

    def test_over_limit_reference_clip_is_not_assessed(self):
        self.setup_manifest(["c0001"], 1.2)
        (self.annotations / "c0001.json").write_text(
            json.dumps(self.annotation("c0001"))
        )
        self.execute(self.args("reference-aligned"))
        row = self.records()[0]
        self.assertEqual(row["assessment_kind"], "not-assessed")
        self.assertEqual(row["words"], [])
        self.assertEqual(self.pipeline.aligner.calls, [])

    def test_workers_preserve_manifest_order(self):
        ids = ["c0003", "c0001", "c0002"]
        self.setup_manifest(ids)
        self.execute(self.args(workers=3))
        self.assertEqual([row["clip_id"] for row in self.records()], ids)

    def test_refuses_repository_output(self):
        self.setup_manifest(["c0001"])
        args = self.args()
        args.out = Path(__file__).resolve().parents[2] / "private-test-output"
        with self.assertRaises(ValueError):
            self.execute(args)

    def test_refuses_existing_evidence_and_annotation_output(self):
        self.setup_manifest(["c0001"])
        self.execute(self.args())
        previous = (self.out / "hypotheses.jsonl").read_bytes()
        with self.assertRaises(ValueError):
            self.execute(self.args())
        self.assertEqual((self.out / "hypotheses.jsonl").read_bytes(), previous)
        args = self.args()
        args.out = self.annotations
        with self.assertRaises(ValueError):
            self.execute(args)

    def test_foreign_audio_with_reused_clip_id_is_not_processed(self):
        self.setup_manifest(["c0001"])
        self.write_wav("c0001", 0.6)
        self.execute(self.args())
        row = self.records()[0]
        self.assertEqual(row["assessment_kind"], "failed")
        self.assertEqual(row["words"], [])
        self.assertEqual(row["alignment_seconds"], 0.0)
        self.assertEqual(row["recognition_seconds"], 0.0)

    def test_clip_failure_has_fixed_code_not_exception_text(self):
        self.setup_manifest(["c0001"])
        self.pipeline.recognizer.recognize = lambda samples, cancelled: (
            _ for _ in ()
        ).throw(ValueError("secret transcript and path"))
        stdout = io.StringIO()
        with contextlib.redirect_stdout(stdout):
            self.execute(self.args())
        row = self.records()[0]
        self.assertEqual(row["assessment_kind"], "failed")
        self.assertEqual(row["failure_code"], "clip-processing-error")
        self.assertNotIn("secret", json.dumps(row))
        self.assertNotIn("secret", stdout.getvalue())


if __name__ == "__main__":
    unittest.main()
