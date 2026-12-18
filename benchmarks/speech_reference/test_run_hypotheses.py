from __future__ import annotations

import contextlib
import hashlib
import io
import json
import math
import multiprocessing
import sys
import tempfile
from types import SimpleNamespace
import unittest
import wave
from argparse import Namespace
from pathlib import Path
from unittest.mock import patch

import numpy as np
import score
import run_hypotheses
from run_hypotheses import run
from schema import load_manifest
import record_lock

from muteinous.core.speech.stages import ClipAnalysisError, Recognition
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


class FailingSecondAligner(FakeAligner):
    """Accepts the first clip, then rejects the next with a recognized clip-level failure."""

    def align(self, samples, words, cancelled):
        if self.calls:
            self.calls.append(words)
            raise ClipAnalysisError("aligner rejected clip")
        return super().align(samples, words, cancelled)


class FakePipeline:
    def __init__(self):
        self.recognizer = FakeRecognizer()
        self.aligner = FakeAligner()
        self.gate = type("Gate", (), {"has_speech": lambda self, samples: True})()
        self.max_clip_seconds = 1.0


def _hold_managed_root(directory, ready, release):
    with record_lock.record_lock(Path(directory)):
        ready.set()
        if not release.wait(15):
            raise RuntimeError("test did not release lock holder")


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

    def non_speech_annotation(self, clip_id, kind="silence"):
        return {
            "schema": 1,
            "clip_id": clip_id,
            "status": "complete",
            "content": "non-speech",
            "language": None,
            "non_speech_kind": kind,
            "speaker_count": 0,
            "overlap": False,
            "overlap_spans": [],
            "quality_note": "",
            "words": [],
            "annotated_at": "2026-12-09T00:00:00+00:00",
        }

    def assertClose(self, actual, expected):
        # Timings are microseconds; compare relatively, not with absolute places.
        self.assertIsNotNone(actual)
        self.assertTrue(
            math.isclose(actual, expected, rel_tol=1e-9, abs_tol=1e-15),
            f"{actual!r} != {expected!r}",
        )

    def score_argv(self, name, hypotheses, run_json=None, hypotheses_b=None):
        aggregate = self.root / f"{name}.json"
        argv = [
            "--manifest", str(self.manifest),
            "--annotations", str(self.annotations),
            "--hypotheses", str(hypotheses),
            "--label", "pilot",
            "--protocol-revision", "test",
            "--out", str(aggregate),
        ]
        if run_json is not None:
            argv += ["--run-json", str(run_json)]
        if hypotheses_b is not None:
            argv += ["--hypotheses-b", str(hypotheses_b)]
        return argv, aggregate

    def score_output(self, name, *, run_json=True):
        argv, aggregate = self.score_argv(
            name, self.out / "hypotheses.jsonl", self.out / "run.json" if run_json else None
        )
        self.assertEqual(score.main(argv), 0)
        return json.loads(aggregate.read_text(encoding="utf-8"))

    def setup_manifest(self, ids, duration=0.5, truncated=()):
        for clip_id in ids:
            self.write_wav(clip_id, duration)
        for clip_id in truncated:
            # Truncate before hashing so the manifest still matches: a real decode failure.
            path = self.clips / f"{clip_id}.wav"
            data = path.read_bytes()
            path.write_bytes(data[: len(data) // 2])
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
            aligner_backend="wav2vec2",
            nemo_dir=None,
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

    def test_run_metadata_records_selected_aligner_backend_and_identity(self):
        self.setup_manifest(["c0001"])
        args = self.args()
        args.aligner_backend = "nemo_int8"
        self.execute(args)
        metadata = json.loads((self.out / "run.json").read_text(encoding="utf-8"))
        self.assertEqual(metadata["aligner_backend"], "nemo_int8")
        self.assertEqual(metadata["model_identities"]["aligner"], {"model": "fake-aligner"})
        self.assertEqual(
            metadata["model_identities"]["recognizer"], {"model": "fake-recognizer"}
        )

    def test_reference_alignment_uses_selected_backend_normalization(self):
        self.setup_manifest(["c0001"])
        (self.annotations / "c0001.json").write_text(
            json.dumps(self.annotation("c0001"))
        )
        args = self.args("reference-aligned")
        args.aligner_backend = "nemo_int8"
        with patch(
            "muteinous.infrastructure.inference.nemo_ctc.normalize_word",
            side_effect=lambda word: f"candidate:{word}",
        ):
            self.execute(args)
        self.assertEqual(
            self.pipeline.aligner.calls,
            [("candidate:Hello,", "candidate:world!")],
        )

    def test_cli_aligner_selection_defaults_to_wav2vec_and_requires_candidate_dir(self):
        base = [
            "--models-root", str(self.root),
            "--manifest", str(self.root / "manifest.json"),
            "--clips-dir", str(self.clips),
            "--out", str(self.out),
            "--mode", "asr",
        ]
        with patch.object(sys, "argv", ["run_hypotheses.py", *base]):
            self.assertEqual(run_hypotheses._arguments().aligner_backend, "wav2vec2")
        with patch.object(
            sys,
            "argv",
            ["run_hypotheses.py", *base, "--aligner-backend", "nemo_int8"],
        ):
            with self.assertRaises(SystemExit):
                run_hypotheses._arguments()

    def test_candidate_selection_composes_candidate_with_existing_recognizer_store(self):
        args = Namespace(
            models_root=self.root,
            threads=1,
            aligner_backend="nemo_int8",
            nemo_dir=self.root / "nemo",
        )
        candidate = SimpleNamespace(
            manifest=SimpleNamespace(model_id="research-nemo-int8")
        )
        backend, plan = object(), object()
        installed = object()
        with (
            patch.object(run_hypotheses, "ModelStore", return_value=installed),
            patch.object(run_hypotheses, "_nemo_backend", return_value=(backend, candidate)),
            patch.object(run_hypotheses, "plan_speech_analysis", return_value=plan) as make_plan,
            patch.object(
                run_hypotheses, "build_speech_pipeline", return_value=self.pipeline
            ) as build,
        ):
            result = run_hypotheses._build_selected_pipeline(args)
        self.assertIs(result, self.pipeline)
        self.assertIs(make_plan.call_args.kwargs["aligner_backend"], backend)
        research_store = make_plan.call_args.args[0]
        self.assertIs(research_store.installed, installed)
        self.assertIs(research_store.candidate, candidate)
        self.assertIs(build.call_args.kwargs["aligner_backend"], backend)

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

    def test_reference_alignment_is_blocked_by_managed_root_lock(self):
        self.setup_manifest(["c0001"])
        managed_root = self.root / "managed-state"
        self.annotations = managed_root / "session-1" / "annotations"
        self.annotations.mkdir(parents=True)
        (managed_root / "session-count.json").write_text(json.dumps({
            "state_id": "0123456789abcdef0123456789abcdef", "count": 1,
        }))
        (managed_root / ".writer.lock").write_bytes(b"\0")
        (self.annotations / "c0001.json").write_text(
            json.dumps(self.annotation("c0001"))
        )
        context = multiprocessing.get_context("spawn")
        ready, release = context.Event(), context.Event()
        holder = context.Process(
            target=_hold_managed_root,
            args=(str(self.annotations), ready, release),
        )
        holder.start()
        try:
            self.assertTrue(ready.wait(10))
            with self.assertRaises(OSError):
                self.execute(self.args("reference-aligned"))
            self.assertFalse(self.out.exists())
        finally:
            release.set()
            holder.join(10)
            if holder.is_alive():
                holder.terminate()
                holder.join()
        self.assertEqual(holder.exitcode, 0)
        self.execute(self.args("reference-aligned"))
        self.assertEqual(len(self.records()), 1)
        self.assertTrue((self.out / "run.json").is_file())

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
        calls = []
        self.pipeline.recognizer.recognize = lambda *args: calls.append(args)
        with self.assertRaisesRegex(ValueError, "clip audio identity mismatch"):
            self.execute(self.args())
        self.assertFalse(self.out.exists())
        self.assertEqual(calls, [])

    def test_late_audio_identity_mismatch_is_unbound(self):
        self.setup_manifest(["c0001"])
        def mutate_after_preflight(_):
            self.write_wav("c0001", 0.6)
            return self.pipeline
        run(self.args(), mutate_after_preflight)
        row = self.records()[0]
        self.assertEqual(row["failure_code"], "source-identity-mismatch")
        self.assertNotIn("dataset_fingerprint", row)
        self.assertNotIn("source_sha256", row)
        result = score.score(
            load_manifest(self.manifest), self.annotations,
            self.out / "hypotheses.jsonl", "pilot", "test",
        )
        self.assertFalse(result["source_identities_verified"])

    def test_stage_timing_is_null_unless_that_stage_completed(self):
        self.setup_manifest(["c0001", "c0002", "c0003"], truncated=("c0002",))
        self.pipeline.aligner = FailingSecondAligner()
        self.execute(self.args())
        rows = {row["clip_id"]: row for row in self.records()}
        self.assertEqual(rows["c0001"]["assessment_kind"], "speech-recognized")
        self.assertIsNotNone(rows["c0001"]["recognition_seconds"])
        self.assertIsNotNone(rows["c0001"]["alignment_seconds"])
        # Decoding fails before any stage runs, so neither stage was measured.
        self.assertEqual(rows["c0002"]["assessment_kind"], "failed")
        self.assertIsNone(rows["c0002"]["recognition_seconds"])
        self.assertIsNone(rows["c0002"]["alignment_seconds"])
        # Recognition completed before the aligner rejected the clip.
        self.assertEqual(rows["c0003"]["assessment_kind"], "failed")
        self.assertIsNotNone(rows["c0003"]["recognition_seconds"])
        self.assertIsNone(rows["c0003"]["alignment_seconds"])

    def test_reference_run_has_no_recognition_measurement(self):
        self.setup_manifest(["c0001", "c0002"], truncated=("c0002",))
        (self.annotations / "c0001.json").write_text(json.dumps(self.annotation("c0001")))
        (self.annotations / "c0002.json").write_text(
            json.dumps(self.non_speech_annotation("c0002"))
        )
        self.execute(self.args("reference-aligned"))
        rows = {row["clip_id"]: row for row in self.records()}
        self.assertIsNone(rows["c0001"]["recognition_seconds"])
        self.assertIsNotNone(rows["c0001"]["alignment_seconds"])
        self.assertEqual(rows["c0002"]["assessment_kind"], "failed")
        self.assertIsNone(rows["c0002"]["recognition_seconds"])
        self.assertIsNone(rows["c0002"]["alignment_seconds"])

    def test_scored_stage_medians_use_only_completed_stage_timings(self):
        """Resource medians cover records whose stage completed: unrun and raising stages
        are excluded, while completed stages on failed clips are still included."""
        self.setup_manifest(["c0001", "c0002"], truncated=("c0002",))
        (self.annotations / "c0001.json").write_text(json.dumps(self.annotation("c0001")))
        (self.annotations / "c0002.json").write_text(json.dumps(self.annotation("c0002")))
        self.execute(self.args())
        success = {row["clip_id"]: row for row in self.records()}["c0001"]
        resources = self.score_output("asr-resources")["metrics"]["resources"]
        self.assertClose(resources["recognition_rtf_median"], success["recognition_seconds"] / 0.5)
        self.assertClose(resources["alignment_rtf_median"], success["alignment_seconds"] / 0.5)

    def test_failed_record_after_completed_recognition_keeps_recognition_timing(self):
        self.setup_manifest(["c0001", "c0002", "c0003"], truncated=("c0002",))
        self.pipeline.aligner = FailingSecondAligner()
        for clip_id in ("c0001", "c0002", "c0003"):
            (self.annotations / f"{clip_id}.json").write_text(
                json.dumps(self.annotation(clip_id))
            )
        self.execute(self.args())
        rows = {row["clip_id"]: row for row in self.records()}
        self.assertEqual(rows["c0003"]["assessment_kind"], "failed")
        resources = self.score_output("failed-after-recognition")["metrics"]["resources"]
        # Both completed recognitions count, including the one on the failed clip.
        self.assertClose(
            resources["recognition_rtf_median"],
            (rows["c0001"]["recognition_seconds"] + rows["c0003"]["recognition_seconds"]) / 2 / 0.5,
        )
        # Only the completed alignment on the successful clip counts.
        self.assertClose(resources["alignment_rtf_median"], rows["c0001"]["alignment_seconds"] / 0.5)

    def test_bound_run_mode_rejects_records_of_another_mode(self):
        self.setup_manifest(["c0001", "c0002"])
        (self.annotations / "c0001.json").write_text(json.dumps(self.annotation("c0001")))
        (self.annotations / "c0002.json").write_text(
            json.dumps(self.non_speech_annotation("c0002"))
        )
        self.execute(self.args("reference-aligned"))
        mixed = self.root / "mixed"
        mixed.mkdir()
        hypotheses = mixed / "hypotheses.jsonl"
        hypotheses.write_text(
            (self.out / "hypotheses.jsonl").read_text(encoding="utf-8")
            + json.dumps(
                {
                    "schema": 1,
                    "clip_id": "c0002",
                    "mode": "asr",
                    "assessment_kind": "speech-recognized",
                    "transcript": "uh",
                    "words": [{"word": "uh", "start": None, "end": None}],
                    "bounded_output": False,
                    "duration_seconds": 0.5,
                    "recognition_seconds": 0.1,
                    "alignment_seconds": None,
                    "elapsed_seconds": 0.2,
                }
            )
            + "\n",
            encoding="utf-8",
        )
        # Rebind run.json to the altered file, so only the mode disagrees.
        metadata = json.loads((self.out / "run.json").read_text(encoding="utf-8"))
        metadata["hypotheses_id"] = hashlib.sha256(hypotheses.read_bytes()).hexdigest()
        run_json = mixed / "run.json"
        run_json.write_text(json.dumps(metadata), encoding="utf-8")
        argv, aggregate = self.score_argv("mixed-mode", hypotheses, run_json)
        with self.assertRaises(ValueError):
            score.main(argv)
        self.assertFalse(aggregate.exists())

    def test_comparison_run_of_another_mode_is_refused(self):
        self.setup_manifest(["c0001"])
        (self.annotations / "c0001.json").write_text(json.dumps(self.annotation("c0001")))
        self.execute(self.args())
        reference = self.args("reference-aligned")
        reference.out = self.root / "reference-out"
        self.execute(reference)
        argv, aggregate = self.score_argv(
            "comparison-mode",
            self.out / "hypotheses.jsonl",
            self.out / "run.json",
            hypotheses_b=reference.out / "hypotheses.jsonl",
        )
        with self.assertRaises(ValueError):
            score.main(argv)
        self.assertFalse(aggregate.exists())

    def test_same_mode_bound_comparison_reports_determinism(self):
        self.setup_manifest(["c0001"])
        (self.annotations / "c0001.json").write_text(json.dumps(self.annotation("c0001")))
        self.execute(self.args())
        second = self.args()
        second.out = self.root / "asr-second"
        self.execute(second)
        argv, aggregate = self.score_argv(
            "same-mode",
            self.out / "hypotheses.jsonl",
            self.out / "run.json",
            hypotheses_b=second.out / "hypotheses.jsonl",
        )
        self.assertEqual(score.main(argv), 0)
        determinism = json.loads(aggregate.read_text(encoding="utf-8"))["metrics"]["determinism"]
        self.assertEqual(determinism["common_clips"], 1)
        self.assertEqual(determinism["identical_transcripts_and_words"], 1)

    def copy_unbound_hypotheses(self, source, name):
        """Copy hypotheses without run.json, as a historical unbound pilot file."""
        directory = self.root / name
        directory.mkdir()
        (directory / "hypotheses.jsonl").write_bytes(source.read_bytes())
        return directory / "hypotheses.jsonl"

    def test_determinism_refuses_asr_against_reference_aligned_even_unbound(self):
        self.setup_manifest(["c0001"])
        (self.annotations / "c0001.json").write_text(json.dumps(self.annotation("c0001")))
        self.execute(self.args())
        reference = self.args("reference-aligned")
        reference.out = self.root / "reference-out"
        self.execute(reference)
        unbound_reference = self.copy_unbound_hypotheses(
            reference.out / "hypotheses.jsonl", "unbound-reference"
        )
        unbound_asr = self.copy_unbound_hypotheses(
            self.out / "hypotheses.jsonl", "unbound-asr"
        )
        cases = {
            "bound-asr-unbound-reference": (self.out / "run.json", self.out / "hypotheses.jsonl"),
            "unbound-asr-unbound-reference": (None, unbound_asr),
        }
        for name, (run_json, primary) in cases.items():
            with self.subTest(case=name):
                argv, aggregate = self.score_argv(
                    f"refused-{name}", primary, run_json, hypotheses_b=unbound_reference
                )
                with self.assertRaises(ValueError):
                    score.main(argv)
                self.assertFalse(aggregate.exists())

    def test_unbound_same_mode_comparison_reports_determinism(self):
        self.setup_manifest(["c0001"])
        (self.annotations / "c0001.json").write_text(json.dumps(self.annotation("c0001")))
        self.execute(self.args())
        primary = self.copy_unbound_hypotheses(self.out / "hypotheses.jsonl", "unbound-primary")
        second = self.copy_unbound_hypotheses(self.out / "hypotheses.jsonl", "unbound-second")
        argv, aggregate = self.score_argv("unbound-same-mode", primary, hypotheses_b=second)
        self.assertEqual(score.main(argv), 0)
        determinism = json.loads(aggregate.read_text(encoding="utf-8"))["metrics"]["determinism"]
        self.assertEqual(determinism["common_clips"], 1)
        self.assertEqual(determinism["identical_transcripts_and_words"], 1)

    def test_bound_run_mode_must_be_a_known_string(self):
        self.setup_manifest(["c0001"])
        (self.annotations / "c0001.json").write_text(json.dumps(self.annotation("c0001")))
        self.execute(self.args("reference-aligned"))
        metadata = json.loads((self.out / "run.json").read_text(encoding="utf-8"))
        for index, invalid in enumerate((["reference-aligned"], "reference", None)):
            metadata["mode"] = invalid
            run_json = self.root / f"invalid-run-{index}.json"
            run_json.write_text(json.dumps(metadata), encoding="utf-8")
            argv, aggregate = self.score_argv(
                f"invalid-mode-{index}", self.out / "hypotheses.jsonl", run_json
            )
            with self.subTest(mode=invalid), self.assertRaises(ValueError):
                score.main(argv)
            self.assertFalse(aggregate.exists())

    def test_reference_run_recognition_median_is_absent(self):
        self.setup_manifest(["c0001", "c0002"], truncated=("c0002",))
        (self.annotations / "c0001.json").write_text(json.dumps(self.annotation("c0001")))
        (self.annotations / "c0002.json").write_text(
            json.dumps(self.non_speech_annotation("c0002"))
        )
        self.execute(self.args("reference-aligned"))
        success = {row["clip_id"]: row for row in self.records()}["c0001"]
        resources = self.score_output("reference-resources")["metrics"]["resources"]
        self.assertIsNone(resources["recognition_rtf_median"])
        self.assertClose(resources["alignment_rtf_median"], success["alignment_seconds"] / 0.5)

    def test_empty_reference_run_counts_non_applicable_clips_from_run_mode(self):
        self.setup_manifest(["c0001", "c0002"])
        for clip_id in ("c0001", "c0002"):
            (self.annotations / f"{clip_id}.json").write_text(
                json.dumps(self.non_speech_annotation(clip_id))
            )
        self.execute(self.args("reference-aligned"))
        self.assertEqual(self.records(), [])
        counts = self.score_output("empty-run")["counts"]
        self.assertEqual(counts["not_applicable"], 2)
        self.assertEqual(counts["missing_hypothesis"], 0)
        # Without bound run metadata, an empty file cannot identify its mode.
        bare = self.score_output("empty-bare", run_json=False)["counts"]
        self.assertEqual(bare["missing_hypothesis"], 2)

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
