"""Development tests for the project catalog, not qualification evidence."""

import json
import tempfile
import unittest
from pathlib import Path

from project_catalog import ResearchMatcher, effective_regions, load_project_catalog

DATA = Path(__file__).with_name("project_data") / "catalog.json"


class ProjectCatalogTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.catalog = load_project_catalog(DATA)

    def test_shared_core_and_explicit_boundaries(self):
        matcher = ResearchMatcher(self.catalog, frozenset(), "strict")
        self.assertEqual(matcher.find("classroom, cockpits, heavenly, shellfish"), [])
        self.assertEqual(len(matcher.find("fucking")), 1)
        self.assertEqual(matcher.find("fuckery"), [])

    def test_region_replacement_and_presets(self):
        self.assertEqual(effective_regions(frozenset({"us"}), frozenset()), frozenset())
        self.assertEqual(effective_regions(frozenset({"us"}), None), frozenset({"us"}))
        text = "bollocks"
        self.assertFalse(ResearchMatcher(self.catalog, frozenset({"us"}), "strict").find(text))
        self.assertTrue(ResearchMatcher(self.catalog, frozenset({"uk-ie", "us"}), "strict").find(text))
        self.assertFalse(ResearchMatcher(self.catalog, frozenset({"uk-ie"}), "light").find(text))

    def test_explicit_preferences_override_and_unknown_ids_inert(self):
        uk = ResearchMatcher(self.catalog, frozenset({"uk-ie"}), "strict")
        eid = uk.find("bollocks")[0].entry_id
        self.assertFalse(ResearchMatcher(self.catalog, frozenset({"uk-ie"}), "strict", {eid: True}, {eid: False}).find("bollocks"))
        self.assertTrue(ResearchMatcher(self.catalog, frozenset(), "light", {eid: True, "missing": True}).find("bollocks"))

    def test_target_span_and_context(self):
        matcher = ResearchMatcher(self.catalog, frozenset(), "strict")
        text = "What  the HELL!"
        match = matcher.find(text)[0]
        self.assertEqual(text[match.start:match.end], "What  the HELL")
        self.assertEqual(text[match.target_start:match.target_end], "HELL")
        self.assertFalse(match.contextual)
        self.assertTrue(matcher.find("God")[0].contextual)
        self.assertFalse(matcher.find("chink in the armour"))

    def test_duplicate_and_retired_id_refused(self):
        raw = json.loads(DATA.read_text(encoding="utf-8"))
        raw["retired_entry_ids"] = [raw["entries"][0]["id"]]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "bad.json"
            path.write_text(json.dumps(raw), encoding="utf-8")
            with self.assertRaises(ValueError):
                load_project_catalog(path)

    def test_regional_catalog_entries_exist(self):
        scopes = {
            p.scope for e in self.catalog.entries for v in e.variants for p in v.profiles
        }
        self.assertEqual(scopes, {"core", "us", "ca", "uk-ie", "au-nz", "za"})
