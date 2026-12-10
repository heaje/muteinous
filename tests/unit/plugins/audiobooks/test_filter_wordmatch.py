"""Table-driven matching contracts for audiobook censor vocabulary."""

from __future__ import annotations

import sys
from dataclasses import replace
from pathlib import Path

import pytest

from experiments.audiobook_filter.wordmatch import (
    Wordlist,
    explain_unmatched_ass_like,
    find_matches,
    load_wordlist,
    strict_only_counts,
)


@pytest.fixture
def matching_wordlist(tmp_path: Path) -> Wordlist:
    path = tmp_path / "matcher.toml"
    path.write_text(
        """
[allow]
harsh = true

[[word]]
text = "hell"
match = "word"
category = "profanity"
level = "moderate"

[[word]]
text = "big-ass"
forms = ["hard-ass", "dumb-ass", "smart-ass", "kick-ass", "half-assed", "grown-ass", "ass-tasting"]
match = "word"
category = "profanity"
level = "moderate"

[[word]]
text = "bad phrase"
match = "phrase"
category = "crude"
level = "strong"

[[word]]
text = "crud"
match = "stem"
category = "crude"
level = "strong"

[[word]]
text = "harsh"
match = "word"
category = "profanity"
level = "moderate"

[[word]]
text = "god"
match = "word"
category = "profanity"
level = "strict"

[[word]]
text = "damn"
match = "word"
category = "profanity"
level = "strict"

[[word]]
text = "god damn"
match = "phrase"
category = "profanity"
level = "strict"

[[word]]
text = "twat"
match = "stem"
category = "profanity"
level = "moderate"

[[word]]
text = "fuck"
match = "stem"
category = "profanity"
level = "moderate"

[presets.moderate]
include = ["profanity:moderate", "crude:strong"]

[presets.strict]
include = ["profanity:*", "crude:*"]
""",
        encoding="utf-8",
    )
    return load_wordlist(path, "moderate")


@pytest.mark.parametrize(
    ("tokens", "expected_targets"),
    [
        (["Big-ass"], [(0,)]),
        (["big", "ass"], [(1,)]),
        (["Hard-ass"], [(0,)]),
        (["half-assed"], [(0,)]),
        (["grown-ass"], [(0,)]),
        (["ass-tasting"], [(0,)]),
        (["boring", "ass"], [(1,)]),
        (["long", "ass"], [(1,)]),
        (["dumbass"], [(0,)]),
        (["jackass"], [(0,)]),
        (["badass"], [(0,)]),
        (["smartass"], [(0,)]),
        (["hardass"], [(0,)]),
        (["fatass"], [(0,)]),
        (["fatasses"], [(0,)]),
        (["lardass"], [(0,)]),
        (["kickass"], [(0,)]),
        (["kickasses"], [(0,)]),
        (["lazyass"], [(0,)]),
        (["tightass"], [(0,)]),
        (["wiseass"], [(0,)]),
        (["candyass"], [(0,)]),
        (["hotass"], [(0,)]),
        (["sexyass"], [(0,)]),
        (["assholes"], [(0,)]),
        (["asswipe"], [(0,)]),
        (["asshat"], [(0,)]),
        (["assclown"], [(0,)]),
        (["assface"], [(0,)]),
        (["asskicker"], [(0,)]),
        (["asskicking"], [(0,)]),
        (["assed"], [(0,)]),
        (["ass"], [(0,)]),
        (["asses"], [(0,)]),
        (["ass's"], [(0,)]),
        (["assing"], [(0,)]),
        (["hell"], [(0,)]),
    ],
)
def test_selected_complete_forms_and_ass_targets(
    matching_wordlist: Wordlist,
    tokens: list[str],
    expected_targets: list[tuple[int, ...]],
) -> None:
    matches = find_matches(tokens, matching_wordlist)
    assert [match.target for match in matches] == expected_targets


@pytest.mark.parametrize(
    "tokens",
    [
        ["big"],
        ["hard"],
        ["dumb"],
        ["smart"],
        ["kick"],
        ["big", "problem"],
        ["hard", "time"],
        ["dumb", "idea"],
        ["smart", "move"],
        ["kick", "off"],
        ["passed"],
        ["passes"],
        ["grasses"],
        ["carcasses"],
        ["bluegrass"],
        ["sunglasses"],
        ["x-class"],
        ["saltwater"],
        ["glassy-eyed"],
        ["classmates"],
        ["assume"],
        ["assigned"],
    ],
)
def test_partial_forms_and_innocent_words_do_not_match(
    matching_wordlist: Wordlist, tokens: list[str]
) -> None:
    assert find_matches(tokens, matching_wordlist) == []


def test_strict_only_god_and_damn_and_complete_phrase(
    matching_wordlist: Wordlist,
) -> None:
    assert find_matches(["god"], matching_wordlist) == []
    assert find_matches(["damn"], matching_wordlist) == []
    assert find_matches(["god", "damn"], matching_wordlist) == []
    strict = replace(
        matching_wordlist,
        preset="strict",
        rules=matching_wordlist.strict_rules,
    )
    assert {match.entry_text for match in find_matches(["god", "damn"], strict)} == {
        "god",
        "damn",
        "god damn",
    }
    assert strict_only_counts(["god", "damn"], matching_wordlist) == {
        "damn": 1,
        "god": 1,
        "god damn": 1,
    }


def test_phrase_indices_stem_allow_and_unmatched_ass_indices(
    matching_wordlist: Wordlist,
) -> None:
    phrase = find_matches(["A", "bad-", "phrase!"], matching_wordlist)
    assert [(match.token_range, match.target) for match in phrase] == [((1, 2), (1, 2))]
    matches = find_matches(["cruddy", "bad", "phrase", "harsh"], matching_wordlist)
    assert [match.entry_text for match in matches] == ["crud", "bad phrase"]
    assert explain_unmatched_ass_like(["class", "ass!", "glass"]) == (0, 2)


@pytest.mark.parametrize(
    ("stem", "tokens", "expected"),
    [
        ("twat", ["twatty"], True),
        ("twat", ["salttwat"], True),
        ("twat", ["saltwater"], False),
        ("twat", ["scunthorpe"], False),
        ("fuck", ["motherfucker"], True),
        ("fuck", ["unfuckable"], True),
        ("cunt", ["scunthorpe"], False),
        ("shit", ["shitake"], False),
        ("shit", ["shiitake"], False),
        ("cock", ["cockpit"], False),
        ("cock", ["cockroach"], False),
        ("cock", ["peacock"], False),
        ("cock", ["hancock"], False),
        ("dick", ["dickens"], False),
        ("dick", ["dickinson"], False),
        ("hell", ["hellenic"], False),
        ("hell", ["hello"], False),
        ("hell", ["shellfish"], False),
        ("hell", ["seashell"], False),
        ("ass", ["assassin"], False),
    ],
)
def test_short_stems_are_anchored_and_long_stems_remain_substrings(
    tmp_path: Path, stem: str, tokens: list[str], expected: bool
) -> None:
    path = tmp_path / "stem.toml"
    path.write_text(
        f"""
[[word]]
text = "{stem}"
match = "stem"
category = "profanity"
level = "moderate"
[presets.moderate]
include = ["profanity:moderate"]
[presets.strict]
include = ["profanity:*"]
""",
        encoding="utf-8",
    )
    assert bool(find_matches(tokens, load_wordlist(path))) is expected


def test_allow_overrides_stem_match(tmp_path: Path) -> None:
    path = tmp_path / "allow.toml"
    path.write_text(
        """
allow = ["twatty"]
[[word]]
text = "twat"
match = "stem"
category = "profanity"
level = "moderate"
[presets.moderate]
include = ["profanity:moderate"]
[presets.strict]
include = ["profanity:*"]
""",
        encoding="utf-8",
    )
    assert find_matches(["twatty"], load_wordlist(path)) == []


def test_scan_real_refuses_relative_arguments(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from experiments.audiobook_filter import scan_real

    monkeypatch.setattr(sys, "argv", ["scan_real.py", "ffmpeg.exe", "book.m4b"])
    assert scan_real.main() == 2
    assert '"error": "relative paths are not accepted"' in capsys.readouterr().out
