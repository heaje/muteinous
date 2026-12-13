"""Reproduce an ID-only overlap audit using the externally supplied pinned TOML.

This is a rights-review aid, not a determination of provenance or legal status.
Do not import or commit the predecessor file or its lexical lists.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import tomllib
import unicodedata
from pathlib import Path
from typing import Any

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from project_catalog import ProjectCatalog, load_project_catalog

PINNED_BLOB = "3d459bc57b90a363f2e01b8a12c8e97e836cd7ed"
DEFAULT_CATALOG = Path(__file__).with_name("project_data") / "catalog.json"
SNAPSHOT = Path(__file__).with_name("project_data") / "predecessor_review.json"


def git_blob(data: bytes) -> str:
    """Git SHA-1 blob identity, not a new security or integrity mechanism."""
    return hashlib.sha1(f"blob {len(data)}\0".encode("ascii") + data).hexdigest()


def normalized(text: str) -> str:
    return " ".join(unicodedata.normalize("NFC", text).casefold().split())


def folded(text: str) -> str:
    """Near-match key: apostrophes removed, hyphens as spaces, whitespace collapsed."""
    value = unicodedata.normalize("NFC", text).casefold()
    value = value.replace("'", "").replace("’", "").replace("-", " ")
    return " ".join(value.split())


def audit_catalog(catalog: ProjectCatalog, source: dict[str, Any], catalog_blob: str,
                  predecessor_blob: str) -> dict[str, Any]:
    headwords = {normalized(row["text"]) for row in source["word"]}
    forms = {normalized(form) for row in source["word"] for form in row.get("forms", [])}
    idioms = {normalized(text) for text in source["idioms"]["phrases"]}
    innocent = {normalized(text) for text in source["innocent"]["phrases"]}
    allowed = {normalized(text) for text in source["allow"]["words"]}
    kinds = (("headword", headwords), ("explicit-form", forms), ("idiom", idioms))
    folded_kinds = [(kind, {folded(text) for text in words}) for kind, words in kinds]
    rows = []
    for entry in catalog.entries:
        for variant in entry.variants:
            surface = normalized(variant.text)
            overlap = [kind for kind, words in kinds if surface in words]
            near = folded(variant.text)
            folded_overlap = [kind for kind, words in folded_kinds
                              if near in words and kind not in overlap]
            declared = sum(p.source == "hushpatch-ordinary-vocabulary" for p in variant.profiles)
            exclusions = {normalized(text) for p in variant.profiles for text in p.exclusions}
            rule_count = len(exclusions & (innocent | allowed))
            if declared or overlap or rule_count or folded_overlap:
                rows.append({
                    "id": f"{entry.id}/{variant.id}",
                    "declared_predecessor_profiles": declared,
                    "exact_lexical_overlap": overlap,
                    "exact_exclusion_overlap_count": rule_count,
                    "folded_lexical_overlap": folded_overlap,
                    "has_target": variant.target_token is not None,
                })
    rows.sort(key=lambda row: row["id"])
    return {
        "schema": 1,
        "catalog_version": catalog.version,
        "catalog_git_blob": catalog_blob,
        "predecessor_git_blob": predecessor_blob,
        "source_counts": {
            "headwords": len(headwords), "forms": len(forms), "idioms": len(idioms),
            "innocent": len(innocent), "allow": len(allowed),
        },
        "summary": {
            "rows": len(rows),
            "tagged_variants": sum(bool(r["declared_predecessor_profiles"]) for r in rows),
            "untagged_exact": sum(not r["declared_predecessor_profiles"] and bool(r["exact_lexical_overlap"]) for r in rows),
            "tagged_without_exact": sum(bool(r["declared_predecessor_profiles"]) and not r["exact_lexical_overlap"] for r in rows),
            "exact_exclusion_overlap_variants": sum(bool(r["exact_exclusion_overlap_count"]) for r in rows),
            # Rows whose only lexical match appears after folding (no exact match).
            "folded_only": sum(bool(r["folded_lexical_overlap"]) and not r["exact_lexical_overlap"] for r in rows),
        },
        "review_required": True,
        "rows": rows,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--predecessor", type=Path, required=True)
    parser.add_argument("--catalog", type=Path, default=DEFAULT_CATALOG)
    parser.add_argument("--verify-snapshot", action="store_true")
    args = parser.parse_args()
    raw = args.predecessor.read_bytes()
    if git_blob(raw) != PINNED_BLOB:
        parser.error("predecessor bytes do not match the pinned blob")
    catalog = load_project_catalog(args.catalog)
    data = args.catalog.read_bytes()
    if hashlib.sha256(data).hexdigest() != catalog.sha256:
        parser.error("catalog changed during audit")
    report = audit_catalog(catalog, tomllib.loads(raw.decode("utf-8")), git_blob(data), PINNED_BLOB)
    if args.verify_snapshot:
        if report != json.loads(SNAPSHOT.read_bytes()):
            parser.error("predecessor audit snapshot does not match")
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
