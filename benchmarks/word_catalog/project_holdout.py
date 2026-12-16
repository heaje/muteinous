"""Validate the new external holdout contract without exposing case contents."""

from __future__ import annotations

import json
import unicodedata
from collections import Counter
from pathlib import Path
from typing import Any

from project_catalog import PRESETS, REGIONS, TIERS
from project_score import T1_CATEGORIES
from regression import reject_historical_test, row_fingerprint

FAMILIES = frozenset(("T1", "T2", "T3", "T4", "T5", "T8"))


def _strings(value: Any, label: str) -> set[str]:
    if not isinstance(value, list) or any(
        not isinstance(v, str) or not v.strip() for v in value
    ) or len(value) != len(set(value)):
        raise ValueError(f"invalid {label}")
    return set(value)


def _identity(value: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", value).casefold().split())


def _span(value: Any, text: str) -> bool:
    return (
        isinstance(value, list) and len(value) == 2
        and all(type(n) is int for n in value)
        and 0 <= value[0] < value[1] <= len(text)
    )


def _validate_phrase_targets(row: dict[str, Any]) -> None:
    expected = row["expected"]
    text = row["text"]
    evidence = row.get("span") or [0, len(text)]
    if not isinstance(expected, dict) or not isinstance(expected.get("additional_targets"), list):
        raise ValueError("phrase requires complete target-set annotation")
    targets = [expected, *expected["additional_targets"]]
    seen: set[tuple[int, int]] = set()
    for target in targets:
        if (
            not isinstance(target, dict) or target.get("target") not in ("word", "phrase")
            or not _span(target.get("target_span"), text)
        ):
            raise ValueError("invalid phrase target")
        start, end = target["target_span"]
        if not evidence[0] <= start < end <= evidence[1]:
            raise ValueError("phrase target outside evidence")
        if (start, end) in seen:
            raise ValueError("duplicate phrase target span")
        seen.add((start, end))


def _lexical_form(row: dict[str, Any]) -> str:
    """Normalized target identity, independent of its surrounding sentence."""
    text = row["text"]
    start, end = row.get("span") or (0, len(text))
    return " ".join(unicodedata.normalize("NFC", text[start:end]).casefold().split())


def _validate_scope_presets(row: dict[str, Any], regions: set[str]) -> None:
    values = row["expected_presets_by_scope"]
    if not isinstance(values, dict) or set(values) != REGIONS | {"core"}:
        raise ValueError("incomplete scope preset expectations")
    memberships = {key: _strings(value, "scope presets") for key, value in values.items()}
    if any(not value <= PRESETS for value in memberships.values()):
        raise ValueError("unknown scope preset")
    if any(value and "strict" not in value for value in memberships.values()):
        raise ValueError("positive scope requires strict membership")
    if bool(memberships["core"]) != row["core_applicable"]:
        raise ValueError("core preset applicability mismatch")
    if any(bool(memberships[region]) != (region in regions) for region in REGIONS):
        raise ValueError("regional preset applicability mismatch")
    if any(not memberships["core"] <= memberships[region] for region in REGIONS):
        raise ValueError("regional preset expectation removes core membership")
    union = set().union(*memberships.values())
    if row["family"] == "T1" and union != set(row["expected_presets"]):
        raise ValueError("all-region preset union mismatch")


def _load_json(path: Path) -> Any:
    def unique(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        result: dict[str, Any] = {}
        for key, value in pairs:
            if key in result:
                raise ValueError("duplicate JSON key")
            result[key] = value
        return result
    try:
        return json.loads(path.read_bytes(), object_pairs_hook=unique)
    except (OSError, ValueError) as exc:
        raise ValueError("invalid or missing holdout file") from exc


def load_holdout(directory: Path) -> tuple[dict[str, Any], list[dict[str, Any]], list[str]]:
    """Return validated input and coverage shortfalls; never score or print rows.

    Author/reviewer declarations are necessary metadata, not proof of isolation.
    The evaluator must verify their truth from external coordination evidence.
    """
    manifest = _load_json(directory / "manifest.json")
    rows = _load_json(directory / "cases.json")
    try:
        if not isinstance(manifest, dict) or not isinstance(rows, list) or not rows:
            raise ValueError("invalid manifest or cases")
        for field in ("dataset_id", "version", "independence_evidence", "label_review_evidence"):
            if not isinstance(manifest[field], str) or not manifest[field].strip():
                raise ValueError(f"missing {field}")
        authors = _strings(manifest["authors"], "authors")
        catalog_authors = _strings(manifest["catalog_authors"], "catalog authors")
        reviewers = _strings(manifest["label_reviewers"], "label reviewers")
        evaluators = _strings(manifest["evaluators"], "evaluators")
        role_sets = tuple(
            {_identity(identity) for identity in role}
            for role in (authors, catalog_authors, reviewers, evaluators)
        )
        if any(not role for role in role_sets) or any(
            left & right for i, left in enumerate(role_sets) for right in role_sets[i + 1:]
        ):
            raise ValueError("independent author/reviewer roles not established")
        if manifest["authors_had_catalog_or_dev_access"] is not False:
            raise ValueError("holdout independence declaration missing")
        sources = manifest["sources"]
        if not isinstance(sources, dict):
            raise ValueError("invalid source inventory")
        ids = set()
        content_keys = set()
        regional_forms: set[tuple[str, str]] = set()
        for row in rows:
            if not isinstance(row, dict):
                raise ValueError("invalid case")
            rid, family, text = row["id"], row["family"], row["text"]
            if (
                not isinstance(rid, str) or not rid or rid in ids
                or family not in FAMILIES or row["split"] != "test"
                or not isinstance(text, str) or not text.strip()
            ):
                raise ValueError("invalid or duplicate case identity")
            ids.add(rid)
            key = family, row_fingerprint(row)
            if key in content_keys:
                raise ValueError("duplicate case content within family")
            content_keys.add(key)
            if row.get("span") is not None and not _span(row["span"], text):
                raise ValueError("invalid case span")
            if type(row["underdetermined"]) is not bool:
                raise ValueError("invalid uncertainty label")
            expected = row["expected"]
            if family in ("T1", "T2", "T8") and expected not in ("match", "no-match"):
                raise ValueError("invalid lexical expectation")
            if family == "T1":
                if expected == "match" and (row["tier"] not in TIERS or row["category"] not in T1_CATEGORIES):
                    raise ValueError("invalid tier/category")
                presets = _strings(row["expected_presets"], "presets")
                if not presets <= PRESETS or (expected == "match" and not presets) or (expected == "no-match" and presets):
                    raise ValueError("invalid expected presets")
            if family in ("T1", "T2", "T8"):
                regions = _strings(row["objectionable_in_regions"], "region labels")
                distinctive = _strings(row["distinctive_regions"], "distinctive regions")
                if (
                    (expected == "match" and not regions) or not regions <= REGIONS or not distinctive <= regions
                    or (expected == "no-match" and (regions or distinctive))
                    or row["region_labels_complete"] is not True
                    or type(row["core_applicable"]) is not bool
                    or (row["core_applicable"] and regions != REGIONS)
                    or (row["core_applicable"] and distinctive)
                ):
                    raise ValueError("incomplete or invalid region labels")
                _validate_scope_presets(row, regions)
                if distinctive and (
                    not isinstance(row["regional_evidence"], str) or not row["regional_evidence"].strip()
                ):
                    raise ValueError("distinctive region lacks evidence")
                if family in ("T1", "T8") and expected == "match":
                    for region in distinctive:
                        key = region, _lexical_form(row)
                        if key in regional_forms:
                            raise ValueError("duplicate distinctive regional lexical form")
                        regional_forms.add(key)
            if family == "T8" and expected == "match" and (row.get("category") not in T1_CATEGORIES or row.get("tier") not in TIERS):
                raise ValueError("missing regional category or tier")
            if family == "T4" and expected not in ("contextual", "unconditional"):
                raise ValueError("invalid contextual label")
            if family == "T5":
                _validate_phrase_targets(row)
            if family == "T3":
                if expected != "no-match" or row["subtype"] not in (
                    "scunthorpe", "name", "compound", "benign-sentence"
                ):
                    raise ValueError("invalid benign label")
                source = sources[row["source_id"]]
                if (
                    row["source_kind"] not in ("synthetic", "public-domain")
                    or source["kind"] != row["source_kind"]
                    or row["benign_reviewed"] is not True
                ):
                    raise ValueError("invalid or unreviewed benign source")
                if row["source_kind"] == "public-domain" and (
                    not isinstance(source["rights_evidence"], str) or not source["rights_evidence"].strip()
                    or not isinstance(source["edition"], str) or not source["edition"].strip()
                    or not isinstance(source["reference"], str) or not source["reference"].strip()
                ):
                    raise ValueError("missing public-domain evidence")
        t1ids = {r["id"] for r in rows if r["family"] == "T1"}
        if any(r["base_id"] not in t1ids for r in rows if r["family"] == "T2"):
            raise ValueError("variant base must identify T1 holdout case")
        positive_t1_ids = {r["id"] for r in rows if r["family"] == "T1" and r["expected"] == "match"}
        if any(r["base_id"] not in positive_t1_ids for r in rows if r["family"] == "T2" and r["expected"] == "match"):
            raise ValueError("required variant must link to a positive T1 base")
        reject_historical_test(rows)
    except (KeyError, TypeError, AttributeError) as exc:
        raise ValueError("invalid or incomplete holdout structure") from exc

    # The historical family totals and DEV share are satisfied by the retained
    # development corpus, not counted toward these independent TEST cells.
    # Region labels are new; old US/UK labels cannot satisfy the regional gate.
    shortfalls = []
    positives = [r for r in rows if r["family"] == "T1" and r["expected"] == "match"]
    tiers = Counter(r["tier"] for r in positives)
    categories = Counter(r["category"] for r in positives)
    for key in sorted(TIERS):
        minimum = 40 if key == "mild" else 73
        if tiers[key] < minimum:
            shortfalls.append(f"T1 tier {key}: {tiers[key]}/{minimum} (pass-capable minimum)")
    for key in T1_CATEGORIES:
        if categories[key] < 40:
            shortfalls.append(f"T1 category {key}: {categories[key]}/40")
    if categories["deity"] < 73:
        shortfalls.append(f"T1 deity: {categories['deity']}/73 (pass-capable minimum)")
    slurs = categories["slur-ethnic"] + categories["slur-other"]
    if slurs < 73:
        shortfalls.append(f"T1 slurs: {slurs}/73 (pass-capable minimum)")
    for region in sorted(REGIONS):
        n = sum(
            region in r.get("distinctive_regions", [])
            for r in rows if r["family"] in ("T1", "T8") and r["expected"] == "match"
        )
        if n < 40:
            shortfalls.append(f"regional {region}: {n}/40")
    variants = sum(r["family"] == "T2" and r["expected"] == "match" for r in rows)
    if variants < 73:
        shortfalls.append(f"T2 positive: {variants}/73 (pass-capable minimum)")
    for label in ("contextual", "unconditional"):
        n = sum(r["family"] == "T4" and r["expected"] == label for r in rows)
        if n < 40:
            shortfalls.append(f"T4 {label}: {n}/40")
    for target in ("word", "phrase"):
        if not any(r["family"] == "T5" and r["expected"]["target"] == target for r in rows):
            shortfalls.append(f"T5 {target} target absent")
    if not any(r["family"] == "T5" and r["expected"]["additional_targets"] for r in rows):
        shortfalls.append("T5 multiple distinct targets absent")
    if not any(r["family"] == "T8" for r in rows):
        shortfalls.append("T8 absent")
    for region in sorted(REGIONS):
        if not any(
            r["family"] in ("T1", "T8") and r["expected"] == "match"
            and region not in r["objectionable_in_regions"] and r["objectionable_in_regions"]
            for r in rows
        ):
            shortfalls.append(f"regional {region} cross-region negative absent")
    if not any(r["family"] == "T2" and r["expected"] == "no-match" for r in rows):
        shortfalls.append("T2 benign controls absent")
    for source in ("synthetic", "public-domain"):
        benign = [r for r in rows if r["family"] == "T3" and r["source_kind"] == source]
        words = sum(r["subtype"] != "benign-sentence" for r in benign)
        tokens = sum(len(r["text"].split()) for r in benign if r["subtype"] == "benign-sentence")
        if words < 40:
            shortfalls.append(f"T3 {source} words: {words}/40")
        sentence_count = sum(r["subtype"] == "benign-sentence" for r in benign)
        if sentence_count < 100:
            shortfalls.append(f"T3 {source} sentences: {sentence_count}/100")
        if tokens < 2000:
            shortfalls.append(f"T3 {source} tokens: {tokens}/2000")
        if not any(r["subtype"] == "scunthorpe" for r in benign):
            shortfalls.append(f"T3 {source} substring traps absent")
    return manifest, rows, shortfalls
