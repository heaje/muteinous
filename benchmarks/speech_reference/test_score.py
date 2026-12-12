import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import score
from schema import fingerprint, write_annotation_atomic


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
        annotation.update(binding)
        write_annotation_atomic(self.annotations, annotation)
        hypothesis = self.hypothesis("c0001", [{"word": "hello", "start": 0.1, "end": 0.3}], mode="reference-aligned")
        hypothesis.update(binding, reference_fingerprint=fingerprint(annotation))
        source = self.root / "hypotheses.jsonl"
        def evaluate():
            source.write_text(json.dumps(hypothesis) + "\n", encoding="utf-8")
            metadata = {
                "dataset_fingerprint": binding["dataset_fingerprint"],
                "hypotheses_id": hashlib.sha256(source.read_bytes()).hexdigest(),
            }
            return score.score(manifest, self.annotations, source, "held-out", "test", metadata)
        self.assertTrue(evaluate()["source_identities_verified"])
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
        self.assertEqual(silence["insertions"], 1)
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


if __name__ == "__main__":
    unittest.main()
