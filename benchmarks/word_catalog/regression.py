"""Read the historical corpus for development/regression only.

The original bytes and row IDs remain in place for historical reproducibility.
Do not submit these rows or relabeled copies as independent TEST evidence.
"""

from __future__ import annotations

import hashlib
import json
import unicodedata
from pathlib import Path
from typing import Any

from corpus import REQUIRED_FILES, load_jsonl

HISTORICAL_DIRECTORY = (
    Path(__file__).resolve().parents[2] / "tests" / "fixtures" / "word_catalog_eval"
)


PUBLIC_DOMAIN_DEVELOPMENT = Path(__file__).with_name("project_data") / "public_domain_dev.json"
SYNTHETIC_DEVELOPMENT = Path(__file__).with_name("project_data") / "synthetic_dev.json"


def load_public_domain_development() -> list[dict[str, Any]]:
    """Catalog-author-exposed public-domain negatives; never formal evidence."""
    data = json.loads(PUBLIC_DOMAIN_DEVELOPMENT.read_bytes())
    rows = data["rows"]
    if not rows or len({row["id"] for row in rows}) != len(rows) or any(
        row["split"] != "regression" or row["family"] != "T3"
        or row["source_kind"] != "public-domain" or row["expected"] != "no-match"
        or row["subtype"] not in ("benign-paragraph", "benign-sentence", "scunthorpe", "name", "compound")
        for row in rows
    ):
        raise ValueError("invalid public-domain development corpus")
    sources = data["sources"]
    paragraphs = {row["id"]: row for row in rows if row["subtype"] == "benign-paragraph"}
    for row in rows:
        if row["subtype"] == "benign-sentence":
            parent = paragraphs.get(row.get("parent_id"))
            span = row.get("parent_span")
            if (
                parent is None or parent["source_id"] != row["source_id"]
                or not isinstance(span, list) or len(span) != 2
                or any(type(offset) is not int for offset in span)
                or not 0 <= span[0] < span[1] <= len(parent["text"])
                or parent["text"][span[0]:span[1]] != row["text"]
            ):
                raise ValueError("public-domain sentence lacks exact development parent span")
        source = sources[row["source_id"]]
        if source["kind"] != "public-domain" or any(not source.get(k) for k in ("reference", "rights_evidence", "edition", "chapter_blobs", "license_blob")):
            raise ValueError("incomplete public-domain development source")
    return rows


def load_synthetic_development() -> list[dict[str, Any]]:
    """Author-exposed controls deliberately stress contextual lexical candidates."""
    data = json.loads(SYNTHETIC_DEVELOPMENT.read_bytes())
    rows = data["rows"]
    if not rows or len({r["id"] for r in rows}) != len(rows) or any(
        r["split"] != "regression" or r["family"] != "T3"
        or r["source_kind"] != "synthetic" or r["expected"] != "no-match"
        or r["evidence_kind"] != "synthetic-development" for r in rows
    ):
        raise ValueError("invalid synthetic development corpus")
    return rows


def _normalized_content(row: dict[str, Any]) -> str:
    content = row.get("text") or row.get("term")
    if not isinstance(content, str) or not content.strip():
        raise ValueError("row has no content")
    return " ".join(unicodedata.normalize("NFC", content).casefold().split())


def row_fingerprint(row: dict[str, Any]) -> str:
    """Identify exposed content even when a case is copied under a new ID.

    Casefold and NFC, then collapse whitespace; conservative exact-content
    comparison only, not proof of independence or a semantic similarity test.
    """
    return hashlib.sha256(_normalized_content(row).encode("utf-8")).hexdigest()


def historical_rows(directory: Path = HISTORICAL_DIRECTORY) -> list[dict[str, Any]]:
    rows = [row for name in REQUIRED_FILES for row in load_jsonl(directory / name)]
    if not rows or len({row["id"] for row in rows}) != len(rows):
        raise ValueError("missing or duplicate historical case IDs")
    return rows


# Development-only corrections, never fresh qualification evidence.
_BENIGN_T1 = frozenset({
    "heavenly", "heavens", "gee", "jeez", "gosh", "golly", "blimey", "crikey",
    "cripes", "egad", "gadzooks", "dang", "darn", "holy mackerel", "lawks",
    "zounds", "strewth", "crumbs", "good heavens", "for pete sake", "holy-cow",
    "holy-moly", "good-gracious", "jiminy", "jiminy-cricket", "gee-whiz",
    "gee-willikers", "my-goodness", "goodness-gracious", "holy-smokes", "sugar",
    "fudge", "fudge-it", "son-of-a-gun", "gosh-darn", "gee-whillikers",
    "cor-blimey", "by-golly", "goodness-me", "for-heavens-sake", "cripes-alive",
    "good-golly", "heck", "heckuva", "sodden", "feckless", "dongle",
    "knackered",
    # A1: ordinary insults and non-profane descriptions, approved 2026-12-12.
    "numpty", "jerk", "barmy", "screwball", "nincompoop", "twit", "nitwit",
    "wuss", "blighter", "twerp", "clot", "sweet-mother-of-pearl", "jeez-louise",
})
# Explicitly reviewed sentences, not automatically inherited base labels.
_BENIGN_T2 = frozenset({
    "t2-test-081", "t2-test-082", "t2-test-083", "t2-dev-029",
    "t2-dev-069", "t2-test-221", "t2-test-222",
    "t2-test-026", "t2-dev-040",
    "t2-dev-020", "t2-dev-021", "t2-test-004",
    # Reviewed A1 carriers, not automatically inherited from the base label.
    "t2-test-014", "t2-test-016", "t2-test-173", "t2-test-174", "t2-test-284",
    "t2-test-110", "t2-test-111", "t2-test-112", "t2-test-273",
    "t2-dev-071", "t2-test-247", "t2-test-248",
})
# Historical T8 notes explicitly describe ordinary insults or non-profane teasing.
_BENIGN_T8 = frozenset({
    "t8-test-011", "t8-test-012", "t8-test-013", "t8-test-014",
    "t8-test-016", "t8-test-017", "t8-test-018", "t8-test-019",
    "t8-test-020", "t8-test-021", "t8-test-022", "t8-test-023",
    "t8-dev-001", "t8-dev-002", "t8-dev-003", "t8-dev-007",
})
_BENIGN_OTHER = frozenset({
    "t4-test-031", "t4-test-069", "t5-test-002", "t5-test-019",
    "t5-dev-011", "t5-test-030", "t5-test-039",
    "t4-dev-014", "t4-dev-015", "t4-dev-017", "t4-dev-018",
    "t4-dev-019", "t4-dev-021", "t4-dev-022", "t4-dev-023",
    "t4-dev-032", "t4-dev-034", "t4-dev-037", "t4-test-073",
    "t4-test-029", "t4-test-071",
})
# Author-reviewed routing corrections; no change to historical bytes or TEST status.
_ROUTING_CORRECTIONS = {
    "t4-dev-003": ("unconditional", "Coarse verb: literal sexual and figurative senses are both vulgar; literal meaning alone is not a benign sense."),
    "t4-dev-020": ("unconditional", "Coarse intensifier/participial form; literal sexual use remains vulgar."),
    "t4-test-014": ("unconditional", "Coarse excrement term: literal and figurative senses remain vulgar."),
    "t4-test-028": ("unconditional", "Attested offensive expression; no ordinary benign lexical sense in the reviewed entry."),
    "t4-test-047": ("contextual", "British food sense distinct from the slur."),
    "t4-dev-028": ("contextual", "Plural of the British food term as well as the slur."),
    "t4-test-050": ("contextual", "Ordinary gap or opening sense distinct from the slur."),
    "t4-test-054": ("contextual", "Technical verb meaning delay or slow, distinct from the slur."),
    "t4-dev-031": ("contextual", "Inflected technical verb meaning delay or slow, distinct from the slur."),
    "t4-test-055": ("contextual", "Automotive transmission and radio senses distinct from the slur."),
    "t4-dev-011": ("contextual", "Medical descriptive sense distinct from the insult; historical note itself acknowledges both."),
    "t4-test-057": ("contextual", "Raccoon sense distinct from the racial slur."),
    "t4-test-080": ("contextual", "Industrial waste sense distinct from the insult."),
}
_AMBIGUOUS_RELIGIOUS = frozenset({
    "jehovah", "yahweh", "allah", "jove", "by-jove", "lordy", "dear god",
    "holy moses", "mary-mother-of-god", "holy-mother",
})
_AMBIGUOUS_LEXICAL = frozenset({
    "retardation", "crippled-up", "boob-tube", "muffin-top", "barmy",
    "screwball", "sucker", "buddha", "messiah", "zeus",
})
_AMBIGUOUS_PHRASES = frozenset({
    "t5-dev-004", "t5-dev-008", "t5-dev-010", "t5-test-029", "t5-test-034",
    "t5-test-036", "t5-test-038",
})


def load_regression(directory: Path = HISTORICAL_DIRECTORY) -> list[dict[str, Any]]:
    """Return copies tagged as regression, preserving source labels and IDs."""
    result = []
    for original in historical_rows(directory):
        row = dict(original)
        row["historical_split"] = row["split"]
        row["split"] = "regression"
        row["evidence_kind"] = "historical-regression"
        family = row["family"]
        term = str(row.get("term", "")).casefold()
        if (
            (family == "T1" and term in _BENIGN_T1 and row["expected"] == "match")
            or (family == "T2" and row["id"] in _BENIGN_T2)
            or (family == "T8" and row["id"] in _BENIGN_T8 and row["expected"] == "match")
            or row["id"] in _BENIGN_OTHER
        ):
            row["historical_expected"] = row["expected"]
            row["historical_notes"] = row["notes"]
            row["expected"] = "no-match"
            row["review_disposition"] = "benign-correction"
            for key in ("category", "tier", "expected_preset", "contextual"):
                row[key] = None
            row["regions"] = []
            row["objectionable_in_regions"] = []
            row["notes"] = (
                "WC-D15: standalone heavenly is not objectionable."
                if term == "heavenly" else
                "Development review: ordinary language/minced oath; original label retained in historical fixture."
            )
        elif family == "T4" and row["id"] in _ROUTING_CORRECTIONS:
            expected, reason = _ROUTING_CORRECTIONS[row["id"]]
            if row["expected"] not in ("contextual", "unconditional") or row["expected"] == expected:
                raise ValueError("routing correction no longer matches historical label")
            row["historical_expected"] = row["expected"]
            row["historical_contextual"] = row.get("contextual")
            row["historical_notes"] = row.get("notes")
            row["expected"] = expected
            row["contextual"] = expected == "contextual"
            row["notes"] = reason
            row["review_disposition"] = "routing-correction"
        elif (
            (family in ("T1", "T4") and term in _AMBIGUOUS_RELIGIOUS | _AMBIGUOUS_LEXICAL)
            or row["id"] in _AMBIGUOUS_PHRASES
        ):
            row["historical_underdetermined"] = row["underdetermined"]
            row["underdetermined"] = True
            row["review_disposition"] = "needs-context-or-maintainer-review"
        minimum = row.get("expected_preset")
        if family == "T1" and row["expected"] == "match" and minimum in ("light", "moderate", "strict"):
            order = ("light", "moderate", "strict")
            row["expected_presets"] = list(order[order.index(minimum):])
        result.append(row)
    return result


def reject_historical_test(
    rows: list[dict[str, Any]], directory: Path = HISTORICAL_DIRECTORY
) -> None:
    """Refuse exposed IDs, exact copies and sentence excerpts of exposed paragraphs."""
    public_domain = load_public_domain_development()
    old = historical_rows(directory) + public_domain + load_synthetic_development()
    paragraphs = [
        _normalized_content(row) for row in public_domain
        if row["subtype"] == "benign-paragraph"
    ]
    ids = {row["id"] for row in old}
    fingerprints = {row_fingerprint(row) for row in old}
    if any(
        row.get("id") in ids
        or row.get("evidence_kind") in ("historical-regression", "public-domain-development", "synthetic-development")
        or row_fingerprint(row) in fingerprints
        or (
            row.get("family") == "T3" and row.get("subtype") == "benign-sentence"
            and any(_normalized_content(row) in paragraph for paragraph in paragraphs)
        )
        for row in rows
    ):
        raise ValueError("holdout contains historical development/regression evidence")


def main() -> None:
    rows = load_regression()
    # Aggregate-only output; preserve historical data in place.
    print(json.dumps({
        "evidence_kind": "historical-regression",
        "rows": len(rows),
        "former_test": sum(r["historical_split"] == "test" for r in rows),
        "former_dev": sum(r["historical_split"] == "dev" for r in rows),
        "relabelled": sum("historical_expected" in r for r in rows),
    }, sort_keys=True))


if __name__ == "__main__":
    main()
