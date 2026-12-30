"""Version-one compact scan and speech payloads, independent of native formats."""

from __future__ import annotations

import json
from dataclasses import asdict
from typing import Any

from muteinous.core.audio.pcm import PCMFormat
from muteinous.core.filtering.language import LanguagePortion, LanguageVerdict
from muteinous.core.scan import AudioMetadata, ScanFailure, ScanFailureKind, ScanResult
from muteinous.core.speech.analysis import SpeechAssessment, SpeechAssessmentKind
from muteinous.core.speech.results import SpeechScanResult
from muteinous.core.speech.signature import AnalysisSignature
from muteinous.models.segment import Segment, SegmentKey
from muteinous.models.source import SourceAssetId, SourceFingerprint
from muteinous.models.speech import SpeechAnalysisResult, WordTiming

from ._filesystem import StorageError, canonical_json, digest, read_json


def _text(value: object) -> str:
    if not isinstance(value, str) or not value:
        raise ValueError("Expected nonempty text")
    return value


def _fingerprints(value: dict[str, Any]) -> dict[SourceAssetId, SourceFingerprint]:
    return {
        SourceAssetId(_text(key)): SourceFingerprint(_text(item))
        for key, item in value.items()
    }


def _failures(value: dict[str, Any]) -> dict[str, ScanFailure]:
    failures: dict[str, ScanFailure] = {}
    for key, item in value.items():
        detail = item["detail"]
        if not isinstance(detail, str):
            raise ValueError("Invalid scan failure detail")
        failures[_text(key)] = ScanFailure(ScanFailureKind(item["kind"]), detail)
    return failures


def _tag(value: object) -> str:
    if not isinstance(value, str):
        raise ValueError("Invalid language hint")
    return value


def _span(value: Any) -> tuple[Any, Any] | None:
    if value is None:
        return None
    start, end = value
    return start, end


def _portion(value: dict[str, Any]) -> LanguagePortion:
    return LanguagePortion(
        _tag(value["tag"]), _span(value["audio"]), _span(value["text"])
    )


def _assessment_value(assessment: SpeechAssessment) -> dict[str, object]:
    value = asdict(assessment)
    # Omitted when unrecorded so earlier saved results stay canonical.
    if assessment.language is None:
        del value["language"]
    return value


def scan_value(scan: ScanResult) -> dict[str, object]:
    value: dict[str, object] = {
        "schema": 1,
        "content_id": scan.content_id,
        "source_id": scan.source_id,
        "segments": [segment.id for segment in scan.segments],
        "audio": {key: asdict(item) for key, item in scan.audio.items()},
        "dependencies": {
            key: sorted(assets) for key, assets in scan.dependencies.items()
        },
        "fingerprints": dict(scan.fingerprints),
        "failures": {key: asdict(item) for key, item in scan.failures.items()},
        "enumeration_failures": {
            key: asdict(item) for key, item in scan.enumeration_failures.items()
        },
    }
    # Absent when empty: earlier saved scans have none and must round-trip.
    if scan.asset_language_hints:
        value["asset_language_hints"] = dict(scan.asset_language_hints)
    if scan.segment_language_hints:
        value["segment_language_hints"] = dict(scan.segment_language_hints)
    if scan.language_portions:
        value["language_portions"] = {
            key: [asdict(portion) for portion in portions]
            for key, portions in scan.language_portions.items()
        }
    if scan.unused_chunks is not None:
        value["unused_chunks"] = {
            str(asset): {
                str(chunk): fingerprint for chunk, fingerprint in chunks.items()
            }
            for asset, chunks in scan.unused_chunks.items()
        }
    if scan.skipped:
        value["skipped"] = {
            str(asset): reason for asset, reason in scan.skipped.items()
        }
    if scan.empty_containers:
        value["empty_containers"] = {
            str(asset): fingerprint
            for asset, fingerprint in scan.empty_containers.items()
        }
    if scan.resource_names:
        value["resource_names"] = dict(scan.resource_names)
    if scan.reader_revision is not None:
        value["reader_revision"] = scan.reader_revision
    return value


def _decode_scan(value: dict[str, Any]) -> ScanResult:
    segments = tuple(Segment(_text(item)) for item in value["segments"])
    ids = {segment.id for segment in segments}
    audio: dict[str, AudioMetadata] = {}
    for key, item in value["audio"].items():
        pcm = PCMFormat(**item["pcm"])
        if any(
            type(number) is not int
            for number in (pcm.rate, pcm.channels, pcm.frames, pcm.channel_mask)
        ):
            raise ValueError("Invalid decoded PCM metadata")
        loop = None
        if item["loop"] is not None:
            start, end = item["loop"]
            if not (
                type(start) is int
                and type(end) is int
                and 0 <= start < end <= pcm.frames
            ):
                raise ValueError("Invalid decoded loop")
            loop = (start, end)
        audio[_text(key)] = AudioMetadata(_text(item["native_encoding"]), pcm, loop)
    dependencies = {
        _text(key): frozenset(SourceAssetId(_text(asset)) for asset in assets)
        for key, assets in value["dependencies"].items()
    }
    fingerprints = _fingerprints(value["fingerprints"])
    failures = {
        SourceAssetId(key): failure
        for key, failure in _failures(value["failures"]).items()
    }
    if len(ids) != len(segments) or ids != audio.keys() or ids != dependencies.keys():
        raise ValueError("Incomplete or duplicate occurrence metadata")
    if any(not assets for assets in dependencies.values()):
        raise ValueError("Occurrence has no verified dependencies")
    required = {asset for assets in dependencies.values() for asset in assets}
    if required != fingerprints.keys() or required.intersection(failures):
        raise ValueError("Inconsistent source evidence")
    asset_hints = {
        SourceAssetId(_text(key)): _tag(item)
        for key, item in value.get("asset_language_hints", {}).items()
    }
    segment_hints = {
        _text(key): _tag(item)
        for key, item in value.get("segment_language_hints", {}).items()
    }
    portions = {
        _text(key): tuple(_portion(item) for item in items)
        for key, items in value.get("language_portions", {}).items()
    }
    resource_names = {
        _text(key): _text(item) for key, item in value.get("resource_names", {}).items()
    }
    reader_revision = value.get("reader_revision")
    if "reader_revision" in value and type(reader_revision) is not int:
        raise ValueError("Invalid reader revision")
    if not resource_names.keys() <= ids:
        raise ValueError("Resource name refers to an unknown segment")
    unused_value = value.get("unused_chunks")
    unused_chunks = (
        None
        if unused_value is None
        else {
            SourceAssetId(_text(asset)): _fingerprints(chunks)
            for asset, chunks in unused_value.items()
        }
    )
    return ScanResult(
        _text(value["content_id"]),
        _text(value["source_id"]),
        segments,
        audio,
        dependencies,
        fingerprints,
        failures,
        _failures(value["enumeration_failures"]),
        asset_hints,
        segment_hints,
        portions,
        unused_chunks,
        {
            SourceAssetId(_text(key)): _text(reason)
            for key, reason in value.get("skipped", {}).items()
        },
        _fingerprints(value.get("empty_containers", {})),
        resource_names,
        reader_revision,
    )


def decode_scan(raw: bytes) -> ScanResult:
    """Validate schema and domain consistency before exposing a scan snapshot."""
    try:
        result = _decode_scan(read_json(raw))
        if canonical_json(scan_value(result)) != raw:
            raise ValueError("Invalid scan schema")
    except (AttributeError, KeyError, TypeError, ValueError, OverflowError) as exc:
        raise StorageError("Invalid persisted scan") from exc
    return result


def speech_value(scan: ScanResult, speech: SpeechScanResult) -> dict[str, object]:
    return {
        "schema": 1,
        "scan": scan_value(scan),
        "content_id": speech.content_id,
        "source_id": speech.source_id,
        "signature": asdict(speech.signature),
        "analyses": {key: asdict(item) for key, item in speech.analyses.items()},
        "assessments": {
            key: _assessment_value(item) for key, item in speech.assessments.items()
        },
        "fingerprints": dict(speech.source_fingerprints),
    }


def decode_speech(raw: bytes) -> tuple[ScanResult, SpeechScanResult]:
    """Restore speech with its own decoded-duration and source evidence."""
    try:
        value = read_json(raw)
        scan = decode_scan(canonical_json(value["scan"]))
        content_id = _text(value["content_id"])
        source_id = _text(value["source_id"])
        if (content_id, source_id) != (scan.content_id, scan.source_id):
            raise ValueError("Speech source context differs from scan")
        signature = AnalysisSignature(**value["signature"])
        signature_payload = json.loads(signature.canonical_json)
        if (
            not isinstance(signature_payload, dict)
            or json.dumps(
                signature_payload,
                sort_keys=True,
                separators=(",", ":"),
                allow_nan=False,
            )
            != signature.canonical_json
            or digest(signature.canonical_json.encode()) != signature.sha256
        ):
            raise ValueError("Invalid analysis signature")
        assessments: dict[str, SpeechAssessment] = {}
        for key, item in value["assessments"].items():
            detail = item["detail"]
            bounded = item["bounded_output"]
            if (detail is not None and not isinstance(detail, str)) or type(
                bounded
            ) is not bool:
                raise ValueError("Invalid speech assessment")
            language = LanguageVerdict(item["language"]) if "language" in item else None
            assessments[_text(key)] = SpeechAssessment(
                SpeechAssessmentKind(item["kind"]), detail, bounded, language
            )
        if assessments.keys() != scan.audio.keys():
            raise ValueError("Incomplete speech coverage")
        fingerprints = _fingerprints(value["fingerprints"])
        if any(
            scan.fingerprints.get(asset) != fingerprint
            for asset, fingerprint in fingerprints.items()
        ):
            raise ValueError("Speech fingerprint differs from scan")
        analyses: dict[str, SpeechAnalysisResult] = {}
        for key, item in value["analyses"].items():
            segment_key = SegmentKey(**item["segment_key"])
            transcript = item["transcript"]
            if segment_key != SegmentKey(content_id, key) or not isinstance(
                transcript, str
            ):
                raise ValueError("Invalid analysis occurrence")
            words = tuple(WordTiming(**word) for word in item["words"])
            analyses[key] = SpeechAnalysisResult(
                segment_key, transcript, words, scan.audio[key].duration
            )
        recognized = {
            SpeechAssessmentKind.SPEECH_RECOGNIZED,
            SpeechAssessmentKind.NO_SPEECH_RECOGNIZED,
        }
        verified_kinds = recognized | {
            SpeechAssessmentKind.SILENT,
            SpeechAssessmentKind.GATE_SKIPPED,
            SpeechAssessmentKind.SKIPPED_UNSUPPORTED,
        }
        if analyses.keys() != {
            key for key, item in assessments.items() if item.kind in recognized
        }:
            raise ValueError("Speech assessment and recognition disagree")
        for key, item in assessments.items():
            if item.kind in verified_kinds and not scan.dependencies[key].issubset(
                fingerprints
            ):
                raise ValueError("Missing verified speech dependency")
            if (
                item.kind == SpeechAssessmentKind.SPEECH_RECOGNIZED
                and not analyses[key].words
            ):
                raise ValueError("Recognized speech has no words")
            if item.kind == SpeechAssessmentKind.NO_SPEECH_RECOGNIZED and (
                analyses[key].words or analyses[key].transcript
            ):
                raise ValueError("Empty recognition contains speech")
        speech = SpeechScanResult(
            content_id, source_id, signature, analyses, assessments, fingerprints
        )
        if canonical_json(speech_value(scan, speech)) != raw:
            raise ValueError("Invalid speech schema")
    except (AttributeError, KeyError, TypeError, ValueError, OverflowError) as exc:
        raise StorageError("Invalid persisted speech") from exc
    return scan, speech
