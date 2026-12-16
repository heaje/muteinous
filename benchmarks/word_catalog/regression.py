"""Load the two retained benign regression sets for catalog checks."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

PUBLIC_DOMAIN_DEVELOPMENT = Path(__file__).with_name("project_data") / "public_domain_dev.json"
SYNTHETIC_DEVELOPMENT = Path(__file__).with_name("project_data") / "synthetic_dev.json"


def _load(path: Path, source_kind: str) -> list[dict[str, Any]]:
    data = json.loads(path.read_bytes())
    rows = data["rows"]
    if not rows or len({row["id"] for row in rows}) != len(rows) or any(
        row["split"] != "regression"
        or row["family"] != "T3"
        or row["source_kind"] != source_kind
        or row["expected"] != "no-match"
        or not isinstance(row.get("text"), str)
        or not row["text"]
        for row in rows
    ):
        raise ValueError(f"invalid {source_kind} benign regression set")
    return rows


def load_public_domain_development() -> list[dict[str, Any]]:
    """Load the retained public-domain benign regression set."""
    return _load(PUBLIC_DOMAIN_DEVELOPMENT, "public-domain")


def load_synthetic_development() -> list[dict[str, Any]]:
    """Load the retained synthetic benign regression set."""
    return _load(SYNTHETIC_DEVELOPMENT, "synthetic")
