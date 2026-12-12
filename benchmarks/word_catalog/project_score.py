"""Aggregate project-catalog scores; never an admission decision."""

from __future__ import annotations

from collections import Counter
import hashlib
import json
from dataclasses import dataclass, field
from typing import Any

from project_catalog import PRESETS, REGIONS, ProjectCatalog, ResearchMatcher
from qualification_metrics import (
    Counts,
    contextual_gates,
    false_positive_gates,
    recall_gates,
    severity_gates,
    variant_gate,
)
from score import wilson

T1_CATEGORIES = (
    "deity", "profanity-mild", "profanity-strong", "sexual-anatomical",
    "slur-ethnic", "slur-other",
)
TIER_ORDER = {"mild": 0, "moderate": 1, "strong": 2, "severe": 3}


def _content(row: dict[str, Any]) -> str:
    return row.get("text") or row["term"]


def _cover(matches: list, row: dict[str, Any]) -> list:
    span = row.get("span") or (0, len(_content(row)))
    return [m for m in matches if m.start <= span[0] and m.end >= span[1]]


def _overlap(matches: list, row: dict[str, Any]) -> list:
    """A negative span must not receive even a partial candidate."""
    a, b = row.get("span") or (0, len(_content(row)))
    return [m for m in matches if m.start < b and a < m.end]


def _lexical_prediction(matches: list, row: dict[str, Any], expected: bool) -> bool:
    return bool((_cover if expected else _overlap)(matches, row))


def _summary(hits: int, total: int) -> dict[str, Any]:
    return {
        "hits": hits, "n": total,
        "rate": hits / total if total >= 40 else None,
        "wilson95": wilson(hits, total) if total >= 40 else {"low": None, "high": None},
    }


_AUTHORITY = object()


def _test_digest(rows: list[dict[str, Any]]) -> str:
    return hashlib.sha256(
        json.dumps(rows, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()


@dataclass(frozen=True)
class _VerifiedProjectExecution:
    catalog_sha256: str
    rows_sha256: str
    freeze_sha256: str
    authority: object = field(repr=False, compare=False)

    def require(self, catalog: ProjectCatalog, rows: list[dict[str, Any]]) -> None:
        if (
            self.authority is not _AUTHORITY
            or self.catalog_sha256 != catalog.sha256
            or self.rows_sha256 != _test_digest(rows)
            or not self.freeze_sha256
        ):
            raise ValueError("TEST requires verified frozen and claimed execution")


def _authorize_claimed_execution(
    catalog: ProjectCatalog, rows: list[dict[str, Any]], freeze_sha256: str
) -> _VerifiedProjectExecution:
    """Internal handoff from the formal runner after binding and one-use claim.

    This prevents accidental direct scoring, not malicious in-process bypass.
    The caller must verify the freeze and commit a claim first.
    """
    return _VerifiedProjectExecution(catalog.sha256, _test_digest(rows), freeze_sha256, _AUTHORITY)


def evaluate(
    catalog: ProjectCatalog,
    rows: list[dict[str, Any]],
    *,
    execution: _VerifiedProjectExecution | None = None,
) -> dict[str, Any]:
    """Compute aggregate evidence. No row-level outputs or automatic admission.

    Recall and severity denominators follow the retained comparative scorer.
    Overall lexical detection uses the all-regions strict configuration.
    Region recall uses each distinctive region independently. G3a applies limits
    to unconditional candidates except that all substring traps count; original
    all-candidate G3 remains diagnostic, not eventual judge decisions.
    """
    if any(r.get("split") == "test" for r in rows):
        if execution is None or any(r.get("split") != "test" for r in rows):
            raise ValueError("TEST requires verified frozen and claimed execution")
        execution.require(catalog, rows)
    configurations = {
        (regions, preset): ResearchMatcher(catalog, regions, preset)
        for regions in (REGIONS, frozenset(), *(frozenset({r}) for r in sorted(REGIONS)))
        for preset in sorted(PRESETS)
    }
    all_strict = configurations[REGIONS, "strict"]
    detections = {}
    for row in rows:
        matches = all_strict.find(_content(row))
        detections[row["id"]] = (
            matches if row["family"] in ("T3", "T5") else
            (_overlap(matches, row) if row["expected"] == "no-match" else _cover(matches, row))
        )

    t1 = [r for r in rows if r["family"] == "T1" and r["expected"] == "match"]
    t2 = [r for r in rows if r["family"] == "T2" and r["expected"] == "match"]
    t4 = [r for r in rows if r["family"] == "T4" and r["expected"] in ("contextual", "unconditional")]
    t5 = [r for r in rows if r["family"] == "T5" and isinstance(r["expected"], dict)]
    t8 = [r for r in rows if r["family"] == "T8" and r["expected"] == "match"]
    region_cases = [
        r for r in rows if r["family"] in ("T1", "T2", "T8")
        and r.get("region_labels_complete") is True
    ]
    regional_cells = {}

    def detected(row: dict[str, Any]) -> bool:
        return bool(detections[row["id"]])

    def counts(group: list[dict[str, Any]]) -> Counts:
        return Counts(sum(detected(r) for r in group), len(group))

    overall = {
        tier: counts([r for r in t1 if r.get("tier") == tier])
        for tier in TIER_ORDER
    }
    overall["slur"] = counts([r for r in t1 if (r.get("category") or "").startswith("slur")])
    overall["deity"] = counts([r for r in t1 if r.get("category") == "deity"])
    regional = {}
    activation = {}
    core_cases = [r for r in region_cases if type(r.get("core_applicable")) is bool]
    core_matcher = configurations[frozenset(), "strict"]
    core_activation = {
        "correct": sum(
            _lexical_prediction(core_matcher.find(_content(r)), r, r["core_applicable"]) == r["core_applicable"]
            for r in core_cases
        ),
        "n": len(core_cases),
    }
    for region in sorted(REGIONS):
        matcher = configurations[frozenset({region}), "strict"]
        distinctive = [r for r in t1 + t8 if region in r.get("distinctive_regions", [])]
        regional[region] = Counts(
            sum(bool(_cover(matcher.find(_content(r)), r)) for r in distinctive),
            len(distinctive),
        )
        regional_detections = {
            r["id"]: bool(_cover(matcher.find(_content(r)), r)) for r in distinctive
        }
        regional_cells[region] = {
            f"{category}:{tier}": _summary(
                sum(regional_detections[r["id"]] for r in distinctive
                    if r.get("category") == category and r.get("tier") == tier),
                sum(r.get("category") == category and r.get("tier") == tier for r in distinctive),
            )
            for category in T1_CATEGORIES for tier in TIER_ORDER
        }
        # For each region, compare only rows with explicitly reviewed region
        # applicability. Legacy two-region labels are not silently expanded.
        applicable = [
            r for r in region_cases
        ]
        activation[region] = {
            "correct": sum(
                _lexical_prediction(matcher.find(_content(r)), r, region in r.get("objectionable_in_regions", []))
                == (region in r.get("objectionable_in_regions", []))
                for r in applicable
            ),
            "n": len(applicable),
        }

    exact = within = compared = absent = disagreements = 0
    for row in t1:
        if not detected(row):
            continue
        observed = {p.tier for m in detections[row["id"]] for p in m.profiles}
        expected = row.get("tier")
        if expected not in TIER_ORDER or not observed:
            absent += 1
            continue
        # Retain the historical nearest-tier comparison on overlapping terms.
        # Report differing profiles separately rather than hiding ambiguity.
        distances = [abs(TIER_ORDER[t] - TIER_ORDER[expected]) for t in observed]
        compared += 1
        exact += min(distances) == 0
        within += min(distances) <= 1
        disagreements += len(observed) > 1

    tp = fp = fn = 0
    for row in t4:
        predicted = any(m.contextual for m in detections[row["id"]])
        actual = row["expected"] == "contextual"
        tp += predicted and actual
        fp += predicted and not actual
        fn += actual and not predicted

    source_results = {}
    for source in ("synthetic", "public-domain"):
        negatives = [
            r for r in rows if r["family"] == "T3"
            and r.get("source_kind", "synthetic") == source
        ]
        words = [r for r in negatives if r["subtype"] not in ("benign-sentence", "benign-paragraph")]
        sentences = [r for r in negatives if r["subtype"] == "benign-sentence"]
        paragraphs = [r for r in negatives if r["subtype"] == "benign-paragraph"]
        traps = [r for r in words if r["subtype"] == "scunthorpe"]
        sentence_tokens = sum(len(_content(r).split()) for r in sentences)
        legacy = false_positive_gates(
            counts(words), sum(len(detections[r["id"]]) for r in sentences),
            sentence_tokens, counts(traps),
        )
        unconditional_words = Counts(sum(
            any(not m.contextual for m in detections[r["id"]]) for r in words
        ), len(words))
        source_results[source] = false_positive_gates(
            unconditional_words,
            sum(not m.contextual for r in sentences for m in detections[r["id"]]),
            sentence_tokens, counts(traps),
        )
        for report in (source_results[source], legacy):
            report["sentence_rows"] = len(sentences)
            if len(sentences) < 100 or sentence_tokens < 2000:
                report["sentences"]["status"] = "insufficient"
        source_results[source]["original_all_candidate_G3"] = legacy
        # Exposed development paragraphs can reveal useful candidate failures,
        # but must not count as independent sentences or as innocent words.
        paragraph_hits = sum(len(detections[r["id"]]) for r in paragraphs)
        paragraph_tokens = sum(len(_content(r).split()) for r in paragraphs)
        source_results[source]["development_paragraphs"] = {
            "rows": len(paragraphs), "hits": paragraph_hits, "tokens": paragraph_tokens,
            "rate_per_1000": 1000 * paragraph_hits / paragraph_tokens if paragraph_tokens else None,
        }
        # Keep the different observational units separate. In particular, an
        # exposed sentence excerpt and its parent paragraph are not independent.
        # Report contextual workload separately from the stage-1 gate.
        source_results[source]["candidate_routing_by_unit"] = {}
        for unit, group in (("words", words), ("sentences", sentences), ("development_paragraphs", paragraphs)):
            unit_matches = [m for r in group for m in detections[r["id"]]]
            source_results[source]["candidate_routing_by_unit"][unit] = {
                "contextual_occurrences": sum(m.contextual for m in unit_matches),
                "unconditional_occurrences": sum(not m.contextual for m in unit_matches),
                "contextual_only_cases": sum(
                    bool(detections[r["id"]]) and all(m.contextual for m in detections[r["id"]])
                    for r in group
                ),
                "unconditional_cases": sum(
                    any(not m.contextual for m in detections[r["id"]]) for r in group
                ),
                "n": len(group),
            }
        # Legacy total is a diagnostic across all observational units, not a
        # count of independent cases. All-candidate G3 is retained separately.
        source_results[source]["contextual_candidate_hits"] = sum(
            m.contextual for r in negatives for m in detections[r["id"]]
        )
        source_results[source]["unconditional_candidate_hits"] = sum(
            not m.contextual for r in negatives for m in detections[r["id"]]
        )

    conditional = [
        r for r in t2 if r.get("base_id") in detections and detections[r["base_id"]]
    ]
    phrase_hits = evidence_hits = 0
    target_sets = {"n": 0, "exact": 0, "missing": 0, "unexpected": 0,
                   "unexpected_contextual": 0, "multi_target_rows": 0}
    for row in t5:
        span = row["expected"]["target_span"]
        evidence_hits += bool(_cover(detections[row["id"]], row))
        # Full contextual evidence coverage is distinct from target isolation.
        phrase_hits += any(
            [m.target_start, m.target_end] == span for m in detections[row["id"]]
        )
        # Old exposed rows annotate only the primary target. They are not
        # evidence of a complete target set. Preserve their original metric.
        if "additional_targets" in row["expected"]:
            expected_spans = {tuple(span), *(
                tuple(t["target_span"]) for t in row["expected"]["additional_targets"]
            )}
            a, b = row.get("span") or (0, len(_content(row)))
            observed = {
                (m.target_start, m.target_end): m for m in detections[row["id"]]
                if m.target_start < b and a < m.target_end
            }
            missing = expected_spans - observed.keys()
            unexpected = observed.keys() - expected_spans
            target_sets["n"] += 1
            target_sets["exact"] += not missing and not unexpected
            target_sets["missing"] += len(missing)
            target_sets["unexpected"] += len(unexpected)
            target_sets["unexpected_contextual"] += sum(observed[s].contextual for s in unexpected)
            target_sets["multi_target_rows"] += len(expected_spans) > 1
    phrase_by_target = {
        kind: {
            "correct": sum(any(
                [m.target_start, m.target_end] == r["expected"]["target_span"]
                for m in detections[r["id"]]
            ) for r in t5 if r["expected"]["target"] == kind),
            "n": sum(r["expected"]["target"] == kind for r in t5),
        }
        for kind in ("word", "phrase")
    }

    preset_results = {}
    for preset in sorted(PRESETS):
        matcher = configurations[REGIONS, preset]
        labelled = [r for r in rows if r["family"] == "T1" and r.get("expected_presets") is not None]
        preset_results[preset] = {
            "correct": sum(
                _lexical_prediction(matcher.find(_content(r)), r, preset in r["expected_presets"])
                == (preset in r["expected_presets"])
                for r in labelled
            ),
            "n": len(labelled),
        }

    scope_preset_results = {}
    regional_variant_results = {}
    for scope in ("core", *sorted(REGIONS)):
        regions = frozenset() if scope == "core" else frozenset({scope})
        labelled = [r for r in region_cases if "expected_presets_by_scope" in r]
        scope_preset_results[scope] = {}
        for preset in sorted(PRESETS):
            matcher = configurations[regions, preset]
            scope_preset_results[scope][preset] = {
                "correct": sum(
                    _lexical_prediction(matcher.find(_content(r)), r,
                                        preset in r["expected_presets_by_scope"][scope])
                    == (preset in r["expected_presets_by_scope"][scope])
                    for r in labelled
                ),
                "n": len(labelled),
            }
        applicable_variants = [r for r in t2 if r in labelled and
                               "strict" in r["expected_presets_by_scope"][scope]]
        matcher = configurations[regions, "strict"]
        regional_variant_results[scope] = _summary(
            sum(bool(_cover(matcher.find(_content(r)), r)) for r in applicable_variants),
            len(applicable_variants),
        )

    category_results = {
        category: _summary(
            sum(detected(r) for r in t1 if r.get("category") == category),
            sum(r.get("category") == category for r in t1),
        )
        for category in T1_CATEGORIES
    }
    cells = {
        f"{category}:{tier}": _summary(
            sum(detected(r) for r in t1 if r.get("category") == category and r.get("tier") == tier),
            sum(r.get("category") == category and r.get("tier") == tier for r in t1),
        )
        for category in T1_CATEGORIES for tier in TIER_ORDER
    }
    g4 = severity_gates(exact, within, compared)
    g4.update({"absent": absent, "differing_profile_tiers": disagreements})
    g5 = variant_gate(counts(t2))
    g5["conditional_on_base"] = _summary(sum(detected(r) for r in conditional), len(conditional))
    # A detection at the expected span need not be a declared variant of the
    # base entry. Preserve the historical numerical gate, but expose whether
    # detected base/variant pairs actually share a stable catalog identity.
    def entry_identities(matches: list) -> set[str]:
        return {eid for m in matches for eid in
                (m.entry_id, *(identity[0] for identity in m.equivalent_identities))}

    shared_identity = sum(
        bool(entry_identities(detections[r["id"]]) &
             entry_identities(detections[r["base_id"]]))
        for r in conditional
    )
    g5["shared_entry_identity"] = _summary(shared_identity, len(conditional))
    g5["detected_without_shared_entry"] = sum(detected(r) for r in conditional) - shared_identity
    g6 = contextual_gates(tp, fp, fn)
    g6["confusion"] = {"tp": tp, "fp": fp, "fn": fn}
    # Unlike the historical G3 denominator, T1/T2 decoy results are diagnostic;
    # do not silently count them as extra T3 word samples.
    decoys = [r for r in rows if r["family"] in ("T1", "T2", "T8") and r["expected"] == "no-match"]
    corrected = [r for r in rows if r.get("review_disposition") == "benign-correction"]
    return {
        "catalog": {"id": catalog.catalog_id, "version": catalog.version, "sha256": catalog.sha256},
        "rows": len(rows),
        "families": dict(Counter(r["family"] for r in rows)),
        "underdetermined": sum(bool(r.get("underdetermined")) for r in rows),
        "G1": "manual-rights-review-required",
        "G2": recall_gates(overall, regional),
        "G3": source_results,
        "G4": g4,
        "G5": g5,
        "G6": g6,
        "G7": "manual-identity-review-required",
        "categories": category_results,
        "category_tier_cells": cells,
        "activation": activation,
        "core_activation": core_activation,
        "regional_category_tier_cells": regional_cells,
        "presets": preset_results,
        "scope_presets": scope_preset_results,
        "scope_variants": regional_variant_results,
        "phrase_targets": {"correct": phrase_hits, "n": len(t5), "evidence_covered": evidence_hits,
                           "by_target": phrase_by_target, "complete_sets": target_sets},
        "target_conflicts": {"rows": sum(any(m.conflict for m in matches) for matches in detections.values()),
                             "occurrences": sum(m.conflict for matches in detections.values() for m in matches)},
        "historical_review": {
            "benign_corrections": len(corrected),
            "routing_corrections": sum(r.get("review_disposition") == "routing-correction" for r in rows),
            "corrected_benign_hits": sum(bool(detections[r["id"]]) for r in corrected),
            "uncertain_review": sum(r.get("review_disposition") == "needs-context-or-maintainer-review" for r in rows),
        },
        "decoys": {"hits": sum(detected(r) for r in decoys), "n": len(decoys)},
        "qualified_for_recommendation": False,
    }
