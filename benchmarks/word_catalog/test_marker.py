"""Synthetic-only freeze marker verification tests."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import marker
import score
from model import Catalog


class MarkerTests(unittest.TestCase):
    def test_non_object_marker_is_refused(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "marker.json"
            path.write_text("[]", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "JSON object"):
                marker.verify_marker(path, [], {}, {})

    def test_python_and_unicode_version_mismatch_are_refused(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            candidate = root / "candidate"
            candidate.write_bytes(b"candidate")
            rows = []
            path = root / "marker.json"
            data = {
                "git_commit": "commit",
                "corpus_sha256": marker.corpus_sha256(rows),
                "corpus_files_sha256": marker.corpus_files_sha256(root),
                "harness_files": {"synthetic": "hash"},
                "candidate_files": {"candidate": marker.file_sha256(candidate)},
                "entry_counts": {"catalog": 1},
                "corpus_shortfalls": [],
                "corpus_findings": marker.corpus_findings(rows),
                "python_version": "Python different",
                "unicodedata_version": "different",
                "frozen_at": "synthetic",
            }
            path.write_text(json.dumps(data), encoding="utf-8")
            with patch.object(
                marker, "harness_hashes", return_value=data["harness_files"]
            ):
                mismatches = marker.verify_marker(
                    path, rows, {"candidate": candidate}, {"catalog": 1}
                )
            self.assertIn("python version", mismatches)
            self.assertIn("Unicode database version", mismatches)

    def test_direct_test_scorer_rejects_without_verified_claim(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "marker.json"
            path.write_text("{}", encoding="utf-8")
            with self.assertRaisesRegex(
                ValueError, "verified claimed execution context"
            ):
                score.score_catalog(Catalog("synthetic", "1", ()), [], "test")

    def test_corpus_file_hash_and_findings_mismatches_are_refused(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            corpus_dir = root / "corpus"
            corpus_dir.mkdir()
            corpus_file = corpus_dir / "probes.jsonl"
            corpus_file.write_text("synthetic\n", encoding="utf-8")
            candidate = root / "candidate"
            candidate.write_bytes(b"candidate")
            rows = []
            path = root / "marker.json"
            baseline = {
                "git_commit": "commit",
                "corpus_sha256": marker.corpus_sha256(rows),
                "corpus_files_sha256": marker.corpus_files_sha256(corpus_dir),
                "harness_files": {"synthetic": "hash"},
                "candidate_files": {"candidate": marker.file_sha256(candidate)},
                "entry_counts": {"catalog": 1},
                "corpus_shortfalls": [],
                "corpus_findings": marker.corpus_findings(rows),
                "python_version": f"Python {__import__('platform').python_version()}",
                "unicodedata_version": __import__("unicodedata").unidata_version,
                "frozen_at": "synthetic",
            }
            for key, expected in (
                ("corpus_files_sha256", "corpus files hash"),
                ("corpus_findings", "corpus findings"),
            ):
                with self.subTest(binding=key):
                    data = dict(baseline)
                    data[key] = "wrong" if key.endswith("sha256") else {}
                    path.write_text(json.dumps(data), encoding="utf-8")
                    with patch.object(
                        marker, "harness_hashes", return_value=data["harness_files"]
                    ):
                        mismatches = marker.verify_marker(
                            path,
                            rows,
                            {"candidate": candidate},
                            {"catalog": 1},
                            corpus_dir=corpus_dir,
                        )
                    self.assertIn(expected, mismatches)


if __name__ == "__main__":
    unittest.main()
