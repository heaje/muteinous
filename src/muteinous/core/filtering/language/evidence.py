"""Scan-scoped, explicit language evidence (never inferred transcripts)."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, replace

from muteinous.core.scan import ScanResult
from muteinous.models.source import SourceAssetId


@dataclass(frozen=True, slots=True)
class LanguagePortion:
    """Value for one explicitly tagged range in the portions mapping."""

    tag: str
    audio: tuple[float, float] | None = None
    text: tuple[int, int] | None = None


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
    if asset_hints is None:
        asset_hints = {
            key: value
            for key, value in (
                previous.asset_language_hints if previous else {}
            ).items()
            if key in unchanged_assets
        }
    if segment_hints is None:
        segment_hints = {
            key: value
            for key, value in (
                previous.segment_language_hints if previous else {}
            ).items()
            if key in unchanged_segments
        }
    if portions is None:
        portions = {
            key: value
            for key, value in (previous.language_portions if previous else {}).items()
            if key in unchanged_segments
        }
    return replace(
        scan,
        asset_language_hints={
            key: value for key, value in asset_hints.items() if key in scan.fingerprints
        },
        segment_language_hints={
            key: value
            for key, value in segment_hints.items()
            if key in scan.dependencies
        },
        language_portions={
            key: value for key, value in portions.items() if key in scan.dependencies
        },
    )
