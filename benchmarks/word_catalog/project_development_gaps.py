"""Row-level diagnostics for committed, exposed development evidence only.

No external dataset or TEST mode is accepted. This is not a qualification scorer.
"""
from __future__ import annotations

import json

from project_catalog import REGIONS, ResearchMatcher, load_project_catalog
from project_evaluate import DEFAULT_CATALOG
from project_score import _content, _cover, _overlap, TIER_ORDER
from regression import load_regression, load_public_domain_development, load_synthetic_development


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
            if any(m.contextual for m in covers) != (row["expected"] == "contextual"):
                reasons.append("context-routing")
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
                "matches": [{"entry": m.entry_id, "variant": m.variant_id,
                             "text": text[m.start:m.end], "contextual": m.contextual,
                             "tiers": sorted({p.tier for p in m.profiles})} for m in matches],
            })
    print(json.dumps({"evidence_kind": "exposed-development-gap-audit",
                      "catalog_sha256": catalog.sha256, "gaps": gaps}, ensure_ascii=False))


if __name__ == "__main__":
    main()
