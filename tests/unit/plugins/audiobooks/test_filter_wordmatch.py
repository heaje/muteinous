"""Contract tests for the experimental audiobook transcript matcher."""

import sys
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
def wordlist(tmp_path: Path) -> Wordlist:
    path = tmp_path / "words.toml"
    path.write_text(
        """
[[word]]
text = "ass"
match = "word"
category = "profanity"
level = "moderate"
ambiguous = true
forms = ["asses", "ass's", "assed", "assing"]

[[word]]
text = "hell"
match = "word"
category = "profanity"
level = "moderate"
ambiguous = true

[[word]]
text = "bad phrase"
match = "phrase"
category = "crude"
level = "strong"

[[word]]
text = "crud"
match = "stem"
category = "profanity"
level = "strong"

[allow]
harsh = true

[presets.moderate]
include = ["profanity:moderate", "crude:strong"]

[presets.strict]
include = ["profanity:*", "crude:*"]
""",
        encoding="utf-8",
    )
    return load_wordlist(path)


@pytest.mark.parametrize(
    "tokens",
    [
        ["boring", "ass"],
        ["long", "ass"],
        ["dumbass"],
        ["half-assed"],
        ["Ass!"],
        ["ass-kicking"],
        ["asses"],
        ["ass's"],
        ["assed"],
        ["assing"],
        ["jackass"],
        ["asshole"],
        ["ass-kicking"],
    ],
)
def test_ass_variants_are_targets(wordlist: Wordlist, tokens: list[str]) -> None:
    found = find_matches(tokens, wordlist)
    assert found
    assert found[-1].target == (len(tokens) - 1,)
    if tokens[0] in {"boring", "long"}:
        assert found[-1].target == (1,)


@pytest.mark.parametrize(
    "token",
    [
        "class",
        "passage",
        "assessment",
        "assassin",
        "Cassie",
        "glass",
        "bass",
        "harass",
        "embarrassing",
        "assume",
        "hassle",
        "sassy",
    ],
)
def test_ass_non_targets_are_not_matched(wordlist: Wordlist, token: str) -> None:
    assert not find_matches([token], wordlist)


def test_phrase_indices_punctuation_and_hyphen_parts(wordlist: Wordlist) -> None:
    matches = find_matches(["A", "bad-", "phrase!"], wordlist)
    phrase = next(match for match in matches if match.entry_text == "bad phrase")
    assert phrase.token_range == (1, 2)
    assert phrase.target == (1, 2)
    assert phrase.surface == "bad- phrase!"


def test_ambiguous_entries_are_censored_and_allow_list_excludes(
    wordlist: Wordlist,
) -> None:
    matches = find_matches(["a", "hell", "of", "a", "day", "harsh"], wordlist)
    assert [match.entry_text for match in matches] == ["hell"]
    assert matches[0].ambiguous
    assert matches[0].target == (1,)


def test_strict_only_counts_and_ass_review_indices(wordlist: Wordlist) -> None:
    assert strict_only_counts(["cruddy", "bad", "phrase"], wordlist) == {"crud": 1}
    assert explain_unmatched_ass_like(["class", "ass!", "glass"]) == (0, 2)


def test_relative_scan_arguments_refuse_with_structured_json(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from experiments.audiobook_filter import scan_real

    monkeypatch.setattr(sys, "argv", ["scan_real.py", "ffmpeg.exe", "book.m4b"])
    assert scan_real.main() == 2
    assert '"error": "relative paths are not accepted"' in capsys.readouterr().out
