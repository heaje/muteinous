"""Synthetic-only tests for creating a frozen TEST marker."""

from __future__ import annotations

import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import freeze


class FreezeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.candidates = self.root / "candidates"
        self.hushpatch = self.root / "hushpatch.toml"
        self.hushpatch.write_text("synthetic", encoding="utf-8")
        self.corpus_dir = self.root / "corpus"
        self.corpus_dir.mkdir()
        (self.corpus_dir / "synthetic.jsonl").write_text(
            "synthetic\n", encoding="utf-8"
        )
        self.out = self.root / "freeze.json"
        self.candidate_file = self.root / "candidate.json"
        self.candidate_file.write_text("synthetic candidate", encoding="utf-8")
        self.corpus = [{"id": "synthetic", "split": "dev"}]
        self.catalogs = {"dsojevic": object()}
        self.reports = {"dsojevic": {"entries_loaded": 1}}
        self.counts = {"dsojevic": 1}

    def _patch_success(self):
        patches = (
            patch.object(
                freeze,
                "_git_output",
                side_effect=("", "a" * 40, "", "a" * 40),
            ),
            patch.object(freeze, "_valid_corpus", return_value=(self.corpus, [])),
            patch.object(
                freeze,
                "_loaded_candidates",
                return_value=(self.catalogs, self.reports, self.counts),
            ),
            patch.object(
                freeze,
                "_candidate_paths",
                return_value={"dsojevic": self.candidate_file},
            ),
            patch.object(
                freeze,
                "_harness_hashes",
                return_value={"benchmarks/word_catalog/freeze.py": "hash"},
            ),
        )
        for active in patches:
            active.start()
            self.addCleanup(active.stop)

    def _args(self, out=None):
        return [
            "--candidates-root",
            str(self.candidates),
            "--hushpatch",
            str(self.hushpatch),
            "--corpus-dir",
            str(self.corpus_dir),
            "--out",
            str(out or self.out),
        ]

    def test_refuses_dirty_repository(self):
        dirty = patch.object(freeze, "_git_output", return_value=" M changed")
        with dirty, contextlib.redirect_stderr(io.StringIO()) as stderr:
            with self.assertRaises(SystemExit):
                freeze.main(self._args())
        self.assertIn("working tree is not clean", stderr.getvalue())
        self.assertFalse(self.out.exists())

    def test_refuses_existing_output(self):
        self.out.write_text("existing", encoding="utf-8")
        with contextlib.redirect_stderr(io.StringIO()) as stderr:
            with self.assertRaises(SystemExit):
                freeze.main(self._args())
        self.assertIn("output file already exists", stderr.getvalue())

    def test_refuses_output_inside_repository(self):
        repo = self.root / "repository"
        repo.mkdir()
        repo = repo.resolve()  # production REPO_ROOT is resolved; 8.3 temp names must match
        inside = repo / "freeze.json"
        with patch.object(freeze, "REPO_ROOT", repo):
            with contextlib.redirect_stderr(io.StringIO()) as stderr:
                with self.assertRaises(SystemExit):
                    freeze.main(self._args(inside))
        self.assertIn("outside the git worktree", stderr.getvalue())
        self.assertFalse(inside.exists())

    def test_writes_marker_with_required_hashes_and_counts(self):
        self._patch_success()
        self.assertEqual(freeze.main(self._args()), 0)
        marker = json.loads(self.out.read_text(encoding="utf-8"))
        self.assertEqual(marker["git_commit"], "a" * 40)
        self.assertEqual(
            marker["harness_files"]["benchmarks/word_catalog/freeze.py"], "hash"
        )
        self.assertEqual(
            marker["candidate_files"]["dsojevic"], freeze._sha256(self.candidate_file)
        )
        self.assertEqual(marker["entry_counts"], self.counts)
        self.assertIn("corpus_sha256", marker)
        self.assertIn("corpus_files_sha256", marker)
        self.assertIn("python_version", marker)
        self.assertIn("unicodedata_version", marker)
        self.assertEqual(marker["corpus_shortfalls"], [])
        self.assertIn("corpus_findings", marker)
        self.assertIn("frozen_at", marker)

    def test_dirty_after_hashing_refuses_freeze(self):
        self._patch_success()
        with patch.object(
            freeze,
            "_git_output",
            side_effect=("", "a" * 40, " M became-dirty"),
        ):
            with contextlib.redirect_stderr(io.StringIO()) as stderr:
                with self.assertRaises(SystemExit):
                    freeze.main(self._args())
        self.assertIn("working tree is not clean", stderr.getvalue())
        self.assertFalse(self.out.exists())

    def test_t8_shortfalls_are_recorded_but_other_shortfalls_refuse(self):
        report = {
            "format_problems": [],
            "problems": [],
            "shortfalls": ["T8: total below 120"],
            "informational": [],
        }
        with patch.object(
            freeze, "load_corpus", return_value=(self.corpus, report)
        ) as loader:
            rows, shortfalls = freeze._valid_corpus(self.corpus_dir)
        loader.assert_called_once_with(
            self.corpus_dir, strict_minima=True, return_report=True
        )
        self.assertEqual(rows, self.corpus)
        self.assertEqual(shortfalls, ["T8: total below 120"])
        with patch.object(
            freeze,
            "load_corpus",
            return_value=(
                self.corpus,
                {
                    "format_problems": [],
                    "problems": [],
                    "shortfalls": ["T1: total below 400"],
                    "informational": [],
                },
            ),
        ):
            with self.assertRaisesRegex(ValueError, "unsupported shortfalls"):
                freeze._valid_corpus(self.corpus_dir)

    def test_t8_identical_content_problem_is_hard_failure(self):
        report = {
            "format_problems": [],
            "problems": ["t8-id: identical content occurs in both splits"],
            "shortfalls": [],
            "informational": [],
        }
        with patch.object(freeze, "load_corpus", return_value=(self.corpus, report)):
            with self.assertRaisesRegex(ValueError, "corpus validation failed"):
                freeze._valid_corpus(self.corpus_dir)

    def test_freeze_cli_refuses_exposed_t1_rows_without_content(self):
        exposed = {
            "id": "t1-test-001",
            "family": "T1",
            "split": "test",
            "term": "private-synthetic-term",
        }
        with patch.object(freeze, "_git_output", side_effect=("", "commit")):
            with patch.object(freeze, "_valid_corpus", return_value=([exposed], [])):
                with patch.object(freeze, "_loaded_candidates") as load_candidates:
                    with contextlib.redirect_stderr(io.StringIO()) as stderr:
                        with self.assertRaises(SystemExit):
                            freeze.main(self._args())
        self.assertIn(
            "freeze refused: corpus retains exposed v1 T1 TEST rows",
            stderr.getvalue(),
        )
        self.assertNotIn("private-synthetic-term", stderr.getvalue())
        load_candidates.assert_not_called()

    def test_corpus_validation_errors_precede_exposed_t1_guard(self):
        report = {
            "format_problems": [],
            "problems": ["synthetic validation problem"],
            "shortfalls": [],
            "informational": [],
        }
        exposed = {
            "id": "t1-test-001",
            "family": "T1",
            "split": "test",
            "term": "synthetic",
        }
        with patch.object(freeze, "load_corpus", return_value=([exposed], report)):
            with self.assertRaisesRegex(ValueError, "corpus validation failed"):
                freeze._valid_corpus(self.corpus_dir)

    def test_valid_corpus_allows_synthetic_t1_test_rows(self):
        report = {
            "format_problems": [],
            "problems": [],
            "shortfalls": [],
            "informational": [],
        }
        synthetic = {
            "id": "synthetic-t1",
            "family": "T1",
            "split": "test",
            "term": "synthetic",
        }
        with patch.object(freeze, "load_corpus", return_value=([synthetic], report)):
            rows, _ = freeze._valid_corpus(self.corpus_dir)
        self.assertEqual(rows, [synthetic])

    def test_freeze_main_refuses_t8_identical_content_problem(self):
        report = {
            "format_problems": [],
            "problems": ["T8: identical content occurs in both splits"],
            "shortfalls": [],
            "informational": [],
        }
        with patch.object(freeze, "_git_output", side_effect=("", "commit")):
            with patch.object(
                freeze, "load_corpus", return_value=(self.corpus, report)
            ):
                with contextlib.redirect_stderr(io.StringIO()) as stderr:
                    with self.assertRaises(SystemExit):
                        freeze.main(self._args())
        self.assertIn("ValueError", stderr.getvalue())
        self.assertNotIn("identical content", stderr.getvalue())

    def test_refuses_head_change_during_freeze(self):
        self._patch_success()
        with patch.object(
            freeze,
            "_git_output",
            side_effect=("", "a" * 40, "", "b" * 40),
        ):
            with contextlib.redirect_stderr(io.StringIO()) as stderr:
                with self.assertRaises(SystemExit):
                    freeze.main(self._args())
        self.assertIn("HEAD changed during freeze", stderr.getvalue())
        self.assertFalse(self.out.exists())
