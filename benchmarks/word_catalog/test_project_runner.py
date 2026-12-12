"""Tiny controlled tests of aggregate scoring and one-use claims."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from project_catalog import load_project_catalog
from project_evaluate import DEFAULT_CATALOG, _claim, formal
from project_holdout import load_holdout
from project_score import evaluate


class ProjectRunnerTests(unittest.TestCase):
    def test_aggregate_scoring_is_not_admission(self):
        catalog = load_project_catalog(DEFAULT_CATALOG)
        rows = [
            {
                "id": "a", "family": "T1", "text": "fuck", "span": None,
                "expected": "match", "tier": "severe", "category": "profanity-strong",
                "expected_presets": ["light", "moderate", "strict"],
            },
            {
                "id": "b", "family": "T3", "text": "classroom", "subtype": "scunthorpe",
                "expected": "no-match", "source_kind": "synthetic",
            },
        ]
        result = evaluate(catalog, rows)
        self.assertEqual(result["G2"]["overall"]["severe"]["hits"], 1)
        self.assertEqual(result["G3"]["synthetic"]["substring_traps"]["status"], "pass")
        self.assertEqual(result["G3"]["public-domain"]["words"]["status"], "insufficient")
        self.assertFalse(result["qualified_for_recommendation"])

    def test_claim_is_atomic_and_content_bound(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "claims.db"
            rows = [{"id": "one", "text": "synthetic nonce A"}]
            _claim(rows, "run1", path)
            with self.assertRaisesRegex(ValueError, "consumed"):
                _claim([{"id": "two", "text": "  SYNTHETIC nonce a "},
                        {"id": "three", "text": "synthetic nonce B"}], "run2", path)
            _claim([{"id": "three", "text": "synthetic nonce B"}], "run3", path)

    def test_manifest_requires_role_separation(self):
        manifest = {
            "dataset_id": "synthetic", "version": "1", "authors": ["same"],
            "catalog_authors": ["same"], "label_reviewers": ["reviewer"],
            "authors_had_catalog_or_dev_access": False, "independence_evidence": "fixture",
            "label_review_evidence": "fixture", "sources": {},
        }
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)
            (path / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
            (path / "cases.json").write_text("[{}]", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "roles"):
                load_holdout(path)

    def test_formal_rejects_identity_mismatch_before_scoring(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            marker = root / "freeze.json"
            marker.write_text(json.dumps({"schema": 1, "bindings": {"x": "old"}}), encoding="utf-8")
            with patch("project_evaluate._bindings", return_value={"x": "new"}):
                with patch("project_evaluate.evaluate") as score:
                    with self.assertRaisesRegex(ValueError, "identity mismatch"):
                        formal(DEFAULT_CATALOG, root, marker, root / "out.json")
                    score.assert_not_called()
