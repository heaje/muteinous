from timing_compare import match_words, read_wordlist


def test_matches_normalized_words_in_order_and_counts_unmatched():
    left = [{"text": "Hello,"}, {"text": "world!"}, {"text": "again"}]
    right = [{"text": "hello"}, {"text": "world"}, {"text": "today"}]

    matched, left_only, right_only = match_words(left, right)

    assert len(matched) == 2
    assert left_only == right_only == 1


def test_read_wordlist_uses_word_entries_only(tmp_path):
    wordlist = tmp_path / "words.toml"
    wordlist.write_text(
        "[[word]]\n"
        'text = "Alpha"\n'
        'forms = ["Beta", ""]\n'
        "\n"
        "[unrelated]\n"
        'idiom = "Gamma"\n'
        'allow = ["Delta"]\n',
        encoding="utf-8",
    )

    assert read_wordlist(wordlist) == {"alpha", "beta"}
