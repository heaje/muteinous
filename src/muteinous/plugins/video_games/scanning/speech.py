"""Scheduled speech analysis; bounded retries are intentionally absent.

No matching/filtering stage exists yet, so no required unaligned censorship edit
can trigger the bounded retry contract.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Sequence
from dataclasses import asdict
from pathlib import Path
from typing import Any, cast

from muteinous.core.audio.pcm import PCMFormat
from muteinous.core.audio.resample import prepare_analysis_audio
from muteinous.core.scan import ScanResult
from muteinous.core.speech.analysis import (
    SpeechAssessment,
    SpeechAssessmentKind,
    SpeechPipeline,
    analyze_clip,
)
from muteinous.core.speech.results import SpeechScanResult
from muteinous.core.speech.signature import AnalysisSignature
from muteinous.infrastructure.inference.pipeline import SpeechPlan
from muteinous.infrastructure.jobs.queue import (
    JobContext,
    JobPlan,
    JobQueue,
    Progress,
    WorkCount,
)
from muteinous.infrastructure.sources.fingerprints import (
    SourceHasher,
    UnstableSourceError,
    open_stable_source,
)
from muteinous.infrastructure.sources.paths import ScanCancelled, source_path
from muteinous.infrastructure.sources.scheduled import OriginalCheck
from muteinous.infrastructure.sources.validity import compare_source_evidence
from muteinous.infrastructure.storage.scan_persistence import ProvisionalNamespace
from muteinous.models.segment import SegmentKey
from muteinous.models.source import SourceAssetId, SourceFingerprint
from muteinous.plugins.video_games.formats.audio.base import AudioFormat
from muteinous.plugins.video_games.formats.audio.supported import AUDIO_FORMATS
from muteinous.plugins.video_games.formats.errors import (
    MalformedFormat,
    UnsupportedFormat,
)

SPEECH_BACKEND = "speech-analysis"


def _pcm_value(pcm: PCMFormat) -> dict[str, object]:
    return cast(dict[str, object], asdict(pcm))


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
            plan_data["engine"],
            plan_data["device_id"],
            tuple((item["model_id"], item["revision"]) for item in plan_data["models"]),
            plan_data["whisper_tool_sha256"],
            AnalysisSignature(
                signature_data["canonical_json"], signature_data["sha256"]
            ),
            tuple(plan_data["resources"]),
        )
        if tuple(plan.resources) != speech_plan.resources:
            return "Speech analysis resources do not match its plan"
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
    check_original: OriginalCheck,
    plan: SpeechPlan,
    pipeline_factory: Callable[[SpeechPlan], SpeechPipeline],
    formats: Sequence[AudioFormat] = AUDIO_FORMATS,
    models_available: Callable[[SpeechPlan], str | None] = lambda _plan: None,
    previous: tuple[ScanResult, SpeechScanResult] | None = None,
) -> str:
    if (scan.content_id, scan.source_id) != (
        namespace.content_id,
        namespace.source_id,
    ):
        raise ValueError("Scan belongs to a different original context")
    formats_by_id = {fmt.id: fmt for fmt in formats}
    root = root.absolute()
    occurrences: list[dict[str, object]] = []
    for segment in scan.segments:
        for asset in sorted(scan.dependencies[segment.id]):
            fmt_id = segment.id.split(":", 1)[0]
            metadata = scan.audio[segment.id]
            occurrences.append(
                {
                    "segment_id": segment.id,
                    "asset_id": str(asset),
                    "fingerprint": str(scan.fingerprints[asset]),
                    "format_id": fmt_id,
                    "pcm": _pcm_value(metadata.pcm),
                }
            )
    job_plan = JobPlan(
        namespace.provider,
        SPEECH_BACKEND,
        plan.resources,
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
        analyses = {}
        assessments: dict[str, SpeechAssessment] = {}
        verified: dict[SourceAssetId, SourceFingerprint] = {}
        total = len(occurrences)
        for index, occurrence in enumerate(occurrences):
            if context.cancelled:
                raise ScanCancelled("Speech analysis cancelled")
            segment_id = str(occurrence["segment_id"])
            context.report(
                Progress(
                    stage="Analyzing speech",
                    activity=segment_id,
                    overall_count=WorkCount(index, total, reliable=True),
                ),
                meaningful=True,
            )
            pcm_data = occurrence["pcm"]
            pcm = PCMFormat(**cast(dict[str, Any], pcm_data))
            duration = pcm.frames / pcm.rate
            if duration > pipeline.max_clip_seconds:
                assessments[segment_id] = SpeechAssessment(
                    SpeechAssessmentKind.NOT_ASSESSED,
                    "Decoded duration exceeds the qualified clip limit",
                )
                continue
            asset = SourceAssetId(str(occurrence["asset_id"]))
            expected = SourceFingerprint(str(occurrence["fingerprint"]))
            fmt = formats_by_id[str(occurrence["format_id"])]
            hasher = SourceHasher()
            try:
                path = source_path(root, Path(str(asset)))
                with open_stable_source(path) as (stream, size):
                    reader = fmt.open(
                        stream,
                        size,
                        observe=hasher.update,
                        cancelled=lambda: context.cancelled,
                    )
                    blocks = tuple(reader.blocks())
                    if hasher.bytes_read != size:
                        raise UnstableSourceError("Incomplete source fingerprint")
                try:
                    source_path(root, Path(str(asset)))
                except OSError:
                    assessments[segment_id] = SpeechAssessment(
                        SpeechAssessmentKind.STALE_SOURCE, "Source path changed"
                    )
                    continue
                verified_fingerprint = hasher.fingerprint()
                if verified_fingerprint != expected or reader.info != pcm:
                    assessments[segment_id] = SpeechAssessment(
                        SpeechAssessmentKind.STALE_SOURCE, "Source evidence changed"
                    )
                    continue
                verified[asset] = verified_fingerprint
                if old_speech is not None and segment_id in reusable:
                    assessments[segment_id] = reusable[segment_id]
                    if segment_id in old_speech.analyses:
                        analyses[segment_id] = old_speech.analyses[segment_id]
                    continue
                samples = prepare_analysis_audio(reader.info, blocks)
            except ValueError as error:
                assessments[segment_id] = SpeechAssessment(
                    SpeechAssessmentKind.FAILED, f"{type(error).__name__}: {error}"
                )
                continue
            except (
                UnsupportedFormat,
                MalformedFormat,
                UnstableSourceError,
                OSError,
            ) as error:
                assessments[segment_id] = SpeechAssessment(
                    SpeechAssessmentKind.FAILED, f"{type(error).__name__}: {error}"
                )
                continue
            assessment, result = analyze_clip(
                SegmentKey(scan.content_id, segment_id),
                samples,
                reader.info.frames / reader.info.rate,
                pipeline,
                lambda: context.cancelled,
            )
            assessments[segment_id] = assessment
            if result is not None:
                analyses[segment_id] = result
        if context.cancelled:
            raise ScanCancelled("Speech analysis cancelled")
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
