"""Scan-scoped, explicit language evidence (never inferred transcripts)."""

from __future__ import annotations

from collections.abc import Container, Mapping
from dataclasses import dataclass, replace
from typing import Any

from muteinous.core.scan import ScanResult
from muteinous.models.source import SourceAssetId


@dataclass(frozen=True, slots=True)
class LanguagePortion:
    """Value for one explicitly tagged range in the portions mapping."""

    tag: str
    audio: tuple[float, float] | None = None
    text: tuple[int, int] | None = None


def _applicable[K](
    supplied: Mapping[K, Any] | None,
    stored: Mapping[K, Any],
    known: Container[K],
    unchanged: Container[K],
) -> dict[K, Any]:
    source, allowed = (stored, unchanged) if supplied is None else (supplied, known)
    return {key: value for key, value in source.items() if key in allowed}


def with_language_evidence(
    scan: ScanResult,
    previous: ScanResult | None = None,
    *,
    asset_hints: Mapping[SourceAssetId, str] | None = None,
    segment_hints: Mapping[str, str] | None = None,
    portions: Mapping[str, tuple[LanguagePortion, ...]] | None = None,
) -> ScanResult:
    """Attach the language evidence that applies to this scan's sources.

    A supplied mapping is the caller's current evidence and replaces what the
    previous scan held. For an omitted mapping, previous evidence is kept only
    where the asset, or the segment's dependencies, still have the same content
    fingerprint. Entries for anything this scan did not verify are dropped.
    """
    unchanged_assets: set[SourceAssetId] = set()
    unchanged_segments: set[str] = set()
    if previous is not None:
        unchanged_assets = {
            asset
            for asset, fingerprint in scan.fingerprints.items()
            if previous.fingerprints.get(asset) == fingerprint
        }
        unchanged_segments = {
            segment
            for segment, assets in scan.dependencies.items()
            if previous.dependencies.get(segment) == assets
            and assets <= unchanged_assets
        }
    # Without a previous scan nothing is unchanged, so nothing stored is kept.
    old = previous or scan
    return replace(
        scan,
        asset_language_hints=_applicable(
            asset_hints,
            old.asset_language_hints,
            scan.fingerprints,
            unchanged_assets,
        ),
        segment_language_hints=_applicable(
            segment_hints,
            old.segment_language_hints,
            scan.dependencies,
            unchanged_segments,
        ),
        language_portions=_applicable(
            portions, old.language_portions, scan.dependencies, unchanged_segments
        ),
    )
