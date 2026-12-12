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


def load_public_domain_development() -> list[dict[str, Any]]:
    """Catalog-author-exposed public-domain negatives; never formal evidence."""
    data = json.loads(PUBLIC_DOMAIN_DEVELOPMENT.read_bytes())
    rows = data["rows"]
    if not rows or len({row["id"] for row in rows}) != len(rows) or any(
        row["split"] != "regression" or row["family"] != "T3"
        or row["source_kind"] != "public-domain" or row["expected"] != "no-match"
        for row in rows
    ):
        raise ValueError("invalid public-domain development corpus")
    return rows


def row_fingerprint(row: dict[str, Any]) -> str:
    """Identify exposed content even when a case is copied under a new ID.

    Casefold and NFC, then collapse whitespace; conservative exact-content
    comparison only, not proof of independence or a semantic similarity test.
    """
    content = row.get("text") or row.get("term")
    if not isinstance(content, str) or not content.strip():
        raise ValueError("row has no content")
    normalized = " ".join(unicodedata.normalize("NFC", content).casefold().split())
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def historical_rows(directory: Path = HISTORICAL_DIRECTORY) -> list[dict[str, Any]]:
    rows = [row for name in REQUIRED_FILES for row in load_jsonl(directory / name)]
    if not rows or len({row["id"] for row in rows}) != len(rows):
        raise ValueError("missing or duplicate historical case IDs")
    return rows


def load_regression(directory: Path = HISTORICAL_DIRECTORY) -> list[dict[str, Any]]:
    """Return copies tagged as regression, preserving source labels and IDs."""
    result = []
    for original in historical_rows(directory):
        row = dict(original)
        row["historical_split"] = row["split"]
        row["split"] = "regression"
        row["evidence_kind"] = "historical-regression"
        if row.get("family") == "T1" and str(row.get("term", "")).casefold() == "heavenly":
            row["historical_expected"] = row["expected"]
            row["expected"] = "no-match"
            for key in ("category", "tier", "expected_preset", "contextual"):
                row[key] = None
            row["regions"] = []
            row["objectionable_in_regions"] = []
            row["notes"] = "WC-D15: standalone heavenly is not objectionable."
        result.append(row)
    return result


def reject_historical_test(
    rows: list[dict[str, Any]], directory: Path = HISTORICAL_DIRECTORY
) -> None:
    """Refuse all old corpus IDs and exact-content copies in a new holdout."""
    old = historical_rows(directory) + load_public_domain_development()
    ids = {row["id"] for row in old}
    fingerprints = {row_fingerprint(row) for row in old}
    if any(
        row.get("id") in ids
        or row.get("evidence_kind") in ("historical-regression", "public-domain-development")
        or row_fingerprint(row) in fingerprints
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
