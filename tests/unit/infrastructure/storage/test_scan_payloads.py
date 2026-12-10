"""Persisted domain evidence must survive a round trip without losing validity."""

import hashlib

import pytest

from muteinous.core.audio.pcm import PCMFormat
from muteinous.core.scan import AudioMetadata, ScanResult
from muteinous.core.speech.analysis import SpeechAssessment, SpeechAssessmentKind
from muteinous.core.speech.results import SpeechScanResult
from muteinous.core.speech.signature import AnalysisSignature
from muteinous.infrastructure.storage._filesystem import StorageError, canonical_json
from muteinous.infrastructure.storage.scan_payloads import (
    decode_scan,
    decode_speech,
    scan_value,
    speech_value,
)
from muteinous.models.segment import Segment, SegmentKey
from muteinous.models.source import SourceAssetId, SourceFingerprint
from muteinous.models.speech import SpeechAnalysisResult, WordTiming

pytestmark = pytest.mark.portable


def _scan() -> ScanResult:
    asset = SourceAssetId("asset")
    return ScanResult(
        "content",
        "original",
        (Segment("clip"),),
        {"clip": AudioMetadata("pcm", PCMFormat(8000, 1, "s16", 8000), None)},
        {"clip": frozenset({asset})},
        {asset: SourceFingerprint("blake3:example")},
        {},
        {},
    )


def test_scan_payload_retains_decoded_source_evidence() -> None:
    scan = _scan()
    assert decode_scan(canonical_json(scan_value(scan))) == scan


def test_scan_payload_rejects_incomplete_occurrence() -> None:
    value = scan_value(_scan())
    value["dependencies"] = {}
    with pytest.raises(StorageError):
        decode_scan(canonical_json(value))


def test_speech_payload_preserves_unaligned_words_and_duration() -> None:
    scan = _scan()
    signature = AnalysisSignature("{}", hashlib.sha256(b"{}").hexdigest())
    analysis = SpeechAnalysisResult(
        SegmentKey("content", "clip"),
        "one two",
        (WordTiming("one", 0.0, 0.5), WordTiming("two")),
        1.0,
    )
    speech = SpeechScanResult(
        "content",
        "original",
        signature,
        {"clip": analysis},
        {"clip": SpeechAssessment(SpeechAssessmentKind.SPEECH_RECOGNIZED)},
        scan.fingerprints,
    )
    assert decode_speech(canonical_json(speech_value(scan, speech))) == (scan, speech)

    invalid = SpeechAnalysisResult(
        analysis.segment_key, "one", (WordTiming("one", 0.0, 2.0),), 2.0
    )
    invalid_speech = SpeechScanResult(
        speech.content_id,
        speech.source_id,
        signature,
        {"clip": invalid},
        speech.assessments,
        speech.source_fingerprints,
    )
    with pytest.raises(StorageError):
        decode_speech(canonical_json(speech_value(scan, invalid_speech)))
