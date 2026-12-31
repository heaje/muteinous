"""Application-owned persistence composition for diagnostic results."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from muteinous.core.filtering.effective import EffectiveConfiguration
from muteinous.core.filtering.language import LanguageAssessment
from muteinous.core.filtering.policy import segments_without_complete_assessment
from muteinous.core.filtering.reevaluation import EditBasis, edit_basis, stale_reasons
from muteinous.core.preview import PreviewService
from muteinous.core.scan import ScanResult
from muteinous.core.speech.results import SpeechScanResult
from muteinous.infrastructure.jobs.queue import JobQueue
from muteinous.infrastructure.platform.installation_volume import volume_problem
from muteinous.infrastructure.sources.scheduled import OriginalCheck
from muteinous.infrastructure.storage._filesystem import StorageError
from muteinous.infrastructure.storage.bundles import ResultStore
from muteinous.infrastructure.storage.scan_persistence import (
    Freshness,
    ScanPersistence,
)
from muteinous.plugins.video_games.formats.audio.base import AudioFormat
from muteinous.plugins.video_games.scanning.persistence import InstallationPersistence


def saved_results_problem(app_root: Path) -> str | None:
    """Require app and results roots to remain on supported durable volumes."""
    app = app_root.resolve()
    for path in (app, app / "results"):
        problem = volume_problem(path)
        if problem is not None:
            return problem
    return None


class SavedResults:
    """Open the result store and its installation-scoped persistence services."""

    def __init__(
        self,
        app_root: Path,
        queue: JobQueue,
        *,
        source_id: str,
        root: Path,
        check_original: OriginalCheck,
        formats: tuple[AudioFormat, ...],
    ) -> None:
        results_root = app_root / "results"
        results_root.mkdir(parents=True, exist_ok=True)
        store = ResultStore(results_root, atomic_rename_supported=True)
        store.cleanup_abandoned()
        installation = InstallationPersistence(
            store,
            queue,
            provider="video-games",
            source_id=source_id,
            root=root,
            check_original=check_original,
            formats=formats,
        )
        self.namespace = installation.namespace
        self.persistence: ScanPersistence = installation.persistence
        self.configuration = installation.configuration


@dataclass(frozen=True)
class EditBasisReport:
    basis: EditBasis
    message: str
    saved: bool
    error: str | None = None
    warning: str | None = None


def record_edit_basis(
    *,
    config: EffectiveConfiguration,
    language: LanguageAssessment,
    scan: ScanResult,
    speech: SpeechScanResult,
    preview: PreviewService,
    persistence: ScanPersistence | None,
    is_current: Freshness,
) -> EditBasisReport:
    """Compare and, when complete, save the current required-edit basis."""
    basis = compute_edit_basis(
        config=config,
        language=language,
        scan=scan,
        speech=speech,
        preview=preview,
    )
    if basis.edits is None:
        return EditBasisReport(basis, "incomplete; not saved", False)
    if persistence is None:
        return EditBasisReport(basis, "not saved on this system", False)

    try:
        expected = persistence.edit_basis_selection()
    except (StorageError, OSError) as error:
        return EditBasisReport(
            basis,
            "not saved (storage unavailable)",
            False,
            str(error),
        )

    recorded = None
    warning = None
    try:
        recorded = persistence.load_edit_basis()
    except (StorageError, OSError) as error:
        recorded = None
        warning = str(error)

    try:
        persistence.publish_edit_basis(
            basis,
            expected=expected,
            is_current=is_current,
        )
    except (StorageError, OSError) as error:
        return EditBasisReport(
            basis,
            "not saved (storage unavailable)",
            False,
            str(error),
        )

    if recorded is None:
        return EditBasisReport(basis, "first saved", True, warning=warning)
    reasons = stale_reasons(recorded, basis)
    message = (
        "unchanged"
        if not reasons
        else "changed or not shown the same: "
        + ", ".join(reason.value for reason in reasons)
    )
    return EditBasisReport(basis, message, True, warning=warning)


def compute_edit_basis(
    *,
    config: EffectiveConfiguration,
    language: LanguageAssessment,
    scan: ScanResult,
    speech: SpeechScanResult,
    preview: PreviewService,
    excluded: frozenset[str] = frozenset(),
) -> EditBasis:
    """Compute the edit comparison basis without persistence side effects."""
    analyzed_audio = tuple(
        line.audio
        for segment in scan.segments
        if segment.id not in excluded
        if (line := preview.line(segment.id)).audio is not None
        and line.speech is not None
    )
    unevaluated = tuple(
        segment_id
        for segment_id in segments_without_complete_assessment(scan, speech)
        if segment_id not in excluded
    )
    return edit_basis(
        config,
        language,
        scan.fingerprints,
        audio=analyzed_audio,
        unevaluated=unevaluated,
    )
