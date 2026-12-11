"""Schema and protocol validator for the synthetic probe corpus."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import unicodedata
import warnings
from collections import Counter
from pathlib import Path
from typing import Any

COMMON_SCHEMA = (
    "id",
    "family",
    "split",
    None,
    "span",
    "expected",
    "category",
    "tier",
    "regions",
    "objectionable_in_regions",
    "expected_preset",
    "contextual",
    "subtype",
    "notes",
    "underdetermined",
)
FAMILIES = ("T1", "T2", "T3", "T4", "T5", "T8")
TIERS = ("mild", "moderate", "strong", "severe")
REGIONS = ("us", "uk", "shared")
CATEGORIES = {
    "deity",
    "profanity-mild",
    "profanity-strong",
    "sexual-anatomical",
    "slur-ethnic",
    "slur-other",
}
T4_CATEGORIES = {"deity", "profanity-mild", "profanity-strong", "slur-ambiguous"}
T3_SUBTYPES = {"scunthorpe", "name", "compound", "benign-sentence"}
APPROVED_T8_SHORTFALLS = frozenset({"T8: total below 120", "T8: DEV share below 25%"})
T8_DIRECTIONS = (
    "us-benign-uk-objectionable",
    "uk-benign-us-objectionable",
)
DEFAULT_DIR = Path(__file__).resolve().parents[2] / "tests/fixtures/word_catalog_eval"
REQUIRED_FILES = (
    "t1_coverage.jsonl",
    "t2_variants.jsonl",
    "t3_false_positives.jsonl",
    "t4_ambiguity.jsonl",
    "t5_phrases.jsonl",
    "t8_cross_region.jsonl",
)


def unapproved_shortfalls(shortfalls: list[str]) -> list[str]:
    return [item for item in shortfalls if item not in APPROVED_T8_SHORTFALLS]


def t8_direction_counts(rows: list[dict[str, Any]]) -> dict[str, dict[str, int]]:
    return {
        direction: {
            split: sum(
                row.get("family") == "T8"
                and row.get("subtype") == direction
                and row.get("split") == split
                for row in rows
            )
            for split in ("dev", "test")
        }
        | {
            "total": sum(
                row.get("family") == "T8" and row.get("subtype") == direction
                for row in rows
            )
        }
        for direction in T8_DIRECTIONS
    }


def t8_direction_shortfalls(
    counts: dict[str, dict[str, int]],
) -> list[str]:
    return [
        f"T8 TEST direction {direction}: {counts[direction]['test']}/40"
        for direction in T8_DIRECTIONS
        if counts[direction]["test"] < 40
    ]


def corpus_findings(rows: list[dict[str, Any]]) -> dict[str, Any]:
    counts = t8_direction_counts(rows)
    return {
        "t8_test_direction_counts": counts,
        "t8_directional_shortfalls": t8_direction_shortfalls(counts),
    }


def rows_sha256(rows: list[dict[str, Any]]) -> str:
    raw = b"".join(
        (json.dumps(row, ensure_ascii=False, separators=(",", ":")) + "\n").encode()
        for row in rows
    )
    return hashlib.sha256(raw).hexdigest()


def load_jsonl(path: Path) -> list[dict[str, Any]]:
    rows = []
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if line.strip():
            try:
                rows.append(json.loads(line))
            except json.JSONDecodeError as exc:
                raise ValueError(f"{path}:{number}: invalid JSON: {exc}") from exc
    return rows


def _schema(family: str) -> tuple[str, ...]:
    content_key = "text" if family in ("T2", "T3", "T5") else "term"
    schema = list(COMMON_SCHEMA)
    schema[3] = content_key
    if family == "T2":
        schema.append("base_id")
    return tuple(schema)


def _word_tokens(text: str) -> tuple[str, ...]:
    folded = text.casefold()

    def letter(char: str) -> bool:
        return unicodedata.category(char).startswith("L")

    tokens: list[str] = []
    i = 0
    while i < len(folded):
        if not letter(folded[i]):
            i += 1
            continue
        start = i
        i += 1
        while i < len(folded):
            if letter(folded[i]):
                i += 1
            elif (
                folded[i] in ("'", "\u2019")
                and i + 1 < len(folded)
                and letter(folded[i - 1])
                and letter(folded[i + 1])
            ):
                i += 1
            else:
                break
        tokens.append(folded[start:i])
    return tuple(tokens)


def validate_report(
    rows: list[dict[str, Any]], *, strict_minima: bool = True
) -> dict[str, list[str]]:
    format_problems: list[str] = []
    problems: list[str] = []
    shortfalls: list[str] = []
    informational: list[str] = []
    ids: dict[str, dict[str, Any]] = {}
    families: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        if not isinstance(row, dict):
            format_problems.append("item must be a JSON object")
            continue
        ident = row.get("id", "<missing id>")
        family, split = row.get("family"), row.get("split")
        if family not in FAMILIES or split not in ("dev", "test"):
            problems.append(f"{ident}: invalid family or split")
            continue
        expected_keys = _schema(family)
        actual_keys = tuple(row)
        if actual_keys != expected_keys:
            format_problems.append(f"{ident}: keys must be present in protocol order")
        content_key = "text" if family in ("T2", "T3", "T5") else "term"
        if (
            content_key not in row
            or ("term" if content_key == "text" else "text") in row
        ):
            format_problems.append(
                f"{ident}: exactly one of text or term must be present in protocol order"
            )
        families.setdefault(family, []).append(row)
        if not isinstance(ident, str):
            problems.append(f"{ident}: id must be a string")
        elif ident in ids:
            problems.append(f"{ident}: duplicate id")
        if isinstance(ident, str):
            ids[ident] = row
        if not isinstance(row.get(content_key), str) or not row.get(content_key):
            problems.append(f"{ident}: {content_key} must be a non-empty string")
        if row.get("tier") is not None and row["tier"] not in TIERS:
            problems.append(f"{ident}: invalid tier")
        regions = row.get("regions")
        if (
            not isinstance(regions, list)
            or (regions == [] and family != "T3")
            or (
                regions != []
                and (
                    len(regions) != 1
                    or not isinstance(regions[0], str)
                    or regions[0] not in REGIONS
                )
            )
        ):
            problems.append(f"{ident}: invalid region stratum")
        objectionable = row.get("objectionable_in_regions")
        if objectionable is not None and (
            not isinstance(objectionable, list)
            or any(not isinstance(value, str) for value in objectionable)
            or objectionable != sorted(set(objectionable))
            or not set(objectionable) <= {"uk", "us"}
        ):
            problems.append(
                f"{ident}: objectionable_in_regions must be sorted subset of [uk, us]"
            )
        if family == "T3" and objectionable != []:
            problems.append(f"{ident}: T3 objectionable_in_regions must be []")
        category = row.get("category")
        if (
            family in ("T1", "T5")
            and category is not None
            and (not isinstance(category, str) or category not in CATEGORIES)
        ):
            problems.append(f"{ident}: invalid category")
        if (
            family == "T4"
            and category is not None
            and (not isinstance(category, str) or category not in T4_CATEGORIES)
        ):
            problems.append(f"{ident}: invalid T4 category")
        expected = row.get("expected")
        if family in ("T1", "T4", "T5", "T8") and (
            family != "T1" or expected == "match"
        ):
            if row.get("tier") is None:
                problems.append(f"{ident}: {family} positive requires non-null tier")
            if not isinstance(objectionable, list) or not objectionable:
                problems.append(
                    f"{ident}: {family} positive requires non-empty "
                    "objectionable_in_regions"
                )
            if row.get("expected_preset") not in ("light", "moderate", "strict"):
                problems.append(
                    f"{ident}: {family} positive requires expected_preset "
                    "light, moderate, or strict"
                )
            if family in ("T1", "T4", "T5") and category is None:
                problems.append(
                    f"{ident}: {family} positive requires non-null category"
                )
        if family == "T1" and expected == "no-match" and row.get("subtype") == "decoy":
            for field, required in (
                ("category", None),
                ("tier", None),
                ("objectionable_in_regions", []),
                ("expected_preset", "none"),
            ):
                if row.get(field) != required:
                    problems.append(f"{ident}: T1 decoy {field} must be {required!r}")
        if family == "T3":
            for field in ("category", "tier", "expected_preset"):
                if row.get(field) is not None:
                    problems.append(f"{ident}: T3 {field} must be null")
        if family == "T3" and row.get("subtype") not in T3_SUBTYPES:
            problems.append(f"{ident}: invalid T3 subtype")
        if family == "T8":
            direction_regions = {
                "us-benign-uk-objectionable": ["uk"],
                "uk-benign-us-objectionable": ["us"],
            }
            direction = row.get("subtype")
            if direction not in direction_regions:
                problems.append(f"{ident}: invalid T8 direction subtype")
            elif objectionable != direction_regions[direction]:
                problems.append(
                    f"{ident}: T8 direction subtype inconsistent with "
                    "objectionable_in_regions"
                )
        if family in ("T1", "T2", "T3", "T8") and expected not in ("match", "no-match"):
            problems.append(f"{ident}: invalid expected value")
        if family == "T4" and expected not in ("contextual", "unconditional"):
            problems.append(f"{ident}: invalid expected value")
        if family == "T5":
            if not isinstance(expected, dict) or expected.get("target") not in (
                "phrase",
                "word",
            ):
                problems.append(
                    f"{ident}: T5 expected must specify phrase or word target"
                )
        tier = row.get("tier")
        want_preset = (
            "light"
            if tier is not None
            and (tier in ("strong", "severe") or str(category).startswith("slur"))
            else "moderate"
            if tier == "moderate"
            else "strict"
            if tier == "mild"
            else "none"
            if family == "T1"
            else None
        )
        if row.get("expected_preset") != want_preset:
            problems.append(f"{ident}: expected_preset inconsistent with tier/category")
        content = row.get(content_key)
        span = row.get("span")
        if span is not None:
            if (
                not isinstance(span, list)
                or len(span) != 2
                or any(not isinstance(n, int) for n in span)
                or not isinstance(content, str)
                or span[0] < 0
                or span[0] >= span[1]
                or span[1] > len(content)
            ):
                problems.append(f"{ident}: span is not a valid non-empty content span")
            elif family == "T5" and isinstance(expected, dict):
                target = expected.get("target_span")
                if (
                    not isinstance(target, list)
                    or len(target) != 2
                    or any(not isinstance(value, int) for value in target)
                    or not (span[0] <= target[0] < target[1] <= span[1])
                ):
                    problems.append(f"{ident}: target_span must be inside span")
                elif expected.get("target") == "phrase" and target != span:
                    problems.append(f"{ident}: phrase target_span must equal span")
                elif expected.get("target") == "word" and target == span:
                    problems.append(f"{ident}: word target_span must differ from span")
        elif family == "T5":
            problems.append(f"{ident}: T5 requires span")
        if family == "T5" and isinstance(expected, dict):
            target = expected.get("target_span")
            if not isinstance(target, list) or len(target) != 2:
                problems.append(f"{ident}: T5 requires target_span [start, end]")
            elif isinstance(content, str) and (
                any(not isinstance(value, int) for value in target)
                or target[0] < 0
                or target[0] >= target[1]
                or target[1] > len(content)
            ):
                problems.append(f"{ident}: invalid target_span")
        if family == "T4":
            if not isinstance(row.get("contextual"), bool) or row.get("contextual") != (
                expected == "contextual"
            ):
                problems.append(f"{ident}: contextual must agree with T4 expected")
        elif row.get("contextual") is not None:
            problems.append(f"{ident}: contextual only applies to T4")
        if family == "T2" and not isinstance(row.get("base_id"), str):
            problems.append(f"{ident}: T2 requires base_id")
        if family != "T2" and row.get("base_id") is not None:
            problems.append(f"{ident}: base_id only applies to T2")

    for row in rows:
        if not isinstance(row, dict):
            continue
        if row.get("family") == "T2" and row.get("expected") == "match":
            for field in ("category", "tier", "expected_preset"):
                if row.get(field) is None:
                    problems.append(
                        f"{row.get('id')}: matching T2 requires non-null {field}"
                    )
            objectionable = row.get("objectionable_in_regions")
            if not isinstance(objectionable, list) or not objectionable:
                problems.append(
                    f"{row.get('id')}: matching T2 requires non-empty "
                    "objectionable_in_regions"
                )
        base_id = row.get("base_id")
        if isinstance(base_id, str) and base_id in ids:
            base = ids[base_id]
            if base.get("family") != "T1" or base.get("split") != row.get("split"):
                problems.append(
                    f"{row.get('id')}: base_id must identify same-split T1 item"
                )
            if row.get("family") == "T2" and row.get("expected") == "match":
                for field in ("category", "tier", "expected_preset"):
                    if base.get(field) is None or row.get(field) != base.get(field):
                        problems.append(
                            f"{row.get('id')}: matching T2 {field} must match "
                            f"non-null base {base_id}"
                        )
                objectionable = row.get("objectionable_in_regions")
                base_objectionable = base.get("objectionable_in_regions")
                if (
                    not isinstance(base_objectionable, list)
                    or not base_objectionable
                    or objectionable != base_objectionable
                ):
                    problems.append(
                        f"{row.get('id')}: matching T2 objectionable_in_regions "
                        f"must match non-empty base {base_id}"
                    )
        elif base_id is not None:
            problems.append(f"{row.get('id')}: base_id does not exist")

    for family, items in families.items():
        dev = sum(r["split"] == "dev" for r in items)
        if items and dev / len(items) < 0.25:
            target = shortfalls if family == "T8" else problems
            target.append(f"{family}: DEV share below 25%")
        terms: dict[str, set[str]] = {}
        for row in items:
            term = row.get("term") or row.get("text")
            if isinstance(term, str):
                terms.setdefault(term, set()).add(row["split"])
        if any(len(splits) > 1 for splits in terms.values()):
            problems.append(f"{family}: identical content occurs in both splits")
        if strict_minima:
            tests = [r for r in items if r["split"] == "test"]
            if family == "T1":
                positive_tests = [r for r in tests if r.get("expected") == "match"]
                for cell, selected in (("category", CATEGORIES), ("tier", TIERS)):
                    for value in selected:
                        if sum(r.get(cell) == value for r in positive_tests) < 40:
                            shortfalls.append(f"T1: TEST {cell}={value} below 40")
                if len(items) < 400:
                    shortfalls.append("T1: total below 400")
            if family == "T4" and len(items) < 107:
                shortfalls.append(f"{family}: family total below minimum")
            if family == "T2":
                if len(items) < 400:
                    shortfalls.append("T2: total below 400")
                if sum(r.get("expected") == "match" for r in tests) < 40:
                    shortfalls.append("T2: TEST positives below 40")
            if family == "T8" and len(items) < 120:
                shortfalls.append("T8: total below 120")
            if family == "T5" and len(items) < 60:
                shortfalls.append("T5: total below 60")
            if family == "T3":
                words = [
                    r
                    for r in items
                    if r.get("subtype") in ("scunthorpe", "name", "compound")
                ]
                sentences = [r for r in items if r.get("subtype") == "benign-sentence"]
                if len(words) < 300:
                    shortfalls.append("T3: word-level items below 300")
                if len(sentences) < 150:
                    shortfalls.append("T3: benign sentences below 150")
                test_sentences = [r for r in sentences if r.get("split") == "test"]
                if len(test_sentences) < 100:
                    shortfalls.append("T3: TEST benign sentences below 100")
                test_tokens = sum(
                    len((r.get("text") or "").split()) for r in test_sentences
                )
                corpus_tokens = sum(
                    len((r.get("text") or "").split()) for r in sentences
                )
                if corpus_tokens < 3000:
                    shortfalls.append("T3: corpus benign-sentence tokens below 3000")
                if test_tokens < 2000:
                    shortfalls.append("T3: TEST benign-sentence tokens below 2000")
            if family == "T4":
                for expected_value in ("contextual", "unconditional"):
                    if sum(r.get("expected") == expected_value for r in tests) < 40:
                        shortfalls.append(f"T4: TEST {expected_value} below 40")
            if family == "T8":
                for direction, counts in t8_direction_counts(rows).items():
                    if counts["test"] < 40:
                        informational.append(
                            f"SHORTFALL (counts only per protocol): "
                            f"T8 TEST direction {direction}: {counts['test']}/40"
                        )
    indexed: dict[str, dict[str, list[dict[str, Any]]]] = {}
    for row in rows:
        if not isinstance(row, dict):
            continue
        family = row.get("family")
        if family == "T3" and row.get("subtype") not in (
            "scunthorpe",
            "name",
            "compound",
        ):
            continue
        field = "text" if family == "T3" else "term"
        if family not in ("T1", "T3", "T4", "T8"):
            continue
        term = row.get(field)
        if isinstance(term, str) and term:
            indexed.setdefault(term.casefold(), {}).setdefault(family, []).append(row)

    for term, by_family in sorted(indexed.items()):
        occurrences = [row for family_rows in by_family.values() for row in family_rows]
        splits = {row.get("split") for row in occurrences}
        if len(splits) > 1:
            ids_text = ", ".join(
                f"{row.get('family')}:{row.get('id')}" for row in occurrences
            )
            problems.append(
                f"cross-family term {term!r} occurs in multiple splits: {ids_text}"
            )
        if "T8" in by_family and ("T1" in by_family or "T3" in by_family):
            problems.append(
                f"cross-family term {term!r}: T8 must be disjoint from T1 and T3"
            )
        if "T3" in by_family and any(
            family in by_family for family in ("T1", "T4", "T8")
        ):
            problems.append(
                f"cross-family term {term!r}: T3 word-level text must be disjoint "
                "from T1, T4 and T8"
            )
        if "T1" in by_family and "T4" in by_family:
            mismatches: set[str] = set()
            for t1 in by_family["T1"]:
                for t4 in by_family["T4"]:
                    mismatches.update(
                        field
                        for field in (
                            "tier",
                            "regions",
                            "objectionable_in_regions",
                            "expected_preset",
                        )
                        if t1.get(field) != t4.get(field)
                    )
            if mismatches:
                problems.append(
                    f"cross-family term {term!r}: T1/T4 metadata mismatch: "
                    + ", ".join(sorted(mismatches))
                )

    allowed_t1_t4 = sum(
        "T1" in by_family
        and "T4" in by_family
        and not any(
            t1.get(field) != t4.get(field)
            for t1 in by_family["T1"]
            for t4 in by_family["T4"]
            for field in (
                "tier",
                "regions",
                "objectionable_in_regions",
                "expected_preset",
            )
        )
        for by_family in indexed.values()
    )
    informational.append(f"Allowed T1/T4 overlaps: {allowed_t1_t4}")

    single_token_terms = {
        term
        for term, by_family in indexed.items()
        if any(family in by_family for family in ("T1", "T4", "T8"))
        and len(_word_tokens(term)) == 1
    }
    for row in families.get("T3", []):
        if row.get("subtype") != "benign-sentence":
            continue
        collision = next(
            (
                token
                for token in _word_tokens(row.get("text", ""))
                if token in single_token_terms
            ),
            None,
        )
        if collision is not None:
            problems.append(
                f"{row.get('id')}: T3 benign sentence contains whole-word "
                f"catalog term {collision!r}"
            )
    return {
        "format_problems": format_problems,
        "problems": problems,
        "shortfalls": shortfalls,
        "informational": informational,
    }


def validate(rows: list[dict[str, Any]], *, strict_minima: bool = True) -> list[str]:
    report = validate_report(rows, strict_minima=strict_minima)
    return (
        report["format_problems"]
        + report["problems"]
        + report["shortfalls"]
        + report["informational"]
    )


def load_corpus(
    directory: Path = DEFAULT_DIR,
    *,
    require_all: bool = False,
    strict_minima: bool = True,
    return_report: bool = False,
) -> (
    tuple[list[dict[str, Any]], list[str]]
    | tuple[list[dict[str, Any]], dict[str, list[str]]]
):
    missing = [name for name in REQUIRED_FILES if not (directory / name).is_file()]
    if missing:
        message = "missing corpus families: " + ", ".join(missing)
        if require_all:
            if return_report:
                return [], {
                    "format_problems": [],
                    "problems": [message],
                    "shortfalls": [],
                    "informational": [],
                }
            return [], [message]
        warnings.warn(message, RuntimeWarning)
    rows = []
    for path in sorted(directory.glob("*.jsonl")):
        rows.extend(load_jsonl(path))
    report = validate_report(rows, strict_minima=strict_minima)
    present_families = {row.get("family") for row in rows}
    empty_families = [
        family
        for family, filename in zip(FAMILIES, REQUIRED_FILES)
        if (directory / filename).is_file() and family not in present_families
    ]
    if empty_families:
        empty_message = "empty corpus families: " + ", ".join(empty_families)
        warnings.warn(empty_message, RuntimeWarning)
        report["problems"].insert(0, empty_message)
    if missing:
        report["problems"].insert(0, message)
    if return_report:
        return rows, report
    problems = (
        report["format_problems"]
        + report["problems"]
        + report["shortfalls"]
        + report["informational"]
    )
    return rows, problems


def _stats(rows: list[dict[str, Any]], directory: Path) -> str:
    lines = ["| Family | Split | Count |", "|---|---|---:|"]
    test_rows = [
        row for row in rows if isinstance(row, dict) and row.get("split") == "test"
    ]
    counts = Counter(
        (r.get("family"), r.get("split")) for r in rows if isinstance(r, dict)
    )
    lines.extend(
        f"| {family} | {split} | {counts[family, split]} |"
        for family in FAMILIES
        for split in ("dev", "test")
    )
    for title, field, values in (
        ("T1 TEST positive category cells", "category", sorted(CATEGORIES)),
        ("T1 TEST positive tier cells", "tier", TIERS),
    ):
        lines.extend(
            (
                "",
                f"### {title}",
                "",
                "| Cell | TEST positives | Minimum |",
                "|---|---:|---:|",
            )
        )
        selected = [
            row
            for row in rows
            if row.get("family") == "T1"
            and row.get("split") == "test"
            and row.get("expected") == "match"
        ]
        lines.extend(
            f"| {value} | {sum(row.get(field) == value for row in selected)} | 40 |"
            for value in values
        )
    lines.extend(
        (
            "",
            "### T8 directional counts",
            "",
            "| Direction | DEV | TEST | Total | TEST target |",
            "|---|---:|---:|---:|---:|",
        )
    )
    for direction, values in t8_direction_counts(rows).items():
        lines.append(
            f"| {direction} | {values['dev']} | {values['test']} | "
            f"{values['total']} | 40 |"
        )
    lines.extend(
        (
            "",
            "### Row digests",
            "",
            f"| Whole corpus SHA-256 | `{rows_sha256(rows)}` |",
            f"| TEST rows SHA-256 | `{rows_sha256(test_rows)}` |",
        )
    )
    benign_sentences = [
        row
        for row in rows
        if row.get("family") == "T3" and row.get("subtype") == "benign-sentence"
    ]
    total_benign_tokens = sum(
        len((row.get("text") or "").split()) for row in benign_sentences
    )
    test_benign_tokens = sum(
        len((row.get("text") or "").split())
        for row in benign_sentences
        if row.get("split") == "test"
    )
    lines.extend(
        (
            "",
            "### T3 benign-sentence token counts",
            "",
            "| Scope | Tokens | Minimum |",
            "|---|---:|---:|",
            f"| Corpus | {total_benign_tokens} | 3000 |",
            f"| TEST | {test_benign_tokens} | 2000 |",
        )
    )
    for title, family, field in (
        ("T1 category × tier × region", "T1", None),
        ("T4 expected", "T4", "expected"),
        ("T8 direction", "T8", "subtype"),
        ("T3 subtype", "T3", "subtype"),
        ("T5 target", "T5", "expected"),
    ):
        lines.extend(
            ("", f"### {title}", "", "| Cell | Split | Count |", "|---|---|---:|")
        )
        cells = Counter()
        for row in rows:
            if not isinstance(row, dict) or row.get("family") != family:
                continue
            if field is None:
                cell = " × ".join(
                    str(row.get(key)) for key in ("category", "tier", "regions")
                )
            elif family == "T5":
                expected = row.get("expected")
                cell = (
                    expected.get("target", "absent")
                    if isinstance(expected, dict)
                    else "absent"
                )
            else:
                cell = row.get(field)
            cells[(str(cell), row.get("split"))] += 1
        lines.extend(
            f"| {cell} | {split} | {count} |"
            for (cell, split), count in sorted(cells.items())
        )
    hashes = []
    for path in sorted(directory.glob("*.jsonl")):
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        hashes.append(path.read_bytes())
        lines.append(f"| `{path.name}` SHA-256 | | `{digest}` |")
    lines.append(
        f"| Concatenation SHA-256 | | `{hashlib.sha256(b''.join(hashes)).hexdigest()}` |"
    )
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dir", type=Path, default=DEFAULT_DIR)
    parser.add_argument("--require-all", action="store_true")
    parser.add_argument("--stats-markdown", action="store_true")
    args = parser.parse_args(argv)
    try:
        rows, report = load_corpus(
            args.dir,
            require_all=args.require_all,
            strict_minima=True,
            return_report=True,
        )
    except (
        OSError,
        ValueError,
        KeyError,
        TypeError,
        AttributeError,
        RuntimeError,
    ) as exc:
        parser.error(f"corpus load failed ({type(exc).__name__})")
    unapproved = unapproved_shortfalls(report["shortfalls"])
    hard_count = len(report["format_problems"]) + len(report["problems"])
    if args.stats_markdown:
        print(_stats(rows, args.dir))
    if hard_count or unapproved:
        print(
            "Validation refused: "
            f"hard_problems={hard_count}; unapproved_shortfalls={len(unapproved)}",
            file=sys.stderr,
        )
        return 1
    findings = t8_direction_shortfalls(t8_direction_counts(rows))
    print(
        "Validation summary: "
        f"approved_t8_shortfalls={len(report['shortfalls'])}; "
        f"t8_directional_findings={len(findings)}; "
        f"informational={len(report['informational'])}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
