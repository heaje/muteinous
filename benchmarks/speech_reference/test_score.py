import contextlib
import hashlib
import io
import json
import subprocess
import sys
import tempfile
import unittest
import wave
from argparse import Namespace
from pathlib import Path

import score
from run_hypotheses import run
from schema import fingerprint, write_annotation_atomic


class _RunnerRecognizer:
    identity = {"model": "fake-recognizer"}


class _RunnerAligner:
    identity = {"model": "fake-aligner"}
    max_clip_seconds = 1.0

    def align(self, samples, words, cancelled):
        raise AssertionError("non-applicable clips must not reach the aligner")


class _RunnerPipeline:
    recognizer = _RunnerRecognizer()
    aligner = _RunnerAligner()


def _write_wav(path, frames=8000):
    with wave.open(str(path), "wb") as output:
        output.setnchannels(1)
        output.setsampwidth(2)
        output.setframerate(16000)
        output.writeframes(b"\x64\x00" * frames)


class ScoreContracts(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.annotations = self.root / "annotations"
        self.annotations.mkdir()

    def tearDown(self):
        self.temp.cleanup()

    def manifest_clip(self, clip_id, duration=2):
        return {
            "clip_id": clip_id,
            "root": "synthetic",
            "source_relative_path": "input",
            "group": "test",
            "source_sha256": "0" * 64,
            "duration_seconds": duration,
            "sample_rate": 16000,
            "channels": 1,
            "bits": 16,
        }

    def annotation(
        self,
        clip_id,
        words=(),
        *,
        language="english",
        content="speech",
        kind=None,
        overlap=False,
        speakers=1,
        status="complete",
    ):
        return {
            "schema": 1,
            "clip_id": clip_id,
            "status": status,
            "content": content,
            "language": language,
            "non_speech_kind": kind,
            "speaker_count": speakers,
            "overlap": overlap,
            "overlap_spans": [],
            "quality_note": "",
            "annotated_at": "2026-01-01T00:00:00Z",
            "words": list(words),
        }

    def word(
        self, text, start=0.1, end=0.3, uncertain=False, alternatives=(), filler=False
    ):
        return {
            "text": text,
            "start": start,
            "end": end,
            "uncertain": uncertain,
            "filler": filler,
            "alternatives": list(alternatives),
        }

    def hypothesis(
        self,
        clip_id,
        words,
        *,
        assessment="speech-recognized",
        mode="asr",
        transcript="words",
        duration=2,
    ):
        return {
            "schema": 1,
            "clip_id": clip_id,
            "mode": mode,
            "assessment_kind": assessment,
            "transcript": transcript,
            "words": words,
            "bounded_output": False,
            "duration_seconds": duration,
            "recognition_seconds": 0.2,
            "alignment_seconds": 0.1,
            "elapsed_seconds": 0.5,
        }

    def run_score(self, annotations, hypotheses, clips=None, b=None):
        clips = clips or [self.manifest_clip(key) for key in annotations]
        for key, annotation in annotations.items():
            write_annotation_atomic(self.annotations, annotation)
        manifest = {"clips": clips}
        source = self.root / "hypotheses.jsonl"
        source.write_text(
            "".join(json.dumps(x) + "\n" for x in hypotheses), encoding="utf8"
        )
        second = None
        if b is not None:
            second = self.root / "other.jsonl"
            second.write_text("".join(json.dumps(x) + "\n" for x in b), encoding="utf8")
        return score.score(
            manifest,
            self.annotations,
            source,
            "pilot",
            "test-revision",
            hypotheses_b=second,
        )

    def test_heldout_refuses_foreign_or_unbound_source_and_stale_reference(self):
        clip = self.manifest_clip("c0001")
        manifest = {"clips": [clip]}
        binding = {"dataset_fingerprint": fingerprint(manifest), "source_sha256": clip["source_sha256"]}
        annotation = self.annotation("c0001", [self.word("hello")])
        annotation.update(schema=2, speaker="one", speaker_count=None, overlap="no")
        annotation.pop("speaker_count")
        annotation.pop("overlap")
        annotation.update(speaker="one", overlap="no")
        annotation.update(binding)
        write_annotation_atomic(self.annotations, annotation)
        hypothesis = self.hypothesis("c0001", [{"word": "hello", "start": 0.1, "end": 0.3}], mode="reference-aligned")
        hypothesis.update(binding, reference_fingerprint=fingerprint(annotation))
        source = self.root / "hypotheses.jsonl"
        metadata = {"dataset_fingerprint": binding["dataset_fingerprint"]}
        def evaluate():
            source.write_text(json.dumps(hypothesis) + "\n", encoding="utf-8")
            metadata["hypotheses_id"] = hashlib.sha256(source.read_bytes()).hexdigest()
            return score.score(manifest, self.annotations, source, "held-out", "test", metadata)
        self.assertTrue(evaluate()["source_identities_verified"])
        metadata["dataset_fingerprint"] = "1" * 64
        with self.assertRaisesRegex(ValueError, "hypothesis run identity mismatch"):
            evaluate()
        metadata["dataset_fingerprint"] = binding["dataset_fingerprint"]
        hypothesis["source_sha256"] = "1" * 64
        with self.assertRaisesRegex(ValueError, "dataset/audio identity mismatch"):
            evaluate()
        hypothesis.update(binding)
        hypothesis["reference_fingerprint"] = "1" * 64
        with self.assertRaisesRegex(ValueError, "reference annotation identity mismatch"):
            evaluate()
        hypothesis.pop("dataset_fingerprint")
        hypothesis.pop("source_sha256")
        with self.assertRaisesRegex(ValueError, "missing dataset/audio identity"):
            evaluate()

    def test_heldout_requires_schema2_and_second_run_binding(self):
        clip = self.manifest_clip("c0001")
        manifest = {"clips": [clip]}
        binding = {"dataset_fingerprint": fingerprint(manifest), "source_sha256": clip["source_sha256"]}
        annotation = self.annotation("c0001", [self.word("hello")])
        annotation.update(binding)
        write_annotation_atomic(self.annotations, annotation)
        hypothesis = self.hypothesis("c0001", [{"word": "hello"}])
        hypothesis.update(binding)
        source = self.root / "hypotheses.jsonl"
        source.write_text(json.dumps(hypothesis) + "\n")
        metadata = {
            "dataset_fingerprint": binding["dataset_fingerprint"],
            "hypotheses_id": hashlib.sha256(source.read_bytes()).hexdigest(),
        }
        with self.assertRaisesRegex(ValueError, "schema 2 annotations"):
            score.score(manifest, self.annotations, source, "held-out", "test", metadata)

        annotation.update(schema=2, speaker="one", overlap="no")
        annotation.pop("speaker_count")
        annotation["overlap"] = "no"
        write_annotation_atomic(self.annotations, annotation)
        second = self.root / "second.jsonl"
        second.write_text(json.dumps(hypothesis) + "\n")
        with self.assertRaisesRegex(ValueError, "missing hypothesis run identity"):
            score.score(
                manifest, self.annotations, source, "held-out", "test", metadata,
                hypotheses_b=second,
            )

    def test_heldout_skips_legacy_draft_without_schema_or_identity_checks(self):
        clips = [self.manifest_clip("c0001"), self.manifest_clip("c0002")]
        manifest = {"clips": clips}
        dataset = fingerprint(manifest)
        binding = {"dataset_fingerprint": dataset, "source_sha256": "0" * 64}
        complete = self.annotation("c0001", [self.word("hello")])
        complete.update(schema=2, speaker="one", overlap="no", **binding)
        complete.pop("speaker_count")
        write_annotation_atomic(self.annotations, complete)
        # Realistic historical schema 1 draft: unaligned words and no identity fields.
        draft = self.annotation(
            "c0002", [self.word("draft", start=None, end=None)], status="draft"
        )
        write_annotation_atomic(self.annotations, draft)
        source = self.root / "hypotheses.jsonl"
        source.write_text(
            json.dumps(
                self.hypothesis("c0001", [{"word": "hello", "start": 0.1, "end": 0.3}])
                | binding
            )
            + "\n"
            + json.dumps(self.hypothesis("c0002", [{"word": "junk"}]) | binding)
            + "\n",
            encoding="utf-8",
        )
        metadata = {
            "dataset_fingerprint": dataset,
            "hypotheses_id": hashlib.sha256(source.read_bytes()).hexdigest(),
        }
        result = score.score(manifest, self.annotations, source, "held-out", "test", metadata)
        self.assertTrue(result["source_identities_verified"])
        self.assertEqual(result["counts"]["draft_annotations"], 1)
        self.assertEqual(result["counts"]["scored"], 1)
        self.assertEqual(result["metrics"]["wer"]["reference_words"], 1)
        self.assertEqual(result["metrics"]["wer"]["insertions"], 0)

        # Skipping the draft must not relax identity checks on complete records.
        complete.update(dataset_fingerprint="1" * 64)
        write_annotation_atomic(self.annotations, complete)
        with self.assertRaisesRegex(ValueError, "dataset/audio identity mismatch"):
            score.score(manifest, self.annotations, source, "held-out", "test", metadata)

    def test_reference_aligned_hypothesis_for_non_applicable_clip_is_rejected(self):
        annotations = {
            "c0001": self.annotation(
                "c0001", content="non-speech", language=None, kind="silence", speakers=0
            ),
            "c0002": self.annotation("c0002", [self.word("bonjour")], language="unsupported"),
        }
        for clip_id in annotations:
            with self.subTest(clip=clip_id), self.assertRaises(ValueError):
                self.run_score(
                    {clip_id: annotations[clip_id]},
                    [
                        self.hypothesis(
                            clip_id,
                            [{"word": "uh", "start": None, "end": None}],
                            mode="reference-aligned",
                        )
                    ],
                )

    def test_unsupported_language_words_are_nonrecognition_insertions_outside_wer(self):
        annotations = {
            "c0001": self.annotation("c0001", [self.word("hello")]),
            "c0002": self.annotation(
                "c0002", [self.word("bonjour")], language="unsupported"
            ),
        }
        result = self.run_score(
            annotations,
            [
                self.hypothesis("c0001", [{"word": "goodbye"}]),
                self.hypothesis("c0002", [{"word": "hello"}, {"word": "there"}]),
            ],
        )
        wer = result["metrics"]["wer"]
        self.assertEqual(
            (wer["substitutions"], wer["deletions"], wer["insertions"]), (1, 0, 0)
        )
        self.assertEqual(wer["reference_words"], 1)
        self.assertEqual(wer["rate"], 1)
        self.assertEqual(wer["nonrecognition_insertions"], 2)
        unsupported = result["metrics"]["strata"]["unsupported"]
        self.assertEqual(unsupported["n_words"], 0)
        self.assertIsNone(unsupported["wer"])
        self.assertEqual(
            unsupported["counts"], {"substitutions": 0, "deletions": 0, "insertions": 0}
        )
        self.assertEqual(unsupported["insertions"], 0)
        self.assertEqual(unsupported["nonrecognition_insertions"], 2)
        self.assertEqual(result["metrics"]["strata"]["all-scored"]["nonrecognition_insertions"], 2)
        self.assertEqual(result["metrics"]["unsupported_language"]["mean_words"], 2)

    def test_wer_edit_counts_uncertain_wildcard_and_alternative_match(self):
        annotations = {
            "c0001": self.annotation(
                "c0001",
                [
                    self.word("alpha"),
                    self.word("beta"),
                    self.word("gamma"),
                    self.word("delta"),
                    self.word("epsilon"),
                ],
            )
        }
        result = self.run_score(
            annotations,
            [
                self.hypothesis(
                    "c0001",
                    [
                        {"word": "alpha"},
                        {"word": "wrong"},
                        {"word": "delta"},
                        {"word": "epsilon"},
                        {"word": "extra"},
                    ],
                )
            ],
        )
        wer = result["metrics"]["wer"]
        self.assertEqual(
            (wer["substitutions"], wer["deletions"], wer["insertions"]), (1, 1, 1)
        )
        uncertain_result = self.run_score(
            {
                "c0002": self.annotation(
                    "c0002",
                    [
                        self.word("alpha"),
                        self.word("unknown", uncertain=True),
                        self.word("omega"),
                    ],
                )
            },
            [
                self.hypothesis(
                    "c0002",
                    [{"word": "alpha"}, {"word": "anything"}, {"word": "omega"}],
                )
            ],
        )
        uncertain_wer = uncertain_result["metrics"]["wer"]
        self.assertEqual(uncertain_wer["uncertain_words"], 1)
        self.assertEqual(uncertain_wer["uncertain_matched"], 1)
        self.assertEqual(uncertain_wer["reference_words"], 2)
        self.assertEqual(uncertain_wer["rate"], 0)
        aligned_result = self.run_score(
            {
                "c0003": self.annotation(
                    "c0003",
                    [
                        self.word("certain"),
                        self.word("uncertain", uncertain=True),
                    ],
                )
            },
            [
                self.hypothesis(
                    "c0003",
                    [
                        {"word": "certain", "start": 0.1, "end": 0.3},
                        {"word": "anything", "start": 0.4, "end": 0.6},
                    ],
                    mode="reference-aligned",
                )
            ],
        )
        self.assertEqual(
            aligned_result["metrics"]["timing"]["reference-aligned"]["words"], 1
        )

    def test_pause_free_boundary_and_clipped_boundary(self):
        refs = [{"start": 0.4, "end": 0.6}]
        free = [{"word": "x", "start": 0.2, "end": 0.6}]
        clip = [{"word": "x", "start": 0.45, "end": 0.75}]
        pair = [(0, 0)]
        self.assertEqual(
            score._summary(refs, free, pair, "asr", 2)["asymmetric_error_ms"]["mean"], 0
        )
        self.assertGreater(
            score._summary(refs, clip, pair, "asr", 2)["asymmetric_error_ms"]["mean"], 0
        )

    def test_unplaced_matches_interpolate_uniformly(self):
        refs = [
            {"start": 0.1, "end": 0.2},
            {"start": 0.4, "end": 0.5},
            {"start": 0.7, "end": 0.8},
        ]
        words = [
            {"word": "a", "start": 0.1, "end": 0.2},
            {"word": "b", "start": None, "end": None},
            {"word": "c", "start": 0.7, "end": 0.8},
        ]
        summary = score._summary(refs, words, [(0, 0), (1, 1), (2, 2)], "asr", 1)
        self.assertEqual(summary["unplaced_matched_words"], 1)
        self.assertEqual(summary["timed_words"], 3)

    def test_reference_aligned_positional_pairs_and_mode_error(self):
        refs = [{"start": 0.1, "end": 0.2}, {"start": 0.3, "end": 0.4}]
        positional = score._summary(
            refs,
            [
                {"word": "x", "start": 0.1, "end": 0.2},
                {"word": "y", "start": 0.3, "end": 0.4},
            ],
            None,
            "reference-aligned",
            1,
        )
        mismatch = score._summary(
            refs,
            [{"word": "x", "start": 0.1, "end": 0.2}],
            None,
            "reference-aligned",
            1,
        )
        self.assertEqual(positional["matched_words"], 2)
        self.assertTrue(mismatch["mode_error"])

    def test_strata_and_non_speech_coverage_metrics(self):
        annotations = {
            "c0001": self.annotation(
                "c0001",
                [self.word("hello", alternatives=["hullo"])],
                overlap=True,
                speakers=2,
            ),
            "c0002": self.annotation(
                "c0002", content="non-speech", language=None, kind="silence", speakers=0
            ),
            "c0003": self.annotation(
                "c0003", content="non-speech", language=None, kind="effect", speakers=0
            ),
        }
        hypotheses = [
            self.hypothesis("c0001", [{"word": "hello", "start": 0.1, "end": 0.3}]),
            self.hypothesis(
                "c0002",
                [{"word": "Uh,", "start": None, "end": None}],
                assessment="speech-recognized",
            ),
            self.hypothesis(
                "c0003",
                [{"word": "uh", "start": None, "end": None}],
                assessment="not-assessed",
            ),
        ]
        result = self.run_score(annotations, hypotheses)
        metrics = result["metrics"]
        self.assertEqual(metrics["strata"]["overlap"]["n_clips"], 1)
        self.assertEqual(metrics["strata"]["multi-speaker"]["n_clips"], 1)
        self.assertEqual(metrics["strata"]["has-alternatives"]["n_words"], 1)
        self.assertEqual(metrics["proper_noun_error_rate"], 0)
        self.assertEqual(metrics["non_speech"]["silence"]["false_positive_rate"], 1)
        self.assertEqual(metrics["non_speech"]["silence"]["filler_only"], 1)
        self.assertEqual(metrics["silence_recall"], 0)
        self.assertEqual(result["counts"]["assessment_kinds"]["not-assessed"], 1)
        self.assertEqual(result["counts"]["bounded_output"], 0)

    def test_stratum_wer_counts_accumulate_across_recognition_clips(self):
        annotations = {
            "c0001": self.annotation("c0001", [self.word("alpha")]),
            "c0002": self.annotation(
                "c0002", [self.word("bravo"), self.word("charlie"), self.word("delta")]
            ),
        }
        result = self.run_score(
            annotations,
            [
                self.hypothesis("c0001", [{"word": "wrong"}]),
                self.hypothesis(
                    "c0002",
                    [{"word": "charlie"}, {"word": "delta"}, {"word": "extra"}],
                ),
            ],
        )

        wer = result["metrics"]["wer"]
        strata = result["metrics"]["strata"]
        expected_counts = {"substitutions": 1, "deletions": 1, "insertions": 1}
        for name in ("all-scored", "english-speech"):
            with self.subTest(stratum=name):
                self.assertEqual(strata[name]["counts"], expected_counts)
                self.assertEqual(strata[name]["wer"], wer["rate"])
                self.assertEqual(strata[name]["insertions"], wer["insertions"])
        self.assertEqual(
            strata["all-scored"]["counts"], {key: wer[key] for key in expected_counts}
        )
        english_speech = strata["english-speech"]
        self.assertEqual(
            english_speech["hypothesis_words"],
            english_speech["n_words"]
            - english_speech["counts"]["deletions"]
            + english_speech["counts"]["insertions"],
        )

    def test_nonrecognition_insertions_stay_out_of_wer_numerator_and_denominator(self):
        annotations = {
            "c0001": self.annotation("c0001", [self.word("hello")]),
            "c0002": self.annotation(
                "c0002", content="non-speech", language=None, kind="silence", speakers=0
            ),
        }
        result = self.run_score(
            annotations,
            [
                self.hypothesis("c0001", [{"word": "goodbye"}]),
                self.hypothesis("c0002", [{"word": "uh"}, {"word": "there"}]),
            ],
        )
        wer = result["metrics"]["wer"]
        self.assertEqual(
            (wer["substitutions"], wer["deletions"], wer["insertions"]), (1, 0, 0)
        )
        self.assertEqual(wer["reference_words"], 1)
        self.assertEqual(wer["rate"], 1)
        self.assertEqual(wer["nonrecognition_insertions"], 2)

        all_scored = result["metrics"]["strata"]["all-scored"]
        self.assertEqual(all_scored["n_words"], 1)
        self.assertEqual(
            all_scored["counts"], {"substitutions": 1, "deletions": 0, "insertions": 0}
        )
        self.assertEqual(all_scored["insertions"], wer["insertions"])
        self.assertEqual(all_scored["nonrecognition_insertions"], 2)
        self.assertEqual(all_scored["wer"], wer["rate"])

        silence = result["metrics"]["strata"]["non-speech:silence"]
        self.assertEqual(silence["n_words"], 0)
        self.assertIsNone(silence["wer"])
        self.assertEqual(silence["hypothesis_words"], 2)
        self.assertEqual(silence["insertions"], 0)
        self.assertEqual(silence["nonrecognition_insertions"], 2)

    def test_legacy_non_speech_overlap_flag_does_not_create_speech_overlap_stratum(self):
        result = self.run_score(
            {
                "c0001": self.annotation(
                    "c0001",
                    content="non-speech",
                    language=None,
                    kind="effect",
                    speakers=0,
                    overlap=True,
                )
            },
            [self.hypothesis("c0001", [{"word": "uh"}], assessment="not-assessed")],
        )
        strata = result["metrics"]["strata"]
        self.assertIn("non-speech:effect", strata)
        self.assertNotIn("overlap", strata)
        self.assertNotIn("unknown-overlap", strata)

    def test_runner_failed_reference_aligned_records_are_coverage_for_non_applicable_clips(self):
        clips_dir = self.root / "clips"
        clips_dir.mkdir()
        annotations = {
            "c0001": self.annotation(
                "c0001", content="non-speech", language=None, kind="silence", speakers=0
            ),
            "c0002": self.annotation(
                "c0002", [self.word("bonjour")], language="unsupported"
            ),
            "c0003": self.annotation(
                "c0003", content="non-speech", language=None, kind="effect", speakers=0
            ),
        }
        for annotation in annotations.values():
            write_annotation_atomic(self.annotations, annotation)
        clips = []
        for clip_id in annotations:
            path = clips_dir / f"{clip_id}.wav"
            _write_wav(path)
            if clip_id != "c0003":
                # Hash matches the manifest, but the file is truncated: a real decode failure
                # that the runner records before checking annotation eligibility.
                data = path.read_bytes()
                path.write_bytes(data[: len(data) // 2])
            clip = self.manifest_clip(clip_id, 0.5)
            clip["source_sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
            clips.append(clip)
        manifest = self.root / "e2e-manifest.json"
        manifest.write_text(
            json.dumps(
                {
                    "schema": 1,
                    "seed": 1,
                    "created": "2026-01-01T00:00:00Z",
                    "roots": {"synthetic": str(self.root)},
                    "clips": clips,
                }
            ),
            encoding="utf8",
        )
        output = self.root / "runner-output"
        args = Namespace(
            models_root=self.root,
            manifest=manifest,
            clips_dir=clips_dir,
            out=output,
            mode="reference-aligned",
            annotations=self.annotations,
            threads=1,
            workers=1,
        )
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(run(args, lambda _: _RunnerPipeline()), 0)
        hypotheses = output / "hypotheses.jsonl"
        self.assertEqual(
            sorted(json.loads(line)["clip_id"] for line in hypotheses.read_text().splitlines()),
            ["c0001", "c0002"],
        )

        aggregate_path = self.root / "e2e-aggregate.json"
        self.assertEqual(
            score.main(
                [
                    "--manifest", str(manifest),
                    "--annotations", str(self.annotations),
                    "--hypotheses", str(hypotheses),
                    "--run-json", str(output / "run.json"),
                    "--label", "pilot",
                    "--protocol-revision", "test",
                    "--out", str(aggregate_path),
                ]
            ),
            0,
        )
        aggregate = json.loads(aggregate_path.read_text(encoding="utf8"))
        counts = aggregate["counts"]
        self.assertEqual(aggregate["schema"], 2)
        self.assertEqual(counts["assessment_kinds"], {"failed": 2})
        self.assertEqual(counts["assessment_kinds_by_mode"], {"reference-aligned": {"failed": 2}})
        self.assertEqual(counts["reference_aligned_records"], 2)
        self.assertEqual(counts["scored"], 2)
        self.assertEqual(counts["not_applicable"], 1)
        metrics = aggregate["metrics"]
        self.assertIsNone(metrics["wer"]["rate"])
        self.assertEqual(metrics["wer"]["reference_words"], 0)
        self.assertEqual(metrics["wer"]["nonrecognition_insertions"], 0)
        self.assertNotIn("reference-aligned", metrics["timing"])
        self.assertEqual(metrics["strata"]["all-scored"]["n_clips"], 2)
        self.assertEqual(metrics["strata"]["all-scored"]["hypothesis_words"], 0)
        self.assertEqual(metrics["strata"]["unsupported"]["n_clips"], 1)
        self.assertEqual(metrics["strata"]["unsupported"]["nonrecognition_insertions"], 0)

        # A successful reference-aligned record for a non-applicable clip is still refused.
        successful = self.root / "successful-hypotheses.jsonl"
        successful.write_text(
            hypotheses.read_text()
            + json.dumps(
                self.hypothesis(
                    "c0003",
                    [{"word": "uh", "start": None, "end": None}],
                    mode="reference-aligned",
                )
            )
            + "\n",
            encoding="utf8",
        )
        with self.assertRaises(ValueError):
            score.main(
                [
                    "--manifest", str(manifest),
                    "--annotations", str(self.annotations),
                    "--hypotheses", str(successful),
                    "--label", "pilot",
                    "--protocol-revision", "test",
                    "--out", str(self.root / "refused-aggregate.json"),
                ]
            )

    def test_failed_records_never_carry_words_or_foreign_identity(self):
        annotation = self.annotation("c0001", [self.word("hello")])
        with self.assertRaises(ValueError):
            self.run_score(
                {"c0001": annotation},
                [self.hypothesis("c0001", [{"word": "hello"}], assessment="failed")],
            )
        foreign = self.hypothesis("c0001", [], assessment="failed")
        foreign.update(dataset_fingerprint="1" * 64, source_sha256="0" * 64)
        with self.assertRaisesRegex(ValueError, "dataset/audio identity mismatch"):
            self.run_score({"c0001": annotation}, [foreign])

    def test_malformed_hypothesis_input_is_refused_without_publication(self):
        """Malformed primary or comparison JSONL raises ValueError that names no input
        content, and no aggregate is published."""
        write_annotation_atomic(
            self.annotations, self.annotation("c0001", [self.word("hello")])
        )
        manifest = self.root / "manifest.json"
        manifest.write_text(
            json.dumps(
                {
                    "schema": 1,
                    "seed": 1,
                    "created": "2026-01-01T00:00:00Z",
                    "roots": {"synthetic": str(self.root)},
                    "clips": [self.manifest_clip("c0001")],
                }
            ),
            encoding="utf8",
        )
        good = self.root / "good.jsonl"
        good.write_text(
            json.dumps(self.hypothesis("c0001", [{"word": "hello", "start": 0.1, "end": 0.3}]))
            + "\n",
            encoding="utf8",
        )
        marker = "SECRET-TRANSCRIPT"
        malformed = (
            "[1, 2]",
            '"text"',
            json.dumps({"schema": 1, "mode": "asr", "words": [{"word": marker}]}),
            json.dumps(
                {"schema": 1, "clip_id": ["c0001"], "mode": "asr", "words": [{"word": marker}]}
            ),
            '{"schema": 1, "clip_id": "c0001", "words": [{"word": "' + marker,
        )

        def refuse(hypotheses, hypotheses_b, name):
            aggregate = self.root / f"{name}.json"
            argv = [
                "--manifest", str(manifest), "--annotations", str(self.annotations),
                "--hypotheses", str(hypotheses), "--label", "pilot",
                "--protocol-revision", "test", "--out", str(aggregate),
            ]
            if hypotheses_b is not None:
                argv += ["--hypotheses-b", str(hypotheses_b)]
            with self.assertRaises(ValueError) as caught:
                score.main(argv)
            self.assertNotIn(marker, str(caught.exception))
            self.assertFalse(aggregate.exists())

        for index, line in enumerate(malformed):
            with self.subTest(primary=index):
                primary = self.root / f"primary-{index}.jsonl"
                primary.write_text(good.read_text(encoding="utf8") + line + "\n", encoding="utf8")
                refuse(primary, None, f"primary-{index}")
            with self.subTest(comparison=index):
                comparison = self.root / f"comparison-{index}.jsonl"
                comparison.write_text(good.read_text(encoding="utf8") + line + "\n", encoding="utf8")
                refuse(good, comparison, f"comparison-{index}")

    def test_aggregate_schema_2_marks_current_insertion_and_overlap_semantics(self):
        result = self.run_score(
            {
                "c0001": self.annotation("c0001", [self.word("hello")]),
                "c0002": self.annotation(
                    "c0002",
                    content="non-speech",
                    language=None,
                    kind="effect",
                    speakers=0,
                    overlap=True,
                ),
            },
            [
                self.hypothesis("c0001", [{"word": "goodbye"}]),
                self.hypothesis("c0002", [{"word": "uh"}, {"word": "there"}]),
            ],
        )
        self.assertEqual(result["schema"], 2)
        wer = result["metrics"]["wer"]
        self.assertEqual(
            (wer["substitutions"], wer["deletions"], wer["insertions"]), (1, 0, 0)
        )
        self.assertEqual(wer["nonrecognition_insertions"], 2)
        self.assertEqual(result["metrics"]["strata"]["all-scored"]["insertions"], 0)
        self.assertEqual(
            result["metrics"]["strata"]["all-scored"]["nonrecognition_insertions"], 2
        )
        self.assertNotIn("overlap", result["metrics"]["strata"])

    def test_proper_noun_error_rate_excludes_uncertain_words(self):
        result = self.run_score(
            {
                "c0001": self.annotation(
                    "c0001",
                    [
                        self.word(
                            "uncertain-name",
                            uncertain=True,
                            alternatives=["uncertain name"],
                        ),
                        self.word("certain-name", alternatives=["certain name"]),
                    ],
                )
            },
            [self.hypothesis("c0001", [{"word": "wrong"}, {"word": "wrong"}])],
        )
        self.assertEqual(result["metrics"]["proper_noun_words"], 1)
        self.assertEqual(result["metrics"]["proper_noun_error_rate"], 1)

    def test_missing_and_draft_counts_and_privacy_backstop(self):
        annotation = self.annotation("c0001", [self.word("one")])
        result = self.run_score(
            {"c0001": annotation},
            [self.hypothesis("c0001", [])],
            clips=[self.manifest_clip("c0001"), self.manifest_clip("c0002")],
        )
        self.assertEqual(result["counts"]["missing_annotations"], 1)
        self.assertNotIn("c0001", json.dumps(result))
        with self.assertRaises(ValueError):
            score._privacy_check({"metrics": {"unexpected": "c1234"}})

    def test_in_repo_output_is_refused(self):
        original = score._repository_root
        try:
            score._repository_root = lambda: self.root
            with self.assertRaises(SystemExit):
                score.main(
                    [
                        "--manifest",
                        "x",
                        "--annotations",
                        "x",
                        "--hypotheses",
                        "x",
                        "--label",
                        "pilot",
                        "--protocol-revision",
                        "r",
                        "--out",
                        str(
                            Path(score.__file__).resolve().parents[2] / "aggregate.json"
                        ),
                    ]
                )
        finally:
            score._repository_root = original

    def test_cli_refuses_input_collision_and_existing_evidence(self):
        manifest = self.root / "manifest.json"
        manifest.write_text("untouched")
        hypotheses = self.root / "hypotheses.jsonl"
        hypotheses.write_text("also untouched")
        aggregate = self.root / "aggregate.json"
        aggregate.write_text("previous evidence")
        base = [
            "--manifest", str(manifest), "--annotations", str(self.annotations),
            "--hypotheses", str(hypotheses), "--label", "pilot",
            "--protocol-revision", "test",
        ]
        for path in (manifest, hypotheses, self.annotations / "c0001.json", aggregate):
            with self.subTest(path=path), self.assertRaises(SystemExit):
                score.main(base + ["--out", str(path)])
        fresh = self.root / "fresh.json"
        with self.assertRaises(SystemExit):
            score.main(base + ["--out", str(fresh), "--markdown", str(fresh)])
        self.assertEqual(manifest.read_text(), "untouched")
        self.assertEqual(hypotheses.read_text(), "also untouched")
        self.assertEqual(aggregate.read_text(), "previous evidence")
        self.assertFalse(fresh.exists())

    def test_aggregate_contains_no_clip_ids(self):
        result = self.run_score(
            {"c0001": self.annotation("c0001", [self.word("ordinary")])},
            [
                self.hypothesis(
                    "c0001", [{"word": "ordinary", "start": 0.1, "end": 0.3}]
                )
            ],
        )
        self.assertNotIn("c0001", json.dumps(result))

    def test_cli_main_writes_private_aggregate_and_markdown(self):
        clip = self.manifest_clip("c0001")
        write_annotation_atomic(
            self.annotations,
            self.annotation("c0001", [self.word("ordinary")]),
        )
        manifest_path = self.root / "manifest.json"
        manifest_path.write_text(
            json.dumps(
                {
                    "schema": 1,
                    "seed": 1,
                    "created": "2026-01-01T00:00:00Z",
                    "roots": {"synthetic": str(self.root)},
                    "clips": [clip],
                }
            ),
            encoding="utf8",
        )
        hypothesis_path = self.root / "hypotheses.jsonl"
        hypothesis_path.write_text(
            json.dumps(
                self.hypothesis(
                    "c0001",
                    [{"word": "ordinary", "start": 0.1, "end": 0.3}],
                )
            )
            + "\n",
            encoding="utf8",
        )
        aggregate_path = self.root / "aggregate.json"
        markdown_path = self.root / "aggregate.md"
        result = score.main(
            [
                "--manifest",
                str(manifest_path),
                "--annotations",
                str(self.annotations),
                "--hypotheses",
                str(hypothesis_path),
                "--label",
                "pilot",
                "--protocol-revision",
                "synthetic-test",
                "--out",
                str(aggregate_path),
                "--markdown",
                str(markdown_path),
            ]
        )
        self.assertEqual(result, 0)
        aggregate = json.loads(aggregate_path.read_text(encoding="utf8"))
        markdown = markdown_path.read_text(encoding="utf8")
        self.assertTrue(aggregate["single_annotator_provisional_timing"])
        self.assertNotIn("c0001", aggregate_path.read_text(encoding="utf8"))
        self.assertNotIn("c0001", markdown)
        self.assertIn("differences from one annotator", markdown)

    def test_hypothesis_normalization_and_reference_aligned_exclusion(self):
        annotations = {
            "c0001": self.annotation("c0001", [self.word("Hello,")]),
            "c0002": self.annotation("c0002", [self.word("Hello,")]),
            "c0003": self.annotation("c0003", [self.word("New York")]),
            "c0004": self.annotation("c0004", [self.word("forty two")]),
        }
        hypotheses = [
            self.hypothesis(
                "c0001",
                [
                    {"word": "!!!", "start": None, "end": None},
                    {"word": "hello", "start": 0.1, "end": 0.3},
                ],
            ),
            self.hypothesis(
                "c0002",
                [{"word": "Hello,", "start": 0.1, "end": 0.3}],
                mode="reference-aligned",
            ),
            self.hypothesis("c0003", [{"word": "New"}]),
            self.hypothesis("c0004", [{"word": "42"}]),
        ]
        normalized_result = self.run_score(
            {"c0001": annotations["c0001"]}, [hypotheses[0]]
        )
        self.assertEqual(normalized_result["metrics"]["wer"]["rate"], 0)
        self.assertEqual(normalized_result["metrics"]["exact_line_rate"], 1)
        result = self.run_score(annotations, hypotheses)
        self.assertEqual(result["metrics"]["wer"]["reference_words"], 3)
        self.assertEqual(result["metrics"]["wer"]["substitutions"], 2)
        self.assertEqual(result["metrics"]["timing"]["asr"]["words"], 1)
        self.assertEqual(
            result["metrics"]["timing"]["asr"]["start_error_ms"]["median"], 0
        )
        self.assertEqual(
            result["metrics"]["timing"]["asr"]["unaligned_hypothesis_word_share"],
            2 / 3,
        )
        self.assertEqual(
            result["metrics"]["timing"]["reference-aligned"]["start_error_ms"][
                "median"
            ],
            0,
        )
        self.assertEqual(
            result["metrics"]["timing"]["reference-aligned"]["end_error_ms"]["median"],
            0,
        )
        self.assertAlmostEqual(
            result["metrics"]["timing"]["reference-aligned"]["midpoint_error_ms"][
                "median"
            ],
            0,
        )

    def test_recognition_universe_excludes_non_speech_and_not_assessed(self):
        annotations = {
            "c0001": self.annotation("c0001", [self.word("known")]),
            "c0002": self.annotation("c0002", [self.word("other")]),
            "c0003": self.annotation(
                "c0003", content="non-speech", language=None, kind="silence", speakers=0
            ),
        }
        hypotheses = [
            self.hypothesis("c0001", [{"word": "known"}]),
            self.hypothesis("c0002", [{"word": "missing"}], assessment="not-assessed"),
            self.hypothesis("c0003", [{"word": "uh"}], assessment="speech-recognized"),
        ]
        result = self.run_score(annotations, hypotheses)
        self.assertEqual(result["metrics"]["wer"]["reference_words"], 1)
        self.assertEqual(result["metrics"]["wer"]["rate"], 0)
        self.assertEqual(
            result["counts"]["recognition_excluded"],
            {"not-assessed": 1},
        )
        self.assertEqual(result["counts"]["non_speech_records"], 1)
        silence = result["metrics"]["strata"]["non-speech:silence"]
        self.assertEqual(silence["n_clips"], 1)
        self.assertEqual(silence["hypothesis_words"], 1)
        self.assertEqual(silence["insertions"], 0)
        self.assertEqual(silence["nonrecognition_insertions"], 1)
        self.assertIsNone(silence["wer"])

    def test_reference_aligned_unassessed_and_failed_are_coverage_not_mode_errors(self):
        annotations = {
            "c0001": self.annotation("c0001", [self.word("timed")]),
            "c0002": self.annotation("c0002", [self.word("one"), self.word("two")]),
            "c0003": self.annotation("c0003", [self.word("failed")]),
        }
        hypotheses = [
            self.hypothesis(
                "c0001", [], assessment="not-assessed", mode="reference-aligned"
            ),
            self.hypothesis(
                "c0002",
                [{"word": "one", "start": 0.1, "end": 0.2}],
                mode="reference-aligned",
            ),
            self.hypothesis("c0003", [], assessment="failed", mode="reference-aligned"),
        ]
        result = self.run_score(annotations, hypotheses)
        timing = result["metrics"]["timing"]["reference-aligned"]
        self.assertEqual(timing["mode_error_clips"], 1)
        self.assertEqual(timing["words"], 0)
        self.assertIsNone(timing["unaligned_hypothesis_word_share"])
        self.assertEqual(timing["out_of_order_timed_words"], 0)
        self.assertEqual(result["metrics"]["wer"]["reference_words"], 0)
        self.assertEqual(result["counts"]["recognition_excluded"], {})
        self.assertEqual(result["counts"]["reference_aligned_records"], 3)
        self.assertEqual(
            result["counts"]["assessment_kinds_by_mode"]["reference-aligned"],
            {"not-assessed": 1, "speech-recognized": 1, "failed": 1},
        )

    def test_reference_aligned_exclusions_remain_in_duration_coverage_only(self):
        annotations = {
            "c0001": self.annotation("c0001", [self.word("long")]),
            "c0002": self.annotation("c0002", [self.word("short")]),
        }
        not_assessed = self.hypothesis(
            "c0001",
            [],
            assessment="not-assessed",
            mode="reference-aligned",
            duration=121,
        )
        not_assessed["alignment_seconds"] = None
        failed = self.hypothesis(
            "c0002", [], assessment="failed", mode="reference-aligned", duration=0.5
        )
        failed["alignment_seconds"] = None
        result = self.run_score(
            annotations,
            [not_assessed, failed],
            clips=[self.manifest_clip("c0001", 121), self.manifest_clip("c0002", 0.5)],
        )

        self.assertEqual(result["counts"]["over_120_s"], 1)
        self.assertEqual(result["counts"]["over_120_s_not_assessed"], 1)
        self.assertEqual(result["counts"]["under_1_s"], 1)
        self.assertEqual(result["metrics"]["wer"]["reference_words"], 0)
        self.assertNotIn("reference-aligned", result["metrics"]["timing"])
        resources = result["metrics"]["resources"]
        self.assertEqual(resources["rtf"]["overall"]["max"], 1)
        self.assertAlmostEqual(
            resources["recognition_rtf_median"], (0.2 / 121 + 0.2 / 0.5) / 2
        )
        self.assertIsNone(resources["alignment_rtf_median"])

    def test_empty_timing_section_reports_no_human_reference(self):
        result = self.run_score({}, [])
        self.assertEqual(
            result["metrics"]["timing"]["status"],
            "no human timing reference annotated",
        )

    def test_protocol_revision_rejects_invalid_free_text(self):
        with self.assertRaises(SystemExit):
            score.main(
                [
                    "--manifest",
                    "x",
                    "--annotations",
                    "x",
                    "--hypotheses",
                    "x",
                    "--label",
                    "pilot",
                    "--protocol-revision",
                    "revision/with-path",
                    "--out",
                    str(self.root / "aggregate.json"),
                ]
            )

    def test_english_without_reference_times_keeps_wer_and_reports_timing_status(self):
        annotation = self.annotation(
            "c0001", [self.word("recognized", start=None, end=None)]
        )
        result = self.run_score(
            {"c0001": annotation},
            [self.hypothesis("c0001", [{"word": "recognized"}])],
        )
        self.assertEqual(result["metrics"]["wer"]["rate"], 0)
        timing = result["metrics"]["timing"]["asr"]
        self.assertEqual(timing["status"], "no human timing reference annotated")
        self.assertEqual(timing["timing_not_annotated"], 1)
        self.assertEqual(timing["words"], 0)
        self.assertIsNone(timing["start_error_ms"]["median"])

        aligned = self.run_score(
            {"c0001": annotation},
            [
                self.hypothesis(
                    "c0001",
                    [{"word": "recognized", "start": None, "end": None}],
                    mode="reference-aligned",
                )
            ],
        )
        aligned_timing = aligned["metrics"]["timing"]["reference-aligned"]
        self.assertEqual(aligned["counts"]["reference_aligned_records"], 1)
        self.assertEqual(aligned_timing["unaligned_hypothesis_word_share"], 1)
        self.assertEqual(aligned_timing["timing_not_annotated"], 1)
        self.assertEqual(
            aligned_timing["status"], "no human timing reference annotated"
        )

    def test_mixed_reference_timing_only_uses_timed_english_clips(self):
        annotations = {
            "c0001": self.annotation("c0001", [self.word("timed", start=0.1, end=0.3)]),
            "c0002": self.annotation(
                "c0002", [self.word("untimed", start=None, end=None)]
            ),
        }
        hypotheses = [
            self.hypothesis("c0001", [{"word": "timed", "start": 0.1, "end": 0.3}]),
            self.hypothesis("c0002", [{"word": "untimed", "start": 0.2, "end": 0.4}]),
        ]
        result = self.run_score(annotations, hypotheses)
        timing = result["metrics"]["timing"]["asr"]
        self.assertEqual(result["metrics"]["wer"]["reference_words"], 2)
        self.assertEqual(timing["clips"], 2)
        self.assertEqual(timing["timing_eligible_clips"], 1)
        self.assertEqual(timing["timing_not_annotated"], 1)
        self.assertEqual(timing["words"], 1)
        self.assertEqual(timing["start_error_ms"]["median"], 0)
        self.assertNotIn("status", timing)

    def test_missing_hypothesis_path_is_not_printed(self):
        missing_path = self.root / "private-missing-hypotheses.jsonl"
        manifest_path = self.root / "manifest.json"
        manifest_path.write_text(
            json.dumps(
                {
                    "schema": 1,
                    "seed": 1,
                    "created": "2026-01-01T00:00:00Z",
                    "roots": {"synthetic": str(self.root)},
                    "clips": [],
                }
            ),
            encoding="utf8",
        )
        completed = subprocess.run(
            [
                sys.executable,
                str(Path(score.__file__).resolve()),
                "--manifest",
                str(manifest_path),
                "--annotations",
                str(self.annotations),
                "--hypotheses",
                str(missing_path),
                "--label",
                "pilot",
                "--protocol-revision",
                "test",
                "--out",
                str(self.root / "out.json"),
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(completed.returncode, 2)
        self.assertNotIn(str(missing_path), completed.stderr)
        self.assertIn("FileNotFoundError", completed.stderr)

    def test_zero_denominator_and_clean_single_speaker_stratum(self):
        annotation = self.annotation("c0001", [self.word("unknown", uncertain=True)])
        result = self.run_score(
            {"c0001": annotation}, [self.hypothesis("c0001", [{"word": "x"}])]
        )
        self.assertIsNone(result["metrics"]["wer"]["rate"])
        self.assertIsNone(result["metrics"]["strata"]["all-scored"]["wer"])
        self.assertEqual(
            result["metrics"]["strata"]["clean-single-speaker"]["n_clips"], 1
        )

    def test_reference_aligned_missing_nonapplicable_clip(self):
        annotations = {
            "c0001": self.annotation("c0001", [self.word("english")]),
            "c0002": self.annotation(
                "c0002", content="non-speech", language=None, kind="silence", speakers=0
            ),
        }
        result = self.run_score(
            annotations,
            [
                self.hypothesis(
                    "c0001",
                    [{"word": "english", "start": 0.1, "end": 0.3}],
                    mode="reference-aligned",
                )
            ],
        )
        self.assertEqual(result["counts"]["missing_hypothesis"], 0)
        self.assertEqual(result["counts"]["not_applicable"], 1)

    def test_partially_timed_non_english_reference_uses_clip_edge_bounds(self):
        annotation = self.annotation(
            "c0001",
            [
                self.word("untimed", start=None, end=None),
                self.word("timed", start=0.5, end=0.7),
            ],
            language="unsupported",
        )
        result = self.run_score(
            {"c0001": annotation},
            [self.hypothesis("c0001", [{"word": "unrelated"}])],
        )
        self.assertIn("unsupported", result["metrics"]["strata"])
        # The timing helper's adjacent untimed reference bound falls back to 0.
        summary = score._summary(
            [
                {"start": None, "end": None},
                {"start": 0.5, "end": 0.7},
            ],
            [{"word": "timed", "start": 0.5, "end": 0.7}],
            [(1, 0)],
            "asr",
            2,
        )
        self.assertEqual(summary["timed_words"], 1)

    def test_unsupported_language_rate_and_determinism(self):
        annotation = self.annotation(
            "c0001", [self.word("generic")], language="unsupported"
        )
        hypothesis = self.hypothesis(
            "c0001", [{"word": "generic", "start": 0.1, "end": 0.3}]
        )
        result = self.run_score(
            {"c0001": annotation},
            [hypothesis],
            b=[hypothesis],
        )
        self.assertEqual(
            result["metrics"]["unsupported_language"]["speech_recognized_rate"], 1
        )
        self.assertEqual(result["metrics"]["unsupported_language"]["mean_words"], 1)
        self.assertEqual(result["metrics"]["determinism"]["common_clips"], 1)
        self.assertEqual(
            result["metrics"]["determinism"]["identical_transcripts_and_words"], 1
        )

    def test_not_assessed_long_clips_remain_coverage_not_scored_rate_samples(self):
        annotations = {
            "c0001": self.annotation(
                "c0001", content="non-speech", language=None, kind="silence", speakers=0
            ),
            "c0002": self.annotation(
                "c0002", content="non-speech", language=None, kind="other", speakers=0
            ),
            "c0003": self.annotation(
                "c0003", [self.word("words")], language="unsupported"
            ),
            "c0004": self.annotation(
                "c0004", content="non-speech", language=None, kind="silence", speakers=0
            ),
            "c0005": self.annotation(
                "c0005", [self.word("words")], language="unsupported"
            ),
        }
        hypotheses = [
            self.hypothesis("c0001", [{"word": "speech"}], assessment="not-assessed", duration=121),
            self.hypothesis("c0002", [{"word": "speech"}], assessment="not-assessed", duration=121),
            self.hypothesis("c0003", [{"word": "words"}], assessment="not-assessed", duration=121),
            self.hypothesis("c0004", [{"word": "speech"}], assessment="speech-recognized", duration=2),
            self.hypothesis("c0005", [{"word": "words"}], assessment="speech-recognized", duration=2),
        ]
        result = self.run_score(
            annotations,
            hypotheses,
            clips=[
                self.manifest_clip("c0001", 121),
                self.manifest_clip("c0002", 121),
                self.manifest_clip("c0003", 121),
                self.manifest_clip("c0004", 2),
                self.manifest_clip("c0005", 2),
            ],
        )
        metrics = result["metrics"]
        self.assertEqual(result["counts"]["assessment_kinds"]["not-assessed"], 3)
        self.assertEqual(result["counts"]["over_120_s_not_assessed"], 3)
        self.assertEqual(metrics["non_speech"]["silence"]["clips"], 1)
        self.assertEqual(metrics["non_speech"]["silence"]["false_positive_rate"], 1)
        self.assertNotIn("other", metrics["non_speech"])
        self.assertEqual(metrics["silence_recall"], 0)
        self.assertEqual(metrics["unsupported_language"]["unsupported_speech_clips"], 1)
        self.assertEqual(metrics["unsupported_language"]["speech_recognized_rate"], 1)

    def test_sensitivity_counts_skipped_silent_failed_as_reference_deletions(self):
        annotations = {
            "c0001": self.annotation("c0001", [self.word("known"), self.word("tail")]),
            "c0002": self.annotation(
                "c0002", [self.word("gated"), self.word("maybe", uncertain=True)]
            ),
            "c0003": self.annotation("c0003", [self.word("quiet")]),
            "c0004": self.annotation("c0004", [self.word("broken"), self.word("again")]),
            "c0005": self.annotation("c0005", [self.word("empty")]),
        }
        hypotheses = [
            self.hypothesis("c0001", [{"word": "known"}, {"word": "other"}]),
            self.hypothesis("c0002", [], assessment="gate-skipped"),
            self.hypothesis("c0003", [], assessment="silent"),
            self.hypothesis("c0004", [], assessment="failed"),
            self.hypothesis("c0005", [], assessment="no-speech-recognized"),
        ]
        result = self.run_score(annotations, hypotheses)
        # Headline WER is unchanged: only recognition-eligible clips count.
        headline = result["metrics"]["wer"]
        self.assertEqual(headline["reference_words"], 3)
        self.assertAlmostEqual(headline["rate"], 2 / 3)
        self.assertEqual(
            result["counts"]["recognition_excluded"],
            {"gate-skipped": 1, "silent": 1, "failed": 1},
        )
        sensitivity = result["metrics"]["sensitivity_wer"]
        self.assertEqual(sensitivity["n_clips"], 5)
        self.assertEqual(sensitivity["reference_words"], 7)
        self.assertEqual(sensitivity["uncertain_words_excluded"], 1)
        self.assertEqual(sensitivity["substitutions"], 1)
        self.assertEqual(sensitivity["deletions"], 5)
        self.assertEqual(sensitivity["insertions"], 0)
        self.assertAlmostEqual(sensitivity["rate"], 6 / 7)
        self.assertFalse(sensitivity["small_n"])
        self.assertEqual(
            sensitivity["clips_by_kind"],
            {
                "speech-recognized": 1,
                "no-speech-recognized": 1,
                "gate-skipped": 1,
                "silent": 1,
                "failed": 1,
            },
        )
        self.assertEqual(
            sensitivity["excluded"],
            {
                "missing_hypothesis": 0,
                "reference_aligned": 0,
                "not_assessed": 0,
                "non_speech_or_non_english": 0,
            },
        )

    def test_sensitivity_exclusions_are_visible_and_not_scored(self):
        annotations = {
            "c0001": self.annotation("c0001", [self.word("late")]),
            "c0002": self.annotation("c0002", [self.word("absent")]),
            "c0003": self.annotation("c0003", [self.word("bonjour")], language="unsupported"),
            "c0004": self.annotation(
                "c0004", content="non-speech", language=None, kind="silence", speakers=0
            ),
            "c0005": self.annotation("c0005", [self.word("known")]),
        }
        hypotheses = [
            self.hypothesis("c0001", [], assessment="not-assessed", duration=121),
            self.hypothesis("c0003", [{"word": "bonjour"}]),
            self.hypothesis("c0004", [], assessment="silent"),
            self.hypothesis("c0005", [{"word": "known"}]),
        ]
        result = self.run_score(
            annotations,
            hypotheses,
            clips=[
                self.manifest_clip("c0001", 121),
                self.manifest_clip("c0002", 2),
                self.manifest_clip("c0003", 2),
                self.manifest_clip("c0004", 2),
                self.manifest_clip("c0005", 2),
            ],
        )
        self.assertEqual(result["counts"]["missing_hypothesis"], 1)
        self.assertEqual(result["metrics"]["wer"]["reference_words"], 1)
        sensitivity = result["metrics"]["sensitivity_wer"]
        self.assertEqual(sensitivity["n_clips"], 1)
        self.assertEqual(sensitivity["reference_words"], 1)
        self.assertEqual(sensitivity["rate"], 0)
        self.assertEqual(sensitivity["clips_by_kind"]["speech-recognized"], 1)
        self.assertEqual(
            sensitivity["excluded"],
            {
                "missing_hypothesis": 1,
                "reference_aligned": 0,
                "not_assessed": 1,
                "non_speech_or_non_english": 2,
            },
        )

    def test_sensitivity_reference_aligned_records_are_excluded(self):
        annotations = {
            "c0001": self.annotation("c0001", [self.word("timed")]),
            "c0002": self.annotation("c0002", [self.word("failed")]),
        }
        hypotheses = [
            self.hypothesis(
                "c0001",
                [{"word": "timed", "start": 0.1, "end": 0.3}],
                mode="reference-aligned",
            ),
            self.hypothesis("c0002", [], assessment="failed", mode="reference-aligned"),
        ]
        result = self.run_score(annotations, hypotheses)
        sensitivity = result["metrics"]["sensitivity_wer"]
        self.assertEqual(sensitivity["n_clips"], 0)
        self.assertEqual(sensitivity["reference_words"], 0)
        self.assertIsNone(sensitivity["rate"])
        self.assertTrue(sensitivity["small_n"])
        self.assertEqual(sensitivity["excluded"]["reference_aligned"], 2)
        self.assertEqual(result["metrics"]["wer"]["reference_words"], 0)

    def test_sensitivity_all_uncertain_clip_has_empty_denominator(self):
        annotation = self.annotation("c0001", [self.word("maybe", uncertain=True)])
        result = self.run_score(
            {"c0001": annotation},
            [self.hypothesis("c0001", [], assessment="gate-skipped")],
        )
        sensitivity = result["metrics"]["sensitivity_wer"]
        self.assertEqual(sensitivity["n_clips"], 1)
        self.assertEqual(sensitivity["reference_words"], 0)
        self.assertEqual(sensitivity["uncertain_words_excluded"], 1)
        self.assertIsNone(sensitivity["rate"])

    def test_sensitivity_refuses_unknown_kind_and_words_on_skipped_records(self):
        annotation = self.annotation("c0001", [self.word("hello")])
        with self.assertRaisesRegex(ValueError, "unknown assessment kind"):
            self.run_score(
                {"c0001": annotation},
                [self.hypothesis("c0001", [], assessment="stale-source")],
            )
        with self.assertRaisesRegex(ValueError, "carries words"):
            self.run_score(
                {"c0001": annotation},
                [self.hypothesis("c0001", [{"word": "hello"}], assessment="silent")],
            )

    def test_heldout_sensitivity_uses_bound_schema2_records(self):
        clip = self.manifest_clip("c0001")
        manifest = {"clips": [clip]}
        binding = {
            "dataset_fingerprint": fingerprint(manifest),
            "source_sha256": clip["source_sha256"],
        }
        annotation = self.annotation("c0001", [self.word("hello"), self.word("there")])
        annotation.pop("speaker_count")
        annotation.pop("overlap")
        annotation.update(schema=2, speaker="one", overlap="no", **binding)
        write_annotation_atomic(self.annotations, annotation)
        hypothesis = self.hypothesis("c0001", [], assessment="gate-skipped")
        hypothesis.update(binding)
        source = self.root / "hypotheses.jsonl"
        source.write_text(json.dumps(hypothesis) + "\n", encoding="utf-8")
        metadata = {
            "dataset_fingerprint": binding["dataset_fingerprint"],
            "hypotheses_id": hashlib.sha256(source.read_bytes()).hexdigest(),
        }
        result = score.score(
            manifest, self.annotations, source, "held-out", "test", metadata
        )
        self.assertTrue(result["source_identities_verified"])
        sensitivity = result["metrics"]["sensitivity_wer"]
        self.assertEqual(sensitivity["rate"], 1)
        self.assertEqual(sensitivity["n_clips"], 1)
        self.assertEqual(sensitivity["reference_words"], 2)
        self.assertEqual(result["metrics"]["wer"]["reference_words"], 0)

    def heldout_score(self, clips, annotations, records, metadata_mode="asr"):
        """Score held-out records bound to one dataset and run.

        Complete annotations become schema 2 and bound to their clip; records are bound to
        their clip, and reference-aligned records carry their annotation fingerprint.
        ``metadata_mode`` is written to run.json as ``mode``; ``None`` omits the key.
        """
        manifest = {"clips": clips}
        dataset = fingerprint(manifest)
        by_id = {clip["clip_id"]: clip for clip in clips}
        for clip in clips:
            annotation = annotations[clip["clip_id"]]
            if annotation["status"] == "complete":
                annotation.pop("speaker_count", None)
                annotation.pop("overlap", None)
                annotation.update(
                    schema=2,
                    speaker="one",
                    overlap="no",
                    dataset_fingerprint=dataset,
                    source_sha256=clip["source_sha256"],
                )
            write_annotation_atomic(self.annotations, annotation)
        lines = []
        for record in records:
            clip = by_id[record["clip_id"]]
            record.update(
                dataset_fingerprint=dataset, source_sha256=clip["source_sha256"]
            )
            if record["mode"] == "reference-aligned":
                record["reference_fingerprint"] = fingerprint(annotations[record["clip_id"]])
            lines.append(json.dumps(record) + "\n")
        source = self.root / "hypotheses.jsonl"
        source.write_text("".join(lines), encoding="utf-8")
        metadata = {
            "dataset_fingerprint": dataset,
            "hypotheses_id": hashlib.sha256(source.read_bytes()).hexdigest(),
        }
        if metadata_mode is not None:
            metadata["mode"] = metadata_mode
        return score.score(manifest, self.annotations, source, "held-out", "test", metadata)

    def test_heldout_asr_missing_eligible_clip_fails_closed(self):
        clips = [self.manifest_clip("c0001"), self.manifest_clip("c0002")]
        annotations = {
            "c0001": self.annotation("c0001", [self.word("hello")]),
            "c0002": self.annotation("c0002", [self.word("absent")]),
        }
        records = [self.hypothesis("c0001", [{"word": "hello"}])]
        with self.assertRaises(ValueError) as caught:
            self.heldout_score(clips, annotations, records, metadata_mode="asr")
        self.assertIn("requires a hypothesis for each eligible English speech clip", str(caught.exception))
        self.assertNotIn("c0002", str(caught.exception))

    def test_heldout_asr_without_mode_fails_closed_on_record_derived_asr(self):
        clips = [self.manifest_clip("c0001"), self.manifest_clip("c0002")]
        annotations = {
            "c0001": self.annotation("c0001", [self.word("hello")]),
            "c0002": self.annotation("c0002", [self.word("absent")]),
        }
        records = [self.hypothesis("c0001", [{"word": "hello"}])]
        with self.assertRaisesRegex(ValueError, "requires a hypothesis"):
            self.heldout_score(clips, annotations, records, metadata_mode=None)

    def test_heldout_undetermined_mode_with_no_records_fails_closed(self):
        clips = [self.manifest_clip("c0001")]
        annotations = {"c0001": self.annotation("c0001", [self.word("hello")])}
        with self.assertRaisesRegex(ValueError, "requires a hypothesis"):
            self.heldout_score(clips, annotations, [], metadata_mode=None)

    def test_heldout_asr_over_120_seconds_missing_clip_stays_descriptive(self):
        clips = [self.manifest_clip("c0001"), self.manifest_clip("c0002", 121)]
        annotations = {
            "c0001": self.annotation("c0001", [self.word("hello")]),
            "c0002": self.annotation("c0002", [self.word("late")]),
        }
        records = [self.hypothesis("c0001", [{"word": "hello"}])]
        result = self.heldout_score(clips, annotations, records, metadata_mode="asr")
        self.assertTrue(result["source_identities_verified"])
        self.assertEqual(result["counts"]["missing_hypothesis"], 1)
        self.assertEqual(result["metrics"]["sensitivity_wer"]["n_clips"], 1)
        self.assertEqual(
            result["metrics"]["sensitivity_wer"]["excluded"]["missing_hypothesis"], 1
        )
        self.assertEqual(result["metrics"]["wer"]["reference_words"], 1)

    def test_heldout_asr_120_second_clip_is_in_scope(self):
        clips = [self.manifest_clip("c0001", 120)]
        annotations = {"c0001": self.annotation("c0001", [self.word("edge")])}
        with self.assertRaisesRegex(ValueError, "requires a hypothesis"):
            self.heldout_score(clips, annotations, [], metadata_mode="asr")

    def test_heldout_asr_draft_and_non_english_missing_clips_are_not_eligible(self):
        clips = [
            self.manifest_clip("c0001"),
            self.manifest_clip("c0002"),
            self.manifest_clip("c0003"),
        ]
        annotations = {
            "c0001": self.annotation("c0001", [self.word("hello")]),
            "c0002": self.annotation("c0002", [self.word("draft")], status="draft"),
            "c0003": self.annotation("c0003", [self.word("bonjour")], language="unsupported"),
        }
        records = [self.hypothesis("c0001", [{"word": "hello"}])]
        result = self.heldout_score(clips, annotations, records, metadata_mode="asr")
        self.assertEqual(result["counts"]["draft_annotations"], 1)
        self.assertEqual(result["counts"]["missing_hypothesis"], 1)
        self.assertEqual(
            result["metrics"]["sensitivity_wer"]["excluded"]["missing_hypothesis"], 0
        )

    def test_heldout_reference_aligned_missing_clip_stays_descriptive(self):
        clips = [self.manifest_clip("c0001"), self.manifest_clip("c0002")]
        annotations = {
            "c0001": self.annotation("c0001", [self.word("known")]),
            "c0002": self.annotation("c0002", [self.word("absent")]),
        }
        records = [
            self.hypothesis(
                "c0001",
                [{"word": "known", "start": 0.1, "end": 0.3}],
                mode="reference-aligned",
            )
        ]
        result = self.heldout_score(
            clips, annotations, records, metadata_mode="reference-aligned"
        )
        self.assertTrue(result["source_identities_verified"])
        self.assertEqual(result["counts"]["missing_hypothesis"], 1)
        self.assertEqual(result["metrics"]["wer"]["reference_words"], 0)

    def test_pilot_missing_eligible_clip_stays_descriptive(self):
        result = self.run_score(
            {
                "c0001": self.annotation("c0001", [self.word("hello")]),
                "c0002": self.annotation("c0002", [self.word("absent")]),
            },
            [self.hypothesis("c0001", [{"word": "hello"}])],
        )
        self.assertEqual(result["counts"]["missing_hypothesis"], 1)
        self.assertEqual(
            result["metrics"]["sensitivity_wer"]["excluded"]["missing_hypothesis"], 1
        )

    def test_heldout_asr_complete_run_keeps_headline_and_sensitivity(self):
        clips = [self.manifest_clip("c0001"), self.manifest_clip("c0002")]
        annotations = {
            "c0001": self.annotation("c0001", [self.word("known"), self.word("tail")]),
            "c0002": self.annotation("c0002", [self.word("alpha")]),
        }
        records = [
            self.hypothesis("c0001", [{"word": "known"}, {"word": "other"}]),
            self.hypothesis("c0002", [{"word": "alpha"}]),
        ]
        result = self.heldout_score(clips, annotations, records, metadata_mode="asr")
        self.assertTrue(result["source_identities_verified"])
        self.assertEqual(result["counts"]["missing_hypothesis"], 0)
        headline = result["metrics"]["wer"]
        self.assertEqual(headline["reference_words"], 3)
        self.assertEqual(headline["substitutions"], 1)
        self.assertAlmostEqual(headline["rate"], 1 / 3)
        sensitivity = result["metrics"]["sensitivity_wer"]
        self.assertEqual(sensitivity["n_clips"], 2)
        self.assertEqual(sensitivity["reference_words"], 3)
        self.assertAlmostEqual(sensitivity["rate"], 1 / 3)
        self.assertEqual(sensitivity["excluded"]["missing_hypothesis"], 0)

    def test_mixed_modes_without_run_mode_are_refused_for_heldout_only(self):
        clips = [self.manifest_clip("c0001"), self.manifest_clip("c0002")]
        full = {
            "schema": 1,
            "seed": 1,
            "created": "2026-01-01T00:00:00Z",
            "roots": {"synthetic": str(self.root)},
            "clips": clips,
        }
        manifest = self.root / "mixed-manifest.json"
        manifest.write_text(json.dumps(full), encoding="utf8")
        dataset = fingerprint(full)
        annotations = {
            "c0001": self.annotation("c0001", [self.word("hello")]),
            "c0002": self.annotation("c0002", [self.word("known")]),
        }
        for clip in clips:
            annotation = annotations[clip["clip_id"]]
            annotation.pop("speaker_count")
            annotation.pop("overlap")
            annotation.update(
                schema=2,
                speaker="one",
                overlap="no",
                dataset_fingerprint=dataset,
                source_sha256=clip["source_sha256"],
            )
            write_annotation_atomic(self.annotations, annotation)
        asr = self.hypothesis("c0001", [{"word": "hello"}]) | {
            "dataset_fingerprint": dataset,
            "source_sha256": "0" * 64,
        }
        reference = self.hypothesis(
            "c0002",
            [{"word": "known", "start": 0.1, "end": 0.3}],
            mode="reference-aligned",
        ) | {
            "dataset_fingerprint": dataset,
            "source_sha256": "0" * 64,
            "reference_fingerprint": fingerprint(annotations["c0002"]),
        }
        source = self.root / "mixed-hypotheses.jsonl"
        source.write_text(json.dumps(asr) + "\n" + json.dumps(reference) + "\n", encoding="utf8")
        # Bound run identity without a mode: the record modes are the only evidence.
        run_json = self.root / "mixed-run.json"
        run_json.write_text(
            json.dumps(
                {
                    "dataset_fingerprint": dataset,
                    "hypotheses_id": hashlib.sha256(source.read_bytes()).hexdigest(),
                }
            ),
            encoding="utf8",
        )

        def argv(label, out):
            return [
                "--manifest", str(manifest), "--annotations", str(self.annotations),
                "--hypotheses", str(source), "--run-json", str(run_json),
                "--label", label, "--protocol-revision", "test", "--out", str(out),
            ]

        heldout_out = self.root / "mixed-heldout.json"
        with self.assertRaises(ValueError) as caught:
            score.main(argv("held-out", heldout_out))
        self.assertIn("held-out hypotheses mix run modes", str(caught.exception))
        for leaked in ("c0001", "c0002", "hello", "known"):
            self.assertNotIn(leaked, str(caught.exception))
        self.assertFalse(heldout_out.exists())

        # Pilot behavior is unchanged: the same mixed records still score.
        pilot_out = self.root / "mixed-pilot.json"
        self.assertEqual(score.main(argv("pilot", pilot_out)), 0)
        pilot = json.loads(pilot_out.read_text(encoding="utf8"))
        self.assertEqual(pilot["schema"], 2)
        self.assertEqual(pilot["counts"]["reference_aligned_records"], 1)


if __name__ == "__main__":
    unittest.main()
