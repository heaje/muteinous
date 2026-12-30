"""Small, scan-local lookup for successful results from one unchanged container."""

from collections.abc import Iterable

from muteinous.core.scan import AudioMetadata, ScanResult
from muteinous.models.segment import Segment
from muteinous.models.source import SourceAssetId, SourceFingerprint


class ReusableSounds:
    """Earlier successful sounds of one container whose content is unchanged."""

    def __init__(
        self,
        previous: ScanResult | None,
        segments: Iterable[Segment],
        failed_banks: set[str],
        current_fingerprints: dict[SourceAssetId, SourceFingerprint],
        *,
        disable_staged_bank_reuse: bool = False,
    ) -> None:
        self.previous = previous
        self.segments = {segment.id: segment for segment in segments}
        self.banks: dict[str, dict[int, str]] = {}
        for segment_id in self.segments:
            prefix, separator, index_text = segment_id.rpartition("/")
            if separator and index_text.isdecimal():
                self.banks.setdefault(prefix, {})[int(index_text)] = segment_id
        self.failed_banks = failed_banks
        self.current_fingerprints = current_fingerprints
        self.disable_staged_bank_reuse = disable_staged_bank_reuse

    def find(
        self,
        sound_id: str,
        failure_key: SourceAssetId,
        dependencies: frozenset[SourceAssetId],
        *,
        staged: bool,
    ) -> list[tuple[Segment, AudioMetadata]] | None:
        if staged:
            if self.disable_staged_bank_reuse:
                return None
            if str(failure_key) in self.failed_banks:
                return None
            old_by_index = self.banks.get(sound_id, {})
            if not old_by_index or set(old_by_index) != set(
                range(1, len(old_by_index) + 1)
            ):
                return None
            reused = [
                self._sound(
                    old_by_index[index],
                    SourceAssetId(f"{failure_key}/{index}"),
                    dependencies,
                )
                for index in range(1, len(old_by_index) + 1)
            ]
            if any(item is None for item in reused):
                return None
            return [item for item in reused if item is not None]
        single = self._sound(sound_id, failure_key, dependencies)
        return None if single is None else [single]

    def _sound(
        self,
        segment_id: str,
        failure_key: SourceAssetId,
        dependencies: frozenset[SourceAssetId],
    ) -> tuple[Segment, AudioMetadata] | None:
        previous = self.previous
        if (
            previous is None
            or segment_id not in self.segments
            or failure_key in previous.failures
            or previous.dependencies.get(segment_id) != dependencies
        ):
            return None
        if any(
            previous.fingerprints.get(dependency)
            != self.current_fingerprints.get(dependency)
            for dependency in dependencies
        ):
            return None
        metadata = previous.audio.get(segment_id)
        return None if metadata is None else (self.segments[segment_id], metadata)
