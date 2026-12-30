"""Persisted domain evidence must survive a round trip without losing validity."""

import hashlib
from dataclasses import replace

import pytest

from muteinous.core.audio.pcm import PCMFormat
from muteinous.core.filtering.language import LanguagePortion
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


def test_reader_revision_round_trips_and_legacy_value_is_omitted() -> None:
    scan = replace(_scan(), reader_revision=3)
    value = scan_value(scan)
    assert value["reader_revision"] == 3
    assert decode_scan(canonical_json(value)) == scan
    assert "reader_revision" not in scan_value(_scan())


@pytest.mark.parametrize("invalid", [None, True, 1.0, "1"])
def test_reader_revision_rejects_non_integer_persisted_values(invalid: object) -> None:
    value = scan_value(_scan())
    value["reader_revision"] = invalid
    with pytest.raises(StorageError):
        decode_scan(canonical_json(value))


def test_resource_names_round_trip_as_optional_display_metadata() -> None:
    named = replace(_scan(), resource_names={"clip": "VOICE"})
    raw = canonical_json(scan_value(named))
    assert decode_scan(raw) == named
    assert b'"resource_names"' in raw
    assert b'"resource_names"' not in canonical_json(scan_value(_scan()))


def test_scan_payload_rejects_incomplete_occurrence() -> None:
    value = scan_value(_scan())
    value["dependencies"] = {}
    with pytest.raises(StorageError):
        decode_scan(canonical_json(value))


def test_language_evidence_persists_deterministically() -> None:
    scan = replace(
        _scan(),
        asset_language_hints={SourceAssetId("asset"): "ja"},
        segment_language_hints={"clip": "en"},
        language_portions={
            "clip": (
                LanguagePortion("en", audio=(0.0, 0.5)),
                LanguagePortion("ja", text=(2, 4)),
            )
        },
    )
    raw = canonical_json(scan_value(scan))
    assert decode_scan(raw) == scan
    assert canonical_json(scan_value(decode_scan(raw))) == raw


def test_unused_chunks_round_trip_and_empty_mapping_is_written() -> None:
    chunk = SourceAssetId("chunk.vpk")
    recorded = replace(
        _scan(),
        unused_chunks={
            SourceAssetId("directory.vpk"): {chunk: SourceFingerprint("blake3:chunk")}
        },
    )
    raw = canonical_json(scan_value(recorded))
    assert decode_scan(raw) == recorded

    empty = replace(_scan(), unused_chunks={})
    assert decode_scan(canonical_json(scan_value(empty))) == empty


# Bytes written by the payload code before language evidence was added (679ccf1).
_EARLIER_SCAN = (
    b'{"audio":{"clip":{"loop":null,"native_encoding":"pcm","pcm":{"channel_mask":0,'
    b'"channels":1,"frames":8000,"rate":8000,"representation":"s16"}}},'
    b'"content_id":"content","dependencies":{"clip":["asset"]},'
    b'"enumeration_failures":{},"failures":{},'
    b'"fingerprints":{"asset":"blake3:example"},"schema":1,"segments":["clip"],'
    b'"source_id":"original"}'
)
_EARLIER_SPEECH = (
    b'{"analyses":{"clip":{"segment_key":{"content_id":"content",'
    b'"segment_id":"clip"},"transcript":"one","words":[{"alignment_score":null,'
    b'"end":0.5,"start":0.0,"text":"one"}]}},"assessments":{"clip":{'
    b'"bounded_output":false,"detail":null,"kind":"speech-recognized"}},'
    b'"content_id":"content","fingerprints":{"asset":"blake3:example"},"scan":'
    + _EARLIER_SCAN
    + b',"schema":1,"signature":{"canonical_json":"{}","sha256":'
    b'"44136fa355b3678a1146ad16f7e8649e94fb4fc21fe77e8310c060f61caaff8a"},'
    b'"source_id":"original"}'
)


def test_earlier_saved_scan_and_speech_remain_readable() -> None:
    assert decode_scan(_EARLIER_SCAN) == _scan()
    scan, speech = decode_speech(_EARLIER_SPEECH)
    assert scan == _scan()
    assert speech.analyses["clip"].transcript == "one"
    # No language was recorded, which is not a verified-English claim.
    assert speech.assessments["clip"].language is None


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
