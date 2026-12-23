"""Selectable censorship regions and their one-time country-based default.

The shared core is always active and is not a selectable region.
"""

from __future__ import annotations

REGION_IDS = ("us", "ca", "uk-ie", "au-nz", "za")
DEFAULT_REGION_ID = "us"
_COUNTRY_REGION_IDS = {
    "US": "us",
    "CA": "ca",
    "GB": "uk-ie",
    "IE": "uk-ie",
    "AU": "au-nz",
    "NZ": "au-nz",
    "ZA": "za",
}


def initial_region_ids(country_code: str | None) -> frozenset[str]:
    """Return the first-setup selection for an ISO 3166-1 alpha-2 country code."""
    region_id = _COUNTRY_REGION_IDS.get(country_code or "", DEFAULT_REGION_ID)
    return frozenset({region_id})
