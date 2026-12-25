import e2_public


def test_seeded_bad_cases_are_reproducible(tmp_path, monkeypatch):
    monkeypatch.setattr(e2_public, "DATA", tmp_path)
    (tmp_path / "payload").write_bytes(b"header8-data")
    (tmp_path / "expected").write_bytes(b"expected")
    vectors = [
        {
            "name": "dickens",
            "codec": "bitknit",
            "compressed": "payload",
            "expected": "expected",
        },
        {
            "name": "other",
            "codec": "kraken",
            "compressed": "payload",
            "expected": "expected",
        },
    ]
    assert e2_public.make_cases(vectors) == e2_public.make_cases(vectors)


def test_outcome_keeps_panic_and_crash_distinct():
    expected = b"expected"
    assert e2_public.outcome({"status": "panicked"}, expected) == "panicked"
    assert e2_public.outcome({"status": "crashed"}, expected) == "crashed"


def test_timeout_kills_stalled_child_and_replacement_decodes():
    payload = b"known valid bytes"
    result = e2_public.timeout_test("stub_decoder", payload, payload, deadline=1.0)

    assert result["parent_reported"] == "timeout"
    assert result["elapsed_seconds"] >= result["deadline_seconds"]
    assert result["child_gone"]
    assert result["replacement_child_works"]
