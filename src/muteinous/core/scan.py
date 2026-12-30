"""Compact source-bound scan results; no audio or analysis cache."""

from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from typing import TYPE_CHECKING

from muteinous.core.audio.pcm import PCMFormat
from muteinous.models.segment import Segment
from muteinous.models.source import (
    AssetFingerprints,
    SegmentAssets,
    SourceAssetId,
    SourceFingerprint,
)

if TYPE_CHECKING:
    # The language package assesses ScanResult, so a runtime import would cycle.
    from muteinous.core.filtering.language.evidence import LanguagePortion


class ScanFailureKind(StrEnum):
    UNSUPPORTED = "unsupported"
    KEY_REQUIRED = "key_required"
    KEY_INCORRECT = "key_incorrect"
    MALFORMED = "malformed"
    INACCESSIBLE = "inaccessible"
    UNSTABLE = "unstable"


@dataclass(frozen=True, slots=True)
class ScanFailure:
    kind: ScanFailureKind
    detail: str


@dataclass(frozen=True, slots=True)
class AudioMetadata:
    native_encoding: str
    pcm: PCMFormat
    loop: tuple[int, int] | None

    @property
    def duration(self) -> float:
        return self.pcm.frames / self.pcm.rate


@dataclass(frozen=True, slots=True)
class ScanResult:
    """Evidence for the supported scan, not all content.

    Only fully read, worker-verified occurrences appear in these mappings.
    Matching identities do not establish freshness on later use. The source
    context is separate from the compatible occurrence namespace.

    The optional language evidence (D64) refers to the sources identified by
    this result's fingerprints and dependencies; it is not valid for others.
    """

    content_id: str
    source_id: str
    segments: tuple[Segment, ...]
    audio: Mapping[str, AudioMetadata]
    dependencies: SegmentAssets
    fingerprints: AssetFingerprints
    failures: Mapping[SourceAssetId, ScanFailure]
    enumeration_failures: Mapping[str, ScanFailure]
    asset_language_hints: Mapping[SourceAssetId, str] = field(default_factory=dict)
    segment_language_hints: Mapping[str, str] = field(default_factory=dict)
    language_portions: Mapping[str, tuple[LanguagePortion, ...]] = field(
        default_factory=dict
    )
    # Chunks holding audio entries or banks read but unused by successful sounds;
    # None means this record was not saved.
    unused_chunks: (
        Mapping[SourceAssetId, Mapping[SourceAssetId, SourceFingerprint]] | None
    ) = None
    # Recognised content with nothing to inspect; not a failure and does not affect complete.
    skipped: Mapping[SourceAssetId, str] = field(default_factory=dict)
    # Containers read completely that gave no sounds.
    empty_containers: Mapping[SourceAssetId, SourceFingerprint] = field(
        default_factory=dict
    )
    # Display metadata only; it is not identity or a source dependency.
    resource_names: Mapping[str, str] = field(default_factory=dict)
    # None means the persisted scan predates reader revision tracking.
    reader_revision: int | None = None

    @property
    def complete(self) -> bool:
        return not self.failures and not self.enumeration_failures
