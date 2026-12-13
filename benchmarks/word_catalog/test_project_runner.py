"""Tiny controlled tests of aggregate scoring and one-use claims."""

import ast
import hashlib
import json
import shutil
import sqlite3
import tempfile
import unittest
import unicodedata
from pathlib import Path
from unittest.mock import patch

import project_evaluate
from project_catalog import REGIONS, load_project_catalog
from project_evaluate import DEFAULT_CATALOG, _claim, _sha, formal, freeze
from project_holdout import load_holdout, _lexical_form, _validate_scope_presets, _validate_phrase_targets
from project_score import T1_CATEGORIES, _authorize_claimed_execution, evaluate

# Nonce-only holdout shaped to satisfy every preflight minimum. It tests the
# loader's acceptance path; it is not qualification evidence.
REGION_ORDER = tuple(sorted(REGIONS))
TIER_ORDER = ("mild", "moderate", "strong", "severe")
SYNTHETIC_SOURCES = {
    "syn": {"kind": "synthetic"},
    "pub": {"kind": "public-domain", "rights_evidence": "synthetic fixture",
            "edition": "synthetic fixture", "reference": "synthetic fixture"},
}


def _scope_presets(region):
    return {scope: ["strict"] if scope == region else [] for scope in (*REGION_ORDER, "core")}


def _synthetic_manifest():
    return {
        "dataset_id": "synthetic-shape-fixture", "version": "1",
        "authors": ["author-fixture"], "catalog_authors": ["catalog-fixture"],
        "label_reviewers": ["reviewer-fixture"], "evaluators": ["evaluator-fixture"],
        "authors_had_catalog_or_dev_access": False,
        "independence_evidence": "synthetic fixture", "label_review_evidence": "synthetic fixture",
        "sources": SYNTHETIC_SOURCES,
    }


def _synthetic_rows():
    rows = []
    # Category counts must be at least 40 each, deity and slurs at least 73,
    # and every tier at least 73 (mild 40); the 4-way tier cycle balances them.
    categories = ["deity"] * 84 + [c for c in T1_CATEGORIES if c != "deity" for _ in range(44)]
    t1_ids = []
    for i, category in enumerate(categories):
        region = REGION_ORDER[i % len(REGION_ORDER)]
        t1_ids.append(f"t1-{i:03d}")
        rows.append({
            "id": t1_ids[-1], "split": "test", "family": "T1", "text": f"zorbnonce{i:03d}",
            "span": None, "underdetermined": False, "expected": "match",
            "tier": TIER_ORDER[i % len(TIER_ORDER)], "category": category,
            "expected_presets": ["strict"], "objectionable_in_regions": [region],
            "distinctive_regions": [region], "regional_evidence": "synthetic fixture",
            "region_labels_complete": True, "core_applicable": False,
            "expected_presets_by_scope": _scope_presets(region),
        })
    for i in range(80):
        region = REGION_ORDER[i % len(REGION_ORDER)]
        rows.append({
            "id": f"t2-{i:03d}", "split": "test", "family": "T2", "text": f"zorbvariant{i:03d}",
            "span": None, "underdetermined": False, "expected": "match", "base_id": t1_ids[i],
            "objectionable_in_regions": [region], "distinctive_regions": [],
            "region_labels_complete": True, "core_applicable": False,
            "expected_presets_by_scope": _scope_presets(region),
        })
    rows.append({
        "id": "t2-benign", "split": "test", "family": "T2", "text": "zorbbenign",
        "span": None, "underdetermined": False, "expected": "no-match", "base_id": t1_ids[0],
        "objectionable_in_regions": [], "distinctive_regions": [], "region_labels_complete": True,
        "core_applicable": False, "expected_presets_by_scope": _scope_presets(None),
    })
    for i, region in enumerate(REGION_ORDER):
        rows.append({
            "id": f"t8-{i}", "split": "test", "family": "T8", "text": f"zorbregional{i}",
            "span": None, "underdetermined": False, "expected": "match",
            "tier": "strong", "category": "profanity-strong",
            "objectionable_in_regions": [region], "distinctive_regions": [region],
            "regional_evidence": "synthetic fixture", "region_labels_complete": True,
            "core_applicable": False, "expected_presets_by_scope": _scope_presets(region),
        })
    for label in ("contextual", "unconditional"):
        for i in range(40):
            rows.append({
                "id": f"t4-{label}-{i:02d}", "split": "test", "family": "T4",
                "text": f"zorbcontext{label}{i:02d}", "span": None,
                "underdetermined": True, "expected": label,
            })
    rows.append({
        "id": "t5-word", "split": "test", "family": "T5", "text": "zorb quux", "span": None,
        "underdetermined": False,
        "expected": {"target": "word", "target_span": [0, 4], "additional_targets": []},
    })
    rows.append({
        "id": "t5-phrase", "split": "test", "family": "T5", "text": "zorb quux flen", "span": None,
        "underdetermined": False,
        "expected": {"target": "phrase", "target_span": [0, 14], "additional_targets": [
            {"target": "word", "target_span": [0, 4]}, {"target": "word", "target_span": [5, 9]},
        ]},
    })
    for source_id, kind in (("syn", "synthetic"), ("pub", "public-domain")):
        subtypes = ("scunthorpe", "name", "compound")
        for i in range(40):
            rows.append({
                "id": f"t3-{source_id}-word-{i:03d}", "split": "test", "family": "T3",
                "text": f"zorb{source_id}word{i:03d}", "span": None, "underdetermined": False,
                "expected": "no-match", "subtype": subtypes[i % 3], "source_id": source_id,
                "source_kind": kind, "benign_reviewed": True,
            })
        for i in range(100):
            rows.append({
                "id": f"t3-{source_id}-sentence-{i:03d}", "split": "test", "family": "T3",
                "text": " ".join(f"zorb{source_id}{i:03d}w{j:02d}" for j in range(25)),
                "span": None, "underdetermined": False, "expected": "no-match",
                "subtype": "benign-sentence", "source_id": source_id, "source_kind": kind,
                "benign_reviewed": True,
            })
    return rows


class ProjectRunnerTests(unittest.TestCase):
    def test_synthetic_minimal_holdout_is_accepted_without_shortfalls(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)
            (path / "manifest.json").write_text(json.dumps(_synthetic_manifest()), encoding="utf-8")
            (path / "cases.json").write_text(json.dumps(_synthetic_rows()), encoding="utf-8")
            manifest, rows, shortfalls = load_holdout(path)
        self.assertEqual(shortfalls, [])
        self.assertEqual(manifest["dataset_id"], "synthetic-shape-fixture")
        self.assertEqual(len(rows), len(_synthetic_rows()))

    def test_evaluator_imports_are_bound(self):
        root = Path(__file__).resolve().parent
        pending, imported = ["project_evaluate"], set()
        while pending:
            name = pending.pop()
            filename = f"{name}.py"
            if filename in imported or not (root / filename).is_file():
                continue
            imported.add(filename)
            tree = ast.parse((root / filename).read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    pending.extend(alias.name for alias in node.names)
                elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                    pending.append(node.module)
        imported.discard("project_evaluate.py")
        self.assertTrue(imported <= set(project_evaluate.BINDINGS), imported - set(project_evaluate.BINDINGS))

    def test_bindings_bind_rights_records_and_upstream_harness(self):
        def fake_git(*args):
            return "" if args[0] == "status" else "a" * 40

        def digest(bindings):
            return hashlib.sha256(json.dumps(bindings, sort_keys=True).encode("utf-8")).hexdigest()

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            dataset = root / "dataset"
            dataset.mkdir()
            (dataset / "manifest.json").write_text("{}", encoding="utf-8")
            (dataset / "cases.json").write_text("[]", encoding="utf-8")
            harness = root / "harness"
            harness.mkdir()
            for name in project_evaluate.BINDINGS:
                shutil.copy2(project_evaluate.HARNESS_DIR / name, harness / name)
            upstream = root / "upstream_overlap_review.json"
            notices = root / "NOTICES.md"
            shutil.copy2(project_evaluate.UPSTREAM_SNAPSHOT, upstream)
            shutil.copy2(project_evaluate.NOTICES_RECORD, notices)
            with patch.object(project_evaluate, "_git", side_effect=fake_git), \
                    patch.object(project_evaluate, "HARNESS_DIR", harness), \
                    patch.object(project_evaluate, "UPSTREAM_SNAPSHOT", upstream), \
                    patch.object(project_evaluate, "NOTICES_RECORD", notices):
                base = project_evaluate._bindings(DEFAULT_CATALOG, dataset)
                self.assertIn("upstream_overlap_review", base)
                self.assertIn("notices_record", base)
                self.assertIn("project_upstream_audit.py", base["harness"])
                base_digest = digest(base)
                mutations = (
                    ("upstream_overlap_review", upstream, lambda b: b["upstream_overlap_review"]),
                    ("notices_record", notices, lambda b: b["notices_record"]),
                    ("project_upstream_audit.py", harness / "project_upstream_audit.py",
                     lambda b: b["harness"]["project_upstream_audit.py"]),
                )
                for label, path, value in mutations:
                    original = path.read_bytes()
                    path.write_bytes(original + b"\n")
                    try:
                        changed = project_evaluate._bindings(DEFAULT_CATALOG, dataset)
                    finally:
                        path.write_bytes(original)
                    with self.subTest(binding=label):
                        self.assertNotEqual(value(changed), value(base))
                        self.assertNotEqual(digest(changed), base_digest)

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

    def test_development_paragraphs_are_not_qualified_sentences_or_words(self):
        catalog = load_project_catalog(DEFAULT_CATALOG)
        rows = [{
            "id": "paragraph", "family": "T3", "text": "A garden path. A quiet house.",
            "expected": "no-match", "source_kind": "public-domain", "subtype": "benign-paragraph",
        }]
        report = evaluate(catalog, rows)["G3"]["public-domain"]
        self.assertEqual(report["sentence_rows"], 0)
        self.assertEqual(report["words"]["n"], 0)
        self.assertEqual(report["sentences"]["status"], "insufficient")
        self.assertEqual(report["development_paragraphs"], {
            "rows": 1, "hits": 0, "tokens": 6, "rate_per_1000": 0.0,
        })

    def test_region_reports_include_benign_negatives_and_small_cells(self):
        catalog = load_project_catalog(DEFAULT_CATALOG)
        rows = [
            {
                "id": "a", "family": "T8", "text": "bollocks", "expected": "match",
                "tier": "moderate", "category": "profanity-mild",
                "region_labels_complete": True, "objectionable_in_regions": ["uk-ie"],
                "distinctive_regions": ["uk-ie"], "core_applicable": False,
            },
            {
                "id": "b", "family": "T8", "text": "ordinary garden", "expected": "no-match",
                "region_labels_complete": True, "objectionable_in_regions": [],
                "distinctive_regions": [], "core_applicable": False,
            },
        ]
        result = evaluate(catalog, rows)
        self.assertEqual(result["activation"]["uk-ie"]["n"], 2)
        self.assertEqual(result["activation"]["uk-ie"]["correct"], 2)
        self.assertEqual(result["core_activation"], {"correct": 2, "n": 2})
        cell = result["regional_category_tier_cells"]["uk-ie"]["profanity-mild:moderate"]
        self.assertEqual((cell["hits"], cell["n"], cell["rate"]), (1, 1, None))

    def test_scope_preset_reports_distinguish_core_regional_and_variant_cases(self):
        catalog = load_project_catalog(DEFAULT_CATALOG)
        membership = {scope: [] for scope in ("core", "us", "ca", "uk-ie", "au-nz", "za")}
        membership["uk-ie"] = ["moderate", "strict"]
        row = {
            "id": "regional-variant", "family": "T2", "text": "bollocks",
            "expected": "match", "region_labels_complete": True,
            "objectionable_in_regions": ["uk-ie"], "distinctive_regions": ["uk-ie"],
            "core_applicable": False, "expected_presets_by_scope": membership,
        }
        result = evaluate(catalog, [row])
        self.assertEqual(result["scope_presets"]["uk-ie"]["strict"], {"correct": 1, "n": 1})
        self.assertEqual(result["scope_presets"]["uk-ie"]["light"], {"correct": 1, "n": 1})
        self.assertEqual(result["scope_presets"]["core"]["strict"], {"correct": 1, "n": 1})
        self.assertEqual(result["scope_variants"]["uk-ie"]["hits"], 1)
        self.assertEqual(result["scope_variants"]["core"]["n"], 0)
        _validate_scope_presets(row, {"uk-ie"})
        with self.assertRaisesRegex(ValueError, "applicability mismatch"):
            _validate_scope_presets(row, {"ca"})

    def test_normalized_lexical_form_not_sentence_identity(self):
        self.assertEqual(_lexical_form({"text": "a Café", "span": [2, 6]}),
                         _lexical_form({"text": "CAFE\u0301 is open", "span": [0, 5]}))

    def test_holdout_rejects_repeated_distinctive_form_in_new_carrier(self):
        manifest = {
            "dataset_id": "unit-fixture-only", "version": "1",
            "authors": ["fixture-author"], "catalog_authors": ["fixture-catalog"],
            "label_reviewers": ["fixture-reviewer"], "evaluators": ["fixture-evaluator"],
            "authors_had_catalog_or_dev_access": False,
            "independence_evidence": "unit fixture, not evidence",
            "label_review_evidence": "unit fixture, not evidence", "sources": {},
        }
        memberships = {scope: [] for scope in ("core", "us", "ca", "uk-ie", "au-nz", "za")}
        memberships["ca"] = ["strict"]
        base = {
            "id": "nonce-a", "family": "T8", "split": "test",
            "text": "nonceprobe492 sample", "span": [0, 13],
            "expected": "match", "tier": "mild", "category": "profanity-mild",
            "underdetermined": False, "region_labels_complete": True,
            "objectionable_in_regions": ["ca"], "distinctive_regions": ["ca"],
            "core_applicable": False, "regional_evidence": "unit fixture",
            "expected_presets_by_scope": memberships,
        }
        other = dict(base, id="nonce-b", text="another nonceprobe492", span=[8, 21])
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)
            (path / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
            (path / "cases.json").write_text(json.dumps([base]), encoding="utf-8")
            _, _, shortfalls = load_holdout(path)
            self.assertIn("regional ca: 1/40", shortfalls)
            self.assertIn("regional ca cross-region negative absent", shortfalls)
            self.assertIn("T5 word target absent", shortfalls)
            self.assertIn("T5 phrase target absent", shortfalls)
            self.assertIn("T5 multiple distinct targets absent", shortfalls)
            self.assertIn("T2 benign controls absent", shortfalls)
            (path / "cases.json").write_text(json.dumps([base, other]), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "duplicate distinctive"):
                load_holdout(path)

    def test_scope_union_cannot_remove_core_membership(self):
        membership = {scope: ["strict"] for scope in ("core", "us", "ca", "uk-ie", "au-nz", "za")}
        row = {"family": "T1", "core_applicable": True, "expected_presets": ["strict"],
               "expected_presets_by_scope": membership}
        regions = {"us", "ca", "uk-ie", "au-nz", "za"}
        _validate_scope_presets(row, regions)
        membership["core"] = ["light", "strict"]
        for region in regions:
            membership[region] = ["light", "strict"]
        row["expected_presets"] = ["light", "strict"]
        membership["ca"] = ["strict"]
        with self.assertRaisesRegex(ValueError, "removes core"):
            _validate_scope_presets(row, regions)

    def test_partial_negative_span_is_not_a_correct_rejection(self):
        catalog = load_project_catalog(DEFAULT_CATALOG)
        rows = [{
            "id": "partial", "family": "T1", "text": "damn warm", "span": [0, 9],
            "expected": "no-match", "expected_presets": [],
            "region_labels_complete": True, "objectionable_in_regions": [],
            "distinctive_regions": [], "core_applicable": False,
        }]
        result = evaluate(catalog, rows)
        self.assertEqual(result["decoys"]["hits"], 1)
        self.assertEqual(result["core_activation"]["correct"], 0)
        self.assertEqual(result["activation"]["us"]["correct"], 0)
        self.assertEqual(result["presets"]["strict"]["correct"], 0)

    def test_phrase_word_target_independent_of_full_evidence_span(self):
        catalog = load_project_catalog(DEFAULT_CATALOG)
        rows = [{
            "id": "phrase", "family": "T5", "text": "damn warm",
            "span": [0, 9], "expected": {"target": "word", "target_span": [0, 4]},
        }]
        result = evaluate(catalog, rows)
        self.assertEqual(result["phrase_targets"]["correct"], 1)
        self.assertEqual(result["phrase_targets"]["evidence_covered"], 0)
        self.assertEqual(result["phrase_targets"]["by_target"]["word"]["n"], 1)

    def test_complete_phrase_target_sets_report_missing_and_extra_targets(self):
        catalog = load_project_catalog(DEFAULT_CATALOG)
        base = {
            "id": "both", "family": "T5", "text": "what the fuck, motherfucker, now",
            "span": [0, 27], "expected": {"target": "word", "target_span": [9, 13],
                "additional_targets": [{"target": "word", "target_span": [15, 27]}]},
        }
        extra = dict(base, id="extra", expected=dict(base["expected"], additional_targets=[]))
        missing = dict(base, id="missing", expected=dict(base["expected"],
            additional_targets=[{"target": "word", "target_span": [15, 27]},
                                {"target": "word", "target_span": [0, 4]}]))
        legacy = dict(base, id="legacy", expected={"target": "word", "target_span": [9, 13]})
        for row in (base, extra, missing):
            _validate_phrase_targets(row)
        report = evaluate(catalog, [base, extra, missing, legacy])["phrase_targets"]
        self.assertEqual(report["correct"], 4)  # historical primary-target metric
        self.assertEqual(report["complete_sets"], {
            "n": 3, "exact": 1, "missing": 1, "unexpected": 1,
            "unexpected_contextual": 0, "multi_target_rows": 2,
        })
        # The extra contextual target is not a final censor/keep decision.
        ambiguous = {"id": "ambiguous", "family": "T5", "text": "bloody hell",
                     "expected": {"target": "word", "target_span": [0, 6],
                                  "additional_targets": []}}
        report = evaluate(catalog, [ambiguous])["phrase_targets"]["complete_sets"]
        self.assertEqual(report["unexpected_contextual"], 1)
        for targets, message in (
            ([{"target": "word", "target_span": [9, 13]}], "duplicate phrase"),
            ([{"target": "word", "target_span": [29, 32]}], "outside evidence"),
        ):
            with self.assertRaisesRegex(ValueError, message):
                _validate_phrase_targets(dict(base, expected=dict(base["expected"],
                    additional_targets=targets)))
        with self.assertRaisesRegex(ValueError, "complete target-set annotation"):
            _validate_phrase_targets(legacy)

    def test_test_rows_cannot_be_scored_directly(self):
        catalog = load_project_catalog(DEFAULT_CATALOG)
        rows = [{"id": "test-a", "split": "test", "family": "T1",
                 "text": "fuck", "expected": "match", "tier": "severe",
                 "category": "profanity-strong", "expected_presets": ["strict"]}]
        with self.assertRaisesRegex(ValueError, "verified frozen"):
            evaluate(catalog, rows)
        execution = _authorize_claimed_execution(catalog, rows, "fixture-marker")
        self.assertEqual(evaluate(catalog, rows, execution=execution)["rows"], 1)
        with self.assertRaisesRegex(ValueError, "verified frozen"):
            evaluate(catalog, [dict(rows[0], text="changed")], execution=execution)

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
            "evaluators": ["evaluator"],
            "authors_had_catalog_or_dev_access": False, "independence_evidence": "fixture",
            "label_review_evidence": "fixture", "sources": {},
        }
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)
            (path / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
            (path / "cases.json").write_text("[{}]", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "roles"):
                load_holdout(path)

    def test_role_separation_normalizes_identity_formatting(self):
        manifest = {
            "dataset_id": "synthetic", "version": "1",
            "authors": ["  Alice   Smith "],
            "catalog_authors": ["alice smith"],
            "label_reviewers": [unicodedata.normalize("NFC", "Zoë")],
            "evaluators": [unicodedata.normalize("NFD", "Zoë")],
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

    def test_candidate_routing_diagnostics_keep_observation_units_separate(self):
        catalog = load_project_catalog(DEFAULT_CATALOG)
        rows = [
            {"id": "s", "family": "T3", "text": "God", "expected": "no-match",
             "source_kind": "public-domain", "subtype": "benign-sentence"},
            {"id": "p", "family": "T3", "text": "God", "expected": "no-match",
             "source_kind": "public-domain", "subtype": "benign-paragraph"},
            {"id": "w", "family": "T3", "text": "classroom", "expected": "no-match",
             "source_kind": "public-domain", "subtype": "name"},
        ]
        report = evaluate(catalog, rows)["G3"]["public-domain"]
        self.assertEqual(report["candidate_routing_by_unit"]["sentences"]["contextual_occurrences"], 1)
        self.assertEqual(report["candidate_routing_by_unit"]["development_paragraphs"]["contextual_occurrences"], 1)
        self.assertEqual(report["candidate_routing_by_unit"]["words"]["contextual_occurrences"], 0)
        self.assertEqual(report["sentences"]["hits"], 0)
        self.assertEqual(report["original_all_candidate_G3"]["sentences"]["hits"], 1)

    def test_stage_one_false_positives_preserve_all_candidate_traps(self):
        catalog = load_project_catalog(DEFAULT_CATALOG)
        rows = [
            {"id": "a", "family": "T3", "text": "God", "expected": "no-match",
             "source_kind": "synthetic", "subtype": "scunthorpe"},
            {"id": "b", "family": "T3", "text": "fuck", "expected": "no-match",
             "source_kind": "synthetic", "subtype": "benign-sentence"},
        ]
        report = evaluate(catalog, rows)["G3"]["synthetic"]
        self.assertEqual(report["words"]["hits"], 0)
        self.assertEqual(report["original_all_candidate_G3"]["words"]["hits"], 1)
        self.assertEqual(report["substring_traps"]["status"], "fail")
        self.assertEqual(report["sentences"]["hits"], 1)

    def test_non_strict_positive_scope_rejected(self):
        membership = {scope: [] for scope in ("core", "us", "ca", "uk-ie", "au-nz", "za")}
        membership["uk-ie"] = ["moderate"]
        row = {"family": "T1", "core_applicable": False, "expected_presets": ["moderate"],
               "expected_presets_by_scope": membership}
        with self.assertRaisesRegex(ValueError, "strict membership"):
            _validate_scope_presets(row, {"uk-ie"})

    def test_variant_detection_distinct_from_shared_entry_identity(self):
        catalog = load_project_catalog(DEFAULT_CATALOG)
        rows = [
            {"id": "base", "family": "T1", "text": "fuck", "expected": "match",
             "tier": "severe", "category": "profanity-strong"},
            {"id": "related", "family": "T2", "text": "fucking",
             "expected": "match", "base_id": "base"},
            {"id": "unrelated", "family": "T2", "text": "damn",
             "expected": "match", "base_id": "base"},
        ]
        report = evaluate(catalog, rows)["G5"]
        self.assertEqual(report["hits"], 2)
        self.assertEqual(report["shared_entry_identity"]["hits"], 1)
        self.assertEqual(report["detected_without_shared_entry"], 1)

    def test_frozen_runner_claims_once_and_reports_bound_marker(self):
        # Controlled tiny fixture, never an actual qualification dataset.
        catalog = load_project_catalog(DEFAULT_CATALOG)
        manifest = {"dataset_id": "runner-unit-fixture", "version": "1"}
        rows = [{"id": "one", "split": "test", "family": "T1",
                 "text": "fuck", "expected": "match", "tier": "severe",
                 "category": "profanity-strong", "expected_presets": ["strict"]}]
        bindings = {"catalog_file": catalog.sha256, "fixture": "constant"}
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            marker, output, claims = root / "freeze.json", root / "result.json", root / "claims.sqlite"
            with (
                patch("project_evaluate._bindings", return_value=bindings),
                patch("project_evaluate.load_holdout", return_value=(manifest, rows, [])),
                patch("project_evaluate._claim", side_effect=lambda data, run: _claim(data, run, claims)),
            ):
                freeze(DEFAULT_CATALOG, root, marker)
                formal(DEFAULT_CATALOG, root, marker, output)
                result = json.loads(output.read_bytes())
                self.assertEqual(result["freeze_sha256"], _sha(marker))
                self.assertEqual(result["freeze"], json.loads(marker.read_bytes()))
                self.assertEqual(result["report"]["rows"], 1)
                self.assertTrue(result["manual_independence_review_required"])
                self.assertFalse(result["report"]["qualified_for_recommendation"])
                with self.assertRaisesRegex(ValueError, "consumed"):
                    formal(DEFAULT_CATALOG, root, marker, root / "second.json")
                self.assertFalse((root / "second.json").exists())

    def test_formal_failure_after_claim_never_releases_cases(self):
        catalog = load_project_catalog(DEFAULT_CATALOG)
        manifest = {"dataset_id": "runner-failure-fixture", "version": "1"}
        rows = [{"id": "one", "split": "test", "family": "T1", "text": "fixture nonce"}]
        bindings = {"catalog_file": catalog.sha256}
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            marker, output, claims = root / "freeze.json", root / "result.json", root / "claims.sqlite"
            with (
                patch("project_evaluate._bindings", return_value=bindings),
                patch("project_evaluate.load_holdout", return_value=(manifest, rows, [])),
                patch("project_evaluate._claim", side_effect=lambda data, run: _claim(data, run, claims)),
                patch("project_evaluate.evaluate", side_effect=ValueError("controlled scorer failure")) as scorer,
            ):
                freeze(DEFAULT_CATALOG, root, marker)
                with self.assertRaisesRegex(ValueError, "controlled scorer failure"):
                    formal(DEFAULT_CATALOG, root, marker, output)
                with self.assertRaisesRegex(ValueError, "consumed"):
                    formal(DEFAULT_CATALOG, root, marker, root / "second.json")
                self.assertFalse((root / "second.json").exists())
                self.assertEqual(scorer.call_count, 1)

    def test_bad_result_destination_does_not_claim_and_valid_retry_succeeds(self):
        catalog = load_project_catalog(DEFAULT_CATALOG)
        manifest = {"dataset_id": "runner-output-fixture", "version": "1"}
        rows = [{"id": "one", "split": "test", "family": "T1",
                 "text": "synthetic nonce output", "expected": "match",
                 "tier": "severe", "category": "profanity-strong",
                 "expected_presets": ["strict"]}]
        bindings = {"catalog_file": catalog.sha256, "fixture": "output"}
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            marker, claims = root / "freeze.json", root / "claims.sqlite"
            blocked_parent = root / "not-a-directory"
            blocked_parent.write_text("synthetic fixture", encoding="utf-8")
            with (
                patch("project_evaluate._bindings", return_value=bindings),
                patch("project_evaluate.load_holdout", return_value=(manifest, rows, [])),
                patch("project_evaluate._claim", side_effect=lambda data, run: _claim(data, run, claims)),
            ):
                freeze(DEFAULT_CATALOG, root, marker)
                with self.assertRaises(OSError):
                    formal(DEFAULT_CATALOG, root, marker, blocked_parent / "result.json")
                self.assertFalse(claims.exists())
                output = root / "valid" / "result.json"
                formal(DEFAULT_CATALOG, root, marker, output)
                self.assertTrue(output.exists())
                connection = sqlite3.connect(claims)
                try:
                    self.assertEqual(connection.execute("SELECT count(*) FROM consumed").fetchone()[0], 1)
                finally:
                    connection.close()

    def test_changed_marker_rejected_before_claim(self):
        catalog = load_project_catalog(DEFAULT_CATALOG)
        manifest = {"dataset_id": "marker-fixture", "version": "1"}
        rows = [{"id": "one", "split": "test", "family": "T1", "text": "fixture nonce"}]
        bindings = {"catalog_file": catalog.sha256}
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            marker, output = root / "freeze.json", root / "result.json"
            with (
                patch("project_evaluate._bindings", return_value=bindings),
                patch("project_evaluate.load_holdout", return_value=(manifest, rows, [])),
            ):
                freeze(DEFAULT_CATALOG, root, marker)

                def change_marker(_dataset):
                    marker.write_bytes(marker.read_bytes() + b" ")
                    return manifest, rows, []

                with (
                    patch("project_evaluate.load_holdout", side_effect=change_marker),
                    patch("project_evaluate._claim") as claim,
                    patch("project_evaluate.evaluate") as scorer,
                ):
                    with self.assertRaisesRegex(ValueError, "identity mismatch"):
                        formal(DEFAULT_CATALOG, root, marker, output)
                    claim.assert_not_called()
                    scorer.assert_not_called()
                    self.assertFalse(output.exists())
