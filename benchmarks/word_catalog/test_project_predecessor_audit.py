"""Controlled tests for the ID-only source-overlap audit; no upstream acquisition."""
import json
import unittest

from project_catalog import load_project_catalog
from project_predecessor_audit import DEFAULT_CATALOG, PINNED_BLOB, SNAPSHOT, audit_catalog, git_blob


class PredecessorAuditTests(unittest.TestCase):
    def test_snapshot_tracks_exact_catalog_and_declared_sources(self):
        catalog = load_project_catalog(DEFAULT_CATALOG)
        data = json.loads(SNAPSHOT.read_bytes())
        self.assertEqual(data["catalog_version"], catalog.version)
        self.assertEqual(data["catalog_git_blob"], git_blob(DEFAULT_CATALOG.read_bytes()))
        self.assertEqual(data["predecessor_git_blob"], PINNED_BLOB)
        self.assertTrue(data["review_required"])
        active = {f"{e.id}/{v.id}": v for e in catalog.entries for v in e.variants}
        tagged = {key: sum(p.source == "hushpatch-ordinary-vocabulary" for p in v.profiles)
                  for key, v in active.items()}
        declared = {r["id"]: r["declared_predecessor_profiles"] for r in data["rows"]}
        self.assertEqual(len(declared), len(data["rows"]))
        self.assertTrue(declared.keys() <= active.keys())
        self.assertEqual({k: n for k, n in declared.items() if n}, {k: n for k, n in tagged.items() if n})
        self.assertEqual(data["summary"]["rows"], len(data["rows"]))

    def test_overlap_not_treated_as_rights_clearance(self):
        catalog = load_project_catalog(DEFAULT_CATALOG)
        source = {
            "word": [{"text": "FUCK", "forms": ["fucking", "schlong"]}],
            "idioms": {"phrases": ["what the hell"]},
            "innocent": {"phrases": []},
            "allow": {"words": ["hellenic"]},
        }
        result = audit_catalog(catalog, source, "fixture-catalog", "fixture-predecessor")
        by_id = {r["id"]: r for r in result["rows"]}
        self.assertEqual(by_id["e0001/v001"]["exact_lexical_overlap"], ["headword"])
        self.assertEqual(by_id["e0281/v001"]["exact_lexical_overlap"], ["explicit-form"])
        self.assertEqual(by_id["e0281/v001"]["declared_predecessor_profiles"], 0)
        self.assertNotIn("e0016/v001", by_id)
        self.assertEqual(result["summary"]["exact_exclusion_overlap_variants"], 0)
        self.assertTrue(result["review_required"])

    def test_folded_near_matches_are_reported_separately_from_exact(self):
        catalog = load_project_catalog(DEFAULT_CATALOG)
        source = {
            "word": [{"text": "FUCK", "forms": []}],
            "idioms": {"phrases": ["For Gods sake", "Holy-Ghost"]},
            "innocent": {"phrases": []},
            "allow": {"words": []},
        }
        result = audit_catalog(catalog, source, "fixture-catalog", "fixture-predecessor")
        by_id = {r["id"]: r for r in result["rows"]}
        # Curly apostrophe variant matches the idiom only after folding.
        self.assertEqual(by_id["e0019/v010"]["exact_lexical_overlap"], [])
        self.assertEqual(by_id["e0019/v010"]["folded_lexical_overlap"], ["idiom"])
        # Exact idiom match is not repeated as a folded match.
        self.assertEqual(by_id["e0019/v017"]["exact_lexical_overlap"], ["idiom"])
        self.assertEqual(by_id["e0019/v017"]["folded_lexical_overlap"], [])
        # Headword exact match is never a folded-only row.
        self.assertEqual(by_id["e0001/v001"]["exact_lexical_overlap"], ["headword"])
        self.assertEqual(by_id["e0001/v001"]["folded_lexical_overlap"], [])
        folded_only = [r for r in result["rows"] if r["folded_lexical_overlap"] and not r["exact_lexical_overlap"]]
        self.assertEqual(result["summary"]["folded_only"], len(folded_only))
        self.assertIn("e0019/v010", {r["id"] for r in folded_only})
