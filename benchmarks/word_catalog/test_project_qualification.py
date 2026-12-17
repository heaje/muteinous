"""Focused numerical and historical-evidence safeguards; no formal TEST."""

import hashlib
import json
import tempfile
import unittest
from types import SimpleNamespace
from pathlib import Path
from unittest.mock import patch

from project_catalog import load_project_catalog
from project_evaluate import DEFAULT_CATALOG
from project_development_gaps import research_inventory, routing_gap
from project_provenance import NOTICE, PROVENANCE, inventory

from qualification_metrics import (
    Counts, contextual_gates, false_positive_gates, recall_gates, severity_gates, variant_gate
)
from regression import (PUBLIC_DOMAIN_DEVELOPMENT, historical_rows, load_public_domain_development,
                        load_regression, load_synthetic_development, reject_historical_test)


class QualificationGateTests(unittest.TestCase):
    def test_provenance_inventory_requires_source_coverage(self):
        catalog = load_project_catalog(DEFAULT_CATALOG)
        report = inventory(catalog)
        self.assertTrue(report["rights_review_required"])
        self.assertIn("hushpatch-ordinary-vocabulary", report["unresolved_source_keys"])
        self.assertNotIn("hushpatch-ordinary-vocabulary", report["active_unresolved_source_keys"])
        raw = json.loads(PROVENANCE.read_bytes())
        raw["sources"].pop("hushpatch-ordinary-vocabulary")
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "provenance.json"
            path.write_text(json.dumps(raw), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "source absent"):
                inventory(catalog, path)

    def test_reviewed_variants_must_be_active_and_cite_their_source(self):
        def profile(source):
            return {"scope": "core", "presets": ["strict"], "tier": "mild", "category": "profanity",
                    "contextual": False, "exclusions": [], "source": source}

        def record(reviewed):
            return {"kind": "individual-lexical-reference", "references": ["https://example.invalid/x"],
                    "rights_status": "reference-only-no-import", "notes": "fixture note",
                    "reviewed_variant_ids": reviewed}

        catalog_raw = {
            "catalog_id": "fixture", "version": "1", "retired_entry_ids": [],
            "retired_variant_ids": [], "entry_aliases": {}, "variant_aliases": {},
            "entries": [{"id": "e1", "variants": [
                {"id": "v001", "text": "blorf", "strategy": "whole", "target_token": None,
                 "profiles": [profile("lexical-review-fixture")]},
                {"id": "v002", "text": "blorfs", "strategy": "whole", "target_token": None,
                 "profiles": [profile("other-fixture")]},
            ]}],
        }
        base = {
            "schema": 1, "catalog_id": "fixture", "source_policy": "fixture",
            "sources": {
                "hushpatch-ordinary-vocabulary": {
                    "kind": "authorized-predecessor-overlap", "references": ["https://example.invalid/h"],
                    "rights_status": "upstream-provenance-unresolved", "notes": "fixture note"},
                "other-fixture": record(["e1/v002"]),
                "lexical-review-fixture": record(["e1/v001"]),
            },
        }
        cases = (
            ("e1/v001", None),
            ("e1/v003", "not active"),
            ("e1/v002", "does not cite"),
        )
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "fixture.json"
            catalog_path = Path(tmp) / "catalog.json"
            catalog_path.write_text(json.dumps(catalog_raw), encoding="utf-8")
            catalog = load_project_catalog(catalog_path)
            for reviewed, expected in cases:
                with self.subTest(reviewed=reviewed):
                    raw = json.loads(json.dumps(base))
                    raw["sources"]["lexical-review-fixture"]["reviewed_variant_ids"] = [reviewed]
                    path.write_text(json.dumps(raw), encoding="utf-8")
                    if expected is None:
                        self.assertIn("lexical-review-fixture", inventory(catalog, path)["source_counts"])
                    else:
                        with self.assertRaisesRegex(ValueError, expected):
                            inventory(catalog, path)
            raw = json.loads(json.dumps(base))
            raw["sources"]["lexical-review-fixture"]["reviewed_variant_ids"] = ["e1/v001"]
            raw["sources"]["orphan-fixture"] = record([])
            raw["sources"]["orphan-fixture"]["references"] = ["https://example.invalid/orphan"]
            path.write_text(json.dumps(raw), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "unused provenance source: orphan-fixture"):
                inventory(catalog, path)

    def test_notices_credit_upstream_projects_and_include_license_copies(self):
        notices = NOTICE.with_name("NOTICES.md")
        self.assertTrue(notices.is_file())
        text = notices.read_text(encoding="utf-8")
        expected_blobs = {
            "monkeyplug-BSD-3-Clause.txt": "f1bd87dbc90489ddff7f70a62b05b23f3b4062c3",
            "areebbeigh-BSD-notice.txt": "36f0109db9817688ebfddb5bfd95b31a614fb6a1",
            "montag-Apache-2.0.txt": "261eeb9e9f8b2b4b0d119366dda99c6fd7d35c64",
        }
        for project in ("monkeyplug", "cleanvid", "montag"):
            self.assertIn(project, text)
        for filename, expected_blob in expected_blobs.items():
            with self.subTest(filename=filename):
                notice = notices.with_name(filename)
                self.assertTrue(notice.is_file())
                self.assertIn(filename, text)
                content = notice.read_bytes()
                self.assertNotIn(b"\r", content)
                actual_blob = hashlib.sha1(
                    b"blob " + str(len(content)).encode("ascii") + b"\0" + content
                ).hexdigest()
                self.assertEqual(actual_blob, expected_blob)

    def test_no_active_profile_cites_original_lexical_judgment(self):
        report = inventory(load_project_catalog(DEFAULT_CATALOG))
        self.assertNotIn("original-lexical-judgment", report["source_counts"])

    def test_active_profile_sources_are_reference_only_with_references(self):
        catalog = load_project_catalog(DEFAULT_CATALOG)
        sources = json.loads(PROVENANCE.read_bytes())["sources"]
        for entry in catalog.entries:
            for variant in entry.variants:
                for profile in variant.profiles:
                    with self.subTest(variant=f"{entry.id}/{variant.id}", source=profile.source):
                        record = sources[profile.source]
                        self.assertEqual(record["rights_status"], "reference-only-no-import")
                        self.assertTrue(record["references"])

    def test_wilson_boundary(self):
        self.assertEqual(variant_gate(Counts(72, 72))["status"], "fail")
        self.assertEqual(variant_gate(Counts(73, 73))["status"], "pass")
        self.assertEqual(variant_gate(Counts(39, 39))["status"], "insufficient")

    def test_all_regional_and_severity_cells_reported(self):
        report = recall_gates({"severe": Counts(73, 73)}, {"us": Counts(40, 40)})
        self.assertEqual(report["overall"]["severe"]["status"], "pass")
        self.assertEqual(report["overall"]["moderate"]["status"], "insufficient")
        self.assertEqual(report["regional"]["us"]["status"], "pass")
        self.assertEqual(report["regional"]["ca"]["status"], "insufficient")

    def test_contextual_recall_lower_bound_precision_point(self):
        report = contextual_gates(45, 15, 5)
        self.assertEqual(report["recall"]["status"], "fail")
        self.assertEqual(report["precision"]["status"], "pass")

    def test_retained_false_positive_and_severity_thresholds(self):
        report = false_positive_gates(Counts(1, 100), 1, 1000, Counts(0, 1))
        self.assertTrue(all(cell["status"] == "pass" for cell in report.values()))
        report = false_positive_gates(Counts(1, 40), 2, 1000, Counts(1, 1))
        self.assertTrue(all(cell["status"] == "fail" for cell in report.values()))
        self.assertEqual(severity_gates(70, 95, 100)["exact"]["status"], "pass")
        self.assertEqual(severity_gates(70, 94, 100)["within_one"]["status"], "fail")

    def test_new_author_exposed_controls_are_not_holdout(self):
        controls = load_synthetic_development()
        self.assertGreater(len(controls), 0)
        with self.assertRaisesRegex(ValueError, "historical"):
            reject_historical_test([dict(controls[0], id="renamed", split="test")])

    def test_old_corpus_never_becomes_test(self):
        original = historical_rows()
        converted = load_regression()
        self.assertEqual(len(original), len(converted))
        self.assertTrue(all(row["split"] == "regression" for row in converted))
        heavenly = [row for row in converted if row.get("term") == "heavenly"]
        self.assertEqual(len(heavenly), 1)
        self.assertEqual(heavenly[0]["expected"], "no-match")
        self.assertEqual(heavenly[0]["historical_expected"], "match")
        self.assertEqual(next(r for r in converted if r.get("term") == "gosh")["expected"], "no-match")
        self.assertEqual(next(r for r in converted if r["id"] == "t5-test-002")["review_disposition"], "benign-correction")
        self.assertEqual(next(r for r in converted if r["id"] == "t2-test-081")["expected"], "no-match")
        with self.assertRaisesRegex(ValueError, "historical"):
            reject_historical_test([dict(original[-1], id="new-identity", split="test")])
        with self.assertRaisesRegex(ValueError, "historical"):
            reject_historical_test([converted[0]])
        self.assertEqual(next(r for r in converted if r["id"] == "t4-dev-014")["expected"], "no-match")
        self.assertEqual(next(r for r in converted if r["id"] == "t2-test-026")["expected"], "no-match")
        for case in ("t1-test-098", "t1-test-134", "t1-test-172", "t1-test-210",
                     "t1-dev-104", "t1-test-315", "t1-test-316", "t2-test-014",
                     "t2-test-016", "t2-test-173", "t2-test-174", "t2-test-284",
                     "t4-test-029", "t4-test-071"):
            row = next(r for r in converted if r["id"] == case)
            self.assertEqual(row["expected"], "no-match")
            self.assertIn("historical_expected", row)
            self.assertIn("historical_notes", row)
            self.assertEqual(row["split"], "regression")
        reject_historical_test([{"id": "fresh", "text": "a synthetic unmatched nonce probe 8317"}])

    def test_a1_regional_ordinary_insults_remain_exposed(self):
        originals = {r["id"]: r for r in historical_rows()}
        reviewed = {r["id"]: r for r in load_regression()}
        for case in ("t8-test-011", "t8-test-014", "t8-test-019", "t8-dev-007",
                     "t1-test-243", "t2-test-110"):
            self.assertEqual(originals[case]["expected"], "match")
            self.assertEqual(reviewed[case]["expected"], "no-match")
            self.assertEqual(reviewed[case]["historical_notes"], originals[case]["notes"])
            self.assertEqual(reviewed[case]["split"], "regression")
        self.assertEqual(reviewed["t8-test-010"]["expected"], "match")
        with self.assertRaisesRegex(ValueError, "historical"):
            reject_historical_test([dict(reviewed["t8-test-011"], id="renamed", split="test")])

    def test_public_domain_development_never_becomes_test(self):
        rows = load_public_domain_development()
        self.assertTrue(all(row["source_kind"] == "public-domain" for row in rows))
        self.assertTrue(any(row["subtype"] == "scunthorpe" for row in rows))
        with self.assertRaisesRegex(ValueError, "historical"):
            reject_historical_test([dict(rows[0], id="renamed", split="test", evidence_kind="new")])

    def test_exposed_paragraph_sentence_cannot_become_holdout(self):
        paragraph = {
            "id": "dev-paragraph", "subtype": "benign-paragraph",
            "text": "A quiet garden was behind the house. The windows overlooked the lane.",
        }
        sentence = {
            "id": "new-sentence", "family": "T3", "subtype": "benign-sentence",
            "text": "  THE windows overlooked the lane.  ", "split": "test",
            "source_kind": "public-domain",
        }
        with (
            patch("regression.load_public_domain_development", return_value=[paragraph]),
            patch("regression.historical_rows", return_value=[]),
            patch("regression.load_synthetic_development", return_value=[]),
        ):
            with self.assertRaisesRegex(ValueError, "historical"):
                reject_historical_test([sentence])
            reject_historical_test([dict(sentence, text="The windows overlooked a different garden.")])
            # Common isolated words are not subjected to the paragraph-substring rule.
            reject_historical_test([dict(sentence, subtype="name", text="garden")])

    def test_public_domain_sentences_bind_exact_exposed_parent(self):
        rows = load_public_domain_development()
        sentences = [row for row in rows if row["subtype"] == "benign-sentence"]
        self.assertGreaterEqual(len(sentences), 100)
        self.assertGreaterEqual(sum(len(row["text"].split()) for row in sentences), 2000)
        parents = {row["id"]: row for row in rows if row["subtype"] == "benign-paragraph"}
        for sentence in sentences:
            start, end = sentence["parent_span"]
            self.assertEqual(parents[sentence["parent_id"]]["text"][start:end], sentence["text"])
        raw = json.loads(PUBLIC_DOMAIN_DEVELOPMENT.read_bytes())
        next(row for row in raw["rows"] if row["subtype"] == "benign-sentence")["parent_span"] = [0, 1]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "public-domain.json"
            path.write_text(json.dumps(raw), encoding="utf-8")
            with patch("regression.PUBLIC_DOMAIN_DEVELOPMENT", path):
                with self.assertRaisesRegex(ValueError, "parent span"):
                    load_public_domain_development()

    def test_routing_corrections_preserve_original_labels_and_remain_exposed(self):
        originals = {r["id"]: r for r in historical_rows()}
        reviewed = [r for r in load_regression() if r.get("review_disposition") == "routing-correction"]
        self.assertEqual(len(reviewed), 13)
        for row in reviewed:
            old = originals[row["id"]]
            self.assertEqual(row["historical_expected"], old["expected"])
            self.assertEqual(row["historical_contextual"], old.get("contextual"))
            self.assertEqual(row["historical_notes"], old.get("notes"))
            self.assertNotEqual(row["expected"], old["expected"])
            self.assertEqual(row["contextual"], row["expected"] == "contextual")
            self.assertEqual(row["split"], "regression")
            self.assertTrue(row["notes"])
        with self.assertRaisesRegex(ValueError, "historical"):
            reject_historical_test([dict(reviewed[0], id="changed-id", split="test")])

    def test_development_routing_audit_does_not_hide_missing_unconditional(self):
        unconditional = SimpleNamespace(contextual=False)
        contextual = SimpleNamespace(contextual=True)
        self.assertEqual(routing_gap([], "unconditional"), "unconditional-coverage")
        self.assertEqual(routing_gap([], "contextual"), "context-routing")
        self.assertEqual(routing_gap([contextual], "unconditional"), "context-routing")
        self.assertEqual(routing_gap([unconditional], "contextual"), "context-routing")
        self.assertIsNone(routing_gap([unconditional], "unconditional"))
        self.assertIsNone(routing_gap([contextual], "contextual"))

    def test_research_inventory_distinguishes_families_forms_and_scopes(self):
        catalog = load_project_catalog(DEFAULT_CATALOG)
        matrix = research_inventory(catalog)["scope_category_tier"]
        self.assertEqual(set(matrix), {"core", "us", "ca", "uk-ie", "au-nz", "za"})
        self.assertEqual(len(matrix["ca"]), 20)
        # Reconcile declared profiles against the source catalog; do not
        # equate the sum of per-cell identities with unique global identities.
        expected = sum(len(v.profiles) for e in catalog.entries for v in e.variants)
        self.assertEqual(sum(cell["profiles"] for cells in matrix.values()
                             for cell in cells.values()), expected)
        self.assertTrue(all(cell["identities"] <= cell["forms"] <= cell["profiles"]
                            for cells in matrix.values() for cell in cells.values()))
        self.assertIn("lexical-review-newfie", matrix["ca"]["slur:moderate"]["source_keys"])
