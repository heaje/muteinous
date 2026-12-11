"""Synthetic-only tests for the structured catalog adapters."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from adapters_structured import (
    describe_dsojevic,
    describe_hushpatch,
    describe_modtc,
    load_dsojevic,
    load_hushpatch,
    load_modtc,
)


class StructuredAdapterTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)

    def tearDown(self) -> None:
        self.temp.cleanup()

    def write(self, name: str, content: str) -> Path:
        path = self.root / name
        path.write_text(content, encoding="utf-8", newline="\n")
        return path

    def test_dsojevic_expansion_severity_and_unsupported_syntax(self) -> None:
        records = [
            {
                "id": f"entry-{number}",
                "match": value,
                "severity": severity,
                "tags": ["general"],
            }
            for number, (severity, value) in enumerate(
                [
                    (1, "alpha|bravo"),
                    (2, "charlie"),
                    (3, "delta"),
                    (4, "echo"),
                    (3, "foxtrot*"),
                    (2, "golf[hotel]"),
                    (1, "india|juliet*"),
                    (2, "kilo lima"),
                ],
                start=1,
            )
        ]
        path = self.write("dso.json", json.dumps(records))
        catalog = load_dsojevic(path)
        self.assertEqual(
            [entry.text for entry in catalog.entries],
            [
                "alpha",
                "bravo",
                "charlie",
                "delta",
                "echo",
                "golf[hotel]",
                "india",
                "kilo lima",
            ],
        )
        self.assertEqual(
            [entry.strategy for entry in catalog.entries],
            [
                "stem",
                "stem",
                "stem",
                "stem",
                "stem",
                "stem",
                "stem",
                "phrase",
            ],
        )
        self.assertEqual(catalog.entries[0].id, "entry-1")
        self.assertEqual(catalog.entries[1].id, "entry-1:2")
        report = describe_dsojevic(path)
        self.assertEqual(report["entries_dropped_unsupported"], 1)
        self.assertIn("wildcard/repetition: 2", report["limitations"])
        self.assertNotIn("optional/grouping syntax: 1", report["limitations"])
        self.assertEqual(
            report["mapped_tier_counts"],
            {"mild": 3, "moderate": 3, "strong": 1, "severe": 1},
        )
        for item in (
            "alpha",
            "bravo",
            "charlie",
            "delta",
            "echo",
            "india",
            "kilo",
        ):
            self.assertNotIn(item, str(report))

    def test_dsojevic_exceptions_and_whole_matching(self) -> None:
        path = self.write(
            "exceptions.json",
            json.dumps(
                [
                    {
                        "id": "example",
                        "match": "alpha",
                        "severity": 1,
                        "allow_partial": False,
                        "exceptions": ["charlie delta", "echo*"],
                    },
                    {
                        "id": "multi-token",
                        "match": "foxtrot golf",
                        "severity": 1,
                        "allow_partial": False,
                    },
                ]
            ),
        )
        entries = load_dsojevic(path).entries
        entry = entries[0]
        self.assertEqual([item.strategy for item in entries], ["whole", "phrase"])
        self.assertEqual(entry.exclusions, ("charlie delta",))
        self.assertIn("exception wildcard: 1", describe_dsojevic(path)["limitations"])

    def test_dso_documented_syntax_literals_dedup_and_id_uniqueness(self) -> None:
        records = [
            {"id": "same", "match": "a|a|b? (x)", "severity": 1},
            {"id": "same", "match": "  ", "severity": 1},
        ]
        path = self.write("literal.json", json.dumps(records))
        catalog = load_dsojevic(path)
        self.assertEqual(
            [(entry.id, entry.text, entry.strategy) for entry in catalog.entries],
            [
                ("same", "a", "stem"),
                ("same:2", "b? (x)", "phrase"),
            ],
        )
        report = describe_dsojevic(path)
        self.assertEqual(
            len({entry.id for entry in catalog.entries}), len(catalog.entries)
        )
        self.assertEqual(report["duplicate_ids"], 0)
        self.assertEqual(report["blank_records"], 1)
        self.assertEqual(report["literal_nonword_forms"], 1)
        self.assertEqual(report["nonword_edge_forms"], 1)
        self.assertEqual(report["entries_dropped_unsupported"], 0)

    def test_dso_duplicate_record_ids_are_suffixed_and_counted(self) -> None:
        path = self.write(
            "duplicate.json",
            json.dumps(
                [
                    {"id": "duplicate", "match": "alpha", "severity": 1},
                    {"id": "duplicate", "match": "bravo", "severity": 1},
                    {"id": "duplicate#2", "match": "charlie", "severity": 1},
                ]
            ),
        )
        catalog = load_dsojevic(path)
        self.assertEqual(
            [entry.id for entry in catalog.entries],
            ["duplicate", "duplicate#2", "duplicate#2#2"],
        )
        self.assertEqual(
            len({entry.id for entry in catalog.entries}), len(catalog.entries)
        )
        self.assertEqual(describe_dsojevic(path)["duplicate_ids"], 2)

    def test_dso_type_validation_and_unrecognized_severity(self) -> None:
        for field, value, expected in (
            ("allow_partial", "false", "allow_partial"),
            ("tags", ["valid", 1], "tags"),
        ):
            path = self.write(
                f"invalid-{field}.json",
                json.dumps(
                    [{"id": "synthetic", "match": "alpha", "severity": 1, field: value}]
                ),
            )
            with (
                self.subTest(field=field),
                self.assertRaisesRegex(ValueError, expected),
            ):
                load_dsojevic(path)

        path = self.write(
            "invalid-severity.json",
            json.dumps([{"id": "synthetic", "match": "alpha", "severity": True}]),
        )
        catalog = load_dsojevic(path)
        report = describe_dsojevic(path)
        self.assertIsNone(catalog.entries[0].tier)
        self.assertEqual(report["severity_unrecognized"], 1)
        self.assertEqual(report["native_severity_counts"], {"other": 1})

    def test_dso_shape_validation(self):
        for name, value, message in (
            ("top-level", {}, "records must be a list"),
            ("record", [None], "records must be objects"),
            ("id", [{"match": "alpha"}], "id must"),
            ("match", [{"id": "x", "match": 3}], "match must"),
            (
                "exceptions",
                [{"id": "x", "match": "alpha", "exceptions": ["ok", 1]}],
                "exceptions must",
            ),
        ):
            with self.subTest(name=name):
                path = self.write(f"shape-{name}.json", json.dumps(value))
                with self.assertRaisesRegex(ValueError, message):
                    load_dsojevic(path)

    def test_dso_deduplicates_before_expansion_cap_and_accepts_bom(self) -> None:
        path = self.root / "cap.json"
        alternatives = [f"word{number}" for number in range(65)]
        alternatives.extend(["word0", "word1"])
        path.write_bytes(
            b"\xef\xbb\xbf"
            + json.dumps(
                [{"id": "cap", "match": "|".join(alternatives), "severity": 1}]
            ).encode()
        )
        catalog = load_dsojevic(path)
        self.assertEqual(len(catalog.entries), 64)
        self.assertIn("expansion cap: 1", describe_dsojevic(path)["limitations"])
        self.assertEqual(
            len({entry.id for entry in catalog.entries}), len(catalog.entries)
        )

    def test_modtc_keeps_duplicates_and_uses_documented_columns(self) -> None:
        path = self.write(
            "modtc.csv",
            "text,canonical_form_1,canonical_form_2,canonical_form_3,"
            "category_1,category_2,category_3,severity_rating,severity_description\n"
            "alpha,bravo,,,general,,,1,Mild\n"
            "alpha,charlie,,,general,,,2,Strong\n"
            "delta echo,,,,racial / ethnic,,,3,Severe\n"
            "foxtrot,,,,religious,,,2.4,Strong\n",
        )
        catalog = load_modtc(path)
        self.assertEqual(len(catalog.entries), 4)
        self.assertEqual(catalog.entries[0].text, catalog.entries[1].text)
        self.assertEqual(catalog.entries[0].variants, ())
        self.assertEqual(catalog.entries[0].tier, "mild")
        self.assertEqual(catalog.entries[1].tier, "strong")
        self.assertEqual(catalog.entries[2].category, "slur-ethnic")
        self.assertEqual(catalog.entries[2].strategy, "phrase")
        report = describe_modtc(path)
        self.assertEqual(report["duplicates"], 1)
        self.assertEqual(report["native_severity_counts"]["Mild"], 1)
        self.assertEqual(report["mapped_tier_counts"]["severe"], 1)
        self.assertNotIn("alpha", str(report))
        self.assertNotIn("delta", str(report))

    def test_modtc_strips_text_and_drops_blank_rows(self) -> None:
        path = self.write(
            "trim.csv",
            "text,canonical_form_1,canonical_form_2,canonical_form_3,"
            "category_1,category_2,category_3,severity_rating,severity_description\n"
            "  alpha beta  ,,,,,,,1,Mild\n"
            "   ,,,,,,,1,Mild\n",
        )
        catalog = load_modtc(path)
        self.assertEqual(
            [(entry.text, entry.strategy) for entry in catalog.entries],
            [("alpha beta", "phrase")],
        )
        self.assertEqual(describe_modtc(path)["empty_text_dropped"], 1)

    def test_modtc_unrecognized_native_severity_uses_fixed_other_key(self):
        path = self.write(
            "unknown-severity.csv",
            "text,severity_description\nalpha,PRIVATE-NATIVE-LABEL\n",
        )
        report = describe_modtc(path)
        self.assertEqual(report["native_severity_counts"], {"other": 1})
        self.assertNotIn("PRIVATE-NATIVE-LABEL", str(report))

    def test_hushpatch_word_tables_and_idioms(self) -> None:
        path = self.write(
            "hush.toml",
            """[[word]]
text = "alpha"
match = "word"
forms = ["bravo"]
category = "profanity"
level = "mild"
ambiguous = true

[[word]]
text = "charlie"
match = "stem"
category = "slur"
level = "moderate"
ambiguous = false

[[word]]
text = "delta echo"
match = "phrase"
category = "deity"
level = "strong"

[idioms]
phrases = ["foxtrot golf"]

[innocent]
phrases = ["hotel india"]

[allow]
names = ["juliet"]
""",
        )
        catalog = load_hushpatch(path)
        self.assertEqual(catalog.name, "hushpatch")
        self.assertEqual(catalog.version, "62c55c4d91fc")
        self.assertEqual(
            [entry.strategy for entry in catalog.entries],
            ["whole", "stem", "phrase", "phrase"],
        )
        self.assertEqual(catalog.entries[0].variants, ("bravo",))
        self.assertTrue(catalog.entries[0].contextual)
        self.assertFalse(catalog.entries[1].contextual)
        self.assertIsNone(catalog.entries[2].contextual)
        self.assertEqual(catalog.entries[1].category, "slur-other")
        self.assertEqual(catalog.entries[3].source_ref, "idioms")
        self.assertEqual(catalog.global_exclusions, ("hotel india", "juliet"))
        report = describe_hushpatch(path)
        self.assertEqual(
            report["table_counts"]["innocent"], {"phrases": 1, "scope": "global"}
        )
        self.assertEqual(
            report["table_counts"]["allow"], {"phrases": 1, "scope": "global"}
        )
        self.assertEqual(
            report["table_counts"]["idioms"], {"phrases": 1, "scope": "global"}
        )
        self.assertEqual(report["field_presence"]["exclusions"], 0)
        self.assertEqual(report["global_exclusions"], 2)
        self.assertEqual(report["mapped_tier_counts"]["strong"], 1)
        self.assertTrue(report["no_severe_tier"])
        for item in ("alpha", "bravo", "charlie", "foxtrot", "hotel", "juliet"):
            self.assertNotIn(item, str(report))

    def test_reports_are_deterministic_and_counts_only(self) -> None:
        path = self.write(
            "deterministic.json",
            json.dumps([{"id": "id", "match": "alpha", "severity": 1}]),
        )
        self.assertEqual(describe_dsojevic(path), describe_dsojevic(path))
        self.assertEqual(load_dsojevic(path), load_dsojevic(path))

    def test_hushpatch_nested_owner_exclusion_scope(self) -> None:
        path = self.write(
            "nested.toml",
            """[[word]]
text = "alpha"
match = "word"
category = "profanity"
level = "mild"

[innocent]
alpha = ["bravo"]
""",
        )
        catalog = load_hushpatch(path)
        self.assertEqual(catalog.entries[0].exclusions, ("bravo",))
        self.assertEqual(catalog.global_exclusions, ())
        self.assertEqual(
            describe_hushpatch(path)["table_counts"]["innocent"],
            {"phrases": 1, "scope": "per-entry"},
        )
        report = describe_hushpatch(path)
        self.assertEqual(report["field_presence"]["exclusions"], 1)
        self.assertEqual(report["global_exclusions"], 0)

    def test_hushpatch_orphan_nested_exclusions_are_dropped_and_counted(self) -> None:
        path = self.write(
            "orphan.toml",
            """[[word]]
text = "alpha"
match = "word"

[innocent]
absent_owner = ["bravo", "charlie"]
""",
        )
        catalog = load_hushpatch(path)
        report = describe_hushpatch(path)
        self.assertEqual(catalog.global_exclusions, ())
        self.assertEqual(catalog.entries[0].exclusions, ())
        self.assertEqual(report["orphan_owner_exclusions"], 2)
        self.assertEqual(report["global_exclusions"], 0)
        self.assertEqual(report["field_presence"]["exclusions"], 0)

    def test_hushpatch_text_rules_forms_and_counts(self) -> None:
        path = self.write(
            "rules.toml",
            """[[word]]
text = " alpha beta "
match = "stem"
forms = ["not-applicable"]

[[word]]
text = " gamma "
match = "word"
forms = "delta"

[[word]]
text = "   "
match = "word"

[idioms]
phrases = [" epsilon zeta "]
""",
        )
        catalog = load_hushpatch(path)
        self.assertEqual(
            [(entry.text, entry.strategy, entry.variants) for entry in catalog.entries],
            [
                ("alpha beta", "phrase", ()),
                ("gamma", "whole", ("delta",)),
                ("epsilon zeta", "phrase", ()),
            ],
        )
        report = describe_hushpatch(path)
        self.assertEqual(report["stem_with_space_as_phrase"], 1)
        self.assertEqual(report["forms_on_nonword_ignored"], 1)
        self.assertEqual(report["empty_text_dropped"], 1)
        self.assertEqual(report["words"], 2)
        self.assertEqual(report["idioms"], 1)
        self.assertEqual(report["entries_loaded"], 3)
        self.assertEqual(
            len({entry.id for entry in catalog.entries}), len(catalog.entries)
        )

    def test_hushpatch_whitespace_word_forms_are_counted_and_ignored(self) -> None:
        path = self.write(
            "phrase-forms.toml",
            """[[word]]
text = " alpha beta "
match = "word"
forms = ["gamma"]
""",
        )
        entry = load_hushpatch(path).entries[0]
        report = describe_hushpatch(path)
        self.assertEqual(entry.strategy, "phrase")
        self.assertEqual(entry.variants, ())
        self.assertEqual(report["forms_on_phrase_ignored"], 1)

    def test_hushpatch_type_validation_names_fields(self) -> None:
        fields = (
            ("ambiguous", "1", "ambiguous"),
            ("category", "1", "category"),
            ("forms", '["alpha", 1]', "forms"),
        )
        for field, value, expected in fields:
            path = self.write(
                f"bad-{field}.toml",
                f'[[word]]\ntext = "alpha"\nmatch = "word"\n{field} = {value}\n',
            )
            with (
                self.subTest(field=field),
                self.assertRaisesRegex(ValueError, expected),
            ):
                load_hushpatch(path)

    def test_hushpatch_shape_validation_and_fixed_level_histogram(self):
        for name, content, message in (
            ("words", 'word = "bad"', "word must be a list"),
            ("item", "word = [1]", "word items must be tables"),
            (
                "match",
                '[[word]]\ntext = "alpha"\nmatch = 1\n',
                "match must be a string",
            ),
            (
                "level",
                '[[word]]\ntext = "alpha"\nmatch = "word"\nlevel = 1\n',
                "level must be a string",
            ),
            (
                "table",
                '[[word]]\ntext = "alpha"\nmatch = "word"\n[innocent]\nphrases = "bad"\n',
                "phrase table values must be lists",
            ),
        ):
            with self.subTest(name=name):
                path = self.write(f"bad-shape-{name}.toml", content)
                with self.assertRaisesRegex(ValueError, message):
                    load_hushpatch(path)
        path = self.write(
            "other-level.toml",
            '[[word]]\ntext = "alpha"\nmatch = "word"\nlevel = "PRIVATE-LEVEL"\n',
        )
        report = describe_hushpatch(path)
        self.assertEqual(report["native_severity_counts"], {"other": 1})
        self.assertNotIn("PRIVATE-LEVEL", str(report))


if __name__ == "__main__":
    unittest.main()
