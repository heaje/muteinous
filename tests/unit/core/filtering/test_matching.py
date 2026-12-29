import json
from dataclasses import replace
from importlib.resources import files
from typing import Any

import pytest

from muteinous.core.filtering.effective import resolve
from muteinous.core.filtering.matching import (
    Matcher,
    native_text_occurrences,
    speech_occurrences,
)
from muteinous.core.filtering.settings import CustomEntry, GlobalSettings, Preference
from muteinous.core.filtering.word_catalog import (
    WordCatalog,
    load_word_catalog,
    parse_word_catalog,
)
from muteinous.models.segment import SegmentKey
from muteinous.models.speech import SpeechAnalysisResult, WordTiming


def make_catalog(
    variants: dict[str, list[tuple[str, str, str, int | None, dict[str, Any] | None]]],
    *,
    entries: list[dict[str, Any]] | None = None,
) -> WordCatalog:
    profile = {
        "scope": "core",
        "presets": ["strict"],
        "tier": "strong",
        "category": "profanity",
        "contextual": False,
        "exclusions": [],
        "source": "fixture",
    }
    rows = entries or [
        {
            "id": eid,
            "variants": [
                {
                    "id": vid,
                    "text": text,
                    "strategy": strategy,
                    "target_token": target,
                    "profiles": [dict(profile, **(extra or {}))],
                }
                for vid, text, strategy, target, extra in values
            ],
        }
        for eid, values in variants.items()
    ]
    return parse_word_catalog(
        json.dumps(
            {
                "catalog_id": "fixture",
                "version": "1",
                "entries": rows,
                "retired_entry_ids": [],
                "retired_variant_ids": [],
                "entry_aliases": {},
                "variant_aliases": {},
            }
        ).encode()
    )


def matcher(cat: WordCatalog, settings: GlobalSettings | None = None) -> Matcher:
    return Matcher(cat, resolve(cat.as_catalog(), settings or GlobalSettings()))


def test_unicode_offsets_repeats_and_strategies() -> None:
    cat = make_catalog(
        {
            "e1": [
                ("v1", "café", "whole", None, None),
                ("v2", "straße plan", "phrase", 0, None),
                ("v3", "blorf", "stem", None, None),
            ]
        }
    )
    m = matcher(cat)
    text = "cafe\u0301 STRASSE plan blorfing"
    found = m.find(text)
    assert [
        (text[x.evidence_start : x.evidence_end], text[x.target_start : x.target_end])
        for x in found
    ] == [
        ("cafe\u0301", "cafe\u0301"),
        ("STRASSE plan", "STRASSE"),
        ("blorfing", "blorfing"),
    ]
    native = native_text_occurrences(
        m, SegmentKey("game", "segment"), "blorfing blorfing"
    )
    assert len(native) == 2
    assert all(occurrence.match.contextual is False for occurrence in native)
    assert m.find("blorfing")


def test_profile_exclusions_selection_and_explicit_enable() -> None:
    rows = [
        {
            "id": "e1",
            "variants": [
                {
                    "id": "v1",
                    "text": "blorf",
                    "strategy": "whole",
                    "target_token": None,
                    "profiles": [
                        {
                            "scope": "core",
                            "presets": ["strict"],
                            "tier": "strong",
                            "category": "profanity",
                            "contextual": False,
                            "exclusions": ["blue blorf"],
                            "source": "core",
                        },
                        {
                            "scope": "uk-ie",
                            "presets": ["strict"],
                            "tier": "moderate",
                            "category": "profanity",
                            "contextual": True,
                            "exclusions": [],
                            "source": "regional",
                        },
                    ],
                }
            ],
        }
    ]
    cat = make_catalog({}, entries=rows)
    selected = Matcher(
        cat, resolve(cat.as_catalog(), GlobalSettings(regions=frozenset({"uk-ie"})))
    )
    assert selected.find("blue blorf")[0].contextual
    assert selected.find("blorf")[0].classifications == (
        ("profanity", "moderate"),
        ("profanity", "strong"),
    )
    no_region = Matcher(
        cat, resolve(cat.as_catalog(), GlobalSettings(regions=frozenset()))
    )
    assert no_region.find("blue blorf") == ()
    explicit = Matcher(
        cat,
        resolve(
            cat.as_catalog(),
            GlobalSettings(
                preset_id="none",
                regions=frozenset(),
                entry_preferences={"e1": Preference.ENABLE},
            ),
        ),
    )
    assert explicit.find("blorf")[0].contextual is False


def test_targets_conflicts_and_speech_unaligned() -> None:
    cat = make_catalog(
        {
            "e1": [("v1", "blorf plonk", "phrase", 1, None)],
            "e2": [("v1", "plonk", "whole", None, {"contextual": True})],
        }
    )
    m = matcher(cat)
    hits = m.find("blorf plonk")
    assert {(x.target_start, x.target_end) for x in hits} == {(6, 11)}
    assert not hits[0].contextual and not hits[0].conflict
    key = SegmentKey("game", "speech")
    result = SpeechAnalysisResult(
        key,
        "blorf plonk",
        (
            WordTiming("blorf", 1.0, 1.2, 0.01),
            WordTiming("plonk"),
        ),
        3.0,
    )
    occurrence = speech_occurrences(m, result)[0]
    assert occurrence.segment_key == key
    assert occurrence.start is None and occurrence.end is None
    assert occurrence.match == hits[0]
    aligned = SpeechAnalysisResult(
        key,
        "blorf plonk",
        (
            WordTiming("blorf", 1.0, 1.2, 0.01),
            WordTiming("plonk", 1.3, 1.5, 0.99),
        ),
        3.0,
    )
    assert (
        speech_occurrences(m, aligned)[0].start,
        speech_occurrences(m, aligned)[0].end,
    ) == (1.3, 1.5)


def test_parser_rejects_duplicate_keys_and_duplicate_forms_and_identity_mismatch() -> (
    None
):
    with pytest.raises(ValueError):
        parse_word_catalog(b'{"catalog_id":"x","catalog_id":"y"}')
    cat = make_catalog({"e1": [("v1", "blorf", "whole", None, None)]})
    config = resolve(cat.as_catalog(), GlobalSettings())
    with pytest.raises(ValueError, match="identity"):
        Matcher(
            cat,
            config.__class__(
                "other",
                config.catalog_version,
                config.preset_id,
                config.region_ids,
                config.enabled_entry_ids,
                config.explicitly_enabled_entry_ids,
                config.custom_entries,
                config.audio_enabled,
                config.text_enabled,
                config.audio,
                config.text,
            ),
        )


def test_phrase_containment_and_spelling_equivalence() -> None:
    cat = make_catalog(
        {
            "e1": [("v1", "son of a bitch", "phrase", None, None)],
            "e2": [("v1", "bitch", "whole", None, {"contextual": True})],
            "e3": [("v1", "smart ass", "phrase", 1, None)],
        }
    )
    m = matcher(cat)
    nested = m.find("son of a bitch")
    assert len(nested) == 1
    assert nested[0].target_start == 0
    assert nested[0].identities == (("e2", "v1"),)
    assert len(m.find("smart-ass")) == 1
    closed = m.find("smartass")[0]
    assert (closed.target_start, closed.target_end) == (0, 8)
    assert not m.find("smart,ass")


def test_hyphenated_whole_forms_match_space_and_closed_spellings() -> None:
    cat = make_catalog(
        {
            "e1": [("v1", "smart-blorf", "whole", 1, None)],
        }
    )
    m = matcher(cat)
    for text, target in (
        ("smart-blorf", "blorf"),
        ("smart blorf", "blorf"),
        ("smartblorf", "smartblorf"),
    ):
        found = m.find(text)
        assert len(found) == 1
        hit = found[0]
        assert (hit.entry_id, hit.variant_id) == ("e1", "v1")
        assert text[hit.target_start : hit.target_end] == target


def test_custom_precedence_and_classification_categories_and_catalog_identity() -> None:
    cat = make_catalog(
        {
            "e1": [("v1", "blorf", "whole", None, None)],
            "e2": [
                (
                    "v1",
                    "deityword",
                    "whole",
                    None,
                    {"category": "deity", "tier": "severe"},
                )
            ],
            "e3": [
                (
                    "v1",
                    "slurword",
                    "whole",
                    None,
                    {"category": "slur", "tier": "strong"},
                )
            ],
            "e4": [
                (
                    "v1",
                    "crudeword",
                    "whole",
                    None,
                    {"category": "crude", "tier": "moderate"},
                )
            ],
        }
    )
    settings = GlobalSettings(
        custom_entries=(
            CustomEntry("custom.blorf", "blorf"),
            CustomEntry("custom.symbol", "foo/bar"),
        )
    )
    config = resolve(cat.as_catalog(), settings)
    match = Matcher(cat, config).find("blorf")[0]
    assert match.entry_id == "custom.blorf"
    assert match.judge_categories == ()
    assert match.identities == (("e1", "v1"),)
    deity = Matcher(cat, resolve(cat.as_catalog(), GlobalSettings())).find("deityword")[
        0
    ]
    assert deity.judge_categories == ("deity",)
    standard = Matcher(cat, resolve(cat.as_catalog(), GlobalSettings()))
    assert standard.find("slurword")[0].judge_categories == ("slur-ambiguous",)
    assert standard.find("crudeword")[0].judge_categories == ("profanity-mild",)
    assert Matcher(cat, config).find("foo/bar")[0].entry_id == "custom.symbol"
    assert config.catalog_content_hash == cat.sha256
    assert (
        load_word_catalog().sha256
        == parse_word_catalog(
            files("muteinous.core.filtering")
            .joinpath("data/word_catalog/catalog.json")
            .read_bytes()
        ).sha256
    )


def test_custom_apostrophes_match_ascii_and_curly_on_either_side() -> None:
    cat = make_catalog({"e1": [("v1", "ordinary", "whole", None, None)]})
    for custom_text in ("foo'bar", "foo\u2019bar"):
        config = resolve(
            cat.as_catalog(),
            GlobalSettings(
                custom_entries=(CustomEntry("custom.apostrophe", custom_text),)
            ),
        )
        custom_matcher = Matcher(cat, config)
        for text in ("foo'bar", "foo\u2019bar"):
            assert [hit.entry_id for hit in custom_matcher.find(text)] == [
                "custom.apostrophe"
            ]


def test_possessives_extend_listed_forms_and_keep_phrase_targets() -> None:
    cat = make_catalog(
        {
            "e1": [("v1", "aa bb", "phrase", None, None)],
            "e2": [("v1", "cc dd", "phrase", 0, None)],
            "e3": [("v1", "ee ff", "phrase", 1, None)],
        }
    )
    m = matcher(cat)
    for apostrophe in ("'", "’"):
        text = f"aa bb{apostrophe}s"
        hit = m.find(text)[0]
        assert text[hit.evidence_start : hit.evidence_end] == text
        assert text[hit.target_start : hit.target_end] == text
        text = f"cc dd{apostrophe}s"
        hit = m.find(text)[0]
        assert text[hit.evidence_start : hit.evidence_end] == text
        assert text[hit.target_start : hit.target_end] == "cc"
        text = f"ee ff{apostrophe}s"
        hit = m.find(text)[0]
        assert text[hit.target_start : hit.target_end] == f"ff{apostrophe}s"
    assert not m.find("aa's bb")


def test_listed_internal_possessive_phrase_takes_a_final_possessive() -> None:
    for declared in ("zorp's blen", "zorp’s blen"):
        for suffix in ("'s", "’s"):
            text = f"{declared}{suffix}"
            for entry, target_token, expected_target in (
                ("whole", None, text),
                ("first", 0, declared.split()[0]),
                ("last", 1, f"blen{suffix}"),
            ):
                cat = make_catalog(
                    {entry: [("v1", declared, "phrase", target_token, None)]}
                )
                m = matcher(cat)
                hit = next(hit for hit in m.find(text) if hit.entry_id == entry)
                assert text[hit.evidence_start : hit.evidence_end] == text
                assert text[hit.target_start : hit.target_end] == expected_target
    assert not m.find("zorp blen's")


def test_listed_internal_possessive_phrase_keeps_bare_spellings() -> None:
    cat = make_catalog({"e1": [("v1", "zorp's blen", "phrase", None, None)]})
    m = matcher(cat)
    for surface in ("zorp's blen", "zorp's-blen", "zorp'sblen"):
        for suffix in ("'s", "’s"):
            text = f"{surface}{suffix}"
            hit = m.find(text)[0]
            assert text[hit.evidence_start : hit.evidence_end] == text


def test_internal_possessive_exclusion_intersects_final_possessive_phrase() -> None:
    cat = make_catalog(
        {
            "e1": [
                (
                    "v1",
                    "zorp's blen",
                    "phrase",
                    None,
                    {"exclusions": ["blue zorp's blen"]},
                )
            ]
        }
    )
    assert not matcher(cat).find("blue zorp's blen's")


def test_declared_suffixed_phrase_variant_keeps_its_identity() -> None:
    cat = make_catalog(
        {
            "e1": [
                ("base", "zorp's blen", "phrase", None, None),
                ("declared", "zorp's blen's", "phrase", None, None),
            ]
        }
    )
    text = "zorp's blen's"
    hits = matcher(cat).find(text)
    assert len(hits) == 1
    assert hits[0].variant_id == "declared"
    assert text[hits[0].evidence_start : hits[0].evidence_end] == text


def test_narrow_possessive_exclusions_remain_distinct() -> None:
    cat = make_catalog(
        {
            "e1": [
                (
                    "v1",
                    "blorf",
                    "whole",
                    None,
                    {"exclusions": ["blue blorf", "blorf in the armor"]},
                )
            ]
        }
    )
    m = matcher(cat)
    assert not m.find("blue blorf's")
    assert not m.find("blue blorf’s")
    assert not m.find("blorf's in the armor")
    assert not m.find("blorf’s in the armor")
    assert [hit.entry_id for hit in m.find("blue's blorf")] == ["e1"]


@pytest.mark.parametrize("apostrophe", ("'", "’"))
def test_custom_single_matches_possessive_and_keeps_full_spans(
    apostrophe: str,
) -> None:
    cat = make_catalog({"e1": [("v1", "ordinary", "whole", None, None)]})
    custom = matcher(
        cat,
        GlobalSettings(custom_entries=(CustomEntry("custom.zork", "zork"),)),
    )
    text = f"zork{apostrophe}s door"
    hit = custom.find(text)[0]
    assert text[hit.evidence_start : hit.evidence_end] == f"zork{apostrophe}s"
    assert text[hit.target_start : hit.target_end] == f"zork{apostrophe}s"
    bare = "zork door"
    hit = custom.find(bare)[0]
    assert bare[hit.evidence_start : hit.evidence_end] == "zork"
    assert bare[hit.target_start : hit.target_end] == "zork"


@pytest.mark.parametrize("apostrophe", ("'", "’"))
def test_custom_phrase_matches_final_possessive_only(apostrophe: str) -> None:
    cat = make_catalog({"e1": [("v1", "ordinary", "whole", None, None)]})
    custom = matcher(
        cat,
        GlobalSettings(custom_entries=(CustomEntry("custom.phrase", "aa bb"),)),
    )
    for text in (f"aa bb{apostrophe}s", f"aa-bb{apostrophe}s", f"aabb{apostrophe}s"):
        hit = custom.find(text)[0]
        assert text[hit.evidence_start : hit.evidence_end] == text
        assert text[hit.target_start : hit.target_end] == text
    assert not custom.find(f"aa{apostrophe}s bb")


@pytest.mark.parametrize(
    ("entry", "text"),
    (
        ("foo/bar", "foo/bar's"),
        ("foo/bar", "foo/bar’s"),
        ("zork's den", "zork's den's"),
        ("zork's den", "zork’s den's"),
        ("zork's den", "zork's den’s"),
        ("zork's den", "zork’s den’s"),
    ),
)
def test_custom_literal_accepts_final_possessive(entry: str, text: str) -> None:
    cat = make_catalog({"e1": [("v1", "ordinary", "whole", None, None)]})
    custom = matcher(
        cat,
        GlobalSettings(custom_entries=(CustomEntry("custom.literal", entry),)),
    )
    hit = custom.find(text)[0]
    assert text[hit.evidence_start : hit.evidence_end] == text
    assert text[hit.target_start : hit.target_end] == text


@pytest.mark.parametrize("apostrophe", ("'", "’"))
def test_custom_possessive_rejects_non_suffix_variants(apostrophe: str) -> None:
    cat = make_catalog({"e1": [("v1", "ordinary", "whole", None, None)]})
    custom = matcher(
        cat,
        GlobalSettings(custom_entries=(CustomEntry("custom.zork", "zork"),)),
    )
    assert not custom.find(f"zork{apostrophe}sx")
    assert not custom.find("zorks")
    assert not custom.find("zork'd")


@pytest.mark.parametrize("apostrophe", ("'", "’"))
def test_custom_punctuation_ending_does_not_take_possessive_suffix(
    apostrophe: str,
) -> None:
    cat = make_catalog({"e1": [("v1", "ordinary", "whole", None, None)]})
    custom = matcher(
        cat,
        GlobalSettings(custom_entries=(CustomEntry("custom.zork", "zork!"),)),
    )
    text = f"zork!{apostrophe}s"
    hits = custom.find(text)
    assert len(hits) == 1
    assert text[hits[0].evidence_start : hits[0].evidence_end] == "zork!"
    assert text[hits[0].target_start : hits[0].target_end] == "zork!"


@pytest.mark.parametrize("apostrophe", ("'", "’"))
def test_custom_possessive_precedes_contextual_listed_word(apostrophe: str) -> None:
    cat = make_catalog({"e1": [("v1", "blorf", "whole", None, {"contextual": True})]})
    custom = matcher(
        cat,
        GlobalSettings(custom_entries=(CustomEntry("custom.blorf", "blorf"),)),
    )
    text = f"blorf{apostrophe}s"
    hits = custom.find(text)
    assert len(hits) == 1
    assert hits[0].entry_id == "custom.blorf"
    assert not hits[0].contextual
    assert hits[0].identities == (("e1", "v1"),)


def test_listed_possessive_variant_keeps_identity_without_duplicate() -> None:
    cat = make_catalog(
        {
            "e1": [
                (
                    "base",
                    "blorf",
                    "whole",
                    None,
                    {"contextual": True, "exclusions": ["blue blorf"]},
                ),
                ("possessive", "blorf’s", "whole", None, None),
            ]
        }
    )
    m = matcher(cat)
    hits = m.find("blorf’s")
    assert len(hits) == 1
    assert hits[0].variant_id == "possessive"
    assert hits[0].contextual
    assert not m.find("blue blorf’s")


def test_listed_multipart_possessive_spellings_keep_their_variant() -> None:
    cat = make_catalog(
        {
            "e1": [
                ("hyphenated", "aa-bb", "whole", None, None),
                ("possessive", "aa-bb's", "whole", None, None),
            ]
        }
    )
    m = matcher(cat)
    for text in ("aa bb's", "aabb's"):
        hits = m.find(text)
        assert len(hits) == 1
        assert hits[0].variant_id == "possessive"
        assert text[hits[0].target_start : hits[0].target_end] == text


def test_joined_possessive_prefers_declared_whole_word_variant() -> None:
    cat = make_catalog(
        {
            "e1": [
                ("phrase", "smart ass", "phrase", 1, None),
                ("joined", "smartass", "whole", None, None),
            ]
        }
    )
    text = "smartass's"
    hits = matcher(cat).find(text)
    assert len(hits) == 1
    assert hits[0].variant_id == "joined"
    assert text[hits[0].target_start : hits[0].target_end] == text


def test_alias_resolution_inactive_ids_and_fingerprint_exclusion() -> None:
    catalog = make_catalog({"e2": [("v1", "blorf", "whole", None, None)]})
    interface = replace(catalog.as_catalog(), entry_aliases=(("e1", "e2"),))
    settings = GlobalSettings(
        preset_id="none", entry_preferences={"e1": Preference.ENABLE}
    )
    resolved = resolve(interface, settings)
    assert resolved.enabled_entry_ids == ("e2",)
    assert resolved.inactive_entry_ids == ()
    overridden = resolve(
        interface,
        GlobalSettings(
            preset_id="none",
            entry_preferences={
                "e1": Preference.ENABLE,
                "e2": Preference.DISABLE,
                "missing": Preference.ENABLE,
            },
        ),
    )
    assert overridden.inactive_entry_ids == ("e1", "missing")
    without_unknown = resolve(
        interface,
        GlobalSettings(
            preset_id="none",
            entry_preferences={"e1": Preference.ENABLE, "e2": Preference.DISABLE},
        ),
    )
    assert overridden.policy_fingerprint == without_unknown.policy_fingerprint


def test_same_target_winner_context_and_classification_rules() -> None:
    entries: list[dict[str, Any]] = [
        {
            "id": "e1",
            "variants": [
                {
                    "id": "v1",
                    "text": "aa bb",
                    "strategy": "phrase",
                    "target_token": 1,
                    "profiles": [
                        {
                            "scope": "core",
                            "presets": ["strict"],
                            "tier": "strong",
                            "category": "profanity",
                            "contextual": False,
                            "exclusions": [],
                            "source": "fixture",
                        }
                    ],
                }
            ],
        },
        {
            "id": "e2",
            "variants": [
                {
                    "id": "v1",
                    "text": "bb",
                    "strategy": "whole",
                    "target_token": None,
                    "profiles": [
                        {
                            "scope": "core",
                            "presets": ["strict"],
                            "tier": "strong",
                            "category": "profanity",
                            "contextual": True,
                            "exclusions": [],
                            "source": "fixture",
                        }
                    ],
                }
            ],
        },
    ]
    specific = Matcher(
        make_catalog({}, entries=entries),
        resolve(
            make_catalog({}, entries=entries).as_catalog(),
            GlobalSettings(),
        ),
    ).find("aa bb")
    assert len(specific) == 1
    assert not specific[0].contextual and not specific[0].conflict

    entries[0]["variants"][0]["profiles"][0]["contextual"] = True
    entries[1]["variants"][0]["profiles"][0]["contextual"] = False
    nested_catalog = make_catalog({}, entries=entries)
    nested = matcher(nested_catalog).find("aa bb")
    assert len(nested) == 1
    # An unconditional member with evidence contained by the longest evidence wins.
    assert not nested[0].contextual and not nested[0].conflict

    entries[1]["variants"][0]["profiles"][0]["category"] = "slur"
    entries[1]["variants"][0]["profiles"][0]["tier"] = "severe"
    incompatible = make_catalog({}, entries=entries)
    conflict = matcher(incompatible).find("aa bb")[0]
    # An unconditional member with evidence contained by the longest evidence wins.
    assert not conflict.contextual and not conflict.conflict


def test_unconditional_inner_evidence_at_phrase_edge_wins() -> None:
    cat = make_catalog(
        {
            "e1": [("v1", "go blorf", "phrase", 1, {"contextual": True})],
            "e2": [("v1", "blorf", "whole", None, None)],
        }
    )
    hits = matcher(cat).find("go blorf")
    assert len(hits) == 1
    # The unconditional member's evidence is a proper part of the longer evidence.
    assert not hits[0].contextual
    assert not hits[0].conflict


def test_three_level_nesting_absorbs_by_any_unconditional_container() -> None:
    cat = make_catalog(
        {
            "e1": [("v1", "aa bb cc", "phrase", None, {"contextual": True})],
            "e2": [("v1", "bb cc", "phrase", None, None)],
            "e3": [("v1", "cc", "whole", None, None)],
        }
    )
    hits = matcher(cat).find("aa bb cc")
    assert {(hit.entry_id, hit.variant_id) for hit in hits} == {
        ("e1", "v1"),
        ("e2", "v1"),
    }
    middle = next(hit for hit in hits if hit.entry_id == "e2")
    assert middle.identities == (("e3", "v1"),)


def test_partial_contextual_targets_conflict_and_both_survive() -> None:
    cat = make_catalog(
        {
            "e1": [("v1", "aa bb", "phrase", None, {"contextual": True})],
            "e2": [("v1", "bb cc", "phrase", None, {"contextual": True})],
        }
    )
    hits = matcher(cat).find("aa bb cc")
    assert {hit.entry_id for hit in hits} == {"e1", "e2"}
    assert all(hit.contextual and hit.conflict for hit in hits)
