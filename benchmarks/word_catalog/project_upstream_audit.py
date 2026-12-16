"""ID-only audit of pinned public word-list overlap with the research catalog.

A research aid, not a rights determination. Public lists are pinned by Git blob identity and
read only from paths supplied on the command line. The report contains identifiers, list names
and counts; it never contains list text or catalog variant text.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path
from typing import Any

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from project_catalog import ProjectCatalog, load_project_catalog  # noqa: E402
from project_predecessor_audit import folded, git_blob, normalized  # noqa: E402

LISTS = {
    "cleanvid-2021-monkeyplug-2021": "66ab07af4fe575b08a4a7a0448b3f07fdb2076f5",
    "montag-2021": "eabbf38f36987d9bfe7e1ebba6d46adad9a8fa24",
    "monkeyplug-f3554684": "6dbe75a96fc93dbc49854e239957289d7ddf0f22",
    "cleanvid-2015": "98f91fdc41fe9800ca14e0a122990b32596158b5",
    "montag-2018": "133d4a6f699f8149cfe04e035e64c11725bf0029",
    "areebbeigh-2018": "6dd62a8cfa274001667d72c69d8919c1f5a8793e",
}
BASELINE_COMMIT = "893960b3990901ff41a2c00e0df0a0e919e18a92"
BASELINE_BLOB = "d2e02cdeeeea6a2f99f26d2fbc53109c6f3197f9"
OLJ = "original-lexical-judgment"
ATTESTED = "attested-retained-pending-legal-lineage-decision"
UNLINKED = "source-cited-unlinked-retained-pending-legal-lineage-decision"
UNATTESTED = "unattested-original-judgment"
RETIRED = "retired"
EDITORIAL_DOMAINS = (
    "cambridge.org", "collinsdictionary.com", "merriam-webster.com", "oed.com",
    "oxfordlearnersdictionaries.com", "dictionary.com", "ahdictionary.com",
    "macmillandictionary.com", "ldoceonline.com", "greensdictofslang.com",
    "dsae.co.za", "dchp.arts.ubc.ca",
)
DATA = Path(__file__).with_name("project_data")
DEFAULT_CATALOG = DATA / "catalog.json"
PROVENANCE = DATA / "provenance.json"
PREDECESSOR_SNAPSHOT = DATA / "predecessor_review.json"
SNAPSHOT = DATA / "upstream_overlap_review.json"


def list_forms(data: bytes) -> set[str]:
    """Normalised headword forms: text before the first '|', empties dropped."""
    forms = set()
    for line in data.decode("utf-8").splitlines():
        form = normalized(line.split("|", 1)[0])
        if form:
            forms.add(form)
    return forms


def _overlap(text: str, lists: dict[str, tuple[set[str], set[str]]]) -> tuple[list[str], list[str]]:
    surface, near = normalized(text), folded(text)
    exact = sorted(name for name, (forms, _) in lists.items() if surface in forms)
    folded_only = sorted(name for name, (_, near_forms) in lists.items()
                         if name not in exact and near in near_forms)
    return exact, folded_only


def _disposition(vid: str, variant: Any, provenance: dict[str, Any]) -> str:
    """ATTESTED only when every profile's source record lists this variant.

    UNLINKED when every profile cites a recorded reference source but at least one record
    does not list the variant. UNATTESTED for original judgment or a missing record.
    """
    sources = provenance["sources"]
    records = []
    for profile in variant.profiles:
        record = sources.get(profile.source)
        if profile.source == OLJ or record is None or not record.get("references"):
            return UNATTESTED
        records.append(record)
    if all(vid in record.get("reviewed_variant_ids", []) for record in records):
        return ATTESTED
    return UNLINKED


def _attestation_type(variant: Any, provenance: dict[str, Any]) -> str:
    sources = provenance["sources"]
    profile_references = []
    for profile in variant.profiles:
        record = sources.get(profile.source)
        refs = record.get("references", []) if record else []
        profile_references.append(refs)
    editorial_each = bool(profile_references) and all(
        any(any(domain in ref.lower() for domain in EDITORIAL_DOMAINS) for ref in refs)
        for refs in profile_references
    )
    if editorial_each:
        return "editorial-dictionary"
    all_refs = [ref.lower() for refs in profile_references for ref in refs]
    if all_refs and all("wiktionary.org" in ref for ref in all_refs):
        return "wiktionary-only"
    return "mixed"


def _attestation_type_raw(variant: Any, provenance: dict[str, Any]) -> str:
    """Same classification for baseline rows represented as raw catalog objects."""
    sources = provenance["sources"]
    profile_references = [
        (sources.get(profile.source) or {}).get("references", [])
        for profile in variant.profiles
    ]
    if profile_references and all(
        any(any(domain in ref.lower() for domain in EDITORIAL_DOMAINS) for ref in refs)
        for refs in profile_references
    ):
        return "editorial-dictionary"
    all_refs = [ref.lower() for refs in profile_references for ref in refs]
    if all_refs and all("wiktionary.org" in ref for ref in all_refs):
        return "wiktionary-only"
    return "mixed"


def audit_upstream(catalog: ProjectCatalog, lists: dict[str, bytes], baseline_catalog: ProjectCatalog,
                   provenance: dict[str, Any], predecessor_snapshot: dict[str, Any], *,
                   catalog_blob: str, baseline_blob: str) -> dict[str, Any]:
    if set(lists) != set(LISTS):
        raise ValueError("all pinned public lists are required")
    indexed = {
        name: (list_forms(data), {folded(form) for form in list_forms(data)})
        for name, data in sorted(lists.items())
    }
    predecessor = {row["id"]: row for row in predecessor_snapshot["rows"]}
    active = {f"{e.id}/{v.id}": v for e in catalog.entries for v in e.variants}
    per_list = {name: {"exact": 0, "folded_only": 0} for name in indexed}
    rows, public_ids, exact_ids, folded_ids = [], set(), set(), set()
    for vid, variant in sorted(active.items()):
        exact, folded_only = _overlap(variant.text, indexed)
        for name in exact:
            per_list[name]["exact"] += 1
        for name in folded_only:
            per_list[name]["folded_only"] += 1
        pred = predecessor.get(vid)
        pred_kinds = []
        if pred is not None:
            pred_kinds = sorted(pred["exact_lexical_overlap"]
                                + [f"folded:{kind}" for kind in pred["folded_lexical_overlap"]])
        if exact or folded_only:
            public_ids.add(vid)
        if exact:
            exact_ids.add(vid)
        elif folded_only:
            folded_ids.add(vid)
        if exact or folded_only or pred_kinds:
            rows.append({
                "id": vid,
                "exact": exact,
                "folded_only": folded_only,
                "predecessor": pred_kinds,
                "disposition": _disposition(vid, variant, provenance),
                "attestation_type": _attestation_type(variant, provenance),
            })
    retired_rows = []
    for entry in baseline_catalog.entries:
        for variant in entry.variants:
            vid = f"{entry.id}/{variant.id}"
            if vid in active:
                continue
            exact, folded_only = _overlap(variant.text, indexed)
            if exact or folded_only:
                retired_rows.append({"id": vid, "exact": exact, "folded_only": folded_only,
                                     "predecessor": [], "disposition": RETIRED,
                                     "attestation_type": _attestation_type_raw(variant, provenance)})
    rows.sort(key=lambda row: row["id"])
    retired_rows.sort(key=lambda row: row["id"])
    predecessor_ids = {vid for vid in predecessor if vid in active}
    disposition = {ATTESTED: 0, UNLINKED: 0, UNATTESTED: 0}
    attestation_type = {"editorial-dictionary": 0, "wiktionary-only": 0, "mixed": 0}
    for row in rows:
        disposition[row["disposition"]] += 1
        attestation_type[row["attestation_type"]] += 1
    return {
        "schema": 1,
        "catalog_version": catalog.version,
        "catalog_git_blob": catalog_blob,
        "baseline": {"git_blob": baseline_blob, "commit": BASELINE_COMMIT},
        "lists": {
            name: {
                "git_blob": LISTS[name],
                "normalized_forms": len(indexed[name][0]),
                "exact_overlap_variants": per_list[name]["exact"],
                "folded_only_variants": per_list[name]["folded_only"],
            }
            for name in sorted(indexed)
        },
        "summary": {
            "active_variants": len(active),
            "public_overlap_variants": len(public_ids),
            "exact_overlap_variants": len(exact_ids),
            "folded_only_variants": len(folded_ids),
            "predecessor_overlap_variants": len(predecessor_ids),
            "predecessor_without_public_overlap": len(predecessor_ids - public_ids),
            "union_variants": len(public_ids | predecessor_ids),
            "retired_since_baseline_overlap_variants": len(retired_rows),
            "rows": len(rows),
            "disposition": disposition,
            "attestation_type": attestation_type,
        },
        "review_required": True,
        "rows": rows,
        "retired_rows": retired_rows,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--list", action="append", default=[], metavar="NAME=PATH")
    parser.add_argument("--baseline-catalog", type=Path, required=True)
    parser.add_argument("--catalog", type=Path, default=DEFAULT_CATALOG)
    parser.add_argument("--verify-snapshot", action="store_true")
    args = parser.parse_args()
    lists: dict[str, bytes] = {}
    for item in args.list:
        name, sep, path = item.partition("=")
        if not sep or name not in LISTS or name in lists:
            parser.error("--list must be NAME=PATH for a pinned, unique list name")
        data = Path(path).read_bytes()
        if git_blob(data) != LISTS[name]:
            parser.error(f"public list blob does not match the pin: {name}")
        lists[name] = data
    if set(lists) != set(LISTS):
        parser.error("all six pinned public lists are required")
    baseline_bytes = args.baseline_catalog.read_bytes()
    if git_blob(baseline_bytes) != BASELINE_BLOB:
        parser.error("baseline catalog blob does not match the pin")
    catalog_bytes = args.catalog.read_bytes()
    report = audit_upstream(
        load_project_catalog(args.catalog), lists,
        load_project_catalog(args.baseline_catalog),
        json.loads(PROVENANCE.read_bytes()),
        json.loads(PREDECESSOR_SNAPSHOT.read_bytes()),
        catalog_blob=git_blob(catalog_bytes), baseline_blob=BASELINE_BLOB,
    )
    if args.verify_snapshot and report != json.loads(SNAPSHOT.read_bytes()):
        parser.error("upstream overlap snapshot does not match")
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
