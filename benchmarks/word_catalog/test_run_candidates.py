"""Synthetic-only tests for the candidate runner and its TEST freeze gate."""

from __future__ import annotations

import contextlib
import io
import json
import os
import platform
import tempfile
import unicodedata
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

import marker
import run_candidates
import test_execution
from model import Catalog, Entry
from run_candidates import _gate_table, _render_markdown, evaluate_catalog
from score import wilson

_corpus_hash = marker.corpus_sha256


def _synthetic_catalogs():
    names = {
        "dsojevic": "dsojevic",
        "mod-tc": "mod-tc",
        "ldnoobw": "ldnoobw",
        "words": "cuss",
        "mmguero": "monkeyplug",
        "hushpatch": "hushpatch",
    }
    catalogs = {
        key: Catalog(
            catalog_name,
            "v1",
            (
                Entry(
                    f"private-{key}",
                    "sample",
                    "whole",
                    tier="strong",
                    contextual=True if key == "dsojevic" else None,
                ),
            ),
        )
        for key, catalog_name in names.items()
    }
    reports = {
        key: {"entries_loaded": 1, "field_presence": {"regions": 0}, "counter": 2}
        for key in names
    }
    counts = {catalog.name: len(catalog.entries) for catalog in catalogs.values()}
    return catalogs, reports, counts


def _gate_score(*, g2_n=40, g2_hits=40, g5_n=40, g5_hits=40):
    recalls = {}
    for key, threshold in run_candidates._G2.items():
        n = g2_n
        hits = g2_hits
        recalls[key] = {
            "hits": hits,
            "n": n,
            "rate": hits / n,
            "wilson95": wilson(hits, n),
            "gate_threshold": threshold,
        }
    return {
        "families": {
            "T1": {"recall": recalls},
            "T2": {
                "variants": {
                    "matched": g5_hits,
                    "n": g5_n,
                    "rate": g5_hits / g5_n if g5_n else None,
                    "conditional_on_base_detected": {
                        "matched": g5_hits,
                        "n": g5_n,
                        "rate": g5_hits / g5_n if g5_n else None,
                    },
                }
            },
            "T3": {
                "word_false_positive": {"hits": 0, "n": 100, "rate": 0.0},
                "sentence_false_positives_per_1000_tokens": 0.5,
                "scunthorpe": {"hits": 0, "n": 40},
                "scunthorpe_zero_rule": {
                    "hits": 0,
                    "catalog_declares_exclusion": False,
                    "pass": True,
                },
                "matches_in_sentences": 1,
                "sentence_tokens": 2000,
            },
            "T4": {
                "n": 40,
                "contextual_flag_absent": False,
                "contextual_recall": 1.0,
                "contextual_precision": 1.0,
            },
        },
        "severity": {
            "exact": None,
            "within_one": None,
            "compared": 0,
        },
    }


def _extra(*, rows=40, tp=40, fp=0, fn=0):
    return {
        "t4_confusion": {
            "true_positive": tp,
            "false_positive": fp,
            "false_negative": fn,
            "rows": rows,
        },
        "t4_flag_coverage": {
            "flagged_rows": tp + fp,
            "n": rows,
            "rate": (tp + fp) / rows if rows else None,
        },
        "region_recall": {},
        "region_partition_recall": {},
    }


class GateTableTests(unittest.TestCase):
    def setUp(self):
        self.catalog = Catalog(
            "dsojevic", "v1", (Entry("id", "sample", "whole", contextual=True),)
        )
        self.adapter = {"field_presence": {"regions": 1}}

    def test_g3_not_assessable_is_json_null_and_matches_markdown(self):
        score = _gate_score()
        score["families"]["T3"]["sentence_false_positives_per_1000_tokens"] = None
        gates = _gate_table(score, _extra(), self.adapter, self.catalog)
        self.assertEqual(gates["G3"]["status"], "not-assessable")
        self.assertIsNone(gates["G3"]["pass"])
        serialized = json.loads(json.dumps(gates))
        self.assertIsNone(serialized["G3"]["pass"])
        result = {
            "split": "dev",
            "catalogs": {
                "dsojevic": {"entries": 1, "gates": serialized},
            },
        }
        markdown = _render_markdown(result)
        self.assertIn("| not-assessable |", markdown)
        self.assertIsNone(result["catalogs"]["dsojevic"]["gates"]["G3"]["pass"])

    def test_dev_rows_do_not_remove_exposed_t1_test_guard(self):
        exposed = {
            "id": "t1-test-001",
            "family": "T1",
            "split": "test",
            "term": "synthetic",
        }
        dev_rows = [
            {"id": f"dev-{index}", "family": "T1", "split": "dev"}
            for index in range(20)
        ]
        self.assertEqual(marker.exposed_t1_test_rows([exposed, *dev_rows]), [exposed])

    def test_g2_uses_lower_bound_and_marks_small_cells_unjudged(self):
        large = _gate_table(_gate_score(), _extra(), self.adapter, self.catalog)
        self.assertFalse(large["G2"]["severe"]["gate_pass"])
        self.assertTrue(large["G2"]["strong"]["gate_pass"])
        score = _gate_score(g2_n=39, g2_hits=39)
        small = _gate_table(score, _extra(), self.adapter, self.catalog)
        self.assertFalse(small["G2"]["severe"]["judged"])
        self.assertIsNone(small["G2"]["severe"]["gate_pass"])

    def test_g5_and_g6_use_intervals_at_forty_and_do_not_pass_small_cells(self):
        large = _gate_table(_gate_score(), _extra(), self.adapter, self.catalog)
        self.assertEqual(large["G5"]["status"], "pass")
        self.assertTrue(large["G6"]["judged"])
        self.assertEqual(large["G6"]["status"], "pass")
        marginal_score = _gate_score()
        marginal_score["families"]["T4"]["contextual_recall"] = 0.9
        marginal_recall = _gate_table(
            marginal_score,
            _extra(tp=36, fp=4, fn=4),
            self.adapter,
            self.catalog,
        )
        self.assertEqual(marginal_recall["G6"]["recall"], 0.9)
        self.assertEqual(marginal_recall["G6"]["status"], "fail")

        small = _gate_table(
            _gate_score(g5_n=39, g5_hits=39),
            _extra(rows=39, tp=39),
            self.adapter,
            self.catalog,
        )
        self.assertFalse(small["G5"]["judged"])
        self.assertIsNone(small["G5"]["gate_pass"])
        self.assertEqual(small["G5"]["wilson95"], {"low": None, "high": None})
        self.assertFalse(small["G6"]["judged"])
        self.assertEqual(small["G6"]["status"], "not-judged")

        marginal_g5 = _gate_table(
            _gate_score(g5_n=40, g5_hits=39),
            _extra(),
            self.adapter,
            self.catalog,
        )
        self.assertGreater(marginal_g5["G5"]["rate"], 0.90)
        self.assertLess(marginal_g5["G5"]["wilson95"]["low"], 0.90)
        self.assertEqual(marginal_g5["G5"]["status"], "fail")

    def test_g6_precision_uses_point_estimate_not_lower_bound(self):
        score = _gate_score()
        score["families"]["T4"]["contextual_precision"] = 40 / 57
        gates = _gate_table(
            score,
            _extra(rows=57, tp=40, fp=17, fn=0),
            self.adapter,
            self.catalog,
        )
        self.assertLess(gates["G6"]["precision_wilson95"]["low"], 0.70)
        self.assertEqual(gates["G6"]["status"], "pass")

    def test_g3_uses_scorer_and_declared_exclusion_does_not_excuse_a_hit(self):
        score = _gate_score()
        score["families"]["T3"]["word_false_positive"] = {
            "hits": 1,
            "n": 100,
            "rate": 0.01,
        }
        score["families"]["T3"]["sentence_false_positives_per_1000_tokens"] = 1
        score["families"]["T3"]["scunthorpe"] = {"hits": 1, "n": 40}
        score["families"]["T3"]["scunthorpe_zero_rule"][
            "catalog_declares_exclusion"
        ] = True
        gates = _gate_table(score, _extra(), self.adapter, self.catalog)
        self.assertFalse(gates["G3"]["scunthorpe"]["pass"])
        self.assertTrue(gates["G3"]["word_false_positive"]["pass"])
        self.assertTrue(gates["G3"]["sentence_false_positives_per_1000_tokens"]["pass"])
        self.assertTrue(gates["G3"]["scunthorpe"]["catalog_declares_exclusion"])
        self.assertFalse(gates["G3"]["pass"])

    def test_g4_not_assessable_and_unjudged_gates_fail_automation(self):
        gates = _gate_table(
            _gate_score(g2_n=39, g2_hits=39),
            _extra(),
            self.adapter,
            self.catalog,
        )
        self.assertEqual(gates["G4"]["status"], "not-assessable")
        self.assertFalse(gates["automatable_gates_pass"])
        self.assertIn("G2:severe", gates["unjudged"])
        self.assertIn("G4", gates["unjudged"])
        self.assertTrue(gates["G7"]["version_present"]["value"])
        self.assertEqual(
            gates["G7"]["version_present"]["source"], "adapter-pinned-revision"
        )
        no_version = Catalog("dsojevic", "", (Entry("id", "sample", "whole"),))
        missing = _gate_table(_gate_score(), _extra(), self.adapter, no_version)
        self.assertFalse(missing["G7"]["version_present"]["value"])

    def test_t8_direction_counts_include_zero_and_region_partitions_are_disjoint(self):
        rows = [
            {
                "id": "a",
                "family": "T1",
                "split": "test",
                "term": "alpha",
                "expected": "match",
                "objectionable_in_regions": ["us"],
            },
            {
                "id": "b",
                "family": "T1",
                "split": "test",
                "term": "bravo",
                "expected": "match",
                "objectionable_in_regions": ["uk"],
            },
            {
                "id": "c",
                "family": "T8",
                "split": "test",
                "term": "charlie",
                "expected": "match",
                "objectionable_in_regions": ["uk", "us"],
                "subtype": "us-benign-uk-objectionable",
            },
        ]
        catalog = Catalog(
            "dsojevic",
            "v1",
            tuple(
                Entry(value, value, "whole") for value in ("alpha", "bravo", "charlie")
            ),
        )
        counts = run_candidates.corpus_findings(rows)
        self.assertEqual(
            counts["t8_test_direction_counts"]["us-benign-uk-objectionable"]["test"],
            1,
        )
        self.assertEqual(
            counts["t8_test_direction_counts"]["uk-benign-us-objectionable"]["test"],
            0,
        )
        metrics_rows = [dict(row, split="dev") for row in rows]
        metrics = run_candidates._extra_metrics(catalog, metrics_rows, "dev")
        self.assertEqual(
            {
                key: value["n"]
                for key, value in metrics["region_partition_recall"].items()
            },
            {"uk-only": 1, "us-only": 1, "both": 1},
        )
        self.assertTrue(
            all(
                value["recall"] is None
                and value["wilson95"] == {"low": None, "high": None}
                for value in metrics["region_partition_recall"].values()
            )
        )

    def test_regional_recall_is_counts_only_below_forty(self):
        for count, expected_rate in ((0, None), (39, None), (40, 1.0)):
            with self.subTest(n=count):
                rows = [
                    {
                        "id": f"regional-{index}",
                        "family": "T1",
                        "split": "dev",
                        "term": f"regional{index}",
                        "expected": "match",
                        "objectionable_in_regions": ["uk"],
                    }
                    for index in range(count)
                ]
                catalog = Catalog(
                    "dsojevic",
                    "v1",
                    tuple(Entry(row["id"], row["term"], "whole") for row in rows),
                )
                result = run_candidates._extra_metrics(catalog, rows, "dev")
                metric = result["region_recall"]["uk"]
                self.assertEqual(metric["n"], count)
                self.assertEqual(metric["recall"], expected_rate)
                if count < 40:
                    self.assertEqual(metric["wilson95"], {"low": None, "high": None})
                else:
                    self.assertIsNotNone(metric["wilson95"]["low"])

    def test_zero_t4_rows_are_not_assessable(self):
        gates = _gate_table(
            _gate_score(),
            _extra(rows=0, tp=0),
            self.adapter,
            self.catalog,
        )
        self.assertEqual(gates["G6"]["status"], "not-assessable")
        self.assertIn("G6", gates["unjudged"])

    def test_g3_not_assessable_is_listed_as_unjudged(self):
        score = _gate_score()
        del score["families"]["T3"]
        gates = _gate_table(score, _extra(), self.adapter, self.catalog)
        self.assertIn("G3", gates["unjudged"])
        self.assertEqual(gates["G3"]["status"], "not-assessable")


class RunnerOutputTests(unittest.TestCase):
    def test_direct_test_evaluation_and_extra_metrics_require_context(self):
        catalog = Catalog("dsojevic", "v1", ())
        with self.assertRaisesRegex(ValueError, "verified claimed execution context"):
            evaluate_catalog(catalog, {}, [], "test")
        with self.assertRaisesRegex(ValueError, "verified claimed execution context"):
            run_candidates._extra_metrics(catalog, [], "test")

    def test_results_never_expose_candidate_text_or_entry_ids(self):
        sentinel = "unique-candidate-sentinel-7f31"
        catalog = Catalog(
            "dsojevic",
            "v1",
            (Entry("private-entry-id-91", sentinel, "whole", tier="strong"),),
        )
        corpus = [
            {
                "id": "synthetic-probe-id",
                "family": "T3",
                "split": "dev",
                "text": sentinel,
                "subtype": "scunthorpe",
                "expected": "no-match",
            }
        ]
        report = {"entries_loaded": 1, "field_presence": {"regions": 0}}
        result = evaluate_catalog(catalog, report, corpus, "dev")
        encoded = json.dumps(result, sort_keys=True)
        markdown = _render_markdown({"split": "dev", "catalogs": {"dsojevic": result}})
        for output in (encoded, markdown):
            self.assertNotIn(sentinel, output)
            self.assertNotIn("private-entry-id-91", output)
            self.assertNotIn("synthetic-probe-id", output)


class TestFreezeGateTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.claim_patch = patch.object(
            run_candidates, "TEST_CLAIM_DIR", self.root / "claims"
        )
        self.claim_patch.start()
        self.addCleanup(self.claim_patch.stop)
        self.candidates_root = self.root / "candidates"
        self.hushpatch = self.root / "hushpatch.toml"
        self.hushpatch.write_text("synthetic", encoding="utf-8")
        for relative, *_ in run_candidates._CANDIDATES.values():
            if relative is not None:
                candidate = self.candidates_root / relative
                candidate.parent.mkdir(parents=True, exist_ok=True)
                candidate.write_text("synthetic", encoding="utf-8")
        self.corpus_dir = self.root / "corpus"
        self.corpus_dir.mkdir()
        (self.corpus_dir / "synthetic.jsonl").write_text(
            "synthetic\n", encoding="utf-8"
        )
        self.out = self.root / "results"
        self.out.mkdir()
        self.marker_path = self.root / "freeze.json"
        self.corpus = [
            {
                "id": "probe",
                "family": "T4",
                "split": "test",
                "term": "sample",
                "span": [0, 6],
                "expected": "contextual",
            },
            {
                "id": "dev-probe",
                "family": "T4",
                "split": "dev",
                "term": "development sample",
                "expected": "contextual",
            },
        ]

    def _patch_inputs(self):
        catalogs, reports, counts = _synthetic_catalogs()
        patches = [
            patch.object(
                run_candidates,
                "load_corpus",
                return_value=(
                    self.corpus,
                    {
                        "format_problems": [],
                        "problems": [],
                        "shortfalls": [],
                        "informational": [],
                    },
                ),
            ),
            patch.object(
                run_candidates,
                "_loaded_candidates",
                return_value=(catalogs, reports, counts),
            ),
            patch.object(
                run_candidates,
                "_harness_hashes",
                return_value={"benchmarks/word_catalog/run_candidates.py": "harness"},
            ),
            patch.object(
                marker,
                "harness_hashes",
                return_value={"benchmarks/word_catalog/run_candidates.py": "harness"},
            ),
            patch.object(
                run_candidates.subprocess,
                "run",
                return_value=type(
                    "GitResult",
                    (),
                    {"stdout": "synthetic-head\n", "returncode": 0},
                )(),
            ),
        ]
        for active in patches:
            active.start()
            self.addCleanup(active.stop)
        return counts

    def _write_marker(self, counts, *, mutate=None):
        candidate_paths = run_candidates._candidate_paths(
            self.candidates_root, self.hushpatch
        )
        marker = {
            "corpus_sha256": _corpus_hash(self.corpus),
            "corpus_files_sha256": run_candidates._corpus_files_sha256(self.corpus_dir),
            "harness_files": {"benchmarks/word_catalog/run_candidates.py": "harness"},
            "candidate_files": {
                name: run_candidates._sha256(path)
                for name, path in sorted(candidate_paths.items())
            },
            "entry_counts": counts,
            "corpus_shortfalls": [],
            "corpus_findings": run_candidates.corpus_findings(self.corpus),
            "python_version": f"Python {platform.python_version()}",
            "unicodedata_version": unicodedata.unidata_version,
            "git_commit": "synthetic-head",
            "frozen_at": "synthetic",
        }
        if mutate:
            mutate(marker)
        self.marker_path.write_text(json.dumps(marker), encoding="utf-8")

    def _args(self, *extra):
        return [
            "--candidates-root",
            str(self.candidates_root),
            "--hushpatch",
            str(self.hushpatch),
            "--corpus-dir",
            str(self.corpus_dir),
            "--out",
            str(self.out),
            "--split",
            "test",
            *extra,
        ]

    def _assert_refused(self, arguments, expected, *, no_output=True):
        stderr = io.StringIO()
        with patch.dict(os.environ, {"WORD_CATALOG_ALLOW_TEST": "1"}):
            with contextlib.redirect_stderr(stderr), self.assertRaises(SystemExit):
                run_candidates.main(arguments)
        self.assertIn(expected, stderr.getvalue())
        if no_output:
            self.assertFalse((self.out / "results-test.json").exists())

    def test_test_requires_marker(self):
        self._patch_inputs()
        self._assert_refused(self._args(), "--freeze-marker")

    def test_test_requires_environment_before_loading_inputs(self):
        with patch.dict(os.environ, {}, clear=True):
            with patch.object(run_candidates, "load_corpus") as loader:
                with contextlib.redirect_stderr(io.StringIO()) as stderr:
                    with self.assertRaises(SystemExit):
                        run_candidates.main(self._args())
        self.assertIn("WORD_CATALOG_ALLOW_TEST=1", stderr.getvalue())
        loader.assert_not_called()

    def test_malformed_marker_refuses_without_traceback(self):
        self._patch_inputs()
        self.marker_path.write_text("[]", encoding="utf-8")
        stderr = io.StringIO()
        with patch.dict(os.environ, {"WORD_CATALOG_ALLOW_TEST": "1"}):
            with contextlib.redirect_stderr(stderr), self.assertRaises(SystemExit):
                run_candidates.main(
                    self._args("--freeze-marker", str(self.marker_path))
                )
        self.assertIn("must be a JSON object", stderr.getvalue())
        self.assertNotIn("Traceback", stderr.getvalue())
        self.assertNotIn("Traceback", stderr.getvalue())

    def test_marker_commit_must_match_current_head(self):
        counts = self._patch_inputs()
        self._write_marker(counts, mutate=lambda value: value.update(git_commit="old"))
        self._assert_refused(
            self._args("--freeze-marker", str(self.marker_path)),
            "git_commit mismatch",
        )

    def test_t8_identical_content_problem_refuses_test(self):
        self._patch_inputs()
        counts = _synthetic_catalogs()[2]
        self._write_marker(counts)
        report = {
            "format_problems": [],
            "problems": ["t8-id: identical content occurs in both splits"],
            "shortfalls": [],
            "informational": [],
        }
        with patch.object(
            run_candidates, "load_corpus", return_value=(self.corpus, report)
        ):
            self._assert_refused(
                self._args("--freeze-marker", str(self.marker_path)),
                "corpus validation failed",
            )

    def test_test_refuses_retained_exposed_t1_rows_before_candidate_loading(self):
        self._patch_inputs()
        self.corpus.append(
            {
                "id": "t1-test-001",
                "family": "T1",
                "split": "test",
                "term": "synthetic",
            }
        )
        with patch.object(run_candidates, "_loaded_candidates") as load_candidates:
            with patch.dict(os.environ, {"WORD_CATALOG_ALLOW_TEST": "1"}):
                with contextlib.redirect_stderr(io.StringIO()) as stderr:
                    with self.assertRaises(SystemExit):
                        run_candidates.main(
                            self._args("--freeze-marker", str(self.marker_path))
                        )
        self.assertIn("retains exposed v1 T1 TEST rows", stderr.getvalue())
        load_candidates.assert_not_called()

    def test_loader_failure_message_uses_exception_type_only(self):
        self._patch_inputs()
        with patch.object(
            run_candidates,
            "load_corpus",
            side_effect=ValueError("private entry text"),
        ):
            stderr = io.StringIO()
            with patch.dict(os.environ, {"WORD_CATALOG_ALLOW_TEST": "1"}):
                with contextlib.redirect_stderr(stderr), self.assertRaises(SystemExit):
                    run_candidates.main(
                        self._args("--freeze-marker", str(self.marker_path))
                    )
        self.assertIn("ValueError", stderr.getvalue())
        self.assertNotIn("private entry text", stderr.getvalue())

    def test_scoring_failure_keeps_claimed_ledger(self):
        counts = self._patch_inputs()
        self._write_marker(counts)
        with patch.object(
            run_candidates, "evaluate_catalog", side_effect=ValueError("private text")
        ):
            stderr = io.StringIO()
            with patch.dict(os.environ, {"WORD_CATALOG_ALLOW_TEST": "1"}):
                with contextlib.redirect_stderr(stderr), self.assertRaises(SystemExit):
                    run_candidates.main(
                        self._args(
                            "--freeze-marker",
                            str(self.marker_path),
                        )
                    )
        test_digest = test_execution._test_rows_sha256(self.corpus)
        ledger = self.root / "claims" / f"test-consumed-{test_digest}.json"
        self.assertTrue(ledger.exists())
        self.assertIn("must be reset by the maintainer", stderr.getvalue())
        self.assertNotIn("private text", stderr.getvalue())

    def test_test_refuses_each_marker_mismatch(self):
        counts = self._patch_inputs()
        marker_flag = ["--freeze-marker", str(self.marker_path)]
        baseline_corpus = [dict(row) for row in self.corpus]
        candidate_paths = run_candidates._candidate_paths(
            self.candidates_root, self.hushpatch
        )
        for label, mismatch in (
            ("corpus hash", "corpus hash"),
            ("harness file", "harness file hashes"),
            ("candidate file", "candidate file hashes"),
            ("entry count", "entry counts"),
        ):
            with self.subTest(mismatch=label):
                self.corpus[:] = [dict(row) for row in baseline_corpus]
                for path in candidate_paths.values():
                    path.write_text("synthetic", encoding="utf-8")
                self._write_marker(counts)
                if label == "corpus hash":
                    self.corpus[0]["split"] = "dev"
                elif label == "candidate file":
                    candidate_paths["dsojevic"].write_text(
                        "changed candidate", encoding="utf-8"
                    )
                elif label == "harness file":
                    with patch.object(
                        marker,
                        "harness_hashes",
                        return_value={
                            "benchmarks/word_catalog/run_candidates.py": "changed"
                        },
                    ):
                        self._assert_refused(self._args(*marker_flag), mismatch)
                    continue
                else:
                    catalogs, reports, changed_counts = _synthetic_catalogs()
                    dso = catalogs["dsojevic"]
                    catalogs["dsojevic"] = Catalog(
                        dso.name,
                        dso.version,
                        (*dso.entries, Entry("extra", "other", "whole")),
                    )
                    changed_counts["dsojevic"] += 1
                    with patch.object(
                        run_candidates,
                        "_loaded_candidates",
                        return_value=(catalogs, reports, changed_counts),
                    ):
                        self._assert_refused(self._args(*marker_flag), mismatch)
                    continue
                self._assert_refused(self._args(*marker_flag), mismatch)

    def test_test_refuses_second_run_and_succeeds_with_correct_marker(self):
        counts = self._patch_inputs()
        self._write_marker(counts)
        marker_flag = ["--freeze-marker", str(self.marker_path)]
        (self.out / "results-test.json").write_text("{}", encoding="utf-8")
        self._assert_refused(
            self._args(*marker_flag),
            "results-test.json already exists",
            no_output=False,
        )
        (self.out / "results-test.json").unlink()
        with patch.dict(os.environ, {"WORD_CATALOG_ALLOW_TEST": "1"}):
            self.assertEqual(run_candidates.main(self._args(*marker_flag)), 0)
        self.assertTrue((self.out / "results-test.json").is_file())
        self.assertTrue(
            (
                self.root
                / "claims"
                / f"test-consumed-{test_execution._test_rows_sha256(self.corpus)}.json"
            ).is_file()
        )
        results = json.loads(
            (self.out / "results-test.json").read_text(encoding="utf-8")
        )
        self.assertEqual(
            results["freeze_marker_sha256"], run_candidates._sha256(self.marker_path)
        )
        self.assertEqual(
            results["test_rows_sha256"],
            test_execution._test_rows_sha256(self.corpus),
        )
        self.assertEqual(
            results["corpus_files_sha256"],
            run_candidates._corpus_files_sha256(self.corpus_dir),
        )
        self.assertTrue(results["git_commit"])
        self.assertTrue(results["unicodedata_version"])
        self.assertEqual(results["corpus_shortfalls"], [])
        self.assertEqual(
            results["corpus_findings"], run_candidates.corpus_findings(self.corpus)
        )

    def test_test_claim_blocks_same_corpus_with_different_marker_and_output(self):
        counts = self._patch_inputs()
        self._write_marker(counts)
        args = self._args("--freeze-marker", str(self.marker_path))
        with patch.dict(os.environ, {"WORD_CATALOG_ALLOW_TEST": "1"}):
            self.assertEqual(run_candidates.main(args), 0)
        alternate_marker = self.root / "alternate-marker.json"
        self.corpus[1]["term"] = "edited development metadata"
        self.marker_path.unlink()
        self._write_marker(counts)
        alternate_marker.write_text(
            self.marker_path.read_text(encoding="utf-8"), encoding="utf-8"
        )
        alternate_out = self.root / "alternate-results"
        alternate_out.mkdir()
        args[args.index("--out") + 1] = str(alternate_out)
        args[args.index("--freeze-marker") + 1] = str(alternate_marker)
        self._assert_refused(args, "consumed claim", no_output=False)
        self.assertFalse((alternate_out / "results-test.json").exists())

    def test_test_refuses_only_before_claiming(self):
        self._patch_inputs()
        self._assert_refused(
            self._args("--freeze-marker", str(self.marker_path), "--only", "dsojevic"),
            "refuses --only",
        )
        self.assertFalse((self.root / "claims").exists())

    def test_atomic_claim_allows_only_one_concurrent_winner(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            marker_path = root / "marker.json"
            marker_path.write_text('{"git_commit":"commit"}', encoding="utf-8")
            rows = [{"id": "test", "split": "test", "term": "synthetic"}]

            def claim(_):
                try:
                    return test_execution.authorize_test_execution(
                        marker_path,
                        rows,
                        {},
                        {},
                        root,
                        {},
                        "commit",
                        root / "claims",
                    )
                except ValueError:
                    return None

            with patch.object(test_execution, "verify_marker", return_value=[]):
                with ThreadPoolExecutor(max_workers=2) as executor:
                    results = list(executor.map(claim, ("one", "two")))
        self.assertEqual(
            sum(
                isinstance(item, test_execution.VerifiedTestExecution)
                for item in results
            ),
            1,
        )
        self.assertEqual(results.count(None), 1)

    def test_test_refuses_existing_ledger(self):
        self._patch_inputs()
        self._write_marker(_synthetic_catalogs()[2])
        claims = self.root / "claims"
        claims.mkdir()
        test_digest = test_execution._test_rows_sha256(self.corpus)
        (claims / f"test-consumed-{test_digest}.json").write_text(
            "consumed", encoding="utf-8"
        )
        self._assert_refused(
            self._args("--freeze-marker", str(self.marker_path)),
            "already have a consumed claim",
        )

    def test_test_refuses_existing_markdown_results(self):
        self._patch_inputs()
        (self.out / "results-test.md").write_text("preserve", encoding="utf-8")
        with patch.dict(os.environ, {"WORD_CATALOG_ALLOW_TEST": "1"}):
            with contextlib.redirect_stderr(io.StringIO()) as stderr:
                with self.assertRaises(SystemExit):
                    run_candidates.main(
                        self._args("--freeze-marker", str(self.marker_path))
                    )
        self.assertIn("results-test.md already exists", stderr.getvalue())
        self.assertEqual(
            (self.out / "results-test.md").read_text(encoding="utf-8"), "preserve"
        )
        self.assertFalse((self.out / "results-test.json").exists())

    def test_test_refuses_harness_change_during_scoring(self):
        counts = self._patch_inputs()
        self._write_marker(counts)
        marker_flag = ["--freeze-marker", str(self.marker_path)]
        with patch.object(
            marker,
            "harness_hashes",
            side_effect=[
                {"benchmarks/word_catalog/run_candidates.py": "harness"},
                {"benchmarks/word_catalog/run_candidates.py": "changed"},
            ],
        ):
            with patch.dict(os.environ, {"WORD_CATALOG_ALLOW_TEST": "1"}):
                self._assert_refused(
                    self._args(*marker_flag),
                    "bound inputs changed while scoring",
                )

    def test_test_allows_t8_shortfall_and_refuses_other_shortfall(self):
        counts = self._patch_inputs()
        self._write_marker(counts)
        marker_flag = ["--freeze-marker", str(self.marker_path)]
        with patch.object(
            run_candidates,
            "load_corpus",
            return_value=(
                self.corpus,
                {
                    "format_problems": [],
                    "problems": [],
                    "shortfalls": ["T8: total below 120"],
                    "informational": [],
                },
            ),
        ) as loader:
            with patch.dict(os.environ, {"WORD_CATALOG_ALLOW_TEST": "1"}):
                self.assertEqual(
                    run_candidates.main(self._args(*marker_flag)),
                    0,
                )
        self.assertTrue(loader.call_args.kwargs["strict_minima"])
        (self.out / "results-test.json").unlink()
        (self.out / "results-test.md").unlink()
        for consumed in self.root.glob("test-consumed*.json"):
            consumed.unlink()
        claim = (
            self.root
            / "claims"
            / f"test-consumed-{test_execution._test_rows_sha256(self.corpus)}.json"
        )
        claim.unlink(missing_ok=True)
        (self.marker_path).unlink()
        with patch.object(
            run_candidates,
            "load_corpus",
            return_value=(
                self.corpus,
                {
                    "format_problems": [],
                    "problems": [],
                    "shortfalls": ["T1: TEST tier=strong below 40"],
                    "informational": [],
                },
            ),
        ):
            self._assert_refused(self._args(*marker_flag), "unsupported shortfalls")

    def test_test_refuses_empty_scunthorpe_row_family_gate(self):
        score = _gate_score()
        score["families"]["T3"]["scunthorpe"] = {"hits": 0, "n": 0}
        gates = _gate_table(
            score,
            _extra(),
            {"field_presence": {}},
            _synthetic_catalogs()[0]["dsojevic"],
        )
        self.assertIsNone(gates["G3"]["scunthorpe"]["pass"])
        self.assertIn("family:T8", gates["unjudged"])

    def test_main_refuses_output_inside_repository(self):
        self._patch_inputs()
        arguments = self._args("--freeze-marker", str(self.marker_path))
        out_index = arguments.index("--out") + 1
        arguments[out_index] = str(run_candidates.REPO_ROOT / "results-inside-test")
        stderr = io.StringIO()
        with patch.dict(os.environ, {"WORD_CATALOG_ALLOW_TEST": "1"}):
            with contextlib.redirect_stderr(stderr), self.assertRaises(SystemExit):
                run_candidates.main(arguments)
        self.assertIn("outside the git worktree", stderr.getvalue())
