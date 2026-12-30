"""Single-writer durable store for source-bound contextual override records."""

from __future__ import annotations

import json
import math
import re
from dataclasses import asdict
from pathlib import Path

from muteinous.core.filtering.judgment import JudgeIdentity, ModelDecision
from muteinous.core.filtering.overrides import ContextualOverride, OccurrenceBinding
from muteinous.infrastructure.persistence.atomic_write import write_text_atomically
from muteinous.models.source import SourceAssetId, SourceFingerprint

OVERRIDES_FILENAME = "contextual-overrides.json"
_SCHEMA_VERSION = 2
_PRE_JUDGE_SCHEMA_VERSION = 1
_DIGEST = re.compile(r"[0-9a-f]{64}\Z")


class ContextualOverrideError(ValueError):
    """Persisted contextual overrides could not be safely read or written."""


def _obj(value: object, keys: set[str]) -> dict[str, object]:
    if not isinstance(value, dict) or set(value) != keys:
        raise ContextualOverrideError("Invalid contextual override structure.")
    return value


def _string(value: object) -> str:
    if not isinstance(value, str) or not value:
        raise ContextualOverrideError("Invalid contextual override identifier.")
    return value


def _boolean(value: object) -> bool:
    if not isinstance(value, bool):
        raise ContextualOverrideError("Invalid contextual override boolean.")
    return value


def _finite_number(value: object) -> float:
    if (
        isinstance(value, bool)
        or not isinstance(value, (int, float))
        or not math.isfinite(value)
    ):
        raise ContextualOverrideError("Invalid judge identity.")
    return float(value)


def _decode_judge(value: object) -> JudgeIdentity | None:
    if value is None:
        return None
    raw = _obj(
        value,
        {
            "model_id",
            "model_revision",
            "prompt_id",
            "prompt_version",
            "answer_rule",
            "decision_threshold",
            "low_confidence_below",
        },
    )
    return JudgeIdentity(
        _string(raw["model_id"]),
        _string(raw["model_revision"]),
        _string(raw["prompt_id"]),
        _string(raw["prompt_version"]),
        _string(raw["answer_rule"]),
        _finite_number(raw["decision_threshold"]),
        _finite_number(raw["low_confidence_below"]),
    )


def _decode(value: object, version: int) -> ContextualOverride:
    keys = {
        "binding",
        "censor",
        "original",
        "modality",
        "entry_id",
        "variant_id",
        "target_start",
        "target_end",
    }
    if version == _SCHEMA_VERSION:
        keys.add("judge")
    raw = _obj(
        value,
        keys,
    )
    binding_raw = _obj(
        raw["binding"], {"content_id", "segment_id", "input_sha256", "sources"}
    )
    digest = _string(binding_raw["input_sha256"])
    if _DIGEST.fullmatch(digest) is None:
        raise ContextualOverrideError("Invalid judge-input digest.")
    sources_raw = binding_raw["sources"]
    if not isinstance(sources_raw, list) or not sources_raw:
        raise ContextualOverrideError("Invalid source fingerprints.")
    sources: list[tuple[SourceAssetId, SourceFingerprint]] = []
    for pair in sources_raw:
        if not isinstance(pair, list) or len(pair) != 2:
            raise ContextualOverrideError("Invalid source fingerprint.")
        asset, fingerprint = _string(pair[0]), _string(pair[1])
        sources.append((SourceAssetId(asset), SourceFingerprint(fingerprint)))
    if len({asset for asset, _ in sources}) != len(sources):
        raise ContextualOverrideError("Duplicate source asset.")
    if sources != sorted(sources, key=lambda item: str(item[0])):
        raise ContextualOverrideError("Unsorted source fingerprints.")
    original_raw = _obj(raw["original"], {"censor", "confidence", "low_confidence"})
    confidence = original_raw["confidence"]
    if (
        isinstance(confidence, bool)
        or not isinstance(confidence, (int, float))
        or not math.isfinite(confidence)
        or not 0 <= confidence <= 1
    ):
        raise ContextualOverrideError("Invalid original confidence.")
    start, end = raw["target_start"], raw["target_end"]
    if (
        isinstance(start, bool)
        or not isinstance(start, int)
        or isinstance(end, bool)
        or not isinstance(end, int)
        or start < 0
        or end < start
    ):
        raise ContextualOverrideError("Invalid target offsets.")
    judge = _decode_judge(raw["judge"]) if version == _SCHEMA_VERSION else None
    return ContextualOverride(
        OccurrenceBinding(
            _string(binding_raw["content_id"]),
            _string(binding_raw["segment_id"]),
            digest,
            tuple(sources),
        ),
        _boolean(raw["censor"]),
        ModelDecision(
            _boolean(original_raw["censor"]),
            float(confidence),
            _boolean(original_raw["low_confidence"]),
        ),
        judge,
        _string(raw["modality"]),
        _string(raw["entry_id"]),
        _string(raw["variant_id"]),
        start,
        end,
    )


def _record(value: ContextualOverride) -> dict[str, object]:
    return {
        "binding": {
            "content_id": value.binding.content_id,
            "segment_id": value.binding.segment_id,
            "input_sha256": value.binding.input_sha256,
            "sources": [
                [str(asset), str(fingerprint)]
                for asset, fingerprint in value.binding.sources
            ],
        },
        "censor": value.censor,
        "original": {
            "censor": value.original.censor,
            "confidence": value.original.confidence,
            "low_confidence": value.original.low_confidence,
        },
        "judge": None if value.judge is None else asdict(value.judge),
        "modality": value.modality,
        "entry_id": value.entry_id,
        "variant_id": value.variant_id,
        "target_start": value.target_start,
        "target_end": value.target_end,
    }


def _load(path: Path) -> tuple[ContextualOverride, ...]:
    try:
        raw: object = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError) as exc:
        raise ContextualOverrideError("Cannot read contextual overrides.") from exc
    try:
        top = _obj(raw, {"schema_version", "overrides"})
        version = top["schema_version"]
        if (
            isinstance(version, bool)
            or not isinstance(version, int)
            or version not in (_PRE_JUDGE_SCHEMA_VERSION, _SCHEMA_VERSION)
        ):
            raise ContextualOverrideError("Unknown contextual override schema version.")
        items = top["overrides"]
        if not isinstance(items, list):
            raise ContextualOverrideError("Invalid contextual override list.")
        records = tuple(_decode(item, version) for item in items)
        bindings = [item.binding for item in records]
        if len(set(bindings)) != len(bindings):
            raise ContextualOverrideError("Duplicate contextual override binding.")
        return records
    except ContextualOverrideError:
        raise
    except (KeyError, TypeError, ValueError, OverflowError) as exc:
        raise ContextualOverrideError("Invalid contextual overrides.") from exc


def load_overrides(root: Path) -> tuple[ContextualOverride, ...]:
    path = Path(root) / OVERRIDES_FILENAME
    try:
        path.stat()
    except FileNotFoundError:
        return ()
    except OSError as exc:
        raise ContextualOverrideError("Cannot read contextual overrides.") from exc
    return _load(path)


def _write(root: Path, records: tuple[ContextualOverride, ...]) -> None:
    path = Path(root) / OVERRIDES_FILENAME
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        text = json.dumps(
            {
                "schema_version": _SCHEMA_VERSION,
                "overrides": [_record(item) for item in records],
            },
            sort_keys=True,
            allow_nan=False,
        )
    except (OSError, TypeError, ValueError) as exc:
        raise ContextualOverrideError("Cannot serialize contextual overrides.") from exc
    write_text_atomically(
        path,
        text,
        write_error=lambda _exc: ContextualOverrideError(
            "Cannot write contextual overrides."
        ),
    )


def set_override(
    root: Path, override: ContextualOverride
) -> tuple[ContextualOverride, ...]:
    """Replace or add a record; callers must serialize writers."""
    current = load_overrides(root)
    updated = tuple(item for item in current if item.binding != override.binding) + (
        override,
    )
    _write(root, updated)
    return updated


def reset_override(
    root: Path, binding: OccurrenceBinding
) -> tuple[ContextualOverride, ...]:
    """Remove even an inactive record; callers must serialize writers."""
    return update_overrides(root, remove=(binding,))


def update_overrides(
    root: Path,
    *,
    add: tuple[ContextualOverride, ...] = (),
    remove: tuple[OccurrenceBinding, ...] = (),
) -> tuple[ContextualOverride, ...]:
    """Apply additions and removals with one load and at most one atomic write."""
    current = load_overrides(root)
    removals = set(remove)
    updated = tuple(item for item in current if item.binding not in removals)
    for override in add:
        updated = tuple(
            item for item in updated if item.binding != override.binding
        ) + (override,)
    if updated != current:
        _write(root, updated)
    return updated
