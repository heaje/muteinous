from timing_compare import match_words


def test_matches_normalized_words_in_order_and_counts_unmatched():
    left = [{"text": "Hello,"}, {"text": "world!"}, {"text": "again"}]
    right = [{"text": "hello"}, {"text": "world"}, {"text": "today"}]

    matched, left_only, right_only = match_words(left, right)

    assert len(matched) == 2
    assert left_only == right_only == 1
