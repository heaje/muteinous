"""Validate research catalog provenance coverage; not a legal approval."""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from typing import Any

from project_catalog import ProjectCatalog

PROJECT_DATA = Path(__file__).with_name("project_data")
CATALOG_DATA = Path(__file__).parents[2] / "src/muteinous/core/filtering/data/word_catalog"
PROVENANCE = PROJECT_DATA / "provenance.json"
NOTICE = CATALOG_DATA / "monkeyplug-BSD-3-Clause.txt"
RIGHTS = frozenset({
    "reference-only-no-import", "original-provisional-classification",
    "upstream-provenance-unresolved",
})


def inventory(catalog: ProjectCatalog, path: Path = PROVENANCE) -> dict[str, Any]:
    """Require a documented record for every profile source.

    A source reference does not prove the asserted origin, license or label.
    Never convert this structural report into a passed G1 gate.
    """
    def unique(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        result: dict[str, Any] = {}
        for key, value in pairs:
            if key in result:
                raise ValueError("duplicate provenance key")
            result[key] = value
        return result
    data = json.loads(path.read_bytes(), object_pairs_hook=unique)
    if data.get("schema") != 1 or data.get("catalog_id") != catalog.catalog_id:
        raise ValueError("provenance catalog identity mismatch")
    sources = data["sources"]
    if not isinstance(sources, dict):
        raise ValueError("invalid source inventory")
    usage = Counter(
        p.source for entry in catalog.entries for v in entry.variants for p in v.profiles
    )
    if not usage.keys() <= sources.keys():
        raise ValueError("catalog profile source absent from provenance inventory")
    for key, record in sources.items():
        if (
            not isinstance(record, dict)
            or record.get("rights_status") not in RIGHTS
            or not isinstance(record.get("kind"), str)
            or not record["kind"].strip()
            or not isinstance(record.get("notes"), str)
            or not record["notes"].strip()
            or not isinstance(record.get("references"), list)
            or not record["references"]
            or any(not isinstance(url, str) or not url.startswith("https://") for url in record["references"])
        ):
            raise ValueError(f"invalid provenance record: {key}")
    # Every reviewed variant must be active and must cite the reviewing source.
    active = {f"{e.id}/{v.id}": v for e in catalog.entries for v in e.variants}
    for key, record in sources.items():
        reviewed = record.get("reviewed_variant_ids", [])
        if not isinstance(reviewed, list) or any(not isinstance(vid, str) for vid in reviewed):
            raise ValueError(f"invalid reviewed variant list: {key}")
        for vid in reviewed:
            if vid not in active:
                raise ValueError(f"reviewed variant is not active: {key}: {vid}")
            if not any(p.source == key for p in active[vid].profiles):
                raise ValueError(f"reviewed variant does not cite its source: {key}: {vid}")
    unused = sorted(key for key in sources if key not in usage and key != "hushpatch-ordinary-vocabulary")
    if unused:
        raise ValueError("unused provenance source: " + ", ".join(unused))
    # Historical review obligations and notices survive source reattribution.
    if "hushpatch-ordinary-vocabulary" not in sources:
        raise ValueError("historical predecessor source absent from provenance inventory")
    if not NOTICE.is_file():
        raise ValueError("missing predecessor upstream license notice")
    return {
        "source_counts": dict(sorted(usage.items())),
        "unresolved_source_keys": sorted(
            key for key in sources if sources[key]["rights_status"] == "upstream-provenance-unresolved"
        ),
        "active_unresolved_source_keys": sorted(
            key for key in usage if sources[key]["rights_status"] == "upstream-provenance-unresolved"
        ),
        "rights_review_required": True,
    }
