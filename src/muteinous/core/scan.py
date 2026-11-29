"""Compact source-bound scan results; no audio or analysis cache."""

from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum

from muteinous.core.audio.pcm import PCMFormat
from muteinous.models.segment import Segment
from muteinous.models.source import AssetFingerprints, SegmentAssets, SourceAssetId


class ScanFailureKind(StrEnum):
    UNSUPPORTED = "unsupported"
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
    """Evidence for the supported native scan, not all game content.

    Only fully decoded, worker-verified occurrences appear in these mappings.
    Matching identities do not establish freshness on later use. The source
    context is separate from the compatible occurrence namespace.
    """

    content_id: str
    source_id: str
    segments: tuple[Segment, ...]
    audio: Mapping[str, AudioMetadata]
    dependencies: SegmentAssets
    fingerprints: AssetFingerprints
    failures: Mapping[SourceAssetId, ScanFailure]
    enumeration_failures: Mapping[str, ScanFailure]

    @property
    def complete(self) -> bool:
        return not self.failures and not self.enumeration_failures
