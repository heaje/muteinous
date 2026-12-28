"""Version-one canonical payloads for filtering result bundles."""

from __future__ import annotations

from typing import Any

from muteinous.core.filtering.judgment import (
    ModelDecision,
    Outcome,
    Unconditional,
    Unresolved,
)
from muteinous.core.filtering.results import (
    FilteringResult,
    FilteringSignature,
    SavedOccurrence,
)
from muteinous.models.source import SourceAssetId, SourceFingerprint

from ._filesystem import StorageError, canonical_json, digest, is_digest, read_json
from .scan_payloads import _text


def filtering_value(result: FilteringResult) -> dict[str, object]:
    occurrences = []
    for item in result.occurrences:
        outcome: dict[str, object]
        if isinstance(item.outcome, Unconditional):
            outcome = {"kind": "unconditional"}
        elif isinstance(item.outcome, ModelDecision):
            outcome = {
                "kind": "decision",
                "censor": item.outcome.censor,
                "confidence": float(item.outcome.confidence),
                "low_confidence": item.outcome.low_confidence,
            }
        else:
            outcome = {"kind": "unresolved", "detail": item.outcome.detail}
        occurrences.append(
            {
                "segment_id": item.segment_id,
                "modality": item.modality,
                "entry_id": item.entry_id,
                "variant_id": item.variant_id,
                "target_start": item.target_start,
                "target_end": item.target_end,
                "input_sha256": item.input_sha256,
                "outcome": outcome,
            }
        )
    return {
        "schema": 1,
        "content_id": result.content_id,
        "signature": {
            "canonical_json": result.signature.canonical_json,
            "sha256": result.signature.sha256,
        },
        "sources": {
            segment: {
                str(asset): str(fingerprint) for asset, fingerprint in values.items()
            }
            for segment, values in result.sources.items()
        },
        "occurrences": occurrences,
    }


def decode_filtering(raw: bytes) -> FilteringResult:
    try:
        value = read_json(raw)
        if type(value["schema"]) is not int or value["schema"] != 1:
            raise ValueError("Invalid filtering schema")
        signature = FilteringSignature(**value["signature"])
        if digest(signature.canonical_json.encode("utf-8")) != signature.sha256:
            raise ValueError("Invalid filtering signature")
        sources = {
            _text(segment): {
                SourceAssetId(_text(asset)): SourceFingerprint(_text(fp))
                for asset, fp in fingerprints.items()
            }
            for segment, fingerprints in value["sources"].items()
        }
        for fingerprints in sources.values():
            if not fingerprints:
                raise ValueError("Invalid source evidence")
        occurrences = []
        for item in value["occurrences"]:
            outcome_value: dict[str, Any] = item["outcome"]
            kind = outcome_value["kind"]
            if kind == "unconditional":
                outcome: Outcome = Unconditional()
            elif kind == "decision":
                censor, low, confidence = (
                    outcome_value["censor"],
                    outcome_value["low_confidence"],
                    outcome_value["confidence"],
                )
                if (
                    type(censor) is not bool
                    or type(low) is not bool
                    or type(confidence) is not float
                    or not 0 <= confidence <= 1
                ):
                    raise ValueError("Invalid decision")
                outcome = ModelDecision(censor, float(confidence), low)
            elif kind == "unresolved":
                if not isinstance(outcome_value["detail"], str):
                    raise ValueError("Invalid unresolved detail")
                outcome = Unresolved(outcome_value["detail"])
            else:
                raise ValueError("Invalid outcome")
            start, end = item["target_start"], item["target_end"]
            if (
                type(start) is not int
                or type(end) is not int
                or start < 0
                or end < start
            ):
                raise ValueError("Invalid target offsets")
            input_hash = item["input_sha256"]
            if (input_hash is not None and not is_digest(input_hash)) or (
                isinstance(outcome, Unconditional) != (input_hash is None)
            ):
                raise ValueError("Invalid input identity")
            segment = _text(item["segment_id"])
            if segment not in sources:
                raise ValueError("Missing occurrence source evidence")
            occurrences.append(
                SavedOccurrence(
                    segment,
                    _text(item["modality"]),
                    _text(item["entry_id"]),
                    _text(item["variant_id"]),
                    start,
                    end,
                    input_hash,
                    outcome,
                )
            )
        result = FilteringResult(
            _text(value["content_id"]), signature, sources, tuple(occurrences)
        )
        if canonical_json(filtering_value(result)) != raw:
            raise ValueError("Noncanonical filtering payload")
        return result
    except (AttributeError, KeyError, TypeError, ValueError, OverflowError) as exc:
        raise StorageError("Invalid persisted filtering result") from exc
