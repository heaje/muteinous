"""Explicit scan/reuse and completed-job publication for one original context."""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path

from muteinous.core.audio.limits import DEFAULT_LIMITS, AudioLimits
from muteinous.core.filtering.language import LanguagePortion
from muteinous.core.scan import ScanResult
from muteinous.core.speech.analysis import SpeechPipeline
from muteinous.core.speech.signature import AnalysisSignature
from muteinous.infrastructure.inference.pipeline import SpeechPlan
from muteinous.infrastructure.jobs.queue import JobQueue
from muteinous.infrastructure.persistence.performance_settings import (
    PerformanceSettings,
)
from muteinous.infrastructure.sources.scheduled import OriginalCheck
from muteinous.infrastructure.storage.bundles import ResultStore, SelectionState
from muteinous.infrastructure.storage.scan_persistence import (
    ProvisionalNamespace,
    ScanPersistence,
)
from muteinous.models.source import SourceAssetId
from muteinous.plugins.video_games.formats.audio.base import AudioFormat
from muteinous.plugins.video_games.formats.audio.supported import AUDIO_FORMATS

from .job import submit_scan
from .speech import submit_speech_analysis


class InstallationPersistence:
    """A narrow single-owner composition boundary for explicit scan operations.

    Construct after the caller establishes original provenance. The owner
    serializes submissions, publication and original-context changes on its
    orchestration thread. Workers do not write the result store. Reload alone
    does not establish freshness; the scheduled scan/speech workers verify
    actual content before reusing historical evidence.
    """

    def __init__(
        self,
        store: ResultStore,
        queue: JobQueue,
        *,
        provider: str,
        source_id: str,
        root: Path,
        check_original: OriginalCheck,
        formats: Sequence[AudioFormat] = AUDIO_FORMATS,
    ) -> None:
        self.root = root.absolute()
        self.queue = queue
        self.check_original = check_original
        self.formats = tuple(formats)
        self.namespace = ProvisionalNamespace.for_original(
            store, provider, source_id, self.root, check_original
        )
        self.persistence = ScanPersistence(
            store, provider, source_id, self.namespace.content_id
        )
        configuration = {"schema": 1, "formats": [fmt.id for fmt in self.formats]}
        decoders = [fmt.decoder for fmt in self.formats if fmt.decoder is not None]
        if decoders:
            configuration["decoders"] = decoders
        self.configuration = json.dumps(
            configuration,
            sort_keys=True,
            separators=(",", ":"),
        )
        self._scan: tuple[str, SelectionState] | None = None
        self._speech: (
            tuple[str, SelectionState, ScanResult, AnalysisSignature] | None
        ) = None

    def _original(self) -> bool:
        return (
            self.check_original(
                self.namespace.provider, self.namespace.source_id, self.root
            )
            is None
        )

    def start_scan(
        self,
        *,
        reuse: bool = True,
        asset_hints: Mapping[SourceAssetId, str] | None = None,
        segment_hints: Mapping[str, str] | None = None,
        portions: Mapping[str, tuple[LanguagePortion, ...]] | None = None,
        on_read: Callable[[str, SourceAssetId], None] | None = None,
    ) -> str:
        """Refresh inventory explicitly; reuse only content-verified prior data.

        An invalid committed payload is reported, not silently repaired. An
        explicit regeneration can use reuse=False and the captured selection.
        """
        expected = self.persistence.scan_selection()
        previous = self.persistence.load_scan(self.configuration) if reuse else None
        job = submit_scan(
            self.queue,
            namespace=self.namespace,
            root=self.root,
            check_original=self.check_original,
            formats=self.formats,
            previous=previous,
            asset_hints=asset_hints,
            segment_hints=segment_hints,
            portions=portions,
            on_read=on_read,
        )
        self._scan = (job, expected)
        self._speech = None
        return job

    def publish_scan(self, job: str) -> ScanResult:
        pending = self._scan
        if pending is None or pending[0] != job:
            raise ValueError("Scan publication has been superseded")
        snapshot = self.queue.snapshot(job)
        self.persistence.publish_scan(
            snapshot,
            self.configuration,
            expected=pending[1],
            is_current=lambda: self._scan is pending and self._original(),
        )
        result = snapshot.result
        assert isinstance(result, ScanResult)
        return result

    def start_speech(
        self,
        scan: ScanResult,
        plan: SpeechPlan,
        pipeline_factory: Callable[[SpeechPlan], SpeechPipeline],
        *,
        performance: PerformanceSettings,
        models_available: Callable[[SpeechPlan], str | None] = lambda _plan: None,
        reuse: bool = True,
        limits: AudioLimits = DEFAULT_LIMITS,
    ) -> str:
        expected = self.persistence.speech_selection()
        previous = (
            self.persistence.load_speech(plan.signature, self.configuration)
            if reuse
            else None
        )
        job = submit_speech_analysis(
            self.queue,
            namespace=self.namespace,
            scan=scan,
            root=self.root,
            check_original=self.check_original,
            plan=plan,
            performance=performance,
            limits=limits,
            pipeline_factory=pipeline_factory,
            formats=self.formats,
            models_available=models_available,
            previous=previous,
        )
        self._speech = (job, expected, scan, plan.signature)
        return job

    def publish_speech(self, job: str) -> None:
        pending = self._speech
        if pending is None or pending[0] != job:
            raise ValueError("Speech publication has been superseded")
        self.persistence.publish_speech(
            self.queue.snapshot(job),
            pending[2],
            pending[3],
            self.configuration,
            expected=pending[1],
            is_current=lambda: self._speech is pending and self._original(),
        )
