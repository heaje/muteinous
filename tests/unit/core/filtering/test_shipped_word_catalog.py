"""Development tests for the project catalog, not qualification evidence."""

import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from typing import Any, cast
from urllib.parse import urlparse

from muteinous.core.filtering.effective import resolve
from muteinous.core.filtering.matching import Matcher
from muteinous.core.filtering.settings import GlobalSettings
from muteinous.core.filtering.word_catalog import (
    Entry,
    Profile,
    Variant,
    WordCatalog,
    _normal,
    _tokens,
)
from tests.unit.core.filtering.shipped_catalog_support import (
    PROVENANCE,
    REGIONS,
    ResearchMatcher,
    ShippedMatch,
    effective_regions,
    load_project_catalog,
)

ROOT = Path(__file__).parents[4]
BATCH5_FORMS = {
    "e0305": ("core", ("he-she", "he-shes")),
    "e0306": ("uk-ie", ("bumboy", "bumboys", "bum boy", "bum boys")),
    "e0307": ("uk-ie", ("batty boy", "batty boys", "batty man", "batty men")),
    "e0308": ("uk-ie", ("beef curtains",)),
    "e0309": ("uk-ie", ("punani",)),
    "e0310": ("uk-ie", ("bloodclaat",)),
    "e0311": ("uk-ie", ("chinky", "chinkies")),
    "e0312": ("uk-ie", ("fenian", "fenians")),
    "e0313": ("core", ("kafir", "kafirs")),
    "e0314": ("uk-ie", ("nonce", "nonces")),
    "e0315": ("za", ("naai", "naais", "naaied", "naaiing")),
    "e0316": ("za", ("hotnot", "hotnots")),
}

DATA = ROOT / "src/muteinous/core/filtering/data/word_catalog/catalog.json"
EDITORIAL_DOMAINS = {
    "cambridge.org",
    "collinsdictionary.com",
    "merriam-webster.com",
    "oed.com",
    "oxfordlearnersdictionaries.com",
    "dictionary.com",
    "ahdictionary.com",
    "macmillandictionary.com",
    "ldoceonline.com",
    "greensdictofslang.com",
    "dsae.co.za",
    "dchp.arts.ubc.ca",
}
ROUND2_EDITORIAL_LISTINGS = {"e0079", "e0125", "e0186", "e0192", "e0244"}
RESIDUAL_WIKTIONARY_ONLY = {
    "e0076": "No listed editorial dictionary supplied corroboration; retain contextual pending review.",
    "e0080": "No listed editorial dictionary supplied corroboration; retain contextual pending review.",
    "e0089": "No listed editorial dictionary supplied corroboration; retain contextual pending review.",
    "e0184": "No listed editorial dictionary supplied corroboration; retain contextual pending review.",
    "e0185": "No listed editorial dictionary supplied corroboration; retain contextual pending review.",
    "e0188": "No listed editorial dictionary supplied corroboration; retain contextual pending review.",
    "e0189": "No listed editorial dictionary supplied corroboration; retain contextual pending review.",
    "e0193": "No listed editorial dictionary supplied corroboration; retain contextual pending review.",
    "e0194": "No listed editorial dictionary supplied corroboration; retain contextual pending review.",
    "e0201": "No listed editorial dictionary supplied corroboration; retain contextual pending review.",
    "e0228": "No listed editorial dictionary supplied corroboration; retain contextual pending review.",
    "e0229": "No listed editorial dictionary supplied corroboration; retain contextual pending review.",
    "e0230": "No listed editorial dictionary supplied corroboration; retain contextual pending review.",
    "e0242": "No listed editorial dictionary supplied corroboration; retain contextual pending review.",
    "e0245": "No listed editorial dictionary supplied corroboration; retain contextual pending review.",
    "e0246": "No listed editorial dictionary supplied corroboration; retain contextual pending review.",
    "e0247": "No listed editorial dictionary supplied corroboration; retain contextual pending review.",
    "e0257": "No listed editorial dictionary supplied corroboration; retain contextual pending review.",
    "e0268": "No listed editorial dictionary supplied corroboration; retain contextual pending review.",
    "e0271": "No listed editorial dictionary supplied corroboration; retain contextual pending review.",
    "e0273": "No listed editorial dictionary supplied corroboration; retain contextual pending review.",
    "e0279": "Only a non-dictionary secondary article is cited; the entry remains contextual pending editorial lexicographic evidence.",
}
RETIRED_BATCH6 = {
    "e0043/v004",
    "e0097/v002",
    "e0010/v005",
    "e0010/v006",
    "e0010/v007",
    "e0010/v008",
    "e0010/v009",
}
DOWNGRADED_BATCH6 = {
    "e0076",
    "e0080",
    "e0089",
    "e0125",
    "e0140",
    "e0184",
    "e0185",
    "e0188",
    "e0189",
    "e0192",
    "e0193",
    "e0194",
    "e0201",
    "e0228",
    "e0229",
    "e0230",
    "e0232",
    "e0242",
    "e0245",
    "e0246",
    "e0247",
    "e0257",
    "e0268",
    "e0271",
    "e0273",
}
R2_FULL_SPAN_EXCEPTIONS = {
    "e0022": "deity name/exclamation: R4 keeps the complete expression as its target.",
    "e0059": "lexicalized noun compound: shit-disturber is not a carrier phrase.",
    "e0077": "#108 whole-phrase target: fuck off and its listed inflections are the swear phrase.",
    "e0084": "fixed epithet: shit-for-brains has no independently coarse constituent.",
    "e0112": "#108 whole-phrase target: christ on a bike is itself the swear phrase.",
    "e0114": "#108 whole-phrase target: the declared Jesus and holy-mother phrases are themselves the swear phrases.",
    "e0115": "#108 whole-phrase target: holy shit and holy fuck are themselves the swear phrases.",
    "e0139": "fixed slur compound: jungle-bunny is an epithet, not a carrier phrase.",
    "e0140": "fixed slur compound: porch-monkey is an epithet, not a carrier phrase.",
    "e0169": "lexicalized adjective compound: shit-kicking is not a particle phrase.",
    "e0211": "non-compositional idiom: meat-curtains has no independently coarse constituent.",
    "e0228": "fixed slur compound: spear-chucker is an epithet, not a carrier phrase.",
    "e0229": "fixed slur compound: camel-jockey is an epithet, not a carrier phrase.",
    "e0230": "fixed slur compound: curry-muncher is an epithet, not a carrier phrase.",
    "e0232": "fixed slur compound: nig-nog is an epithet, not a carrier phrase.",
    "e0250": "lexicalized noun compound: knob-end is not a particle phrase.",
    "e0253": "non-compositional idiom: wedding-tackle has no independently coarse constituent.",
    "e0262": "fixed slur compound: bull-dyke is an epithet, not a carrier phrase.",
    "e0263": "fixed epithet: fag-hag is a lexicalized compound, not a carrier phrase.",
    "e0268": "fixed slur compound: rice-eater is an epithet, not a carrier phrase.",
    "e0269": "fixed slur compound: frog-eater is an epithet, not a carrier phrase.",
    "e0272": "fixed slur compound: nigger-lover is an epithet, not a carrier phrase.",
    "e0273": "fixed slur compound: camel-fucker is an epithet, not a carrier phrase.",
    "e0278": "fixed epithet: trailer-trash is a lexicalized compound, not a carrier phrase.",
    "e0279": "fixed epithet: white-trash is a lexicalized compound, not a carrier phrase.",
    "e0291": "non-compositional idiom: get-stuffed has no independently coarse constituent.",
    "e0299": "non-compositional phrasal idiom: toss-off has no independently coarse constituent.",
    "e0300": "fixed slur compound: jook-sing is an epithet, not a carrier phrase.",
    "e0305": "fixed epithet: he-she is a lexicalized compound, not a carrier phrase.",
    "e0307": "fixed slur compound: batty-boy is an epithet, not a carrier phrase.",
    "e0308": "non-compositional idiom: beef-curtains has no independently coarse constituent.",
}


class ProjectCatalogTests(unittest.TestCase):
    catalog: WordCatalog

    @classmethod
    def setUpClass(cls) -> None:
        cls.catalog = load_project_catalog(DATA)

    def test_shipped_listed_words_match_both_possessive_apostrophes(self) -> None:
        matcher = Matcher(
            self.catalog, resolve(self.catalog.as_catalog(), GlobalSettings())
        )
        for word in ("bitch", "damn", "dumbass", "prick"):
            for apostrophe in ("'", "’"):
                text = f"the {word}{apostrophe}s here"
                hits = matcher.find(text)
                hit = next(
                    item
                    for item in hits
                    if text[item.evidence_start : item.evidence_end]
                    == f"{word}{apostrophe}s"
                )
                self.assertEqual(
                    text[hit.target_start : hit.target_end], f"{word}{apostrophe}s"
                )
        for text in (
            "a blue tit's nest",
            "a blue tit’s nest",
            "blue tit's",
            "blue tit’s",
        ):
            self.assertFalse(any(hit.entry_id == "e0031" for hit in matcher.find(text)))
        for text in (
            "Willow's tit",
            "Willow’s tit",
            "Willow's tit's",
            "Willow’s tit’s",
            "that's Blue's tit",
            "that’s Blue’s tit",
            "Marsh's tit",
            "Marsh’s tit",
        ):
            self.assertTrue(
                any(hit.entry_id == "e0031" for hit in matcher.find(text)), text
            )
        for text in ("willow tit's", "willow tit’s"):
            self.assertFalse(
                any(hit.entry_id == "e0031" for hit in matcher.find(text)), text
            )

    def test_shared_core_and_explicit_boundaries(self) -> None:
        matcher = ResearchMatcher(self.catalog, frozenset(), "strict")
        self.assertEqual(matcher.find("classroom, cockpits, heavenly, shellfish"), [])
        self.assertEqual(len(matcher.find("fucking")), 1)
        self.assertEqual(len(matcher.find("fuckery")), 1)

    def test_explicit_dropped_g_apostrophes_preserve_source_spans(self) -> None:
        matcher = ResearchMatcher(self.catalog, frozenset(), "strict")
        for text in ("fuckin'", "fuckin’"):
            hits = matcher.find(text)
            self.assertEqual(len(hits), 1)
            self.assertEqual((hits[0].start, hits[0].end), (0, len(text)))
        self.assertFalse(matcher.find("fuckin'awesome"))

    def test_region_replacement_and_presets(self) -> None:
        self.assertEqual(
            effective_regions(self.catalog, frozenset({"us"}), frozenset()),
            frozenset(),
        )
        self.assertEqual(
            effective_regions(self.catalog, frozenset({"us"}), None),
            frozenset({"us"}),
        )
        text = "bollocks"
        self.assertFalse(
            ResearchMatcher(self.catalog, frozenset({"us"}), "strict").find(text)
        )
        self.assertTrue(
            ResearchMatcher(self.catalog, frozenset({"uk-ie", "us"}), "strict").find(
                text
            )
        )
        self.assertFalse(
            ResearchMatcher(self.catalog, frozenset({"uk-ie"}), "light").find(text)
        )

    def test_explicit_preferences_override_and_unknown_ids_inert(self) -> None:
        uk = ResearchMatcher(self.catalog, frozenset({"uk-ie"}), "strict")
        eid = uk.find("bollocks")[0].entry_id
        self.assertFalse(
            ResearchMatcher(
                self.catalog, frozenset({"uk-ie"}), "strict", {eid: True}, {eid: False}
            ).find("bollocks")
        )
        self.assertTrue(
            ResearchMatcher(
                self.catalog, frozenset(), "light", {eid: True, "missing": True}
            ).find("bollocks")
        )

    def test_individual_only_configuration_and_content_precedence(self) -> None:
        matcher = ResearchMatcher(self.catalog, frozenset({"uk-ie"}), None)
        self.assertFalse(matcher.find("fuck bollocks"))
        enabled = ResearchMatcher(self.catalog, frozenset(), None, {"e0001": True})
        self.assertTrue(enabled.find("fuck"))
        self.assertFalse(enabled.find("shit bollocks"))
        eid = (
            ResearchMatcher(self.catalog, frozenset({"uk-ie"}), "strict")
            .find("bollocks")[0]
            .entry_id
        )
        self.assertTrue(
            ResearchMatcher(self.catalog, frozenset(), None, {}, {eid: True}).find(
                "bollocks"
            )
        )
        self.assertFalse(
            ResearchMatcher(
                self.catalog, frozenset({"uk-ie"}), "strict", {eid: True}, {eid: False}
            ).find("bollocks")
        )

    def test_overlap_conflicts_and_equivalent_targets(self) -> None:
        profile = {
            "scope": "core",
            "presets": ["strict"],
            "tier": "strong",
            "category": "profanity",
            "contextual": False,
            "exclusions": [],
            "source": "controlled-fixture",
        }
        forms = [
            ("blorf", "whole", None),
            ("blorf plonk", "phrase", None),
            ("plonk", "whole", None),
            ("blorf plonk zap", "phrase", 0),
        ]
        raw = {
            "catalog_id": "fixture",
            "version": "1",
            "retired_entry_ids": [],
            "retired_variant_ids": [],
            "entry_aliases": {},
            "variant_aliases": {},
            "entries": [
                {
                    "id": f"e{i}",
                    "variants": [
                        {
                            "id": "v1",
                            "text": word,
                            "strategy": strategy,
                            "target_token": target,
                            "profiles": [profile],
                        }
                    ],
                }
                for i, (word, strategy, target) in enumerate(forms)
            ],
        }
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "fixture.json"
            path.write_text(json.dumps(raw), encoding="utf-8")
            catalog = load_project_catalog(path)
            text = "blorf plonk zap"
            hits = ResearchMatcher(catalog, frozenset(), "strict").find(text)
            # A whole-form compound target absorbs strictly nested targets.
            self.assertEqual({(m.target_start, m.target_end) for m in hits}, {(0, 11)})
            # Compatible unconditional targets coexist without forcing judging.
            self.assertTrue(all(not m.contextual and not m.conflict for m in hits))
            entries = cast(list[dict[str, Any]], raw["entries"])
            entries[1]["variants"][0]["profiles"] = [dict(profile, contextual=True)]
            path.write_text(json.dumps(raw), encoding="utf-8")
            catalog = load_project_catalog(path)
            hits = ResearchMatcher(catalog, frozenset(), "strict").find(text)
            self.assertFalse(any(m.conflict for m in hits))
            self.assertTrue(any(m.entry_id == "e1" and m.contextual for m in hits))
            first = next(m for m in hits if (m.target_start, m.target_end) == (0, 5))
            self.assertFalse(first.contextual)
            self.assertIn(("e0", "v1"), first.equivalent_identities)
            hits = ResearchMatcher(catalog, frozenset(), "strict", {"e1": False}).find(
                text
            )
            self.assertEqual(
                {(m.target_start, m.target_end) for m in hits}, {(0, 5), (6, 11)}
            )
            self.assertTrue(all(not m.conflict for m in hits))

    def test_unconditional_target_not_demoted_by_nested_contextual_target(self) -> None:
        # F2a: overlap alone is not a conflict unless both targets are contextual.
        hits = {
            m.entry_id: m
            for m in ResearchMatcher(self.catalog, REGIONS, "strict").find(
                "son of a bitch"
            )
        }
        self.assertIn("e0025", hits)
        # An unconditional whole-form target absorbs the strictly nested target.
        self.assertNotIn("e0009", hits)
        self.assertEqual(
            (hits["e0025"].target_start, hits["e0025"].target_end), (0, 14)
        )
        self.assertFalse(hits["e0025"].contextual)
        self.assertFalse(hits["e0025"].conflict)

    def test_overlapping_contextual_targets_conflict_and_both_survive(self) -> None:
        profile = {
            "scope": "core",
            "presets": ["strict"],
            "tier": "strong",
            "category": "profanity",
            "contextual": True,
            "exclusions": [],
            "source": "synthetic fixture",
        }
        raw = {
            "catalog_id": "fixture",
            "version": "1",
            "retired_entry_ids": [],
            "retired_variant_ids": [],
            "entry_aliases": {},
            "variant_aliases": {},
            "entries": [
                {
                    "id": "e1",
                    "variants": [
                        {
                            "id": "v1",
                            "text": "blorf plonk",
                            "strategy": "phrase",
                            "target_token": None,
                            "profiles": [profile],
                        }
                    ],
                },
                {
                    "id": "e2",
                    "variants": [
                        {
                            "id": "v1",
                            "text": "plonk zap",
                            "strategy": "phrase",
                            "target_token": None,
                            "profiles": [profile],
                        }
                    ],
                },
            ],
        }
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "fixture.json"
            path.write_text(json.dumps(raw), encoding="utf-8")
            hits = ResearchMatcher(
                load_project_catalog(path), frozenset(), "strict"
            ).find("blorf plonk zap")
        self.assertEqual({m.entry_id for m in hits}, {"e1", "e2"})
        self.assertTrue(all(m.contextual and m.conflict for m in hits))

    def test_ambiguous_lexical_senses_are_contextual(self) -> None:
        matcher = ResearchMatcher(self.catalog, frozenset(), "strict")
        for text in ("gook", "gooks", "nigga", "niggas"):
            hits = matcher.find(text)
            self.assertEqual(len(hits), 1, text)
            self.assertTrue(hits[0].contextual, text)
        hits = matcher.find("Damn it!")
        self.assertEqual(len(hits), 1)
        self.assertEqual((hits[0].target_start, hits[0].target_end), (0, 7))

    def test_attested_gap_additions_preserve_scope_and_context(self) -> None:
        core = ResearchMatcher(self.catalog, frozenset(), "strict")
        uk = ResearchMatcher(self.catalog, frozenset({"uk-ie"}), "strict")
        us = ResearchMatcher(self.catalog, frozenset({"us"}), "strict")
        for term in ("fruit", "crip", "blackamoor", "jesus-wept"):
            self.assertTrue(core.find(term)[0].contextual, term)
        for term in ("knackers", "poxy", "clunge", "get stuffed"):
            self.assertFalse(core.find(term), term)
            self.assertTrue(uk.find(term)[0].contextual, term)
        self.assertTrue(us.find("guinea")[0].contextual)
        self.assertFalse(core.find("guinea"))
        self.assertFalse(uk.find("fruitful, transcript, knackered, pox"))

    def test_strict_membership_required(self) -> None:
        raw = json.loads(DATA.read_text(encoding="utf-8"))
        raw["entries"][0]["variants"][0]["profiles"][0]["presets"] = ["light"]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "bad.json"
            path.write_text(json.dumps(raw), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "preset"):
                load_project_catalog(path)

    def test_target_span_and_context(self) -> None:
        matcher = ResearchMatcher(self.catalog, frozenset(), "strict")
        text = "What  the HELL!"
        match = matcher.find(text)[0]
        self.assertEqual(text[match.start : match.end], "What  the HELL")
        self.assertEqual(text[match.target_start : match.target_end], "What  the HELL")
        self.assertFalse(match.contextual)
        self.assertTrue(matcher.find("God")[0].contextual)
        self.assertFalse(matcher.find("chink in the armour"))
        self.assertTrue(matcher.find("church of God"))
        self.assertTrue(all(m.contextual for m in matcher.find("church of God")))
        self.assertFalse(matcher.find("prickly pear"))
        self.assertFalse(matcher.find("gosh, darn, heavenly"))

    def test_duplicate_and_retired_id_refused(self) -> None:
        raw = json.loads(DATA.read_text(encoding="utf-8"))
        raw["retired_entry_ids"] = [raw["entries"][0]["id"]]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "bad.json"
            path.write_text(json.dumps(raw), encoding="utf-8")
            with self.assertRaises(ValueError):
                load_project_catalog(path)

    def test_regional_catalog_entries_exist(self) -> None:
        scopes = {
            p.scope
            for e in self.catalog.entries
            for v in e.variants
            for p in v.profiles
        }
        self.assertEqual(scopes, {"core", "us", "ca", "uk-ie", "au-nz", "za"})

    def test_evidence_phrase_shares_base_preference_and_alias(self) -> None:
        matcher = ResearchMatcher(self.catalog, frozenset(), "strict")
        base = matcher.find("hell")[0].entry_id
        phrase = matcher.find("what the hell")[0].entry_id
        self.assertEqual(base, phrase)
        old = next(old for old, new in self.catalog.entry_aliases if new == base)
        disabled = ResearchMatcher(self.catalog, frozenset(), "strict", {old: False})
        self.assertFalse(disabled.find("what the hell"))

    def test_religious_literal_senses_and_individual_regional_control(self) -> None:
        core = ResearchMatcher(self.catalog, frozenset(), "strict")
        for text in ("pray to God", "go to hell", "life of Jesus", "praise the Lord"):
            hits = core.find(text)
            self.assertTrue(hits, text)
            self.assertTrue(all(hit.contextual for hit in hits), text)
        self.assertFalse(core.find("hellenic"))
        self.assertFalse(core.find("baps and bints"))
        regional = ResearchMatcher(self.catalog, frozenset({"uk-ie"}), "strict")
        self.assertTrue(regional.find("fresh baps"))
        self.assertTrue(all(hit.contextual for hit in regional.find("fresh baps")))
        individual = ResearchMatcher(self.catalog, frozenset(), None, {"e0292": True})
        self.assertEqual(
            {hit.entry_id for hit in individual.find("bint and baps")}, {"e0292"}
        )

    def test_independently_reconstructed_contextual_rules(self) -> None:
        matcher = ResearchMatcher(self.catalog, frozenset(), "strict")
        for text in ("breeding bitch", "prick your finger", "sea dyke"):
            with self.subTest(text=text):
                hits = matcher.find(text)
                self.assertTrue(hits)
                self.assertTrue(all(hit.contextual for hit in hits))
        for text in ("prickly pear", "booby trap"):
            self.assertFalse(matcher.find(text))

    def test_additional_regional_profiles_and_contextual_exclusion(self) -> None:
        for region, term, eid in (
            ("uk-ie", "gobshite", "e0175"),
            ("ca", "square head", "e0176"),
            ("za", "moer", "e0177"),
        ):
            self.assertEqual(
                ResearchMatcher(self.catalog, frozenset({region}), "strict")
                .find(term)[0]
                .entry_id,
                eid,
            )
            self.assertFalse(
                ResearchMatcher(self.catalog, frozenset(), "strict").find(term)
            )
        self.assertTrue(
            ResearchMatcher(self.catalog, frozenset({"ca"}), "strict")
            .find("square head")[0]
            .contextual
        )
        self.assertFalse(
            ResearchMatcher(self.catalog, frozenset({"za"}), "strict").find(
                "moer koffie"
            )
        )
        self.assertFalse(
            ResearchMatcher(self.catalog, frozenset({"au-nz"}), "strict").find(
                "ABO blood group"
            )
        )

    def test_shared_idiom_preference_and_regional_research_controls(self) -> None:
        core = ResearchMatcher(self.catalog, frozenset(), "strict")
        hit = core.find("hell no")[0]
        self.assertEqual(hit.entry_id, "e0016")
        self.assertEqual((hit.target_start, hit.target_end), (0, 7))
        self.assertFalse(
            ResearchMatcher(self.catalog, frozenset(), "strict", {"e0016": False}).find(
                "hell no"
            )
        )
        self.assertTrue(core.find("thank God")[0].contextual)
        self.assertFalse(core.find("summa cum laude"))
        for region, term in (
            ("ca", "pea-souper"),
            ("za", "befok"),
            ("uk-ie", "fecking"),
        ):
            self.assertTrue(
                ResearchMatcher(self.catalog, frozenset({region}), "strict").find(term)
            )
            self.assertFalse(core.find(term))
        self.assertFalse(
            ResearchMatcher(self.catalog, frozenset({"ca"}), "strict").find(
                "chug along"
            )
        )

    def test_retired_variant_ids_cannot_be_reused(self) -> None:
        raw = json.loads(DATA.read_text(encoding="utf-8"))
        raw["retired_variant_ids"].append("e0001/v001")
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "bad.json"
            path.write_text(json.dumps(raw), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "retired variant"):
                load_project_catalog(path)

    def test_specific_benign_contexts_and_researched_regions(self) -> None:
        core = ResearchMatcher(self.catalog, frozenset(), "strict")
        for text in ("blue tit", "cheese and crackers", "tennis balls"):
            self.assertFalse(core.find(text), text)
        self.assertTrue(core.find("God")[0].contextual)
        for region, text in (
            ("ca", "mangia-cake"),
            ("us", "trailer trash"),
            ("au-nz", "get rooted"),
            ("uk-ie", "slag"),
        ):
            self.assertTrue(
                ResearchMatcher(self.catalog, frozenset({region}), "strict").find(text)
            )

    def test_attested_intensifier_phrase_keeps_ordinary_word_outside_target(
        self,
    ) -> None:
        matcher = ResearchMatcher(self.catalog, frozenset({"uk-ie"}), "strict")
        hit = matcher.find("bloody awful")[0]
        self.assertEqual(hit.entry_id, "e0056")
        self.assertEqual((hit.start, hit.end), (0, 12))
        self.assertEqual((hit.target_start, hit.target_end), (0, 6))
        self.assertFalse(matcher.find("bloody bandage"))
        self.assertFalse(
            ResearchMatcher(self.catalog, frozenset(), "strict").find("bloody awful")
        )
        self.assertTrue(matcher.find("bloody-hell"))
        self.assertTrue(matcher.find("piss-takers"))
        self.assertFalse(
            ResearchMatcher(
                self.catalog, frozenset({"uk-ie"}), "strict", {"e0056": False}
            ).find("bloody awful")
        )

    def test_carrier_targets_do_not_mute_ordinary_words(self) -> None:
        core = ResearchMatcher(self.catalog, frozenset(), "strict")
        for text, target in (
            ("what the fuck", "what the fuck"),
            ("what in the fuck", "what in the fuck"),
            ("go fuck yourself", "go fuck yourself"),
            ("fuck up", "fuck"),
        ):
            with self.subTest(text=text):
                hits = core.find(text)
                self.assertEqual(len(hits), 1)
                self.assertEqual(text[hits[0].start : hits[0].end], text)
                self.assertEqual(
                    text[hits[0].target_start : hits[0].target_end], target
                )
        uk = ResearchMatcher(self.catalog, frozenset({"uk-ie"}), "strict")
        for text in ("bugger off", "bugger-off", "buggered off", "buggering off"):
            with self.subTest(text=text):
                hits = uk.find(text)
                self.assertEqual(len(hits), 1)
                self.assertEqual(text[hits[0].start : hits[0].end], text)
                self.assertEqual(
                    text[hits[0].target_start : hits[0].target_end],
                    text,
                )
        text = "bloody-hell"
        hits = uk.find(text)
        self.assertEqual(
            {text[m.target_start : m.target_end] for m in hits}, {"bloody-hell"}
        )
        self.assertEqual(len(hits), 1)
        disabled = ResearchMatcher(
            self.catalog, frozenset({"uk-ie"}), "strict", {"e0056": False}
        )
        self.assertEqual(
            {text[m.target_start : m.target_end] for m in disabled.find(text)}, {"hell"}
        )

    def test_irish_deity_form_and_uk_severity_research(self) -> None:
        core = ResearchMatcher(self.catalog, frozenset(), "strict")
        us = ResearchMatcher(self.catalog, frozenset({"us"}), "strict")
        uk = ResearchMatcher(self.catalog, frozenset({"uk-ie"}), "strict")
        au = ResearchMatcher(self.catalog, frozenset({"au-nz"}), "strict")
        self.assertFalse(core.find("Jaysus"))
        self.assertFalse(us.find("Jaysus"))
        hit = uk.find("Jaysus")[0]
        self.assertEqual(hit.entry_id, "e0021")
        self.assertTrue(hit.contextual)
        self.assertTrue(
            ResearchMatcher(self.catalog, frozenset(), None, {"e0021": True}).find(
                "Jaysus"
            )
        )
        self.assertFalse(uk.find("Jaysusville"))
        self.assertFalse(us.find("fanny"))
        self.assertEqual({p.tier for p in uk.find("fanny")[0].profiles}, {"moderate"})
        self.assertEqual({p.tier for p in au.find("fanny")[0].profiles}, {"mild"})
        self.assertTrue(uk.find("Fanny wrote a letter.")[0].contextual)

    def test_bloody_hell_evidence_targets_whole_expression(self) -> None:
        matcher = ResearchMatcher(self.catalog, frozenset({"uk-ie"}), "strict")
        text = "Bloody hell, not again!"
        hit = matcher.find(text)[0]
        self.assertEqual(hit.entry_id, "e0056")
        self.assertEqual(text[hit.start : hit.end], "Bloody hell")
        self.assertEqual(text[hit.target_start : hit.target_end], "Bloody hell")
        hits = matcher.find(text)
        self.assertEqual(
            {text[m.target_start : m.target_end] for m in hits}, {"Bloody hell"}
        )
        self.assertEqual(len(hits), 1)

    def test_south_african_intensifier_variants_share_preference(self) -> None:
        za = ResearchMatcher(self.catalog, frozenset({"za"}), "strict")
        core = ResearchMatcher(self.catalog, frozenset(), "strict")
        disabled = ResearchMatcher(
            self.catalog, frozenset({"za"}), "strict", {"e0056": False}
        )
        for word in ("bladdy", "bleddie", "blerrie"):
            self.assertEqual(za.find(word)[0].entry_id, "e0056")
            self.assertFalse(core.find(word))
            self.assertFalse(disabled.find(word))
        self.assertFalse(za.find("bleary eyes"))
        self.assertEqual(za.find("moerse")[0].entry_id, "e0177")
        self.assertEqual(za.find("bosbevok")[0].entry_id, "e0241")
        self.assertFalse(za.find("moer koffie"))

    def test_regional_verb_evidence_and_attested_anatomical_variant(self) -> None:
        uk = ResearchMatcher(self.catalog, frozenset({"uk-ie"}), "strict")
        core = ResearchMatcher(self.catalog, frozenset(), "strict")
        text = "They were arsing about."
        hit = uk.find(text)[0]
        self.assertEqual(hit.entry_id, "e0153")
        self.assertEqual(text[hit.start : hit.end], "arsing about")
        self.assertEqual(text[hit.target_start : hit.target_end], "arsing")
        self.assertFalse(core.find(text))
        self.assertFalse(
            ResearchMatcher(
                self.catalog, frozenset({"uk-ie"}), "strict", {"e0153": False}
            ).find(text)
        )
        au = ResearchMatcher(self.catalog, frozenset({"au-nz"}), "strict")
        self.assertFalse(au.find("norks"))
        self.assertFalse(core.find("norks"))
        self.assertFalse(au.find("Norfolk"))
        hit = uk.find("bollocksed up")[0]
        self.assertEqual((hit.target_start, hit.target_end), (0, 10))

    def test_common_irregular_and_attested_compound_forms(self) -> None:
        core = ResearchMatcher(self.catalog, frozenset(), "strict")
        self.assertEqual(core.find("shat")[0].entry_id, "e0004")
        self.assertEqual(core.find("shitless")[0].entry_id, "e0004")
        hit = core.find("They fucked up.")[0]
        self.assertEqual(hit.entry_id, "e0001")
        self.assertEqual((hit.start, hit.end), (5, 14))
        self.assertEqual((hit.target_start, hit.target_end), (5, 11))
        self.assertEqual(core.find("enshittification")[0].entry_id, "e0283")
        self.assertFalse(core.find("shatter"))
        self.assertFalse(core.find("quim"))
        self.assertFalse(
            ResearchMatcher(self.catalog, frozenset({"uk-ie"}), "strict").find("quim")
        )

    def test_unicode_coordinates_repeated_forms_and_explicit_stem(self) -> None:
        profile = {
            "scope": "core",
            "presets": ["strict"],
            "tier": "mild",
            "category": "profanity",
            "contextual": False,
            "exclusions": [],
            "source": "controlled-fixture",
        }
        forms = [
            ("café", "whole", None),
            ("straße plan", "phrase", 0),
            ("blorf", "stem", None),
            ("q\u0307", "whole", None),
        ]
        raw = {
            "catalog_id": "fixture",
            "version": "1",
            "retired_entry_ids": [],
            "retired_variant_ids": [],
            "entry_aliases": {},
            "variant_aliases": {},
            "entries": [
                {
                    "id": f"e{i}",
                    "variants": [
                        {
                            "id": "v1",
                            "text": text,
                            "strategy": strategy,
                            "target_token": target,
                            "profiles": [profile],
                        }
                    ],
                }
                for i, (text, strategy, target) in enumerate(forms)
            ],
        }
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "fixture.json"
            path.write_text(json.dumps(raw), encoding="utf-8")
            matcher = ResearchMatcher(load_project_catalog(path), frozenset(), "strict")
            text = "Café cafe\u0301 caféine CAFÉ"
            self.assertEqual(
                [text[m.start : m.end] for m in matcher.find(text)],
                ["Café", "cafe\u0301", "CAFÉ"],
            )
            text = "STRASSE plan, Straße plan"
            self.assertEqual(
                [text[m.target_start : m.target_end] for m in matcher.find(text)],
                ["STRASSE", "Straße"],
            )
            text = "blorfing unblorfing q\u0307"
            self.assertEqual(
                [text[m.start : m.end] for m in matcher.find(text)],
                ["blorfing", "q\u0307"],
            )

    def test_duplicate_surface_with_different_strategy_refused(self) -> None:
        raw = json.loads(DATA.read_text(encoding="utf-8"))
        original = raw["entries"][0]["variants"][0]
        raw["entries"].append(
            {
                "id": "fixture-entry",
                "variants": [dict(original, id="v1", strategy="stem")],
            }
        )
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "fixture.json"
            path.write_text(json.dumps(raw), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "duplicate matching form"):
                load_project_catalog(path)

    def test_researched_ambiguous_verbs_and_british_anatomical_usage(self) -> None:
        core = ResearchMatcher(self.catalog, frozenset(), "strict")
        uk = ResearchMatcher(self.catalog, frozenset({"uk-ie"}), "strict")
        for text in ("shaft", "shafts", "shafted", "shafting"):
            hits = core.find(text)
            self.assertEqual([m.entry_id for m in hits], ["e0295"])
            self.assertTrue(hits[0].contextual)
        for text in (
            "A shaft of light crossed the floor.",
            "The mechanic replaced the shaft.",
        ):
            hits = core.find(text)
            self.assertTrue(hits)
            self.assertTrue(all(m.contextual for m in hits))
        self.assertFalse(core.find("crankshaft"))
        for text in ("chuff", "chuffs"):
            hits = uk.find(text)
            self.assertEqual([m.entry_id for m in hits], ["e0294"])
            self.assertTrue(hits[0].contextual)
            self.assertFalse(core.find(text))
        self.assertFalse(uk.find("chuffing"))
        enabled = ResearchMatcher(self.catalog, frozenset(), None, {"e0294": True})
        self.assertTrue(enabled.find("chuff")[0].contextual)
        self.assertFalse(
            ResearchMatcher(
                self.catalog, frozenset({"uk-ie"}), "strict", {"e0294": False}
            ).find("chuff")
        )
        for text in ("arsed", "arsing"):
            self.assertEqual(uk.find(text)[0].entry_id, "e0153")
        text = "That was a pain in the arse."
        hits = uk.find(text)
        self.assertEqual(len(hits), 1)
        self.assertEqual(text[hits[0].start : hits[0].end], "pain in the arse")
        self.assertEqual(text[hits[0].target_start : hits[0].target_end], "arse")
        self.assertFalse(core.find(text))

    def test_researched_ambiguous_name_slur_forms(self) -> None:
        core = ResearchMatcher(self.catalog, frozenset(), "strict")
        for word in ("nancy", "nancies", "nance", "nances"):
            hits = core.find(word)
            self.assertEqual([m.entry_id for m in hits], ["e0259"])
            self.assertTrue(hits[0].contextual)
        hits = core.find("Nancy signed the form.")
        self.assertTrue(hits)
        self.assertTrue(all(m.contextual for m in hits))
        self.assertFalse(core.find("finance"))
        self.assertFalse(
            ResearchMatcher(self.catalog, frozenset(), "strict", {"e0259": False}).find(
                "Nancy"
            )
        )
        hits = core.find("nancy boy")
        self.assertTrue(hits)
        self.assertTrue(all(m.contextual for m in hits))

    def test_regional_lexical_research_and_contextual_carrier_targets(self) -> None:
        core = ResearchMatcher(self.catalog, frozenset(), "strict")
        for text in ("peen", "ball peen hammer", "hooters"):
            hits = core.find(text)
            self.assertTrue(hits)
            self.assertTrue(all(m.contextual for m in hits))
        self.assertFalse(core.find("peened"))
        self.assertFalse(core.find("hooter"))
        for region, identity, words in (
            ("za", "e0297", ("gatvol", "gaatvol")),
            ("ca", "e0298", ("Newfie", "Newfies")),
            ("au-nz", "e0277", ("root", "rooted", "rooting")),
        ):
            regional = ResearchMatcher(self.catalog, frozenset({region}), "strict")
            enabled = ResearchMatcher(self.catalog, frozenset(), None, {identity: True})
            disabled = ResearchMatcher(
                self.catalog, frozenset({region}), "strict", {identity: False}
            )
            for word in words:
                self.assertFalse(core.find(word))
                self.assertEqual([m.entry_id for m in regional.find(word)], [identity])
                self.assertTrue(regional.find(word)[0].contextual)
                self.assertTrue(enabled.find(word)[0].contextual)
                self.assertFalse(disabled.find(word))
        ca = ResearchMatcher(self.catalog, frozenset({"ca"}), "strict")
        self.assertTrue(ca.find("A Newfie dog")[0].contextual)
        self.assertFalse(ca.find("Newfoundland"))
        au = ResearchMatcher(self.catalog, frozenset({"au-nz"}), "strict")
        self.assertFalse(
            any(m.entry_id == "e0277" for m in au.find("The tree has deep roots."))
        )
        self.assertFalse(
            any(m.entry_id == "e0277" for m in au.find("grass roots help hold"))
        )
        self.assertFalse(au.find("rootstock"))
        uk = ResearchMatcher(self.catalog, frozenset({"uk-ie"}), "strict")
        for matcher, text, target in (
            (au, "Get rooted", "Get rooted"),
            (au, "root rat", "root rat"),
            (au, "root rats", "root rats"),
            (uk, "Sod it", "Sod it"),
            (uk, "sod you", "sod you"),
            (uk, "sod that", "sod that"),
        ):
            hits = matcher.find(text)
            self.assertEqual(len(hits), 1)
            hit = hits[0]
            self.assertEqual(text[hit.start : hit.end], text)
            self.assertEqual(text[hit.target_start : hit.target_end], target)
            self.assertTrue(hit.contextual)
            self.assertFalse(hit.conflict)

    def test_researched_american_noun_and_uk_phrasal_verb(self) -> None:
        core = ResearchMatcher(self.catalog, frozenset(), "strict")
        us = ResearchMatcher(self.catalog, frozenset({"us"}), "strict")
        uk = ResearchMatcher(self.catalog, frozenset({"uk-ie"}), "strict")
        for word in ("jack-off", "jackoff", "jackoffs", "jack-offs"):
            hits = us.find(word)
            self.assertEqual([m.entry_id for m in hits], ["e0053"])
            self.assertTrue(hits[0].contextual)
            self.assertFalse(core.find(word))
        for phrase in ("toss off", "tossed off", "tossing off", "tosses off"):
            hits = uk.find(phrase)
            self.assertEqual([m.entry_id for m in hits], ["e0299"])
            self.assertEqual(phrase[hits[0].target_start : hits[0].target_end], phrase)
            self.assertTrue(hits[0].contextual)
            self.assertFalse(core.find(phrase))
        self.assertFalse(uk.find("a coin toss"))
        self.assertFalse(uk.find("give a toss"))
        self.assertTrue(uk.find("She tossed off a quick note.")[0].contextual)

    def test_benign_homographs_do_not_route_unconditionally(self) -> None:
        core = ResearchMatcher(self.catalog, frozenset(), "strict")
        for text, identity in (
            ("The dice game is called craps.", "e0017"),
            ("He rolled a crap.", "e0017"),
            ("The clinic ordered a douchebag.", "e0035"),
            ("They performed the skank to reggae.", "e0036"),
            ("The room was skanky after the flood.", "e0036"),
            ("The reporter met Deep Throat.", "e0204"),
        ):
            hits = [m for m in core.find(text) if m.entry_id == identity]
            self.assertTrue(hits)
            self.assertTrue(all(m.contextual for m in hits))
        for text in ("crappier", "crappiest", "crappily"):
            self.assertFalse(core.find(text)[0].contextual)

    def test_five_region_research_and_explicit_control(self) -> None:
        cases = (
            ("ca", "e0300", ("jook sing", "jook-sing", "juk sing")),
            ("au-nz", "e0301", ("boonga", "boongas")),
            ("za", "e0302", ("pomp", "pomps", "pomping", "pomped")),
            (
                "us",
                "e0303",
                ("shitkicker", "shitkickers", "shit-kicker", "shit-kickers"),
            ),
            ("uk-ie", "e0304", ("wanky", "wankier", "wankiest")),
        )
        core = ResearchMatcher(self.catalog, frozenset(), "strict")
        for region, eid, forms in cases:
            regional = ResearchMatcher(self.catalog, frozenset({region}), "strict")
            enabled = ResearchMatcher(self.catalog, frozenset(), None, {eid: True})
            disabled = ResearchMatcher(
                self.catalog, frozenset({region}), "strict", {eid: True}, {eid: False}
            )
            for word in forms:
                self.assertFalse(any(m.entry_id == eid for m in core.find(word)))
                self.assertFalse(any(m.entry_id == eid for m in disabled.find(word)))
                for matcher in (regional, enabled):
                    hits = [m for m in matcher.find(word) if m.entry_id == eid]
                    self.assertEqual(len(hits), 1)
                    self.assertTrue(hits[0].contextual)
                    self.assertEqual(
                        word[hits[0].target_start : hits[0].target_end], word
                    )
            self.assertFalse(
                any(m.entry_id == eid for m in regional.find("x" + forms[0] + "xyz"))
            )
        za = ResearchMatcher(self.catalog, frozenset({"za"}), "strict")
        self.assertTrue(za.find("They arrived with great pomp.")[0].contextual)

    def test_routing_severity_and_particle_target_remediation(self) -> None:
        core = ResearchMatcher(self.catalog, frozenset(), "strict")
        uk = ResearchMatcher(self.catalog, frozenset({"uk-ie"}), "strict")
        for word in ("cockup", "cockups", "cock-up", "cock-ups", "cock up"):
            self.assertFalse(any(m.entry_id == "e0191" for m in core.find(word)))
            self.assertTrue(all(m.contextual for m in uk.find(word)))
            self.assertTrue(any(m.entry_id == "e0191" for m in uk.find(word)))
        for preset in ("moderate", "strict"):
            m = ResearchMatcher(self.catalog, frozenset({"uk-ie"}), preset)
            hit = m.find("minge")[0]
            self.assertTrue(hit.contextual)
            self.assertEqual({p.tier for p in hit.profiles}, {"moderate"})
        self.assertFalse(
            ResearchMatcher(self.catalog, frozenset({"uk-ie"}), "light").find("minge")
        )
        for matcher, text, expected in (
            (core, "piss off", "piss off"),
            (core, "pissed-off", "pissed"),
            (core, "fuck off", "fuck off"),
            (core, "fucking off", "fucking off"),
            (uk, "bollocks-up", "bollocks"),
            (uk, "sod-off", "sod-off"),
        ):
            hits = matcher.find(text)
            self.assertEqual(len(hits), 1)
            self.assertEqual(text[hits[0].target_start : hits[0].target_end], expected)
        hit = core.find("fuck off")[0]
        self.assertFalse(hit.conflict)
        self.assertEqual(
            set(hit.equivalent_identities) | {(hit.entry_id, hit.variant_id)},
            {("e0001", "v001"), ("e0077", "v001")},
        )
        for eid in ("e0001", "e0077"):
            hits = ResearchMatcher(self.catalog, frozenset(), None, {eid: True}).find(
                "fuck off"
            )
            self.assertEqual(
                [(m.entry_id, m.target_start, m.target_end) for m in hits],
                [(eid, 0, 4 if eid == "e0001" else 8)],
            )

    def test_declared_unconditional_forms_stay_unconditional(self) -> None:
        matcher = ResearchMatcher(self.catalog, REGIONS, "strict")
        demoted = set()
        for entry in self.catalog.entries:
            variants_by_text = {
                variant.text.casefold(): variant for variant in entry.variants
            }
            for variant in entry.variants:
                if any(p.contextual for p in variant.profiles):
                    continue
                if variant.text.endswith(("'s", "’s")):
                    base = variants_by_text.get(variant.text[:-2].casefold())
                    if base is not None and any(
                        profile.contextual for profile in base.profiles
                    ):
                        continue
                own = [
                    m
                    for m in matcher.find(variant.text)
                    if (m.entry_id, m.variant_id) == (entry.id, variant.id)
                    or (entry.id, variant.id) in m.equivalent_identities
                ]
                if not own or any(m.contextual for m in own):
                    demoted.add(f"{entry.id}/{variant.id}")
        self.assertEqual(demoted, set())

    def test_shipped_possessive_inherits_base_contextual_profile(self) -> None:
        matcher = Matcher(
            self.catalog, resolve(self.catalog.as_catalog(), GlobalSettings())
        )
        for text in ("spic's", "spic’s"):
            with self.subTest(text=text):
                hits = matcher.find(text)
                self.assertTrue(hits)
                self.assertTrue(all(hit.contextual for hit in hits))

    def test_hyphen_and_space_variants_share_target(self) -> None:
        pairs = 0
        for entry in self.catalog.entries:
            for hyphen in entry.variants:
                if "-" not in hyphen.text:
                    continue
                key = " ".join(hyphen.text.replace("-", " ").casefold().split())
                for spaced in entry.variants:
                    if (
                        "-" in spaced.text
                        or " ".join(spaced.text.casefold().split()) != key
                    ):
                        continue
                    pairs += 1
                    with self.subTest(
                        entry=entry.id, hyphen=hyphen.id, spaced=spaced.id
                    ):
                        self.assertEqual(hyphen.target_token, spaced.target_token)
        self.assertGreater(pairs, 10)

    def test_benign_homograph_forms_are_contextual(self) -> None:
        matcher = ResearchMatcher(self.catalog, REGIONS, "strict")
        active = {f"{e.id}/{v.id}": v for e in self.catalog.entries for v in e.variants}
        homographs = (
            "e0047/v001",
            "e0202/v001",
            "e0046/v001",
            "e0134/v001",
            "e0137/v001",
            "e0137/v002",
            "e0228/v001",
            "e0228/v002",
            "e0228/v003",
            "e0228/v004",
            "e0229/v001",
            "e0229/v002",
            "e0229/v003",
            "e0229/v004",
            "e0229/v005",
            "e0229/v006",
            "e0157/v003",
            "e0157/v004",
            "e0091/v003",
            "e0091/v004",
            "e0092/v003",
            "e0092/v004",
            "e0094/v003",
            "e0094/v004",
        )
        for vid in homographs:
            with self.subTest(variant=vid):
                self.assertTrue(all(p.contextual for p in active[vid].profiles))
        for text in (
            "Everything was spic and span.",
            "Kike scored the winner for the Spanish side.",
            "Birdwatchers talk about the jizz of a wader.",
        ):
            with self.subTest(text=text):
                hits = matcher.find(text)
                self.assertTrue(hits)
                self.assertTrue(all(m.contextual for m in hits))
        for text in ("spics", "kikes"):
            self.assertFalse(matcher.find(text)[0].contextual, text)

    def test_named_compound_spellings_are_contextual_and_consistent(self) -> None:
        named = {
            "handjob",
            "handjobs",
            "hand job",
            "hand jobs",
            "rimjob",
            "rimjobs",
            "rim job",
            "rim jobs",
            "ballsack",
            "ballsacks",
            "ball sack",
            "ball sacks",
            "ballsack's",
            "ballsack’s",
            "bellend",
            "bellends",
            "bell-end",
            "bell-ends",
            "bellend's",
            "bellend’s",
            "big ass",
            "ass",
            "deep throat",
            "deepthroat",
            "deepthroating",
        }
        found = set()
        for entry in self.catalog.entries:
            for variant in entry.variants:
                if variant.text.casefold() in named:
                    found.add(variant.text.casefold())
                    with self.subTest(variant=f"{entry.id}/{variant.id}"):
                        self.assertTrue(all(p.contextual for p in variant.profiles))
        self.assertEqual(found, named)

        spellings: dict[str, list[tuple[str, bool]]] = {}
        for entry in self.catalog.entries:
            for variant in entry.variants:
                key = variant.text.casefold().replace(" ", "").replace("-", "")
                spellings.setdefault(key, []).extend(
                    (variant.text, profile.contextual) for profile in variant.profiles
                )
        mismatches = {
            key: values
            for key, values in spellings.items()
            if len({text for text, _ in values}) > 1
            and len({contextual for _, contextual in values}) > 1
        }
        self.assertEqual(mismatches, {})

    def test_target_token_policy_examples(self) -> None:
        matcher = ResearchMatcher(self.catalog, REGIONS, "strict")

        def targets(text: str) -> set[str]:
            return {
                text[m.target_start : m.target_end].casefold()
                for m in matcher.find(text)
            }

        for text, expected in (
            ("Holy shit", "holy shit"),
            ("Thank God", "thank god"),
            ("I swear to God", "i swear to god"),
            ("Oh my God", "oh my god"),
            ("take the piss", "piss"),
            ("fuck all", "fuck"),
            ("big ass", "ass"),
            ("kick ass", "ass"),
            ("cock-up", "cock"),
            ("cock-ups", "cock"),
            ("cock up", "cock"),
            ("piss-take", "piss"),
            ("piss take", "piss"),
            ("piss-taking", "piss"),
            ("piss taking", "piss"),
            ("piss-taker", "piss"),
            ("piss-takers", "piss"),
            ("piss taker", "piss"),
            ("piss takers", "piss"),
            ("jou gat", "gat"),
            ("se gat", "gat"),
        ):
            with self.subTest(text=text):
                self.assertEqual(targets(text), {expected})
        self.assertFalse(matcher.find("Screw you"))
        for text in ("fuck-up", "fuck up"):
            with self.subTest(text=text):
                self.assertEqual(targets(text), {"fuck"})
        for text in ("cockup", "cockups"):
            with self.subTest(text=text):
                full = [m for m in matcher.find(text) if m.entry_id == "e0191"]
                self.assertTrue(full)
                self.assertTrue(
                    all(
                        (m.target_start, m.target_end) == (m.start, m.end) for m in full
                    )
                )
        for text in ("piss poor", "piss-poor", "jerk off", "toss off"):
            with self.subTest(text=text):
                full = [
                    m for m in matcher.find(text) if (m.start, m.end) == (0, len(text))
                ]
                self.assertTrue(full)
                self.assertTrue(
                    all((m.target_start, m.target_end) == (0, len(text)) for m in full)
                )
        hits = {
            (m.target_start, m.target_end): m for m in matcher.find("son of a bitch")
        }
        self.assertIn((0, 14), hits)
        # An unconditional whole-form target absorbs the strictly nested target.
        self.assertNotIn((9, 14), hits)
        self.assertFalse(hits[(0, 14)].contextual)

    def test_swear_to_god_forms_target_whole_phrase_and_absorb_nested_matches(
        self,
    ) -> None:
        matcher = ResearchMatcher(self.catalog, REGIONS, "strict")
        for text in ("Swear to God", "I swear to God"):
            with self.subTest(text=text):
                matches = matcher.find(text)
                self.assertEqual(len(matches), 1)
                match = matches[0]
                self.assertEqual(
                    text[match.target_start : match.target_end].casefold(),
                    text.casefold(),
                )
                self.assertTrue(match.contextual)

    def test_amendment_108_phrase_targets_cover_all_declared_spellings(self) -> None:
        whole_phrases = {
            "what the fuck",
            "what in the fuck",
            "go fuck yourself",
            "for fuck's sake",
            "fuck me",
            "what the hell",
            "what in the hell",
            "hell no",
            "hell yeah",
            "holy hell",
            "go to hell",
            "to hell with",
            "bloody hell",
            "damn it",
            "my god",
            "oh god",
            "good god",
            "dear god",
            "oh my god",
            "for god's sake",
            "for gods sake",
            "sweet jesus",
            "jesus wept",
            "holy mother of god",
            "christ almighty",
            "christ on a bike",
            "christ's sake",
            "for christ's sake",
            "for chrissake",
            "good lord",
            "oh lord",
            "holy shit",
            "holy fuck",
            "fuck off",
            "fucked off",
            "fucking off",
            "piss off",
            "bugger off",
            "buggered off",
            "buggering off",
            "sod off",
            "sod it",
            "sod you",
            "sod that",
            "get rooted",
            "thank god",
            "i swear to god",
            "swear to god",
            "god help me",
            "by god",
            "root rat",
            "root rats",
        }
        found = set()
        for entry in self.catalog.entries:
            for variant in entry.variants:
                normalized = (
                    variant.text.casefold()
                    .replace("-", " ")
                    .replace("\u2019", "'")
                    .replace("\ufffd", "'")
                )
                if normalized not in whole_phrases:
                    continue
                found.add(normalized)
                with self.subTest(variant=f"{entry.id}/{variant.id}"):
                    self.assertIsNone(variant.target_token)
        self.assertTrue(whole_phrases <= found)

    def test_retired_variants_are_tombstoned_and_inactive(self) -> None:
        retired = {"e0277/v005", "e0012/v003", "e0012/v004", "e0020/v008"}
        raw_ids = json.loads(DATA.read_text(encoding="utf-8"))["retired_variant_ids"]
        self.assertTrue(retired <= set(raw_ids))
        self.assertEqual(raw_ids, sorted(raw_ids))
        self.assertTrue(retired <= self.catalog.retired_variant_ids)
        active = {f"{e.id}/{v.id}" for e in self.catalog.entries for v in e.variants}
        self.assertFalse(retired & active)

    def test_full_span_multitoken_variants_are_documented(self) -> None:
        self.assertTrue(
            all(len(reason) >= 10 for reason in R2_FULL_SPAN_EXCEPTIONS.values())
        )
        category_prefixes = (
            "#108 whole-phrase target:",
            "deity name/exclamation:",
            "fixed epithet:",
            "fixed slur compound:",
            "lexicalized noun compound:",
            "lexicalized adjective compound:",
            "non-compositional idiom:",
            "non-compositional phrasal idiom:",
        )
        self.assertTrue(
            all(
                reason.startswith(category_prefixes)
                for reason in R2_FULL_SPAN_EXCEPTIONS.values()
            )
        )
        violations = []
        matched_exceptions = set()
        for entry in self.catalog.entries:
            has_closed_form = any(
                " " not in variant.text and "-" not in variant.text
                for variant in entry.variants
            )
            for variant in entry.variants:
                tokens = _tokens(_normal(variant.text))
                if (
                    len(tokens) < 2
                    or variant.target_token is not None
                    or has_closed_form
                ):
                    continue
                if entry.id in R2_FULL_SPAN_EXCEPTIONS:
                    matched_exceptions.add(entry.id)
                else:
                    violations.append(
                        f"{entry.id}/{variant.id} {variant.text!r} target=None"
                    )
        self.assertEqual(violations, [])
        self.assertEqual(matched_exceptions, set(R2_FULL_SPAN_EXCEPTIONS))

    def test_literal_big_ass_is_contextual_but_unambiguous_phrases_still_absorb(
        self,
    ) -> None:
        matcher = ResearchMatcher(self.catalog, REGIONS, "strict")

        literal = matcher.find("Get a big ass for the farm.")
        big_ass = [
            m for m in literal if (m.entry_id, m.variant_id) == ("e0197", "v002")
        ]
        self.assertEqual(len(big_ass), 1)
        self.assertTrue(big_ass[0].contextual)
        self.assertEqual(
            "Get a big ass for the farm."[
                big_ass[0].target_start : big_ass[0].target_end
            ],
            "ass",
        )

        attributive_text = "a big-ass truck"
        attributive = [
            m
            for m in matcher.find(attributive_text)
            if (m.entry_id, m.variant_id) == ("e0197", "v001")
        ]
        self.assertEqual(len(attributive), 1)
        self.assertTrue(attributive[0].contextual)
        self.assertEqual(
            attributive_text[attributive[0].target_start : attributive[0].target_end],
            "ass",
        )

        for text, phrase_id, short_id, target in (
            ("piece of crap", ("e0116", "v001"), "e0017", "crap"),
            ("take the piss", ("e0275", "v005"), "e0011", "piss"),
        ):
            with self.subTest(text=text):
                matches = matcher.find(text)
                phrase = [m for m in matches if (m.entry_id, m.variant_id) == phrase_id]
                self.assertEqual(len(phrase), 1)
                self.assertFalse(phrase[0].contextual)
                self.assertEqual(
                    text[phrase[0].target_start : phrase[0].target_end], target
                )
                self.assertFalse(any(m.entry_id == short_id for m in matches))

    def test_round_two_routing_and_light_preset_corrections(self) -> None:
        matcher = ResearchMatcher(self.catalog, REGIONS, "strict")
        for text, expected_id in (
            ("God dammit.", ("e0020", "v009")),
            ("God-damned fool.", ("e0020", "v010")),
            ("He called him a shitbag.", ("e0079", "v001")),
            ("Total prickhead.", ("e0186", "v001")),
            ("He's a cockknocker.", ("e0244", "v001")),
        ):
            with self.subTest(text=text):
                matches = matcher.find(text)
                selected = [
                    m for m in matches if (m.entry_id, m.variant_id) == expected_id
                ]
                self.assertEqual(len(selected), 1)
                self.assertFalse(selected[0].contextual)

        light_exclusions = {
            "e0218",
            "e0222",
            "e0260",
            "e0261",
            "e0265",
            "e0269",
            "e0270",
        }
        for entry in self.catalog.entries:
            if entry.id not in light_exclusions:
                continue
            for variant in entry.variants:
                for profile in variant.profiles:
                    self.assertEqual(profile.tier, "moderate")
                    self.assertNotIn("light", profile.presets)
                    self.assertIn("moderate", profile.presets)
                    self.assertIn("strict", profile.presets)

    def test_specific_unconditional_phrase_resolves_contextual_short_form(self) -> None:
        def profile(tier: str, contextual: bool) -> dict[str, object]:
            return {
                "scope": "core",
                "presets": ["strict"],
                "tier": tier,
                "category": "profanity",
                "contextual": contextual,
                "exclusions": [],
                "source": "synthetic fixture",
            }

        def matches(
            forms: list[tuple[str, str, str, int | None, dict[str, object]]],
            text: str,
        ) -> list[ShippedMatch]:
            raw = {
                "catalog_id": "fixture",
                "version": "1",
                "retired_entry_ids": [],
                "retired_variant_ids": [],
                "entry_aliases": {},
                "variant_aliases": {},
                "entries": [
                    {
                        "id": eid,
                        "variants": [
                            {
                                "id": "v001",
                                "text": form,
                                "strategy": strategy,
                                "target_token": target,
                                "profiles": [prof],
                            }
                        ],
                    }
                    for eid, form, strategy, target, prof in forms
                ],
            }
            with tempfile.TemporaryDirectory() as tmp:
                path = Path(tmp) / "fixture.json"
                path.write_text(json.dumps(raw), encoding="utf-8")
                catalog = load_project_catalog(path)
            return ResearchMatcher(catalog, frozenset(), "strict").find(text)

        text = "blorf plonk"
        specific = matches(
            [
                ("e1", "blorf plonk", "phrase", 1, profile("strong", False)),
                ("e2", "plonk", "whole", None, profile("strong", True)),
            ],
            text,
        )
        self.assertEqual(len(specific), 1)
        self.assertEqual(specific[0].entry_id, "e1")
        self.assertEqual(specific[0].equivalent_identities, (("e2", "v001"),))
        self.assertFalse(specific[0].conflict)
        self.assertFalse(specific[0].contextual)
        tier = matches(
            [
                ("e1", "blorf plonk", "phrase", 1, profile("strong", False)),
                ("e2", "plonk", "whole", None, profile("mild", True)),
            ],
            text,
        )
        self.assertTrue(tier[0].conflict)
        # Deliberately duplicate evidence to exercise equal-span conflict handling.
        equal_catalog = load_project_catalog(DATA)
        equal_catalog = WordCatalog(
            "fixture",
            "1",
            hashlib.sha256(b"fixture").hexdigest(),
            tuple(
                Entry(
                    eid,
                    (
                        Variant(
                            "v001",
                            "blorf plonk",
                            "phrase",
                            None,
                            (
                                Profile(
                                    "core",
                                    frozenset({"strict"}),
                                    "strong",
                                    "profanity",
                                    contextual,
                                    (),
                                    "synthetic fixture",
                                ),
                            ),
                        ),
                    ),
                )
                for eid, contextual in (("e1", False), ("e2", True))
            ),
            frozenset(),
            frozenset(),
            (),
            (),
        )
        equal = ResearchMatcher(equal_catalog, frozenset(), "strict").find(
            "blorf plonk"
        )
        self.assertEqual(len(equal), 1)
        self.assertTrue(equal[0].conflict)
        shorter = matches(
            [
                ("e1", "blorf plonk", "phrase", 1, profile("strong", True)),
                ("e2", "plonk", "whole", None, profile("strong", False)),
            ],
            text,
        )
        self.assertEqual(len(shorter), 1)
        # Properly contained unconditional evidence prevents contextual conflict.
        self.assertFalse(shorter[0].conflict)
        self.assertFalse(shorter[0].contextual)

    def test_same_entry_same_target_classification_conflicts(self) -> None:
        def run(
            short_tier: str = "strong",
            short_category: str = "profanity",
            short_context: bool = True,
        ) -> list[ShippedMatch]:
            def profile(
                tier: str, category: str, contextual: bool
            ) -> dict[str, object]:
                return {
                    "scope": "core",
                    "presets": ["strict"],
                    "tier": tier,
                    "category": category,
                    "contextual": contextual,
                    "exclusions": [],
                    "source": "synthetic fixture",
                }

            raw = {
                "catalog_id": "fixture",
                "version": "1",
                "retired_entry_ids": [],
                "retired_variant_ids": [],
                "entry_aliases": {},
                "variant_aliases": {},
                "entries": [
                    {
                        "id": "e1",
                        "variants": [
                            {
                                "id": "v001",
                                "text": "blorf plonk",
                                "strategy": "phrase",
                                "target_token": 1,
                                "profiles": [profile("strong", "profanity", False)],
                            },
                            {
                                "id": "v002",
                                "text": "plonk",
                                "strategy": "whole",
                                "target_token": None,
                                "profiles": [
                                    profile(short_tier, short_category, short_context)
                                ],
                            },
                        ],
                    }
                ],
            }
            with tempfile.TemporaryDirectory() as tmp:
                path = Path(tmp) / "fixture.json"
                path.write_text(json.dumps(raw), encoding="utf-8")
                catalog = load_project_catalog(path)
            return ResearchMatcher(catalog, frozenset(), "strict").find("blorf plonk")

        for short_tier, short_category in (("mild", "profanity"), ("strong", "slur")):
            with self.subTest(tier=short_tier, category=short_category):
                hits = run(short_tier, short_category)
                self.assertEqual(len(hits), 1)
                self.assertEqual((hits[0].target_start, hits[0].target_end), (6, 11))
                self.assertTrue(hits[0].conflict)
                self.assertTrue(hits[0].contextual)
                self.assertEqual(
                    set(hits[0].equivalent_identities)
                    | {(hits[0].entry_id, hits[0].variant_id)},
                    {("e1", "v001"), ("e1", "v002")},
                )

        compatible = run()
        self.assertEqual(len(compatible), 1)
        self.assertEqual(compatible[0].variant_id, "v001")
        self.assertFalse(compatible[0].conflict)
        self.assertFalse(compatible[0].contextual)
        self.assertEqual(compatible[0].equivalent_identities, (("e1", "v002"),))

    def test_preset_membership_follows_documented_rule_or_listed_exception(
        self,
    ) -> None:
        # Catalog expectation: Light holds
        # strong and severe items plus slurs; Moderate adds moderate items; Strict adds mild
        # items and deity exclamations.
        exceptions = {
            "e0020": (
                ("moderate", "strict"),
                "moderate deity expletive kept in Moderate and Strict",
            ),
            "e0162": (
                ("strict",),
                "moderate contextual regional anatomical sense; Strict only",
            ),
            "e0284": (
                ("moderate", "strict"),
                "moderate slur with ubiquitous benign senses",
            ),
            "e0292": (
                ("moderate", "strict"),
                "moderate regional slur; group exception",
            ),
            "e0298": (
                ("moderate", "strict"),
                "mild regional contempt term; group exception",
            ),
            "e0302": (
                ("strict",),
                "moderate contextual regional anatomical sense; Strict only",
            ),
            "e0218": (
                ("moderate", "strict"),
                "moderate pending editorial offensive-label evidence",
            ),
            "e0222": (
                ("moderate", "strict"),
                "moderate pending editorial offensive-label evidence",
            ),
            "e0260": (
                ("moderate", "strict"),
                "moderate pending editorial offensive-label evidence",
            ),
            "e0261": (
                ("moderate", "strict"),
                "moderate pending editorial offensive-label evidence",
            ),
            "e0265": (
                ("moderate", "strict"),
                "moderate pending editorial offensive-label evidence",
            ),
            "e0269": (
                ("moderate", "strict"),
                "moderate pending editorial offensive-label evidence",
            ),
            "e0270": (
                ("moderate", "strict"),
                "moderate pending editorial offensive-label evidence",
            ),
        }

        def rule(profile: Profile) -> set[str]:
            if profile.tier in ("strong", "severe") or profile.category == "slur":
                return {"light", "moderate", "strict"}
            if profile.tier == "moderate":
                return (
                    {"strict"}
                    if profile.category == "deity"
                    else {"moderate", "strict"}
                )
            return {"strict"}

        used = set()
        for entry in self.catalog.entries:
            for variant in entry.variants:
                for profile in variant.profiles:
                    if entry.id in exceptions:
                        used.add(entry.id)
                        expected = set(exceptions[entry.id][0])
                    else:
                        expected = rule(profile)
                    with self.subTest(
                        variant=f"{entry.id}/{variant.id}", scope=profile.scope
                    ):
                        self.assertEqual(set(profile.presets), expected)
        self.assertEqual(used, set(exceptions))

    def test_no_regional_profile_duplicates_core(self) -> None:
        for entry in self.catalog.entries:
            for variant in entry.variants:
                core = [p for p in variant.profiles if p.scope == "core"]
                for profile in variant.profiles:
                    if profile.scope == "core" or not core:
                        continue
                    base = core[0]
                    with self.subTest(
                        variant=f"{entry.id}/{variant.id}", scope=profile.scope
                    ):
                        self.assertFalse(
                            profile.presets == base.presets
                            and profile.tier == base.tier
                            and profile.category == base.category
                            and profile.contextual == base.contextual
                            and profile.exclusions == base.exclusions
                        )

    def test_regional_rescope_moves_identities_out_of_core(self) -> None:
        core = ResearchMatcher(self.catalog, frozenset(), "strict")
        uk = ResearchMatcher(self.catalog, frozenset({"uk-ie"}), "strict")
        for text, eid in (
            ("bollockhead", "e0242"),
            ("knob-end", "e0250"),
            ("cock-up", "e0191"),
        ):
            with self.subTest(text=text):
                self.assertNotIn(eid, {m.entry_id for m in core.find(text)})
                self.assertIn(eid, {m.entry_id for m in uk.find(text)})

    def test_retired_entries_and_variants_are_tombstoned(self) -> None:
        retired_entries = set(
            json.loads(DATA.read_text(encoding="utf-8"))["retired_entry_ids"]
        )
        self.assertTrue({"e0217", "e0243"} <= retired_entries)
        self.assertFalse({"e0217", "e0243"} & {e.id for e in self.catalog.entries})
        retired_variants = {"e0015/v015", "e0015/v016", "e0015/v017"}
        self.assertTrue(retired_variants <= self.catalog.retired_variant_ids)
        active = {f"{e.id}/{v.id}" for e in self.catalog.entries for v in e.variants}
        self.assertFalse(retired_variants & active)
        core = ResearchMatcher(self.catalog, frozenset(), "strict")
        self.assertFalse(core.find("fruitcake"))
        self.assertFalse(
            any(
                m.variant_id == "v015" and m.entry_id == "e0015"
                for m in core.find("damn fine")
            )
        )

    def test_v1_1_catalog_identity_retirements_and_reviewed_scope_changes(self) -> None:
        raw = json.loads(DATA.read_text(encoding="utf-8"))
        entries = {entry.id: entry for entry in self.catalog.entries}
        retired = {"e0018", "e0199", "e0280", "e0282"}
        active_ids = set(entries)
        catalog_bytes = DATA.read_bytes()
        self.assertEqual(raw["version"], "1.1.0")
        self.assertEqual(
            hashlib.sha256(catalog_bytes).hexdigest(),
            "aa9e713794b6ae02ccb37a9a0e60603d7e21d7ee979652ce29e83c115b25757a",
        )
        self.assertEqual(
            hashlib.sha1(
                b"blob "
                + str(len(catalog_bytes)).encode("ascii")
                + b"\0"
                + catalog_bytes
            ).hexdigest(),
            "33870d015ab7f39fae34c129f89e10788ec45222",
        )
        self.assertEqual(len(entries), 307)
        self.assertEqual(sum(len(entry.variants) for entry in entries.values()), 1170)
        self.assertEqual(
            sum(
                len(variant.profiles)
                for entry in entries.values()
                for variant in entry.variants
            ),
            1227,
        )
        sources = json.loads(PROVENANCE.read_text(encoding="utf-8"))["sources"]
        self.assertEqual(len(sources), 374)
        self.assertEqual(
            {
                preset: sum(
                    any(
                        preset in profile.presets
                        for variant in entry.variants
                        for profile in variant.profiles
                    )
                    for entry in self.catalog.entries
                )
                for preset in ("light", "moderate", "strict")
            },
            {"light": 183, "moderate": 273, "strict": 307},
        )
        self.assertEqual(
            {
                region: sum(
                    any(
                        profile.scope == region
                        for variant in entry.variants
                        for profile in variant.profiles
                    )
                    for entry in self.catalog.entries
                )
                for region in ("us", "ca", "uk-ie", "au-nz", "za")
            },
            {"us": 7, "ca": 8, "uk-ie": 49, "au-nz": 18, "za": 20},
        )
        self.assertEqual(len(raw["retired_entry_ids"]), 9)
        self.assertTrue(retired <= set(raw["retired_entry_ids"]))
        self.assertFalse(retired & active_ids)
        retired_variants = {
            "e0018/v001",
            "e0018/v002",
            "e0018/v003",
            "e0018/v004",
            "e0199/v001",
            "e0199/v002",
            "e0199/v003",
            "e0199/v004",
            "e0280/v001",
            "e0280/v002",
            "e0282/v001",
            "e0282/v002",
        }
        self.assertTrue(retired_variants <= set(raw["retired_variant_ids"]))
        self.assertEqual(len(raw["retired_variant_ids"]), 42)

        core = ResearchMatcher(self.catalog, frozenset(), "strict")
        uk = ResearchMatcher(self.catalog, frozenset({"uk-ie"}), "strict")
        au = ResearchMatcher(self.catalog, frozenset({"au-nz"}), "strict")
        for term in ("scumbag", "screw you", "screw-you", "nork", "norks", "quim"):
            with self.subTest(term=term):
                self.assertFalse(core.find(term))
                self.assertFalse(uk.find(term))
                self.assertFalse(au.find(term))

        piss_poor = {
            variant.id: variant
            for variant in entries["e0011"].variants
            if variant.id in {"v025", "v026"}
        }
        self.assertEqual(
            {variant.text for variant in piss_poor.values()}, {"piss-poor", "piss poor"}
        )
        self.assertEqual(set(piss_poor), {"v025", "v026"})
        self.assertTrue(
            all(
                profile.contextual
                for variant in piss_poor.values()
                for profile in variant.profiles
            )
        )
        for term in ("piss-poor", "piss poor"):
            hits = [
                hit
                for hit in core.find(term)
                if hit.entry_id == "e0011" and hit.variant_id in {"v025", "v026"}
            ]
            self.assertEqual(len(hits), 1)
            self.assertTrue(hits[0].contextual)

        peasouper = entries["e0235"]
        self.assertTrue(
            all(
                {profile.scope for profile in variant.profiles} == {"ca"}
                for variant in peasouper.variants
            )
        )
        self.assertTrue(
            ResearchMatcher(self.catalog, frozenset({"ca"}), "strict").find("peasouper")
        )
        self.assertFalse(au.find("peasouper"))
        self.assertTrue({"e0016", "e0195", "e0196", "e0277"} <= active_ids)

    def test_identity_merge_aliases_resolve_to_merged_entry(self) -> None:
        enabled = ResearchMatcher(self.catalog, frozenset(), None, {"e0243": True})
        strict = ResearchMatcher(self.catalog, REGIONS, "strict")
        disabled = ResearchMatcher(self.catalog, REGIONS, "strict", {"e0243": False})
        for text in ("fucknuckle", "fucknuckles"):
            with self.subTest(text=text):
                self.assertEqual({m.entry_id for m in enabled.find(text)}, {"e0189"})
                self.assertEqual({m.entry_id for m in strict.find(text)}, {"e0189"})
                self.assertFalse(disabled.find(text))
        self.assertFalse(disabled.find("fuckknuckle"))

    def test_no_stale_exclusions(self) -> None:
        def words(text: str) -> list[str]:
            return [t[0] for t in _tokens(_normal(text))]

        for entry in self.catalog.entries:
            for variant in entry.variants:
                own = words(variant.text)
                for profile in variant.profiles:
                    for exclusion in profile.exclusions:
                        other = words(exclusion)
                        if variant.strategy == "stem":
                            shared = any(
                                t == own[0] or t.startswith(own[0]) for t in other
                            )
                        else:
                            shared = bool(set(other) & set(own))
                        with self.subTest(
                            variant=f"{entry.id}/{variant.id}", exclusion=exclusion
                        ):
                            self.assertTrue(shared)

    def test_batch5_entries_are_inactive_outside_their_scope(self) -> None:
        core = ResearchMatcher(self.catalog, frozenset(), "strict")
        for eid, (scope, forms) in BATCH5_FORMS.items():
            regional = ResearchMatcher(
                self.catalog,
                frozenset() if scope == "core" else frozenset({scope}),
                "strict",
            )
            for form in forms:
                with self.subTest(entry=eid, form=form):
                    self.assertTrue(any(m.entry_id == eid for m in regional.find(form)))
                    if scope != "core":
                        self.assertFalse(
                            any(m.entry_id == eid for m in core.find(form))
                        )

    def test_batch5_entries_are_contextual_with_reference_sources(self) -> None:
        sources = json.loads(PROVENANCE.read_bytes())["sources"]
        for eid in BATCH5_FORMS:
            entry = next(e for e in self.catalog.entries if e.id == eid)
            for variant in entry.variants:
                for profile in variant.profiles:
                    with self.subTest(variant=f"{eid}/{variant.id}"):
                        self.assertTrue(profile.contextual)
                        self.assertNotEqual(profile.source, "original-lexical-judgment")
                        self.assertTrue(sources[profile.source]["references"])

    def test_benign_senses_of_batch5_candidates_stay_contextual(self) -> None:
        uk = ResearchMatcher(self.catalog, frozenset({"uk-ie"}), "strict")
        for text, eid in (
            ("the Fenian Brotherhood", "e0312"),
            ("for the nonce", "e0314"),
            ("a nonce word", "e0314"),
        ):
            with self.subTest(text=text):
                hits = [m for m in uk.find(text) if m.entry_id == eid]
                self.assertTrue(hits)
                self.assertTrue(all(m.contextual for m in hits))

    def test_shitfuck_inflections_match_unconditionally(self) -> None:
        core = ResearchMatcher(self.catalog, frozenset(), "strict")
        for text in ("shitfucked", "shitfucking", "shitfuckin'", "shitfuckin’"):
            with self.subTest(text=text):
                hits = core.find(text)
                self.assertEqual([m.entry_id for m in hits], ["e0183"])
                self.assertFalse(hits[0].contextual)

    def test_strong_severe_slur_entries_have_editorial_reference_or_documented_contextual_residual(
        self,
    ) -> None:
        sources = json.loads(PROVENANCE.read_bytes())["sources"]
        residual = {}
        for entry in self.catalog.entries:
            profiles = [p for v in entry.variants for p in v.profiles]
            if not any(
                p.tier in {"strong", "severe"} or p.category == "slur" for p in profiles
            ):
                continue
            has_editorial = any(
                urlparse(ref).hostname
                and any(
                    urlparse(ref).hostname == domain
                    or urlparse(ref).hostname.endswith("." + domain)
                    for domain in EDITORIAL_DOMAINS
                )
                for p in profiles
                for ref in sources[p.source]["references"]
            )
            if has_editorial:
                self.assertNotIn(entry.id, RESIDUAL_WIKTIONARY_ONLY)
                continue
            if entry.id in ROUND2_EDITORIAL_LISTINGS:
                self.assertNotIn(entry.id, RESIDUAL_WIKTIONARY_ONLY)
                continue
            self.assertTrue(all(p.contextual for p in profiles), entry.id)
            self.assertIn(entry.id, RESIDUAL_WIKTIONARY_ONLY, entry.id)
            residual[entry.id] = RESIDUAL_WIKTIONARY_ONLY[entry.id]
        self.assertEqual(set(residual), set(RESIDUAL_WIKTIONARY_ONLY))

    def test_batch6_retired_variants_are_tombstoned_and_inactive(self) -> None:
        tombstones = set(json.loads(DATA.read_bytes()).get("retired_variant_ids", []))
        self.assertTrue(RETIRED_BATCH6 <= tombstones)
        active = {
            f"{entry.id}/{variant.id}"
            for entry in self.catalog.entries
            for variant in entry.variants
        }
        self.assertFalse(RETIRED_BATCH6 & active)
        sources = json.loads(PROVENANCE.read_bytes())["sources"]
        reviewed = {
            vid
            for record in sources.values()
            for vid in record.get("reviewed_variant_ids", [])
        }
        self.assertFalse(RETIRED_BATCH6 & reviewed)

    def test_batch6_downgraded_entries_have_no_unconditional_variant(self) -> None:
        entries = {entry.id: entry for entry in self.catalog.entries}
        for entry_id in DOWNGRADED_BATCH6:
            for variant in entries[entry_id].variants:
                with self.subTest(entry=entry_id, variant=variant.id):
                    self.assertTrue(
                        all(profile.contextual for profile in variant.profiles)
                    )

    def test_spelling_attestation_rule_has_form_specific_and_lexeme_level_evidence(
        self,
    ) -> None:
        sources = json.loads(PROVENANCE.read_bytes())["sources"]
        e0198 = next(entry for entry in self.catalog.entries if entry.id == "e0198")
        asskicking = next(v for v in e0198.variants if v.id == "v001")
        record = sources[asskicking.profiles[0].source]
        self.assertTrue(
            any(
                "ass_kicking" in ref or "ass-kicking" in ref
                for ref in record["references"]
            )
        )
        self.assertIn("orthographic variant", record["notes"])
        shitfuck = next(entry for entry in self.catalog.entries if entry.id == "e0183")
        record = sources[shitfuck.variants[0].profiles[0].source]
        self.assertIn("noun, verb and exclamation", record["notes"])

    def test_provenance_e0114_holy_mother_links_wiktionary_interjection_page(
        self,
    ) -> None:
        sources = json.loads(PROVENANCE.read_bytes())["sources"]
        record = sources["wiktionary-e0114-sweet-jesus"]
        self.assertIn(
            "https://en.wiktionary.org/wiki/Holy_Mother_of_God", record["references"]
        )
        self.assertTrue(
            {"e0114/v004", "e0114/v007"} <= set(record["reviewed_variant_ids"])
        )
        entry = next(entry for entry in self.catalog.entries if entry.id == "e0114")
        for variant_id in ("v004", "v007"):
            variant = next(v for v in entry.variants if v.id == variant_id)
            with self.subTest(variant=variant_id):
                self.assertTrue(
                    all(
                        p.source == "wiktionary-e0114-sweet-jesus"
                        for p in variant.profiles
                    )
                )
