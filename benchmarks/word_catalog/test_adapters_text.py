"""Synthetic-format tests for the text catalog adapters."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from adapters_text import (
    describe_cuss,
    describe_ldnoobw,
    describe_monkeyplug,
    load_cuss,
    load_ldnoobw,
    load_monkeyplug,
)


class TextAdapterTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.directory = Path(self.temp.name)

    def write(self, filename: str, content: str) -> Path:
        path = self.directory / filename
        path.write_text(content, encoding="utf-8", newline="\n")
        return path

    def test_ldnoobw_flat_list_and_counts(self) -> None:
        path = self.write("flat.txt", "\nalpha\ncharlie delta\n\nbravo\n")
        catalog = load_ldnoobw(path)
        self.assertEqual(catalog.name, "ldnoobw")
        self.assertEqual(catalog.version, "5faf2ba42d7b")
        self.assertEqual(
            [(entry.id, entry.text, entry.strategy) for entry in catalog.entries],
            [
                ("ldnoobw:2", "alpha", "whole"),
                ("ldnoobw:3", "charlie delta", "phrase"),
                ("ldnoobw:5", "bravo", "whole"),
            ],
        )
        report = describe_ldnoobw(path)
        self.assertEqual(report["entries_loaded"], 3)
        self.assertEqual(report["lines_skipped"], 3)
        self.assert_no_entry_text(report, ("alpha", "bravo", "charlie delta"))
        with self.assertRaises((AttributeError, TypeError)):
            catalog.entries[0].text = "changed"

    def test_bom_mixed_newlines_keep_physical_line_ids(self) -> None:
        path = self.directory / "lines.txt"
        path.write_bytes(b"\xef\xbb\xbfalpha\n\nbravo\n")
        catalog = load_ldnoobw(path)
        self.assertEqual(
            [(entry.id, entry.text) for entry in catalog.entries],
            [("ldnoobw:1", "alpha"), ("ldnoobw:3", "bravo")],
        )
        self.assertEqual(describe_ldnoobw(path)["lines_skipped"], 2)

    def test_monkeyplug_pipe_default_and_determinism(self) -> None:
        path = self.write("pipe.txt", "alpha|note\ncharlie delta\n\nbravo\n")
        first = load_monkeyplug(path)
        second = load_monkeyplug(path)
        self.assertEqual(first, second)
        self.assertEqual(
            [(entry.id, entry.text, entry.strategy) for entry in first.entries],
            [
                ("monkeyplug:1", "alpha", "whole"),
                ("monkeyplug:2", "charlie delta", "phrase"),
                ("monkeyplug:4", "bravo", "whole"),
            ],
        )
        report = describe_monkeyplug(path)
        self.assertEqual(report["pipe_lines"], 1)
        self.assertEqual(report["lines_skipped"], 2)
        self.assert_no_entry_text(report, ("alpha", "bravo", "charlie delta"))

    def test_cuss_ratings_and_unparsed_line(self) -> None:
        path = self.write(
            "object.js",
            "export const cuss = {\n"
            "  alpha: 0,\n"
            '  "bravo": 1,\n'
            "  'charlie delta': 2,\n"
            '  "alpha": 2,\n'
            '  "  ": 1,\n'
            "  this is not a property\n"
            "};\n",
        )
        catalog = load_cuss(path)
        self.assertEqual(catalog.name, "cuss")
        self.assertEqual(catalog.version, "6bab3fef2504")
        self.assertEqual(
            [
                (entry.id, entry.text, entry.strategy, entry.contextual)
                for entry in catalog.entries
            ],
            [
                ("cuss:alpha", "alpha", "whole", None),
                ("cuss:bravo", "bravo", "whole", True),
                ("cuss:charlie delta", "charlie delta", "phrase", False),
                ("cuss:alpha#2", "alpha", "whole", False),
            ],
        )
        report = describe_cuss(path)
        self.assertEqual(report["entries_loaded"], 4)
        self.assertEqual(report["lines_unparsed_unsupported"], 1)
        self.assertEqual(report["duplicate_keys"], 1)
        self.assertEqual(report["duplicate_ids"], 1)
        self.assertEqual(report["empty_text_dropped"], 1)
        self.assertEqual(report["field_presence"]["contextual"], 3)
        self.assert_no_entry_text(report, ("alpha", "bravo", "charlie delta"))
        with self.assertRaises((AttributeError, TypeError)):
            catalog.entries[0].contextual = False

    def assert_no_entry_text(
        self, report: dict[str, object], entries: tuple[str, ...]
    ) -> None:
        rendered = repr(report)
        for entry in entries:
            self.assertNotIn(entry, rendered)


if __name__ == "__main__":
    unittest.main()
