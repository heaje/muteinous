import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import corpus
import review_sample
import score
from matcher import find
from model import Catalog, Entry


def catalog(*entries, exclusions=()):
    return Catalog("synthetic", "1", tuple(entries), tuple(exclusions))


class MatcherTests(unittest.TestCase):
    def test_unicode_offsets_and_casefold(self):
        cat = catalog(Entry("a", "café", "whole"), Entry("b", "strasse", "whole"))
        self.assertEqual(
            [(m.start, m.end) for m in find(cat, "e\u0301 café Straße")],
            [(3, 7), (8, 14)],
        )
        astral = find(catalog(Entry("a", "abc", "whole")), "😀 abc")
        self.assertEqual((astral[0].start, astral[0].end), (2, 5))
        sharp_s = find(catalog(Entry("s", "strasse", "whole")), "Straße")
        self.assertEqual((sharp_s[0].start, sharp_s[0].end), (0, 6))

    def test_apostrophe_hyphen_variants_and_stem_rules(self):
        cat = catalog(
            Entry("a", "abc", "whole", variants=("abc's",)), Entry("s", "abc", "stem")
        )
        self.assertEqual(
            [(m.entry_id, m.start, m.end) for m in find(cat, "x-abc's abcx zabc")],
            [("a", 2, 7), ("s", 8, 12)],
        )
        self.assertEqual(
            [
                (m.start, m.end)
                for m in find(catalog(Entry("u", "foo", "whole")), "foo-bar foo'bar")
            ],
            [(0, 3)],
        )
        self.assertEqual(
            [
                (m.start, m.end)
                for m in find(catalog(Entry("u", "foo", "whole")), "foo\u2019bar")
            ],
            [],
        )
        self.assertEqual(
            [
                (m.start, m.end)
                for m in find(
                    catalog(Entry("u", "foo\u2019bar", "whole")), "foo\u2019bar"
                )
            ],
            [(0, 7)],
        )
        curly_variant = catalog(Entry("u", "foo", "whole", variants=("foo\u2019bar",)))
        self.assertEqual(
            [(m.start, m.end) for m in find(curly_variant, "foo\u2019bar")], [(0, 7)]
        )
        self.assertEqual(
            [
                (m.start, m.end)
                for m in find(
                    catalog(Entry("s", "abc", "stem")), "abc abcs abcing xabc abc-x"
                )
            ],
            [(0, 3), (4, 8), (9, 15), (21, 24)],
        )

    def test_phrase_exclusion_precedence_and_repeats(self):
        cat = catalog(
            Entry("short", "abc", "whole"),
            Entry("long", "abc def", "phrase"),
            Entry("later", "abc", "whole"),
            exclusions=("abc def",),
        )
        self.assertEqual(
            [(m.entry_id, m.start, m.end) for m in find(cat, "abc def abc")],
            [("short", 8, 11)],
        )
        repeated = find(catalog(Entry("a", "foo", "whole")), "foo foo")
        self.assertEqual([(m.start, m.end) for m in repeated], [(0, 3), (4, 7)])
        phrases = catalog(Entry("p", "foo bar", "phrase"))
        self.assertEqual(
            [(m.start, m.end) for m in find(phrases, "FOO \t\nbar")], [(0, 9)]
        )
        overlap = catalog(
            Entry("first", "abc", "whole"),
            Entry("second", "abc", "whole"),
            Entry("long", "abc def", "phrase"),
        )
        self.assertEqual(
            [(m.entry_id, m.start, m.end) for m in find(overlap, "abc def")],
            [("long", 0, 7)],
        )
        tie = catalog(Entry("first", "abc", "whole"), Entry("second", "abc", "whole"))
        self.assertEqual(find(tie, "abc")[0].entry_id, "first")
        self.assertEqual(find(tie, "abc"), find(tie, "abc"))

    def test_entry_and_global_exclusion_scope(self):
        scoped = catalog(
            Entry("excluded", "abc", "whole", exclusions=("abc def",)),
            Entry("other", "abc", "whole"),
        )
        self.assertEqual(
            [(m.entry_id, m.start) for m in find(scoped, "abc def")], [("other", 0)]
        )
        global_exclusion = catalog(
            Entry("first", "abc", "whole"),
            Entry("second", "abc", "whole"),
            exclusions=("abc def",),
        )
        self.assertEqual(find(global_exclusion, "abc def"), [])

    def test_stem_only_matches_at_word_start(self):
        stem = catalog(Entry("s", "abc", "stem"))
        self.assertEqual(
            [(m.start, m.end) for m in find(stem, "abcx xabc abc")],
            [(0, 4), (10, 13)],
        )


class ReviewSampleTests(unittest.TestCase):
    def setUp(self):
        self.rows = [
            {
                "id": f"id-{index}",
                "family": ("T1", "T3", "T4")[index % 3],
                "split": "dev" if index % 2 == 0 else "test",
                "category": "deity",
                "tier": "mild",
                "regions": ["us"],
                "term": f"token-{index}",
            }
            for index in range(12)
        ]

    def test_excluded_ids_are_removed_from_pool(self):
        included, sampled, excluded_count = review_sample.select_sample(
            self.rows, 9402, 5, excluded_ids={"id-0", "unknown"}
        )
        sampled_ids = {row["id"] for row in sampled}
        self.assertEqual(included, [])
        self.assertEqual(len(sampled), 5)
        self.assertNotIn("id-0", sampled_ids)
        self.assertEqual(excluded_count, 1)

    def test_included_items_are_first_and_count_against_n(self):
        included, sampled, excluded_count = review_sample.select_sample(
            self.rows,
            9402,
            4,
            excluded_ids={"id-0", "id-7"},
            included_ids=["id-7", "id-2"],
        )
        self.assertEqual([row["id"] for row in included], ["id-7", "id-2"])
        self.assertEqual(len(included) + len(sampled), 4)
        self.assertNotIn("id-0", [row["id"] for row in sampled])
        self.assertEqual(excluded_count, 1)
        rendered = review_sample.markdown(included + sampled, included)
        self.assertTrue(rendered.startswith("## Changed items"))
        self.assertLess(rendered.index("| id-7 |"), rendered.index("## Sampled items"))

    def test_include_over_n_keeps_all_and_samples_nothing(self):
        included, sampled, _ = review_sample.select_sample(
            self.rows, 9402, 2, included_ids=["id-1", "id-2", "id-3"]
        )
        self.assertEqual([row["id"] for row in included], ["id-1", "id-2", "id-3"])
        self.assertEqual(sampled, [])

    def test_include_and_exclude_selection_is_deterministic(self):
        args = {
            "excluded_ids": {"id-0", "id-4"},
            "included_ids": ["id-9", "id-2"],
        }
        first = review_sample.select_sample(self.rows, 9402, 7, **args)
        second = review_sample.select_sample(self.rows, 9402, 7, **args)
        self.assertEqual(first, second)


class CorpusTests(unittest.TestCase):
    def item(self, **changes):
        family = changes.get("family", "T1")
        content_key = "text" if family in ("T2", "T3", "T5") else "term"
        row = {
            "id": "id",
            "family": family,
            "split": "dev",
            content_key: "abc",
            "span": None,
            "expected": "contextual" if family == "T4" else "match",
            "category": "deity" if family == "T1" else None,
            "tier": "mild" if family == "T1" else None,
            "regions": [] if family == "T3" else ["us"],
            "objectionable_in_regions": ["us"] if family == "T1" else [],
            "expected_preset": "strict" if family == "T1" else None,
            "contextual": True if family == "T4" else None,
            "subtype": "term",
            "notes": "",
            "underdetermined": False,
        }
        if family == "T2":
            row["base_id"] = "base"
        row.update(changes)
        return row

    def test_isolated_cli_entry_points(self):
        family_data = (
            ("T1", "t1_coverage.jsonl", dict(id="base", term="abc")),
            (
                "T2",
                "t2_variants.jsonl",
                dict(
                    id="variant",
                    text="abc2",
                    base_id="base",
                    category="deity",
                    tier="mild",
                    objectionable_in_regions=["us"],
                    expected_preset="strict",
                ),
            ),
            (
                "T3",
                "t3_false_positives.jsonl",
                dict(
                    id="word",
                    text="xyz",
                    expected="no-match",
                    category=None,
                    tier=None,
                    regions=[],
                    objectionable_in_regions=[],
                    expected_preset=None,
                    subtype="scunthorpe",
                ),
            ),
            (
                "T4",
                "t4_ambiguity.jsonl",
                dict(
                    id="context",
                    term="context",
                    category="deity",
                    tier="mild",
                    expected_preset="strict",
                    objectionable_in_regions=["us"],
                    subtype="deity-use",
                ),
            ),
            (
                "T5",
                "t5_phrases.jsonl",
                dict(
                    id="phrase",
                    text="phrase here",
                    span=[0, 11],
                    expected={"target": "phrase", "target_span": [0, 11]},
                    category="profanity-mild",
                    tier="mild",
                    regions=["us"],
                    objectionable_in_regions=["us"],
                    expected_preset="strict",
                    subtype="exclamation",
                ),
            ),
            (
                "T8",
                "t8_cross_region.jsonl",
                dict(
                    id="regional",
                    term="regional",
                    category=None,
                    tier="moderate",
                    objectionable_in_regions=["uk"],
                    expected_preset="moderate",
                    subtype="us-benign-uk-objectionable",
                ),
            ),
        )
        rows = [
            self.item(family=family, **changes) for family, _, changes in family_data
        ]
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for (_, filename, _), row in zip(family_data, rows):
                (root / filename).write_text(json.dumps(row) + "\n", encoding="utf-8")

            sample_script = Path(review_sample.__file__).resolve()
            output_directory = root / "outputs"
            exclude_path = root / "inputs" / "previous.jsonl"
            exclude_path.parent.mkdir(parents=True)
            exclude_path.write_text(json.dumps(rows[2]) + "\n", encoding="utf-8")
            outputs = [
                output_directory / "sample-a.md",
                output_directory / "sample-b.md",
            ]
            for output in outputs:
                result = subprocess.run(
                    [
                        sys.executable,
                        "-I",
                        str(sample_script),
                        "--dir",
                        str(root),
                        "--seed",
                        "9401",
                        "--n",
                        "4",
                        "--exclude-jsonl",
                        str(exclude_path),
                        "--include-ids",
                        "base",
                        "--out",
                        str(output),
                    ],
                    capture_output=True,
                    text=True,
                    check=False,
                )
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertTrue(output.is_file())
                self.assertTrue(output.with_suffix(".jsonl").is_file())
            self.assertEqual(outputs[0].read_bytes(), outputs[1].read_bytes())
            self.assertEqual(
                outputs[0].with_suffix(".jsonl").read_bytes(),
                outputs[1].with_suffix(".jsonl").read_bytes(),
            )
            selected_rows = [
                json.loads(line)
                for line in outputs[0]
                .with_suffix(".jsonl")
                .read_text(encoding="utf-8")
                .splitlines()
            ]
            self.assertEqual(len(selected_rows), 4)
            self.assertEqual(selected_rows[0]["id"], "base")
            self.assertNotIn("word", [row["id"] for row in selected_rows])
            self.assertTrue(
                outputs[0].read_text(encoding="utf-8").startswith("## Changed items")
            )
            include_path = root / "inputs" / "included.txt"
            include_path.write_text("context\n", encoding="utf-8")
            include_output = output_directory / "include-file.md"
            result = subprocess.run(
                [
                    sys.executable,
                    "-I",
                    str(sample_script),
                    "--dir",
                    str(root),
                    "--n",
                    "2",
                    "--include-file",
                    str(include_path),
                    "--out",
                    str(include_output),
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            first_selected = json.loads(
                include_output.with_suffix(".jsonl")
                .read_text(encoding="utf-8")
                .splitlines()[0]
            )
            self.assertEqual(first_selected["id"], "context")

            corpus_script = Path(corpus.__file__).resolve()
            result = subprocess.run(
                [
                    sys.executable,
                    "-I",
                    str(corpus_script),
                    "--dir",
                    str(root),
                    "--stats-markdown",
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(result.returncode, 1, result.stderr)
            self.assertIn("| Family | Split | Count |", result.stdout)
            self.assertIn("### Row digests", result.stdout)
            self.assertIn("| TEST rows SHA-256 |", result.stdout)
            self.assertIn("### T3 benign-sentence token counts", result.stdout)
            self.assertNotIn("| context |", result.stdout + result.stderr)
            self.assertIn("unapproved_shortfalls=", result.stderr)

    def test_schema_and_expected_preset_validation(self):
        report = corpus.validate_report([self.item()], strict_minima=False)
        self.assertEqual(report["format_problems"], [])
        self.assertEqual(report["problems"], [])
        self.assertEqual(report["shortfalls"], [])
        problems = corpus.validate(
            [self.item(expected="bad", expected_preset="none")], strict_minima=False
        )
        self.assertTrue(any("expected value" in p for p in problems))
        self.assertTrue(any("expected_preset" in p for p in problems))

    def test_family_consistency_rules_accept_valid_rows(self):
        t1 = self.item(id="base", term="alpha")
        t1_decoy = self.item(
            id="decoy",
            term="alphabet",
            expected="no-match",
            category=None,
            tier=None,
            objectionable_in_regions=[],
            expected_preset="none",
            subtype="decoy",
        )
        t2 = self.item(
            id="variant",
            family="T2",
            text="alpha2",
            base_id="base",
            category="deity",
            tier="mild",
            objectionable_in_regions=["us"],
            expected_preset="strict",
        )
        t3 = self.item(
            id="t3",
            family="T3",
            text="xyz",
            expected="no-match",
            category=None,
            tier=None,
            regions=[],
            objectionable_in_regions=[],
            expected_preset=None,
            subtype="name",
        )
        t4 = self.item(
            id="t4",
            family="T4",
            term="beta",
            expected="contextual",
            category="deity",
            tier="mild",
            objectionable_in_regions=["uk"],
            expected_preset="strict",
            contextual=True,
        )
        t5_phrase = self.item(
            id="t5-phrase",
            family="T5",
            text="gamma delta",
            span=[0, 11],
            expected={"target": "phrase", "target_span": [0, 11]},
            category="profanity-mild",
            tier="mild",
            objectionable_in_regions=["us"],
            expected_preset="strict",
        )
        t5_word = dict(
            t5_phrase,
            id="t5-word",
            text="gamma delta",
            span=[0, 11],
            expected={"target": "word", "target_span": [0, 5]},
        )
        t8 = self.item(
            id="t8",
            family="T8",
            term="epsilon",
            category=None,
            tier="moderate",
            objectionable_in_regions=["uk"],
            expected_preset="moderate",
            subtype="us-benign-uk-objectionable",
        )
        rows = [t1, t1_decoy, t2, t3, t4, t5_phrase, t5_word, t8]
        report = corpus.validate_report(rows, strict_minima=False)
        self.assertEqual(report["problems"], [])

    def test_positive_family_required_fields_report_item_id(self):
        valid_rows = (
            ("T1", self.item(id="t1", term="alpha")),
            (
                "T4",
                self.item(
                    id="t4",
                    family="T4",
                    term="beta",
                    category="deity",
                    tier="mild",
                    objectionable_in_regions=["us"],
                    expected_preset="strict",
                ),
            ),
            (
                "T5",
                self.item(
                    id="t5",
                    family="T5",
                    text="gamma",
                    span=[0, 5],
                    expected={"target": "phrase", "target_span": [0, 5]},
                    category="profanity-mild",
                    tier="mild",
                    objectionable_in_regions=["us"],
                    expected_preset="strict",
                ),
            ),
            (
                "T8",
                self.item(
                    id="t8",
                    family="T8",
                    term="delta",
                    category=None,
                    tier="moderate",
                    objectionable_in_regions=["uk"],
                    expected_preset="moderate",
                    subtype="us-benign-uk-objectionable",
                ),
            ),
        )
        for family, row in valid_rows:
            with self.subTest(family=family):
                self.assertEqual(
                    corpus.validate_report([row], strict_minima=False)["problems"],
                    [],
                )
                violations = (
                    ("tier", None),
                    ("objectionable_in_regions", []),
                    ("expected_preset", None),
                )
                if family in ("T1", "T4", "T5"):
                    violations += (("category", None),)
                for field, invalid in violations:
                    with self.subTest(family=family, field=field):
                        bad_row = dict(row, id=f"{family}-{field}", **{field: invalid})
                        errors = corpus.validate_report([bad_row], strict_minima=False)[
                            "problems"
                        ]
                        self.assertTrue(
                            any(
                                error.startswith(f"{bad_row['id']}:")
                                for error in errors
                            ),
                            errors,
                        )

    def test_t1_decoy_required_values_and_t3_null_fields(self):
        decoy = self.item(
            id="decoy",
            expected="no-match",
            category=None,
            tier=None,
            objectionable_in_regions=[],
            expected_preset="none",
            subtype="decoy",
        )
        self.assertEqual(
            corpus.validate_report([decoy], strict_minima=False)["problems"], []
        )
        for field, invalid in (
            ("category", "deity"),
            ("tier", "mild"),
            ("objectionable_in_regions", ["us"]),
            ("expected_preset", "strict"),
        ):
            with self.subTest(decoy_field=field):
                bad = dict(decoy, id=f"decoy-{field}", **{field: invalid})
                errors = corpus.validate_report([bad], strict_minima=False)["problems"]
                self.assertTrue(
                    any(
                        error.startswith(f"{bad['id']}: T1 decoy {field}")
                        for error in errors
                    ),
                    errors,
                )

        t3 = self.item(
            id="t3",
            family="T3",
            text="xyz",
            expected="no-match",
            category=None,
            tier=None,
            regions=[],
            objectionable_in_regions=[],
            expected_preset=None,
            subtype="name",
        )
        self.assertEqual(
            corpus.validate_report([t3], strict_minima=False)["problems"], []
        )
        for field, invalid in (
            ("category", "deity"),
            ("tier", "mild"),
            ("expected_preset", "strict"),
            ("objectionable_in_regions", ["us"]),
        ):
            with self.subTest(t3_field=field):
                bad = dict(t3, id=f"t3-{field}", **{field: invalid})
                errors = corpus.validate_report([bad], strict_minima=False)["problems"]
                self.assertTrue(
                    any(
                        error.startswith(f"{bad['id']}: T3 {field}") for error in errors
                    ),
                    errors,
                )

    def test_matching_t2_copies_non_null_base_metadata(self):
        base = self.item(id="base", term="alpha")
        variant = self.item(
            id="variant",
            family="T2",
            text="alpha2",
            base_id="base",
            category="deity",
            tier="mild",
            objectionable_in_regions=["us"],
            expected_preset="strict",
        )
        self.assertEqual(
            corpus.validate_report([base, variant], strict_minima=False)["problems"],
            [],
        )
        for field, invalid in (
            ("category", "profanity-mild"),
            ("tier", "moderate"),
            ("expected_preset", "moderate"),
            ("objectionable_in_regions", ["uk"]),
        ):
            with self.subTest(t2_field=field):
                bad = dict(variant, id=f"variant-{field}", **{field: invalid})
                errors = corpus.validate_report([base, bad], strict_minima=False)[
                    "problems"
                ]
                self.assertTrue(
                    any(
                        error.startswith(f"{bad['id']}: matching T2 {field}")
                        for error in errors
                    ),
                    errors,
                )
        missing = dict(variant, id="variant-missing", expected_preset=None)
        errors = corpus.validate_report([base, missing], strict_minima=False)[
            "problems"
        ]
        self.assertTrue(
            any(
                error.startswith("variant-missing: matching T2 requires non-null")
                for error in errors
            ),
            errors,
        )
        for field, invalid in (
            ("category", None),
            ("tier", None),
            ("objectionable_in_regions", []),
        ):
            with self.subTest(t2_missing=field):
                bad = dict(variant, id=f"variant-missing-{field}", **{field: invalid})
                errors = corpus.validate_report([base, bad], strict_minima=False)[
                    "problems"
                ]
                required_text = (
                    "requires non-empty"
                    if field == "objectionable_in_regions"
                    else f"requires non-null {field}"
                )
                self.assertTrue(
                    any(
                        error.startswith(f"{bad['id']}: matching T2 {required_text}")
                        for error in errors
                    ),
                    errors,
                )

    def test_t5_target_span_equals_span_only_for_phrase(self):
        phrase = self.item(
            id="phrase",
            family="T5",
            text="gamma delta",
            span=[0, 11],
            expected={"target": "phrase", "target_span": [0, 11]},
            category="profanity-mild",
            tier="mild",
            objectionable_in_regions=["us"],
            expected_preset="strict",
        )
        word = dict(
            phrase,
            id="word",
            expected={"target": "word", "target_span": [0, 5]},
        )
        for row in (phrase, word):
            with self.subTest(row=row["id"]):
                self.assertEqual(
                    corpus.validate_report([row], strict_minima=False)["problems"], []
                )
        phrase_bad = dict(
            phrase,
            id="phrase-bad",
            expected={"target": "phrase", "target_span": [0, 5]},
        )
        word_bad = dict(
            word,
            id="word-bad",
            expected={"target": "word", "target_span": [0, 11]},
        )
        for row in (phrase_bad, word_bad):
            with self.subTest(row=row["id"]):
                errors = corpus.validate_report([row], strict_minima=False)["problems"]
                self.assertTrue(
                    any(error.startswith(f"{row['id']}:") for error in errors),
                    errors,
                )

    def test_duplicate_and_cross_split_validation(self):
        first = self.item()
        second = self.item(split="test")
        problems = corpus.validate([first, second], strict_minima=False)
        self.assertTrue(any("both splits" in p for p in problems))
        self.assertTrue(any("duplicate id" in p for p in problems))

    def test_t3_real_subtype_minima(self):
        rows = []
        subtype_counts = {
            "scunthorpe": (180, 108),
            "name": (60, 36),
            "compound": (65, 39),
            "benign-sentence": (165, 120),
        }
        for subtype, (total, test_count) in subtype_counts.items():
            for index in range(total):
                split = "test" if index < test_count else "dev"
                content = (
                    "quiet " * 18 + f"sentence{index}"
                    if subtype == "benign-sentence"
                    else f"token{subtype}{index}"
                )
                rows.append(
                    self.item(
                        id=f"{subtype}-{index}",
                        family="T3",
                        split=split,
                        text=content,
                        expected="no-match",
                        category=None,
                        tier=None,
                        regions=[],
                        objectionable_in_regions=[],
                        expected_preset=None,
                        subtype=subtype,
                    )
                )
        report = corpus.validate_report(rows)
        self.assertFalse(
            [problem for problem in report["shortfalls"] if problem.startswith("T3:")]
        )

    def test_t3_documented_minima_do_not_add_subtype_quotas(self):
        row = self.item(
            id="scun",
            family="T3",
            split="test",
            text="abc",
            expected="no-match",
            category=None,
            tier=None,
            regions=[],
            objectionable_in_regions=[],
            expected_preset=None,
            subtype="scunthorpe",
        )
        report = corpus.validate_report([row])
        self.assertIn("T3: word-level items below 300", report["shortfalls"])
        self.assertIn("T3: benign sentences below 150", report["shortfalls"])
        self.assertIn("T3: TEST benign sentences below 100", report["shortfalls"])
        self.assertNotIn("T3: scunthorpe items below 150", report["shortfalls"])
        self.assertNotIn("T3: DEV share below 25% for scunthorpe", report["shortfalls"])

    def test_t3_requires_3000_benign_tokens_across_corpus_and_2000_test(self):
        rows = [
            self.item(
                id=f"sentence-{split}-{index}",
                family="T3",
                split=split,
                text="word " * (19 if split == "test" else 9),
                expected="no-match",
                category=None,
                tier=None,
                regions=[],
                objectionable_in_regions=[],
                expected_preset=None,
                subtype="benign-sentence",
            )
            for split, count in (("dev", 120), ("test", 100))
            for index in range(count)
        ]
        report = corpus.validate_report(rows)
        self.assertIn(
            "T3: corpus benign-sentence tokens below 3000", report["shortfalls"]
        )
        self.assertIn(
            "T3: TEST benign-sentence tokens below 2000", report["shortfalls"]
        )
        rows = [
            dict(row, text="word " * (20 if row["split"] == "test" else 10))
            for row in rows
        ]
        report = corpus.validate_report(rows)
        self.assertNotIn(
            "T3: corpus benign-sentence tokens below 3000", report["shortfalls"]
        )
        self.assertNotIn(
            "T3: TEST benign-sentence tokens below 2000", report["shortfalls"]
        )

    def test_t8_direction_subtype_is_required_and_consistent(self):
        base = self.item(
            id="direction",
            family="T8",
            term="directional",
            category=None,
            tier="moderate",
            objectionable_in_regions=["uk"],
            expected_preset="moderate",
            subtype="us-benign-uk-objectionable",
        )
        self.assertEqual(
            corpus.validate_report([base], strict_minima=False)["problems"], []
        )
        wrong_subtype = dict(base, subtype="unknown-direction")
        self.assertTrue(
            any(
                "invalid T8 direction subtype" in error
                for error in corpus.validate_report(
                    [wrong_subtype], strict_minima=False
                )["problems"]
            )
        )
        inconsistent = dict(base, objectionable_in_regions=["us"])
        self.assertTrue(
            any(
                "T8 direction subtype inconsistent" in error
                for error in corpus.validate_report(
                    [inconsistent], strict_minima=False
                )["problems"]
            )
        )
        opposite = dict(
            base,
            objectionable_in_regions=["us"],
            subtype="uk-benign-us-objectionable",
        )
        self.assertEqual(
            corpus.validate_report([opposite], strict_minima=False)["problems"], []
        )

    def test_casefolded_cross_split_terms_are_errors(self):
        t1 = self.item(id="t1", term="abc", split="dev")
        t4 = self.item(
            id="t4",
            family="T4",
            term="ABC",
            split="test",
            category="deity",
            tier="mild",
            expected="contextual",
            contextual=True,
            expected_preset="strict",
        )
        report = corpus.validate_report([t1, t4], strict_minima=False)
        self.assertTrue(
            any("occurs in multiple splits" in error for error in report["problems"])
        )

    def test_t8_disjointness_and_t3_word_term_overlap_errors(self):
        t1 = self.item(id="t1", term="abc")
        t8 = self.item(
            id="t8",
            family="T8",
            term="ABC",
            category=None,
            tier=None,
            expected_preset=None,
            subtype="us-benign-uk-objectionable",
        )
        report = corpus.validate_report([t1, t8])
        self.assertTrue(
            any(
                "T8 must be disjoint from T1 and T3" in error
                for error in report["problems"]
            ),
            report,
        )
        self.assertTrue(
            any(
                "SHORTFALL (counts only per protocol)" in item
                for item in report["informational"]
            )
        )
        test_only_t8 = dict(t8, id="t8-test", term="xyz", split="test")
        report = corpus.validate_report([test_only_t8])
        self.assertIn("T8: DEV share below 25%", report["shortfalls"])

        t3 = self.item(
            id="t3",
            family="T3",
            text="abc",
            expected="no-match",
            category=None,
            tier=None,
            regions=[],
            objectionable_in_regions=[],
            expected_preset=None,
            subtype="name",
        )
        report = corpus.validate_report([t1, t3], strict_minima=False)
        self.assertTrue(
            any(
                "T3 word-level text must be disjoint" in error
                for error in report["problems"]
            )
        )

    def test_t1_t4_metadata_mismatch_is_error_and_matching_overlap_is_silent(self):
        t1 = self.item(id="t1", term="abc")
        t4 = self.item(
            id="t4",
            family="T4",
            term="ABC",
            category="deity",
            tier="strong",
            expected="contextual",
            contextual=True,
            expected_preset="light",
        )
        report = corpus.validate_report([t1, t4], strict_minima=False)
        self.assertTrue(
            any(
                "T1/T4 metadata mismatch" in error and "tier" in error
                for error in report["problems"]
            ),
            report,
        )

        matching_t4 = dict(
            t4,
            tier="mild",
            objectionable_in_regions=["us"],
            expected_preset="strict",
        )
        report = corpus.validate_report([t1, matching_t4], strict_minima=False)
        self.assertEqual(report["problems"], [])
        self.assertEqual(report["informational"], ["Allowed T1/T4 overlaps: 1"])

    def test_sentence_whole_word_collision_only(self):
        t1 = self.item(id="t1", term="abc")
        safe_sentence = self.item(
            id="safe",
            family="T3",
            text="xabcy",
            expected="no-match",
            category=None,
            tier=None,
            regions=[],
            objectionable_in_regions=[],
            expected_preset=None,
            subtype="benign-sentence",
        )
        report = corpus.validate_report([t1, safe_sentence], strict_minima=False)
        self.assertFalse(
            any("whole-word catalog term" in p for p in report["problems"])
        )

        colliding_sentence = dict(safe_sentence, id="collision", text="xyz abc, safe")
        report = corpus.validate_report([t1, colliding_sentence], strict_minima=False)
        self.assertIn(
            "collision: T3 benign sentence contains whole-word catalog term 'abc'",
            report["problems"],
        )

    def test_t2_base_reference_validation(self):
        base = self.item()
        variant = self.item(id="v", family="T2", base_id="missing", text="form")
        variant.pop("term", None)
        problems = corpus.validate([base, variant], strict_minima=False)
        self.assertTrue(any("base_id does not exist" in p for p in problems))

    def test_region_span_and_t5_target_failures(self):
        invalid = self.item(regions=["usa"], span=[1, 9])
        problems = corpus.validate([invalid], strict_minima=False)
        self.assertTrue(any("region stratum" in p for p in problems))
        self.assertTrue(any("span" in p for p in problems))
        t3 = self.item(
            family="T3",
            text="harmless",
            category=None,
            tier=None,
            regions=[],
            objectionable_in_regions=["us"],
            expected_preset=None,
            subtype="name",
        )
        self.assertTrue(
            any(
                "T3 objectionable_in_regions must be []" in problem
                for problem in corpus.validate([t3], strict_minima=False)
            )
        )

        phrase = self.item(
            id="phrase",
            family="T5",
            text="foo bar",
            span=[0, 7],
            expected={"target": "word", "target_span": [0, 99]},
        )
        problems = corpus.validate([phrase], strict_minima=False)
        self.assertTrue(any("target_span" in p for p in problems))

    def test_missing_families_are_visible(self):
        with tempfile.TemporaryDirectory() as directory:
            with self.assertWarns(RuntimeWarning):
                _, problems = corpus.load_corpus(Path(directory), strict_minima=False)
            self.assertTrue(any("missing corpus families" in p for p in problems))

    def test_load_corpus_report_keeps_t8_shortfalls_separate_from_hard_problems(self):
        rows = [
            self.item(id="same-dev", family="T8", term="same", split="dev"),
            self.item(id="same-test", family="T8", term="same", split="test"),
            self.item(id="test-2", family="T8", term="other-2", split="test"),
            self.item(id="test-3", family="T8", term="other-3", split="test"),
            self.item(id="test-4", family="T8", term="other-4", split="test"),
        ]
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / corpus.REQUIRED_FILES[-1]
            path.write_text(
                "".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8"
            )
            with self.assertWarns(RuntimeWarning):
                loaded, report = corpus.load_corpus(
                    Path(directory), strict_minima=True, return_report=True
                )
        self.assertEqual(loaded, rows)
        self.assertTrue(
            any(
                "identical content occurs in both splits" in problem
                for problem in report["problems"]
            )
        )
        self.assertIn("T8: total below 120", report["shortfalls"])
        self.assertIn("T8: DEV share below 25%", report["shortfalls"])
        self.assertEqual(corpus.unapproved_shortfalls(report["shortfalls"]), [])

    def test_t8_only_approved_exact_size_share_shortfalls_are_tolerated(self):
        self.assertEqual(
            corpus.unapproved_shortfalls(
                ["T8: total below 120", "T8: DEV share below 25%"]
            ),
            [],
        )
        self.assertEqual(
            corpus.unapproved_shortfalls(
                [
                    "T8: total below 120 ",
                    "T8: underdetermined share above 5%",
                    "T1: total below 400",
                ]
            ),
            [
                "T8: total below 120 ",
                "T8: underdetermined share above 5%",
                "T1: total below 400",
            ],
        )

    def test_t1_test_positive_category_and_tier_minima_are_checked(self):
        rows = [
            self.item(
                id=f"positive-{index}",
                term=f"term-{index}",
                split="test",
                expected="match",
                category="deity",
                tier="mild",
            )
            for index in range(39)
        ]
        report = corpus.validate_report(rows, strict_minima=True)
        self.assertIn("T1: TEST category=deity below 40", report["shortfalls"])
        self.assertIn("T1: TEST tier=mild below 40", report["shortfalls"])

    def test_real_ordered_family_sample_loads_and_validates(self):
        rows = [
            self.item(
                id="t1",
                term="abc",
                category="deity",
                tier="mild",
                regions=["shared"],
                objectionable_in_regions=["uk", "us"],
                expected_preset="strict",
                subtype="oath",
            ),
            self.item(
                id="t2",
                family="T2",
                text="abc2",
                base_id="t1",
                category="deity",
                tier="mild",
                regions=["shared"],
                objectionable_in_regions=["uk", "us"],
                expected_preset="strict",
                subtype="variant",
            ),
            self.item(
                id="t3",
                family="T3",
                text="abc3",
                expected="no-match",
                category=None,
                tier=None,
                regions=[],
                objectionable_in_regions=[],
                expected_preset=None,
                subtype="scunthorpe",
            ),
            self.item(
                id="t4",
                family="T4",
                term="abc4",
                category="deity",
                tier="mild",
                regions=["shared"],
                objectionable_in_regions=["uk", "us"],
                expected_preset="strict",
                expected="contextual",
                contextual=True,
                subtype="deity-use",
            ),
            self.item(
                id="t5",
                family="T5",
                text="abc5",
                span=[0, 4],
                expected={"target": "phrase", "target_span": [0, 4]},
                category="profanity-mild",
                tier="mild",
                regions=["shared"],
                objectionable_in_regions=["uk", "us"],
                expected_preset="strict",
                subtype="exclamation",
            ),
            self.item(
                id="t8",
                family="T8",
                term="abc8",
                category=None,
                tier="moderate",
                regions=["shared"],
                objectionable_in_regions=["uk"],
                expected_preset="moderate",
                subtype="us-benign-uk-objectionable",
            ),
        ]
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "sample.jsonl"
            path.write_text(
                "".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8"
            )
            loaded = corpus.load_jsonl(path)
        report = corpus.validate_report(loaded, strict_minima=False)
        self.assertEqual(report["format_problems"], [])
        self.assertEqual(report["problems"], [])

    def test_real_fixture_directory_has_no_format_problems(self):
        rows = []
        for path in corpus.DEFAULT_DIR.glob("*.jsonl"):
            rows.extend(corpus.load_jsonl(path))
        report = corpus.validate_report(rows, strict_minima=False)
        self.assertEqual(report["format_problems"], [])


class ScoreTests(unittest.TestCase):
    def test_wilson_reference(self):
        interval = score.wilson(5, 10)
        self.assertAlmostEqual(interval["low"], 0.2366, places=3)
        self.assertAlmostEqual(interval["high"], 0.7634, places=3)

    def test_aggregates_and_test_gate(self):
        cat = catalog(Entry("e", "abc", "whole", tier="strong", category="deity"))
        rows = [
            {
                "id": "x",
                "family": "T1",
                "split": "dev",
                "term": "abc",
                "span": [0, 3],
                "expected": "match",
                "tier": "strong",
                "category": "deity",
                "objectionable_in_regions": [],
            }
        ]
        result = score.score_catalog(cat, rows)
        self.assertEqual(result["families"]["T1"]["recall"]["strong"]["hits"], 1)
        self.assertEqual(result["over_censoring"]["us:light"]["over_censored"], 1)
        self.assertEqual(
            result["severity"]["tier_absent_matches"], result["severity"]["absent"]
        )
        false_positive = {
            "id": "word",
            "family": "T3",
            "split": "dev",
            "text": "abc",
            "subtype": "scunthorpe",
            "expected": "no-match",
        }
        fp = score.score_catalog(cat, [false_positive])
        self.assertEqual(fp["families"]["T3"]["word_false_positive"]["hits"], 1)
        with self.assertRaisesRegex(ValueError, "verified claimed execution context"):
            score.score_catalog(cat, rows, "test")
        recall = result["families"]["T1"]["recall"]["strong"]
        self.assertIsNone(recall["rate"])
        self.assertEqual(recall["wilson95"], {"low": None, "high": None})

    def test_t2_without_span_uses_the_whole_text_target(self):
        cat = catalog(Entry("e", "variant", "whole"))
        row = {
            "id": "variant",
            "family": "T2",
            "split": "dev",
            "text": "variant",
            "expected": "match",
            "base_id": "base",
        }
        result = score.score_catalog(cat, [row])
        self.assertEqual(result["families"]["T2"]["variants"]["matched"], 1)
        self.assertIsNone(result["families"]["T2"]["variants"]["rate"])

    def test_over_censoring_callout_is_reported_only_when_n_is_reportable(self):
        for count, reportable in ((39, False), (40, True)):
            rows = [
                {
                    "id": f"term-{index}",
                    "family": "T1",
                    "split": "dev",
                    "term": "term",
                    "expected": "match",
                    "objectionable_in_regions": [],
                }
                for index in range(count)
            ]
            # Unique terms keep the over-censoring denominator at the item count.
            for index, row in enumerate(rows):
                row["term"] = f"term{index}"
            candidate = catalog(
                *(
                    Entry(f"entry-{i}", f"term{i}", "whole", tier="strong")
                    for i in range(count)
                )
            )
            metric = score.score_catalog(candidate, rows)["over_censoring"]["us:light"]
            self.assertEqual(metric["reportable"], reportable)
            self.assertEqual(
                metric["over_5_percent_callout"], True if reportable else None
            )
            if not reportable:
                self.assertIsNone(metric["share"])

    def test_severity_ignores_t1_no_match_rows(self):
        cat = catalog(Entry("e", "term", "whole", tier="strong"))
        rows = [
            {
                "id": "decoy",
                "family": "T1",
                "split": "dev",
                "term": "term",
                "expected": "no-match",
                "tier": None,
            }
        ]
        self.assertEqual(score.score_catalog(cat, rows)["severity"]["compared"], 0)

    def test_scunthorpe_zero_rule_is_not_judged_without_rows(self):
        metrics = score.score_catalog(
            catalog(),
            [
                {
                    "id": "name",
                    "family": "T3",
                    "split": "dev",
                    "text": "safe",
                    "subtype": "name",
                }
            ],
        )["families"]["T3"]
        self.assertIsNone(metrics["scunthorpe_zero_rule"]["pass"])
        self.assertEqual(metrics["scunthorpe_zero_rule"]["status"], "not-judged")

    def test_t4_contextual_metrics_include_unmatched_rows(self):
        flagged = catalog(Entry("flagged", "token", "whole", contextual=True))
        rows = [
            {
                "id": "miss",
                "family": "T4",
                "split": "dev",
                "term": "unmatched",
                "expected": "contextual",
            },
            {
                "id": "false-positive",
                "family": "T4",
                "split": "dev",
                "term": "token",
                "expected": "unconditional",
            },
        ]
        metrics = score.score_catalog(flagged, rows)["families"]["T4"]
        self.assertIsNone(metrics["contextual_recall"])
        self.assertEqual(metrics["contextual_recall_n"], 1)
        self.assertIsNone(metrics["contextual_precision"])
        self.assertEqual(metrics["contextual_precision_n"], 1)
        self.assertFalse(metrics["contextual_flag_absent"])

    def test_t4_catalog_without_contextual_flags_reports_absent(self):
        cat = catalog(Entry("plain", "token", "whole"))
        rows = [
            {
                "id": "context",
                "family": "T4",
                "split": "dev",
                "term": "unmatched",
                "expected": "contextual",
            }
        ]
        metrics = score.score_catalog(cat, rows)["families"]["T4"]
        self.assertTrue(metrics["contextual_flag_absent"])
        self.assertIsNone(metrics["contextual_recall"])
        self.assertIsNone(metrics["contextual_precision"])

    def test_t3_metrics_use_corpus_subtypes_and_count_sentence_matches(self):
        cat = catalog(Entry("hit", "token", "whole"), Entry("second", "quiet", "whole"))
        rows = [
            {
                "id": "scun",
                "family": "T3",
                "split": "dev",
                "text": "token",
                "subtype": "scunthorpe",
            },
            {
                "id": "name",
                "family": "T3",
                "split": "dev",
                "text": "safe",
                "subtype": "name",
            },
            {
                "id": "sentence",
                "family": "T3",
                "split": "dev",
                "text": "quiet token safe",
                "subtype": "benign-sentence",
            },
        ]
        metrics = score.score_catalog(
            Catalog("synthetic", "1", cat.entries, ("excluded phrase",)), rows
        )["families"]["T3"]
        self.assertEqual(
            metrics["word_false_positive"], {"hits": 1, "n": 2, "rate": None}
        )
        self.assertEqual(metrics["matches_in_sentences"], 2)
        self.assertEqual(metrics["sentence_tokens"], 3)
        self.assertEqual(metrics["sentence_false_positives_per_1000_tokens"], 2000 / 3)
        self.assertEqual(metrics["scunthorpe"], {"hits": 1, "n": 1})
        self.assertEqual(
            metrics["scunthorpe_zero_rule"],
            {
                "hits": 1,
                "catalog_declares_exclusion": True,
                "pass": False,
                "status": "judged",
            },
        )

    def test_t3_sentence_rate_is_none_without_tokens(self):
        rows = [
            {
                "id": "sentence",
                "family": "T3",
                "split": "dev",
                "text": "",
                "subtype": "benign-sentence",
            }
        ]
        metrics = score.score_catalog(catalog(), rows)["families"]["T3"]
        self.assertIsNone(metrics["sentence_false_positives_per_1000_tokens"])
        self.assertEqual(metrics["matches_in_sentences"], 0)
        self.assertEqual(metrics["sentence_tokens"], 0)


class ReviewTests(unittest.TestCase):
    def test_seeded_sample_is_deterministic(self):
        rows = [
            {"id": str(i), "family": family, "split": "dev", "term": "abc"}
            for i, family in enumerate(("T1", "T3", "T4", "T5", "T8", "T2"))
        ]
        self.assertEqual(
            review_sample.sample(rows, 9401, 4), review_sample.sample(rows, 9401, 4)
        )
        self.assertEqual(len(review_sample.sample(rows, 9401, 4)), 4)


if __name__ == "__main__":
    unittest.main()
