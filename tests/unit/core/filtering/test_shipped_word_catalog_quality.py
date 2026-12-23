"""V1 benign checks under D173: contextual matches refer, only unconditional matches count as false positives."""

import hashlib
import json
import pathlib
import unittest
from typing import cast

from muteinous.core.filtering.word_catalog import WordCatalog
from tests.unit.core.filtering.shipped_catalog_support import (
    REGIONS,
    ResearchMatcher,
    load_project_catalog,
)

ROOT = pathlib.Path(__file__).parents[4]
CATALOG_DATA = ROOT / "src/muteinous/core/filtering/data/word_catalog"
CATALOG = CATALOG_DATA / "catalog.json"
CATALOG_FILES = CATALOG_DATA
BENIGN_DATA = ROOT / "benchmarks/word_catalog/project_data"


def _load_benign(filename: str, source_kind: str) -> list[dict[str, object]]:
    data = json.loads((BENIGN_DATA / filename).read_bytes())
    rows = data["rows"]
    if (
        not rows
        or len({row["id"] for row in rows}) != len(rows)
        or any(
            row["split"] != "regression"
            or row["family"] != "T3"
            or row["source_kind"] != source_kind
            or row["expected"] != "no-match"
            or not isinstance(row.get("text"), str)
            or not row["text"]
            for row in rows
        )
    ):
        raise ValueError(f"invalid {source_kind} benign regression set")
    return cast(list[dict[str, object]], rows)


class BenignTextTests(unittest.TestCase):
    catalog: WordCatalog
    matcher: ResearchMatcher

    def test_notices_credit_upstream_projects_and_keep_license_copies(self) -> None:
        notices = (CATALOG_FILES / "NOTICES.md").read_text(encoding="utf-8")
        for project in ("monkeyplug", "cleanvid", "montag"):
            with self.subTest(project=project):
                self.assertIn(project, notices)
        expected_blobs = {
            "monkeyplug-BSD-3-Clause.txt": "f1bd87dbc90489ddff7f70a62b05b23f3b4062c3",
            "areebbeigh-BSD-notice.txt": "36f0109db9817688ebfddb5bfd95b31a614fb6a1",
            "montag-Apache-2.0.txt": "261eeb9e9f8b2b4b0d119366dda99c6fd7d35c64",
        }
        for filename, expected_blob in expected_blobs.items():
            with self.subTest(license_file=filename):
                self.assertIn(filename, notices)
                content = (CATALOG_FILES / filename).read_bytes()
                self.assertNotIn(b"\r", content)
                actual_blob = hashlib.sha1(
                    b"blob " + str(len(content)).encode("ascii") + b"\0" + content
                ).hexdigest()
                self.assertEqual(actual_blob, expected_blob)

    @classmethod
    def setUpClass(cls) -> None:
        cls.catalog = load_project_catalog(CATALOG)
        # Strict across all regions is the superset configuration: every
        # built-in profile that can be enabled is active.
        cls.matcher = ResearchMatcher(cls.catalog, REGIONS, "strict")

    def assert_no_unconditional_matches(self, rows: list[dict[str, object]]) -> None:
        self.assertTrue(rows)
        for row in rows:
            text = cast(str, row["text"])
            matches = self.matcher.find(text)
            self.assertEqual(
                [match for match in matches if not match.contextual],
                [],
                str(row["id"]),
            )

    def test_synthetic_benign_text_has_no_catalog_matches(self) -> None:
        rows = _load_benign("synthetic_dev.json", "synthetic")
        self.assert_no_unconditional_matches(rows)

    def test_public_domain_benign_text_has_no_catalog_matches(self) -> None:
        rows = _load_benign("public_domain_dev.json", "public-domain")
        self.assert_no_unconditional_matches(rows)
