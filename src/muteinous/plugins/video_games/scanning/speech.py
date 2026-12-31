"""Scheduled speech analysis; bounded retries are intentionally absent.

No matching/filtering stage exists yet, so no required unaligned censorship edit
can trigger the bounded retry contract.
"""

from __future__ import annotations

import json
import os
from collections import deque
from collections.abc import Callable, Iterator, Sequence
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from contextlib import AbstractContextManager, nullcontext
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from threading import Event, Lock
from typing import Any, BinaryIO, cast

import numpy as np
from numpy.typing import NDArray

from muteinous.core.audio.limits import DEFAULT_LIMITS, AudioLimits
from muteinous.core.audio.pcm import PCMFormat
from muteinous.core.audio.resample import prepare_analysis_audio
from muteinous.core.filtering.language import LanguageVerdict, assess_language
from muteinous.core.scan import ScanResult
from muteinous.core.speech.analysis import (
    SpeechAssessment,
    SpeechAssessmentKind,
    SpeechPipeline,
    analyze_clip,
)
from muteinous.core.speech.pieces import piece_seconds
from muteinous.core.speech.results import SpeechScanResult
from muteinous.core.speech.signature import AnalysisSignature
from muteinous.core.speech.stages import AnalysisCancelled
from muteinous.core.temporary_space import (
    format_bytes,
    require_temporary_space,
    temporary_space_shortfall,
)
from muteinous.infrastructure.inference.pipeline import SpeechPlan
from muteinous.infrastructure.installation.originals import OriginalView
from muteinous.infrastructure.jobs.queue import (
    JobContext,
    JobPlan,
    JobQueue,
    Progress,
    WorkCount,
)
from muteinous.infrastructure.persistence.performance_settings import (
    PerformanceSettings,
    audio_in_flight_limit_seconds,
    resolve_workers,
)
from muteinous.infrastructure.platform.hardware import detect_hardware
from muteinous.infrastructure.sources.fingerprints import (
    SourceHasher,
    UnstableSourceError,
    open_stable_source,
)
from muteinous.infrastructure.sources.paths import ScanCancelled
from muteinous.infrastructure.sources.scheduled import OriginalCheck
from muteinous.infrastructure.sources.validity import compare_source_evidence
from muteinous.infrastructure.storage.scan_persistence import ProvisionalNamespace
from muteinous.models.segment import SegmentKey
from muteinous.models.source import SourceAssetId, SourceFingerprint
from muteinous.models.speech import SpeechAnalysisResult
from muteinous.plugins.video_games.formats.audio.base import (
    AudioFormat,
    AudioReader,
    MinimumTemporary,
    Sound,
    StagedBank,
)
from muteinous.plugins.video_games.formats.audio.containers import (
    VerifiedBlockMismatch,
    VerifiedSlice,
    fingerprint_container,
    verified_sound_view,
)
from muteinous.plugins.video_games.formats.audio.decoded import (
    is_vgmstream_native_encoding,
)
from muteinous.plugins.video_games.formats.audio.embedded import (
    EmbeddedEntryCopy,
    EmbeddedSound,
)
from muteinous.plugins.video_games.formats.audio.supported import (
    AUDIO_FORMATS,
    READER_REVISION,
)
from muteinous.plugins.video_games.formats.errors import (
    DecoderUnavailable,
    IncorrectKey,
    KeyRequired,
    MalformedFormat,
    ReadCancelled,
    UnsupportedFormat,
)
from muteinous.plugins.video_games.scanning.readers import (
    copy_bank_entry,
    read_bank_sound,
    read_file,
    read_inner_sound,
    read_listed_sound,
    stage_bank,
    stage_inner_bank,
)
from muteinous.plugins.video_games.scanning.volumes import (
    open_volume_asset,
    volume_provider,
)

SPEECH_BACKEND = "speech-analysis"


def _speech_clip_is_read(
    pcm: PCMFormat, *, unsupported: bool, max_speech_clip_seconds: int
) -> bool:
    """Unsupported clips are still drained; long supported clips are not read."""
    return pcm.frames / pcm.rate <= max_speech_clip_seconds or unsupported


def _prepare_reader_audio(
    reader: AudioReader,
) -> tuple[NDArray[np.float32] | None, ValueError | None]:
    """Hold conversion errors until the source stream has been verified."""
    reader_failed = False

    def blocks() -> Iterator[bytes]:
        nonlocal reader_failed
        try:
            yield from reader.blocks()
        except ValueError:
            reader_failed = True
            raise

    stream = blocks()
    try:
        return prepare_analysis_audio(reader.info, stream), None
    except ValueError as error:
        if reader_failed:
            raise
        deque(stream, maxlen=0)
        return None, error.with_traceback(None)


def in_flight_duration_seconds(
    duration: float, piece: float, max_speech_clip_seconds: int
) -> float:
    if duration > max_speech_clip_seconds:
        return 0.0
    return min(duration, piece)


class _ContainerProof:
    def __init__(
        self,
        fingerprint: SourceFingerprint | None,
        sounds: dict[str, Sound],
        block_digests: tuple[bytes, ...],
        stat_identity: tuple[int, int],
        release: Callable[[], None] | None,
        space_problems: dict[str, Exception],
    ) -> None:
        self.fingerprint = fingerprint
        self.sounds = sounds
        self.block_digests = block_digests
        self.stat_identity = stat_identity
        self.release = release
        self.space_problems = space_problems


@dataclass(frozen=True, slots=True)
class _VolumeProof:
    fingerprint: SourceFingerprint | None
    block_digests: tuple[bytes, ...]
    stat_identity: tuple[int, int]


def _prove_volume(
    root: Path,
    relative: Path,
    expected: SourceFingerprint,
    cancelled: Callable[[], bool],
    view: OriginalView | None = None,
) -> _VolumeProof:
    with open_volume_asset(root, relative, view) as (stream, size):
        evidence = fingerprint_container(stream, size, cancelled=cancelled)
        info = os.fstat(stream.fileno())
    return _VolumeProof(
        evidence.fingerprint if evidence.fingerprint == expected else None,
        evidence.block_digests,
        (info.st_size, info.st_mtime_ns),
    )


def _prove_container(
    path: Path,
    fmt: AudioFormat,
    expected: SourceFingerprint,
    cancelled: Callable[[], bool],
    volumes: Callable[[int], AbstractContextManager[tuple[BinaryIO, int]]]
    | None = None,
) -> _ContainerProof:
    assert fmt.sounds is not None
    with open_stable_source(path) as (stream, size):
        evidence = fingerprint_container(stream, size, cancelled=cancelled)
        args = (
            cast(
                BinaryIO,
                VerifiedSlice(stream, 0, size, evidence.block_digests, size),
            ),
            size,
        )
        listing = (
            fmt.sounds(*args, cancelled=cancelled, volumes=volumes)
            if fmt.volume_name is not None
            else fmt.sounds(*args, cancelled=cancelled)
        )
        identity = (
            os.fstat(stream.fileno()).st_size,
            os.fstat(stream.fileno()).st_mtime_ns,
        )
    return _ContainerProof(
        evidence.fingerprint if evidence.fingerprint == expected else None,
        {sound.key: sound for sound in listing.sounds},
        evidence.block_digests,
        identity,
        listing.release,
        {problem.key: problem.error for problem in listing.problems},
    )


def _pcm_value(pcm: PCMFormat) -> dict[str, object]:
    return cast(dict[str, object], asdict(pcm))


def _embedded_entry_key(sound_key: str) -> str | None:
    return sound_key.rsplit("::", 1)[0] if "::" in sound_key else None


def _inner_bank_key(sound_key: str, entry_key: str) -> str:
    """Return the inner bank that a sound of an archive-embedded bank belongs to."""
    return sound_key.removeprefix(f"{entry_key}::").rsplit("/", 1)[0]


def _plan_value(plan: SpeechPlan) -> dict[str, object]:
    return plan.to_json_value()


def validate_speech_plan(
    plan: JobPlan,
    check_original: OriginalCheck,
    models_available: Callable[[SpeechPlan], str | None],
) -> str | None:
    if plan.backend != SPEECH_BACKEND:
        return "Speech analysis execution context is unavailable"
    try:
        data = json.loads(plan.input_json)
        source_id, content_id, root, pinned, occurrences = (
            data["source_id"],
            data["content_id"],
            data["root"],
            data["plan"],
            data["occurrences"],
        )
        if not all(
            isinstance(value, str) and value for value in (source_id, content_id, root)
        ):
            return "Speech analysis context is invalid"
        if not isinstance(pinned, dict) or not isinstance(occurrences, list):
            return "Speech analysis context is invalid"
        plan_data = pinned
        signature_data = plan_data["signature"]
        speech_plan = SpeechPlan(
            engine=plan_data["engine"],
            models=tuple(
                (item["model_id"], item["revision"]) for item in plan_data["models"]
            ),
            signature=AnalysisSignature(
                signature_data["canonical_json"], signature_data["sha256"]
            ),
            workers=plan_data.get("workers", 1),
            threads=plan_data.get("threads"),
            unusable_reason=plan_data.get("unusable_reason"),
            resolution_notes=tuple(plan_data.get("resolution_notes", ())),
        )
        if speech_plan.unusable_reason is not None:
            return speech_plan.unusable_reason
        for occurrence in occurrences:
            if (
                not isinstance(occurrence, dict)
                or not all(
                    isinstance(occurrence.get(key), str) and occurrence[key]
                    for key in ("segment_id", "asset_id", "fingerprint", "format_id")
                )
                or not isinstance(occurrence.get("pcm"), dict)
            ):
                return "Speech analysis occurrence is invalid"
            chunks = occurrence.get("chunks", [])
            if not isinstance(chunks, list) or not all(
                isinstance(chunk, dict)
                and isinstance(chunk.get("asset_id"), str)
                and bool(chunk["asset_id"])
                and isinstance(chunk.get("fingerprint"), str)
                and bool(chunk["fingerprint"])
                for chunk in chunks
            ):
                return "Speech analysis chunk dependency is invalid"
    except KeyError, TypeError, ValueError:
        return "Speech analysis context is invalid"
    path = Path(root)
    if not path.is_absolute() or not path.is_dir():
        return "Original source location is unavailable"
    reason = check_original(plan.provider, source_id, path)
    return reason if reason is not None else models_available(speech_plan)


def submit_speech_analysis(
    queue: JobQueue,
    *,
    namespace: ProvisionalNamespace,
    scan: ScanResult,
    root: Path,
    app_root: Path | None = None,
    check_original: OriginalCheck,
    plan: SpeechPlan,
    performance: PerformanceSettings,
    limits: AudioLimits = DEFAULT_LIMITS,
    logical_cpu_count: int | None = None,
    max_in_flight_seconds: float | None = None,
    pipeline_factory: Callable[[SpeechPlan], SpeechPipeline],
    formats: Sequence[AudioFormat] = AUDIO_FORMATS,
    models_available: Callable[[SpeechPlan], str | None] = lambda _plan: None,
    previous: tuple[ScanResult, SpeechScanResult] | None = None,
) -> str:
    max_speech_clip_seconds = limits.max_speech_clip_seconds
    if (scan.content_id, scan.source_id) != (
        namespace.content_id,
        namespace.source_id,
    ):
        raise ValueError("Scan belongs to a different original context")
    formats_by_id = {fmt.id: fmt for fmt in formats}
    detected_hardware = (
        detect_hardware()
        if logical_cpu_count is None or max_in_flight_seconds is None
        else None
    )
    in_flight_limit = (
        max_in_flight_seconds
        if max_in_flight_seconds is not None
        else audio_in_flight_limit_seconds(
            detected_hardware.physical_memory_bytes if detected_hardware else None
        )
    )
    root = root.absolute()
    occurrences: list[dict[str, object]] = []
    for segment in scan.segments:
        fmt_id, remainder = segment.id.split(":", 1)
        primary_text = remainder.split("::", 1)[0]
        asset = SourceAssetId(primary_text)
        dependencies = scan.dependencies[segment.id]
        chunks = [
            {
                "asset_id": str(dependency),
                "fingerprint": str(scan.fingerprints[dependency]),
            }
            for dependency in sorted(dependencies)
            if dependency != asset
        ]
        metadata = scan.audio[segment.id]
        occurrence: dict[str, object] = {
            "segment_id": segment.id,
            "asset_id": str(asset),
            "fingerprint": str(scan.fingerprints[asset]),
            "format_id": fmt_id,
            "pcm": _pcm_value(metadata.pcm),
        }
        if chunks:
            occurrence["chunks"] = chunks
        occurrences.append(occurrence)
    detected_cpu_count = (
        detected_hardware.logical_cpu_count
        if detected_hardware is not None and logical_cpu_count is None
        else logical_cpu_count
    )
    resolution = resolve_workers(performance, len(occurrences), detected_cpu_count)
    plan = replace(
        plan,
        workers=resolution.workers,
        threads=resolution.threads_per_worker,
        unusable_reason=None if resolution.usable else resolution.reason,
        resolution_notes=resolution.notes,
    )
    job_plan = JobPlan(
        namespace.provider,
        SPEECH_BACKEND,
        json.dumps(
            {
                "source_id": namespace.source_id,
                "content_id": scan.content_id,
                "root": str(root),
                "plan": _plan_value(plan),
                "occurrences": occurrences,
            },
            separators=(",", ":"),
        ),
    )

    def run(submitted: JobPlan, context: JobContext) -> SpeechScanResult:
        view = OriginalView(root, app_root)
        view.verify(lambda: context.cancelled)
        reason = validate_speech_plan(submitted, check_original, models_available)
        if reason is not None:
            raise ValueError(reason)
        pipeline = pipeline_factory(plan)
        if pipeline.signature != plan.signature:
            raise ValueError("Actual analysis signature differs from submitted plan")
        reusable: dict[str, SpeechAssessment] = {}
        old_speech: SpeechScanResult | None = None
        if previous is not None:
            old_scan, old_speech = previous
            if (
                old_scan.content_id == scan.content_id
                and old_scan.source_id == scan.source_id
                and old_scan.reader_revision == READER_REVISION
                and old_speech.content_id == scan.content_id
                and old_speech.source_id == scan.source_id
                and old_speech.signature == pipeline.signature
            ):
                candidates = {
                    key: item
                    for key, item in old_speech.assessments.items()
                    if key in scan.audio
                    and old_scan.audio.get(key) == scan.audio[key]
                    and item.kind
                    in {
                        SpeechAssessmentKind.SPEECH_RECOGNIZED,
                        SpeechAssessmentKind.NO_SPEECH_RECOGNIZED,
                        SpeechAssessmentKind.SILENT,
                        SpeechAssessmentKind.GATE_SKIPPED,
                    }
                }
                validity = compare_source_evidence(
                    candidates,
                    old_scan.dependencies,
                    scan.dependencies,
                    old_speech.source_fingerprints,
                    scan.fingerprints,
                )
                reusable = dict(validity.retained)
        analyses: dict[str, SpeechAnalysisResult] = {}
        assessments: dict[str, SpeechAssessment] = {}
        verified: dict[SourceAssetId, SourceFingerprint] = {}
        # Reassessed on every run from current evidence and rules (D62); only
        # applied to an occurrence after its source has been re-verified.
        language = {item.segment_id: item for item in assess_language(scan).outcomes}
        total = len(occurrences)
        stop_workers = Event()
        container_proofs: dict[SourceAssetId, _ContainerProof | BaseException] = {}
        container_proofs_locks: dict[SourceAssetId, Lock] = {}
        container_proofs_guard = Lock()
        container_references: dict[SourceAssetId, int] = {}
        volume_proofs: dict[SourceAssetId, _VolumeProof | BaseException] = {}
        volume_proofs_locks: dict[SourceAssetId, Lock] = {}
        volume_proofs_guard = Lock()
        staged_banks: dict[tuple[SourceAssetId, str], StagedBank | BaseException] = {}
        staged_locks: dict[tuple[SourceAssetId, str], Lock] = {}
        staged_guard = Lock()
        staged_references: dict[tuple[SourceAssetId, str], int] = {}
        embedded_copies: dict[
            tuple[SourceAssetId, str], EmbeddedEntryCopy | BaseException
        ] = {}
        embedded_copy_locks: dict[tuple[SourceAssetId, str], Lock] = {}
        embedded_copy_guard = Lock()
        embedded_stages: dict[
            tuple[SourceAssetId, str, str], StagedBank | BaseException
        ] = {}
        embedded_stage_locks: dict[tuple[SourceAssetId, str, str], Lock] = {}
        embedded_stage_guard = Lock()
        embedded_references: dict[tuple[SourceAssetId, str], int] = {}
        embedded_stage_references: dict[tuple[SourceAssetId, str, str], int] = {}
        for occurrence in occurrences:
            fmt = formats_by_id[str(occurrence["format_id"])]
            if fmt.sounds is not None:
                asset = SourceAssetId(str(occurrence["asset_id"]))
                container_references[asset] = container_references.get(asset, 0) + 1
                prefix = f"{fmt.id}:{asset}::"
                sound_key = str(occurrence["segment_id"]).removeprefix(prefix)
                entry_key = _embedded_entry_key(sound_key)
                if entry_key is not None:
                    key = (asset, entry_key)
                    embedded_references[key] = embedded_references.get(key, 0) + 1
                    stage_key = (
                        asset,
                        entry_key,
                        _inner_bank_key(sound_key, entry_key),
                    )
                    embedded_stage_references[stage_key] = (
                        embedded_stage_references.get(stage_key, 0) + 1
                    )
            if fmt.stage is not None:
                asset = SourceAssetId(str(occurrence["asset_id"]))
                bank = (
                    str(occurrence["segment_id"]).rsplit("::", 1)[1].rsplit("/", 1)[0]
                )
                key = (asset, bank)
                staged_references[key] = staged_references.get(key, 0) + 1

        def cancelled() -> bool:
            return context.cancelled or stop_workers.is_set()

        stage = "Analyzing speech"
        if plan.resolution_notes:
            stage += ": " + " ".join(plan.resolution_notes)
        estimate_sizes = []
        minimum_temporary = 0
        loose_assets: dict[SourceAssetId, MinimumTemporary] = {}
        for occurrence in occurrences:
            fmt = formats_by_id[str(occurrence["format_id"])]
            pcm = PCMFormat(**cast(dict[str, Any], occurrence["pcm"]))
            unsupported = language[str(occurrence["segment_id"])].verdict == (
                LanguageVerdict.UNSUPPORTED
            )
            if not _speech_clip_is_read(
                pcm,
                unsupported=unsupported,
                max_speech_clip_seconds=max_speech_clip_seconds,
            ):
                continue
            pcm_size = pcm.frames * pcm.frame_bytes
            if is_vgmstream_native_encoding(
                scan.audio[str(occurrence["segment_id"])].native_encoding
            ):
                minimum_temporary = max(minimum_temporary, pcm_size)
            if fmt.sounds is None and fmt.minimum_temporary is not None:
                minimum_temporary_fn = fmt.minimum_temporary
                loose_assets[SourceAssetId(str(occurrence["asset_id"]))] = (
                    minimum_temporary_fn
                )
            if fmt.decoder is not None or fmt.sounds is not None:
                estimate_sizes.append(pcm_size)
        worker_estimate = sum(sorted(estimate_sizes, reverse=True)[: plan.workers]) * 2
        for asset, minimum_temporary_fn in loose_assets.items():
            if context.cancelled:
                raise ScanCancelled("Speech analysis cancelled")
            try:
                relative = Path(str(asset))
                with open_stable_source(view.path(relative)) as (
                    minimum_stream,
                    minimum_size,
                ):
                    requirement = minimum_temporary_fn(
                        minimum_stream,
                        minimum_size,
                        cancelled=lambda: context.cancelled,
                    )
                minimum_temporary = max(minimum_temporary, requirement)
            except ReadCancelled as error:
                raise ScanCancelled("Speech analysis cancelled") from error
            except OSError, MalformedFormat, UnsupportedFormat, DecoderUnavailable:
                pass
        estimate = max(worker_estimate, minimum_temporary)
        if minimum_temporary or estimate:
            space_text = "Temporary disk space: "
            if minimum_temporary:
                space_text += f"at least {format_bytes(minimum_temporary)}, "
            space_text += f"about {format_bytes(estimate)} estimated."
            available = temporary_space_shortfall(estimate)
            if available is not None:
                space_text += (
                    f" Only {format_bytes(available)} free; space may run short."
                )
            stage = stage.rstrip(".") + ". " + space_text
        context.report(
            Progress(
                stage=stage,
                overall_count=WorkCount(0, total, reliable=True),
            ),
            meaningful=True,
        )

        def process_occurrence(
            occurrence: dict[str, object],
        ) -> tuple[
            str,
            SpeechAssessment,
            SpeechAnalysisResult | None,
            tuple[tuple[SourceAssetId, SourceFingerprint], ...] | None,
        ]:
            segment_id = str(occurrence["segment_id"])
            pcm_data = occurrence["pcm"]
            pcm = PCMFormat(**cast(dict[str, Any], pcm_data))
            verdict = language[segment_id].verdict
            unsupported = verdict == LanguageVerdict.UNSUPPORTED
            # A language skip applies at any length, so it is reported as such.
            if not _speech_clip_is_read(
                pcm,
                unsupported=unsupported,
                max_speech_clip_seconds=max_speech_clip_seconds,
            ):
                return (
                    segment_id,
                    SpeechAssessment(
                        SpeechAssessmentKind.NOT_ASSESSED,
                        "Decoded duration exceeds the qualified clip limit",
                    ),
                    None,
                    None,
                )
            asset = SourceAssetId(str(occurrence["asset_id"]))
            expected = SourceFingerprint(str(occurrence["fingerprint"]))
            fmt = formats_by_id[str(occurrence["format_id"])]
            hasher = SourceHasher()
            fingerprint: tuple[tuple[SourceAssetId, SourceFingerprint], ...] | None = (
                None
            )
            try:
                path = view.path(Path(str(asset)))
                media_expected = expected
                media_size: int | None = None
                sound = None
                proof_identity: tuple[int, int] | None = None
                chunk_values = cast(list[dict[str, str]], occurrence.get("chunks", []))
                occurrence_chunks: dict[
                    SourceAssetId, tuple[SourceFingerprint, _VolumeProof]
                ] = {}
                if chunk_values:
                    if fmt.volume_name is None:
                        raise MalformedFormat(
                            "Format does not support chunk dependencies"
                        )
                    for chunk_value in chunk_values:
                        chunk_asset = SourceAssetId(chunk_value["asset_id"])
                        chunk_expected = SourceFingerprint(chunk_value["fingerprint"])
                        with volume_proofs_guard:
                            volume_lock = volume_proofs_locks.setdefault(
                                chunk_asset, Lock()
                            )
                        with volume_lock:
                            cached_volume = volume_proofs.get(chunk_asset)
                            if cached_volume is None:
                                try:
                                    cached_volume = _prove_volume(
                                        root,
                                        Path(str(chunk_asset)),
                                        chunk_expected,
                                        cancelled,
                                        view,
                                    )
                                except BaseException as error:
                                    volume_proofs[chunk_asset] = error
                                    raise
                                volume_proofs[chunk_asset] = cached_volume
                        if isinstance(cached_volume, BaseException):
                            raise cached_volume
                        if cached_volume.fingerprint is None:
                            return (
                                segment_id,
                                SpeechAssessment(
                                    SpeechAssessmentKind.STALE_SOURCE,
                                    "Source evidence changed",
                                ),
                                None,
                                None,
                            )
                        occurrence_chunks[chunk_asset] = (
                            chunk_expected,
                            cached_volume,
                        )
                if fmt.sounds is not None:
                    with container_proofs_guard:
                        proof_lock = container_proofs_locks.setdefault(asset, Lock())
                    with proof_lock:
                        cached_proof = container_proofs.get(asset)
                        if cached_proof is None:
                            try:
                                cached_proof = _prove_container(
                                    path,
                                    fmt,
                                    expected,
                                    cancelled,
                                    volume_provider(root, Path(str(asset)), fmt, view)
                                    if fmt.volume_name is not None
                                    else None,
                                )
                            except BaseException as error:
                                container_proofs[asset] = error
                                raise
                            container_proofs[asset] = cached_proof
                    if isinstance(cached_proof, BaseException):
                        raise cached_proof
                    proof = cached_proof
                    if proof is None:
                        raise RuntimeError("Container proof cache is inconsistent")
                    if proof.fingerprint is None:
                        return (
                            segment_id,
                            SpeechAssessment(
                                SpeechAssessmentKind.STALE_SOURCE,
                                "Source evidence changed",
                            ),
                            None,
                            None,
                        )
                    prefix = f"{fmt.id}:{asset}::"
                    sound_key = segment_id.removeprefix(prefix)
                    bank_key = index_text = ""
                    if fmt.stage is not None:
                        bank_key, index_text = sound_key.rsplit("/", 1)
                        sound = proof.sounds.get(bank_key)
                    else:
                        sound = proof.sounds.get(sound_key)
                        if sound is None and "/" in sound_key:
                            sound = proof.sounds.get(sound_key.rsplit("/", 1)[0])
                        elif sound is not None and "/" in sound_key:
                            shortened = proof.sounds.get(sound_key.rsplit("/", 1)[0])
                            if (
                                isinstance(shortened, EmbeddedSound)
                                and shortened.format.stage is not None
                            ):
                                sound = shortened
                    if sound is None:
                        listing_shortfall = next(
                            (
                                error
                                for key, error in proof.space_problems.items()
                                if sound_key == key or sound_key.startswith(f"{key}::")
                            ),
                            None,
                        )
                        if listing_shortfall is not None:
                            raise listing_shortfall
                        raise MalformedFormat("Sound is missing from container index")
                    media_size = sound.size
                    proof_identity = proof.stat_identity
                chunk_proof = None
                chunk_context: AbstractContextManager[tuple[BinaryIO, int] | None] = (
                    nullcontext(None)
                )
                selected_chunk_asset: SourceAssetId | None = None
                if sound is not None and sound.extents:
                    volume_index = next(
                        (
                            extent.volume
                            for extent in sound.extents
                            if extent.volume is not None
                        ),
                        None,
                    )
                    if volume_index is not None:
                        if fmt.volume_name is None:
                            raise MalformedFormat("Format does not support volumes")
                        selected_chunk_asset = SourceAssetId(
                            Path(str(asset))
                            .with_name(
                                fmt.volume_name(Path(str(asset)).name, volume_index)
                            )
                            .as_posix()
                        )
                        chunk_record = occurrence_chunks.get(selected_chunk_asset)
                        if chunk_record is None:
                            raise MalformedFormat("Container chunk evidence is missing")
                        chunk_proof = chunk_record[1]
                        chunk_context = open_volume_asset(
                            root, Path(str(selected_chunk_asset)), view
                        )
                with (
                    chunk_context as chunk_opened,
                    open_stable_source(path) as (
                        stream,
                        size,
                    ),
                ):
                    if sound is not None:
                        before = os.fstat(stream.fileno())
                        if (before.st_size, before.st_mtime_ns) != proof_identity:
                            return (
                                segment_id,
                                SpeechAssessment(
                                    SpeechAssessmentKind.STALE_SOURCE,
                                    "Source evidence changed",
                                ),
                                None,
                                None,
                            )
                        if sound.extents and chunk_opened is not None:
                            if selected_chunk_asset is None:
                                raise MalformedFormat(
                                    "Container chunk identity is missing"
                                )
                            chunk_stream, _ = chunk_opened
                            chunk_stat = os.fstat(chunk_stream.fileno())
                            if (
                                chunk_stat.st_size,
                                chunk_stat.st_mtime_ns,
                            ) != occurrence_chunks[selected_chunk_asset][
                                1
                            ].stat_identity:
                                return (
                                    segment_id,
                                    SpeechAssessment(
                                        SpeechAssessmentKind.STALE_SOURCE,
                                        "Source evidence changed",
                                    ),
                                    None,
                                    None,
                                )
                        if fmt.stage is not None:
                            key = (asset, bank_key)
                            with staged_guard:
                                stage_lock = staged_locks.setdefault(key, Lock())
                            with stage_lock:
                                staged = staged_banks.get(key)
                                if staged is None:
                                    try:
                                        staged = stage_bank(
                                            fmt,
                                            stream,
                                            size,
                                            sound,
                                            proof.block_digests,
                                            cancelled=cancelled,
                                        )
                                    except BaseException as error:
                                        staged_banks[key] = error
                                        raise
                                    staged_banks[key] = staged
                                if isinstance(staged, BaseException):
                                    raise staged.with_traceback(None)
                            reader_context: AbstractContextManager[AudioReader] = (
                                read_bank_sound(
                                    staged,
                                    int(index_text),
                                    cancelled=cancelled,
                                )
                            )
                        elif isinstance(sound, EmbeddedSound):
                            if fmt.copy_entry is None:
                                raise MalformedFormat(
                                    "Archive does not support embedded entry copies"
                                )
                            sound_view = verified_sound_view(
                                stream,
                                size,
                                sound,
                                proof.block_digests,
                                volume=(
                                    chunk_opened[0],
                                    chunk_opened[1],
                                    chunk_proof.block_digests,
                                )
                                if chunk_opened is not None and chunk_proof is not None
                                else None,
                            )
                            embedded_key = (asset, sound.entry.key)
                            with embedded_copy_guard:
                                copy_lock = embedded_copy_locks.setdefault(
                                    embedded_key, Lock()
                                )
                            with copy_lock:
                                copied = embedded_copies.get(embedded_key)
                                if copied is None:
                                    try:
                                        copied = copy_bank_entry(
                                            fmt.copy_entry,
                                            sound_view,
                                            sound,
                                            cancelled=cancelled,
                                        )
                                    except BaseException as error:
                                        embedded_copies[embedded_key] = error
                                        raise
                                    embedded_copies[embedded_key] = copied
                                if isinstance(copied, BaseException):
                                    raise copied.with_traceback(None)
                            if sound.format.stage is not None:
                                inner_bank_key = sound.inner.key
                                inner_index = sound_key.rsplit("/", 1)[1]
                                stage_key = (
                                    asset,
                                    sound.entry.key,
                                    inner_bank_key,
                                )
                                with embedded_stage_guard:
                                    stage_lock = embedded_stage_locks.setdefault(
                                        stage_key, Lock()
                                    )
                                with stage_lock:
                                    embedded_stage = embedded_stages.get(stage_key)
                                    if embedded_stage is None:
                                        try:
                                            embedded_stage = stage_inner_bank(
                                                copied, sound, cancelled=cancelled
                                            )
                                        except BaseException as error:
                                            embedded_stages[stage_key] = error
                                            raise
                                        embedded_stages[stage_key] = embedded_stage
                                    if isinstance(embedded_stage, BaseException):
                                        raise embedded_stage.with_traceback(None)
                                reader_context = read_bank_sound(
                                    embedded_stage,
                                    int(inner_index),
                                    cancelled=cancelled,
                                )
                            else:
                                reader_context = read_inner_sound(
                                    copied, sound, cancelled=cancelled
                                )
                        else:
                            if sound.extents:
                                sound_view = verified_sound_view(
                                    stream,
                                    size,
                                    sound,
                                    proof.block_digests,
                                    volume=(
                                        chunk_opened[0],
                                        chunk_opened[1],
                                        chunk_proof.block_digests,
                                    )
                                    if chunk_opened is not None
                                    and chunk_proof is not None
                                    else None,
                                )
                            else:
                                sound_view = cast(
                                    BinaryIO,
                                    VerifiedSlice(
                                        stream,
                                        sound.offset,
                                        sound.size,
                                        proof.block_digests,
                                        size,
                                    ),
                                )
                            reader_context = read_listed_sound(
                                fmt, sound_view, sound, cancelled=cancelled
                            )
                        media_size = sound.size
                    else:
                        media_size = size
                        reader_context = read_file(
                            fmt,
                            stream,
                            size,
                            observe=hasher.update,
                            cancelled=cancelled,
                        )
                    decoder_backed = (
                        sound.format.decoder
                        if isinstance(sound, EmbeddedSound)
                        else fmt.decoder
                    )
                    if decoder_backed is not None:
                        require_temporary_space(pcm.frames * pcm.frame_bytes)
                    with reader_context as reader:
                        if reader.info != pcm:
                            return (
                                segment_id,
                                SpeechAssessment(
                                    SpeechAssessmentKind.STALE_SOURCE,
                                    "Source evidence changed",
                                ),
                                None,
                                None,
                            )
                        conversion_error: ValueError | None = None
                        samples = None
                        if unsupported or (
                            old_speech is not None and segment_id in reusable
                        ):
                            deque(reader.blocks(), maxlen=0)
                        else:
                            samples, conversion_error = _prepare_reader_audio(reader)
                if sound is None and hasher.bytes_read != media_size:
                    raise UnstableSourceError("Incomplete source fingerprint")
                try:
                    view.path(Path(str(asset)))
                except OSError:
                    return (
                        segment_id,
                        SpeechAssessment(
                            SpeechAssessmentKind.STALE_SOURCE, "Source path changed"
                        ),
                        None,
                        None,
                    )
                verified_fingerprint = hasher.fingerprint()
                if sound is None and verified_fingerprint != media_expected:
                    return (
                        segment_id,
                        SpeechAssessment(
                            SpeechAssessmentKind.STALE_SOURCE, "Source evidence changed"
                        ),
                        None,
                        None,
                    )
                fingerprint = (
                    (asset, expected),
                    *(
                        (chunk_id, chunk_expected)
                        for chunk_id, (chunk_expected, _) in occurrence_chunks.items()
                    ),
                )
                if unsupported:
                    return (
                        segment_id,
                        SpeechAssessment(
                            SpeechAssessmentKind.SKIPPED_UNSUPPORTED,
                            "Known unsupported language "
                            f"({language[segment_id].basis.value} evidence)",
                            language=verdict,
                        ),
                        None,
                        fingerprint,
                    )
                if old_speech is not None and segment_id in reusable:
                    return (
                        segment_id,
                        replace(reusable[segment_id], language=verdict),
                        old_speech.analyses.get(segment_id),
                        fingerprint,
                    )
                if conversion_error is not None:
                    raise conversion_error.with_traceback(None)
                assert samples is not None
            except VerifiedBlockMismatch:
                return (
                    segment_id,
                    SpeechAssessment(
                        SpeechAssessmentKind.STALE_SOURCE,
                        "Source evidence changed",
                    ),
                    None,
                    None,
                )
            except ValueError as error:
                if isinstance(error, KeyRequired):
                    detail = "Archive key is required"
                elif isinstance(error, IncorrectKey):
                    detail = "Archive key is incorrect"
                else:
                    detail = f"{type(error).__name__}: {error}"
                return (
                    segment_id,
                    SpeechAssessment(
                        SpeechAssessmentKind.FAILED,
                        detail,
                        language=None if fingerprint is None else verdict,
                    ),
                    None,
                    fingerprint,
                )
            except ReadCancelled as error:
                if cancelled():
                    raise ScanCancelled("Speech analysis cancelled") from error
                raise
            except (
                UnsupportedFormat,
                MalformedFormat,
                OSError,
            ) as error:
                if isinstance(error, KeyRequired):
                    detail = "Archive key is required"
                elif isinstance(error, IncorrectKey):
                    detail = "Archive key is incorrect"
                else:
                    detail = f"{type(error).__name__}: {error}"
                return (
                    segment_id,
                    SpeechAssessment(SpeechAssessmentKind.FAILED, detail),
                    None,
                    None,
                )
            if cancelled():
                raise ScanCancelled("Speech analysis cancelled")
            assessment, result = analyze_clip(
                SegmentKey(scan.content_id, segment_id),
                samples,
                reader.info.frames / reader.info.rate,
                pipeline,
                cancelled,
                max_speech_clip_seconds=max_speech_clip_seconds,
            )
            assessment = replace(assessment, language=verdict)
            return segment_id, assessment, result, fingerprint

        def process(
            occurrence: dict[str, object],
        ) -> tuple[
            str,
            SpeechAssessment,
            SpeechAnalysisResult | None,
            tuple[tuple[SourceAssetId, SourceFingerprint], ...] | None,
        ]:
            key: tuple[SourceAssetId, str] | None = None
            embedded_key: tuple[SourceAssetId, str] | None = None
            embedded_stage_key: tuple[SourceAssetId, str, str] | None = None
            fmt = formats_by_id[str(occurrence["format_id"])]
            if fmt.stage is not None:
                asset = SourceAssetId(str(occurrence["asset_id"]))
                bank = (
                    str(occurrence["segment_id"]).rsplit("::", 1)[1].rsplit("/", 1)[0]
                )
                key = (asset, bank)
            elif fmt.sounds is not None:
                asset = SourceAssetId(str(occurrence["asset_id"]))
                prefix = f"{fmt.id}:{asset}::"
                sound_key = str(occurrence["segment_id"]).removeprefix(prefix)
                entry_key = _embedded_entry_key(sound_key)
                if entry_key is not None:
                    embedded_key = (asset, entry_key)
                    embedded_stage_key = (
                        asset,
                        entry_key,
                        _inner_bank_key(sound_key, entry_key),
                    )
            try:
                return process_occurrence(occurrence)
            finally:
                if fmt.sounds is not None:
                    with container_proofs_guard:
                        remaining = container_references[asset] - 1
                        container_references[asset] = remaining
                        if remaining == 0:
                            proof = container_proofs.pop(asset, None)
                            if isinstance(proof, _ContainerProof) and proof.release:
                                proof.release()
                if key is not None:
                    with staged_guard:
                        remaining = staged_references[key] - 1
                        staged_references[key] = remaining
                        if remaining == 0:
                            value = staged_banks.pop(key, None)
                            if value is not None and not isinstance(
                                value, BaseException
                            ):
                                value.close()
                if embedded_stage_key is not None:
                    with embedded_stage_guard:
                        remaining = embedded_stage_references[embedded_stage_key] - 1
                        embedded_stage_references[embedded_stage_key] = remaining
                        if remaining == 0:
                            stage_value = embedded_stages.pop(embedded_stage_key, None)
                            if stage_value is not None and not isinstance(
                                stage_value, BaseException
                            ):
                                stage_value.close()
                if embedded_key is not None:
                    with embedded_copy_guard:
                        remaining = embedded_references[embedded_key] - 1
                        embedded_references[embedded_key] = remaining
                        if remaining == 0:
                            copied = embedded_copies.pop(embedded_key, None)
                            if copied is not None and not isinstance(
                                copied, BaseException
                            ):
                                copied.close()

        executor = ThreadPoolExecutor(max_workers=plan.workers)
        pending: dict[
            Future[
                tuple[
                    str,
                    SpeechAssessment,
                    SpeechAnalysisResult | None,
                    tuple[tuple[SourceAssetId, SourceFingerprint], ...] | None,
                ]
            ],
            int,
        ] = {}
        in_flight_seconds: dict[int, float] = {}
        for index, occurrence in enumerate(occurrences):
            pcm = PCMFormat(**cast(dict[str, Any], occurrence["pcm"]))
            duration = pcm.frames / pcm.rate
            in_flight_seconds[index] = in_flight_duration_seconds(
                duration,
                piece_seconds(pipeline.max_clip_seconds),
                max_speech_clip_seconds,
            )
        outcomes: list[
            tuple[
                str,
                SpeechAssessment,
                SpeechAnalysisResult | None,
                tuple[tuple[SourceAssetId, SourceFingerprint], ...] | None,
            ]
            | None
        ] = [None] * total
        next_submit = 0
        completed = 0
        failure: BaseException | None = None
        worker_cancelled = False

        def submit_available() -> None:
            nonlocal next_submit
            while (
                next_submit < total
                and len(pending) < plan.workers
                and (
                    not pending
                    or sum(in_flight_seconds[index] for index in pending.values())
                    + in_flight_seconds[next_submit]
                    <= in_flight_limit
                )
            ):
                future = executor.submit(process, occurrences[next_submit])
                pending[future] = next_submit
                next_submit += 1

        try:
            if not context.cancelled:
                submit_available()
            while pending:
                done, _ = wait(pending, return_when=FIRST_COMPLETED)
                for future in done:
                    index = pending.pop(future)
                    try:
                        outcome = future.result()
                    except (AnalysisCancelled, ScanCancelled, ReadCancelled) as error:
                        if context.cancelled or stop_workers.is_set():
                            worker_cancelled = True
                        elif failure is None:
                            failure = error
                            stop_workers.set()
                    except BaseException as error:
                        if failure is None:
                            failure = error
                            stop_workers.set()
                    else:
                        outcomes[index] = outcome
                        completed += 1
                        context.report(
                            Progress(
                                stage=stage,
                                activity=outcome[0],
                                overall_count=WorkCount(
                                    completed, total, reliable=True
                                ),
                            ),
                            meaningful=True,
                        )
                if failure is None and not worker_cancelled and not context.cancelled:
                    submit_available()
        finally:
            stop_workers.set()
            executor.shutdown(wait=True, cancel_futures=False)
            with staged_guard:
                remaining_banks = tuple(staged_banks.values())
                staged_banks.clear()
            for staged_value in remaining_banks:
                if not isinstance(staged_value, BaseException):
                    staged_value.close()
            with embedded_copy_guard:
                remaining_embedded = tuple(embedded_copies.values())
                embedded_copies.clear()
            with embedded_stage_guard:
                remaining_stages = tuple(embedded_stages.values())
                embedded_stages.clear()
            for stage_value in remaining_stages:
                if not isinstance(stage_value, BaseException):
                    stage_value.close()
            for copied in remaining_embedded:
                if not isinstance(copied, BaseException):
                    copied.close()
            with container_proofs_guard:
                remaining_proofs = tuple(container_proofs.values())
                container_proofs.clear()
            for proof in remaining_proofs:
                if isinstance(proof, _ContainerProof) and proof.release is not None:
                    proof.release()
        if context.cancelled:
            raise ScanCancelled("Speech analysis cancelled")
        if failure is not None:
            raise failure
        if worker_cancelled:
            raise ScanCancelled("Speech analysis cancelled")
        for indexed_outcome in outcomes:
            if indexed_outcome is None:
                raise RuntimeError("Speech worker omitted an occurrence outcome")
            segment_id, assessment, analysis, fingerprint = indexed_outcome
            assessments[segment_id] = assessment
            if analysis is not None:
                analyses[segment_id] = analysis
            if fingerprint is not None:
                verified.update(fingerprint)
        reason = validate_speech_plan(submitted, check_original, models_available)
        if reason is not None:
            raise ValueError(reason)
        return SpeechScanResult(
            scan.content_id,
            scan.source_id,
            pipeline.signature,
            analyses,
            assessments,
            verified,
        )

    return queue.submit(job_plan, run)
