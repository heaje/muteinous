"""Row-level diagnostics for committed, exposed development evidence only.

No external dataset or TEST mode is accepted. This is not a qualification scorer.
"""
from __future__ import annotations

import json
from collections import Counter

from project_catalog import CATEGORIES, REGIONS, TIERS, ProjectCatalog, ResearchMatcher, load_project_catalog
from project_evaluate import DEFAULT_CATALOG
from project_provenance import inventory, PROVENANCE
from project_score import _content, _cover, _overlap, TIER_ORDER
from regression import load_regression, load_public_domain_development, load_synthetic_development


def research_inventory(catalog: ProjectCatalog) -> dict:
    """Declared scope coverage, not lexical completeness or qualification.

    Multi-scope forms count once in each applicable cell. Count distinct
    identities, variants and referenced sources separately so inflection
    volume cannot masquerade as regional lexical-family coverage.
    """
    sources = json.loads(PROVENANCE.read_bytes())["sources"]
    inventory(catalog)
    cells = {}
    for scope in sorted(REGIONS | {"core"}):
        cells[scope] = {}
        for category in sorted(CATEGORIES):
            for tier in sorted(TIERS):
                profiles = [
                    (e, v, p) for e in catalog.entries for v in e.variants
                    for p in v.profiles
                    if (p.scope, p.category, p.tier) == (scope, category, tier)
                ]
                cells[scope][f"{category}:{tier}"] = {
                    "identities": len({e.id for e, _, _ in profiles}),
                    "forms": len({(e.id, v.id) for e, v, _ in profiles}),
                    "profiles": len(profiles),
                    "contextual_profiles": sum(p.contextual for _, _, p in profiles),
                    "strategy_profiles": dict(Counter(v.strategy for _, v, _ in profiles)),
                    "source_status_profiles": dict(Counter(
                        sources[p.source]["rights_status"] for _, _, p in profiles
                    )),
                    "source_keys": sorted({p.source for _, _, p in profiles}),
                }
    return {"scope_category_tier": cells, "interpretation": "declared inventory only; empty cells need research, not automatic additions"}


def routing_gap(matches: list, expected: str) -> str | None:
    # Retain the existing contextual-classification flag, including missed
    # contextual positives. A missing unconditional candidate was previously
    # invisible because false == false; report it separately without changing
    # the historical G6 classification denominator or the old flag meaning.
    if any(m.contextual for m in matches) != (expected == "contextual"):
        return "context-routing"
    if not matches:
        return "unconditional-coverage"
    return None


def main() -> None:
    catalog = load_project_catalog(DEFAULT_CATALOG)
    matcher = ResearchMatcher(catalog, REGIONS, "strict")
    rows = load_regression() + load_public_domain_development() + load_synthetic_development()
    if any(row["split"] != "regression" for row in rows):
        raise ValueError("development evidence only")
    gaps = []
    for row in rows:
        text = _content(row)
        matches = matcher.find(text)
        covers = _cover(matches, row)
        reasons = []
        if row["family"] in ("T1", "T2", "T8") and row["expected"] == "match" and not covers:
            reasons.append("positive-coverage")
        if row["expected"] == "no-match" and (matches if row["family"] == "T3" else _overlap(matches, row)):
            reasons.append("negative-candidate")
        if row["family"] == "T1" and row["expected"] == "match" and covers:
            tiers = {p.tier for m in covers for p in m.profiles}
            if row.get("tier") in TIER_ORDER and row["tier"] not in tiers:
                reasons.append("severity-disagreement")
        if row["family"] == "T4" and row["expected"] in ("contextual", "unconditional"):
            reason = routing_gap(covers, row["expected"])
            if reason:
                reasons.append(reason)
        if row["family"] == "T5" and isinstance(row["expected"], dict):
            if not any([m.target_start, m.target_end] == row["expected"]["target_span"] for m in matches):
                reasons.append("target-span")
        if row.get("underdetermined"):
            reasons.append("label-review")
        if reasons:
            gaps.append({
                "id": row["id"], "family": row["family"], "text": text,
                "span": row.get("span"), "expected": row["expected"],
                "tier": row.get("tier"), "category": row.get("category"),
                "reasons": reasons,
                "coverage_kind": ("partial-evidence" if _overlap(matches, row) else "no-overlap")
                if "positive-coverage" in reasons else None,
                "matches": [{"entry": m.entry_id, "variant": m.variant_id,
                             "text": text[m.start:m.end], "contextual": m.contextual,
                             "evidence_span": [m.start, m.end],
                             "target_span": [m.target_start, m.target_end], "conflict": m.conflict,
                             "tiers": sorted({p.tier for p in m.profiles})} for m in matches],
            })
    print(json.dumps({"evidence_kind": "exposed-development-gap-audit",
                      "catalog_sha256": catalog.sha256,
                      "research_inventory": research_inventory(catalog),
                      "gap_counts": dict(Counter(reason for gap in gaps for reason in gap["reasons"])),
                      "gaps": gaps}, ensure_ascii=False))


if __name__ == "__main__":
    main()
