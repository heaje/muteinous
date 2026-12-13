"""Controlled tests for the ID-only public-list overlap audit; no upstream list text is committed."""
import json
import tempfile
import unittest
from pathlib import Path

from project_catalog import load_project_catalog
from project_predecessor_audit import git_blob
from project_upstream_audit import (
    ATTESTED, BASELINE_BLOB, BASELINE_COMMIT, DEFAULT_CATALOG, LISTS, RETIRED, SNAPSHOT,
    UNATTESTED, UNLINKED, audit_upstream,
)

# Exact count of active overlapping rows whose cited sources do not list the variant (D-07).
PINNED_UNLINKED = 33

PROFILE = {"scope": "core", "presets": ["strict"], "tier": "mild", "category": "profanity",
           "contextual": False, "exclusions": [], "source": "lexical-review-fixture"}


def _catalog(tmp, forms):
    raw = {
        "catalog_id": "fixture", "version": "1", "retired_entry_ids": [], "retired_variant_ids": [],
        "entry_aliases": {}, "variant_aliases": {},
        "entries": [
            {"id": eid, "variants": [{"id": "v001", "text": text, "strategy": "whole",
                                      "target_token": None, "profiles": [dict(PROFILE, source=source)]}]}
            for eid, text, source in forms
        ],
    }
    path = Path(tmp) / f"catalog-{len(forms)}.json"
    path.write_text(json.dumps(raw), encoding="utf-8")
    return load_project_catalog(path)


class UpstreamAuditFixtureTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        active = [
            ("e1", "blorf", "lexical-review-fixture"),          # exact in list A
            ("e2", "blorf's", "lexical-review-fixture"),         # folded only in list B
            ("e3", "plonk", "original-lexical-judgment"),        # exact in list C, unattested
            ("e4", "zorbq", "no-such-record"),                   # exact in list D, missing record
            ("e5", "quiet", "lexical-review-fixture"),           # no overlap
        ]
        self.catalog = _catalog(self.tmp.name, active)
        self.baseline = _catalog(self.tmp.name, active + [("e9", "gorby", "lexical-review-fixture")])
        names = sorted(LISTS)
        self.lists = {
            names[0]: b"blorf\n",
            names[1]: b"blorfs\n",
            names[2]: b"plonk|plink\n",
            names[3]: b"zorbq\n",
            names[4]: b"unrelated\ngorby\n",
            names[5]: b"\n",
        }
        self.provenance = {"sources": {
            "lexical-review-fixture": {"references": ["https://example.invalid/x"],
                                       "reviewed_variant_ids": ["e1/v001"]},
            "original-lexical-judgment": {"references": ["https://example.invalid/o"]},
        }}
        self.predecessor = {"rows": [{"id": "e1/v001", "exact_lexical_overlap": ["headword"],
                                      "folded_lexical_overlap": []}]}

    def run_audit(self):
        return audit_upstream(self.catalog, self.lists, self.baseline, self.provenance, self.predecessor,
                              catalog_blob="c" * 40, baseline_blob=BASELINE_BLOB)

    def test_exact_and_folded_overlap_are_separated(self):
        report = self.run_audit()
        rows = {r["id"]: r for r in report["rows"]}
        self.assertEqual(rows["e1/v001"]["exact"], [sorted(LISTS)[0]])
        self.assertEqual(rows["e1/v001"]["folded_only"], [])
        self.assertEqual(rows["e1/v001"]["predecessor"], ["headword"])
        self.assertEqual(rows["e2/v001"]["exact"], [])
        self.assertEqual(rows["e2/v001"]["folded_only"], [sorted(LISTS)[1]])
        self.assertNotIn("e5/v001", rows)
        self.assertEqual(report["summary"]["exact_overlap_variants"], 3)
        self.assertEqual(report["summary"]["folded_only_variants"], 1)

    def test_retired_baseline_overlap_is_reported_as_retired(self):
        report = self.run_audit()
        self.assertEqual([r["id"] for r in report["retired_rows"]], ["e9/v001"])
        self.assertEqual(report["retired_rows"][0]["disposition"], RETIRED)
        self.assertEqual(report["retired_rows"][0]["exact"], [sorted(LISTS)[4]])
        self.assertEqual(report["summary"]["retired_since_baseline_overlap_variants"], 1)

    def test_disposition_distinguishes_linked_unlinked_and_unattested(self):
        report = self.run_audit()
        rows = {r["id"]: r for r in report["rows"]}
        # Linked: the cited source record lists the variant.
        self.assertEqual(rows["e1/v001"]["disposition"], ATTESTED)
        # Unlinked: the source cites a recorded reference but does not list this variant.
        self.assertEqual(rows["e2/v001"]["disposition"], UNLINKED)
        # Unattested: original judgment, or a missing source record.
        self.assertEqual(rows["e3/v001"]["disposition"], UNATTESTED)
        self.assertEqual(rows["e4/v001"]["disposition"], UNATTESTED)
        self.assertEqual(report["summary"]["disposition"],
                         {ATTESTED: 1, UNLINKED: 1, UNATTESTED: 2})

    def test_counts_and_list_blobs_are_reported_without_text(self):
        report = self.run_audit()
        for name, data in report["lists"].items():
            self.assertEqual(data["git_blob"], LISTS[name])
        self.assertEqual(report["lists"][sorted(LISTS)[2]]["normalized_forms"], 1)
        self.assertEqual(report["baseline"], {"git_blob": BASELINE_BLOB, "commit": BASELINE_COMMIT})
        self.assertEqual(report["summary"]["rows"], len(report["rows"]))
        self.assertEqual(sum(report["summary"]["attestation_type"].values()), len(report["rows"]))
        self.assertTrue(all(row["attestation_type"] == "mixed" for row in report["rows"]))
        serialized = json.dumps(report, ensure_ascii=False)
        for text in ("blorf", "plonk", "plink", "zorbq", "quiet", "unrelated", "gorby"):
            self.assertNotIn(text, serialized)

    def test_incomplete_or_unpinned_lists_are_refused(self):
        self.lists.pop(sorted(LISTS)[0])
        with self.assertRaisesRegex(ValueError, "all pinned"):
            self.run_audit()


class UpstreamSnapshotTests(unittest.TestCase):
    def test_snapshot_tracks_exact_catalog_pinned_lists_and_dispositions(self):
        catalog = load_project_catalog(DEFAULT_CATALOG)
        data = json.loads(SNAPSHOT.read_bytes())
        self.assertEqual(data["catalog_version"], catalog.version)
        self.assertEqual(data["catalog_git_blob"], git_blob(DEFAULT_CATALOG.read_bytes()))
        self.assertEqual(data["baseline"], {"git_blob": BASELINE_BLOB, "commit": BASELINE_COMMIT})
        self.assertEqual({name: v["git_blob"] for name, v in data["lists"].items()}, LISTS)
        active = {f"{e.id}/{v.id}": v for e in catalog.entries for v in e.variants}
        self.assertTrue({row["id"] for row in data["rows"]} <= set(active))
        self.assertFalse({row["id"] for row in data["retired_rows"]} & set(active))
        summary = data["summary"]
        self.assertEqual(summary["disposition"][UNATTESTED], 0)
        self.assertEqual(summary["disposition"][ATTESTED] + summary["disposition"][UNLINKED],
                         len(data["rows"]))
        self.assertEqual(summary["disposition"][UNLINKED], PINNED_UNLINKED)
        self.assertEqual(summary["rows"], len(data["rows"]))
        valid_attestations = {"editorial-dictionary", "wiktionary-only", "mixed"}
        self.assertEqual(set(summary["attestation_type"]), valid_attestations)
        self.assertEqual(sum(summary["attestation_type"].values()), len(data["rows"]))
        self.assertEqual(summary["retired_since_baseline_overlap_variants"], len(data["retired_rows"]))
        self.assertEqual(summary["exact_overlap_variants"] + summary["folded_only_variants"],
                         summary["public_overlap_variants"])
        self.assertGreaterEqual(summary["union_variants"], summary["public_overlap_variants"])
        for row in data["rows"]:
            self.assertIn(row["disposition"], (ATTESTED, UNLINKED), row["id"])
            self.assertIn(row["attestation_type"], valid_attestations, row["id"])
            self.assertTrue(row["exact"] or row["folded_only"] or row["predecessor"], row["id"])
        for row in data["retired_rows"]:
            self.assertIn(row["attestation_type"], valid_attestations, row["id"])
        raw = SNAPSHOT.read_bytes().decode("utf-8")
        self.assertIn("\n", raw)
        self.assertNotIn("\r", raw)
        for vid, variant in active.items():
            if len(variant.text) >= 5:
                self.assertNotIn(variant.text, raw, vid)
