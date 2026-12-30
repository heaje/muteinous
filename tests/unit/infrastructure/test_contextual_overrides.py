import json
from dataclasses import asdict, replace
from pathlib import Path

import pytest

from muteinous.core.filtering.judgment import native_text_segment
from muteinous.core.filtering.overrides import (
    ContextualOverride,
    OverrideProvenance,
    apply_overrides,
    contextual_override,
)
from muteinous.core.filtering.results import evaluate_filtering
from muteinous.infrastructure.persistence import contextual_overrides as override_store
from muteinous.infrastructure.persistence.contextual_overrides import (
    OVERRIDES_FILENAME,
    ContextualOverrideError,
    load_overrides,
    reset_override,
    set_override,
    update_overrides,
)
from muteinous.models.segment import SegmentKey
from muteinous.models.source import SourceAssetId, SourceFingerprint
from tests.support.context_judge import FakeJudge, FakeJudgeProvider
from tests.unit.core.filtering.test_judgment import setup_matcher


def test_round_trip_and_reset_inactive_record_through_store(tmp_path: Path) -> None:
    matcher = setup_matcher()
    evaluation = evaluate_filtering(
        FakeJudgeProvider(FakeJudge(0.9)),
        matcher.config,
        "content",
        (native_text_segment(matcher, SegmentKey("content", "line"), "blorf"),),
        {"line": {SourceAssetId("asset"): SourceFingerprint("source")}},
    )
    override = contextual_override(
        evaluation.result, evaluation.result.occurrences[0], censor=False
    )
    inactive = replace(
        override,
        binding=replace(override.binding, input_sha256="0" * 64),
    )
    assert set_override(tmp_path, inactive) == (inactive,)
    assert load_overrides(tmp_path) == (inactive,)
    assert load_overrides(tmp_path)[0].judge == evaluation.classification.judge
    assert reset_override(tmp_path, inactive.binding) == ()
    assert load_overrides(tmp_path) == ()


def test_batch_update_uses_one_atomic_write_and_preserves_file_on_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    original = _record()
    replacement = replace(original, censor=True)
    second = replace(
        original,
        binding=replace(original.binding, segment_id="another-segment"),
    )
    set_override(tmp_path, original)
    path = tmp_path / OVERRIDES_FILENAME
    before = path.read_bytes()
    calls = 0

    def fail_write(_root: Path, _records: tuple[ContextualOverride, ...]) -> None:
        nonlocal calls
        calls += 1
        raise ContextualOverrideError("synthetic atomic write failure")

    monkeypatch.setattr(override_store, "_write", fail_write)
    with pytest.raises(ContextualOverrideError, match="synthetic atomic write failure"):
        update_overrides(tmp_path, add=(replacement, second))

    assert calls == 1
    assert path.read_bytes() == before


def _record() -> ContextualOverride:
    matcher = setup_matcher()
    evaluation = evaluate_filtering(
        FakeJudgeProvider(FakeJudge(0.9)),
        matcher.config,
        "content",
        (native_text_segment(matcher, SegmentKey("content", "line"), "blorf"),),
        {"line": {SourceAssetId("asset"): SourceFingerprint("source")}},
    )
    return contextual_override(
        evaluation.result, evaluation.result.occurrences[0], censor=False
    )


@pytest.mark.parametrize("kind", ["schema", "garbage", "confidence", "judge"])
def test_invalid_store_is_refused_without_rewrite_by_setter(
    tmp_path: Path, kind: str
) -> None:
    path = tmp_path / OVERRIDES_FILENAME
    record = _record()
    if kind == "schema":
        text = json.dumps({"schema_version": 9, "overrides": []})
    elif kind == "garbage":
        text = "{not-json"
    else:
        assert record.judge is not None
        judge: dict[str, object] | None = (
            asdict(record.judge) if kind == "judge" else None
        )
        value: dict[str, object] = {
            "schema_version": 2 if kind == "judge" else 1,
            "overrides": [
                {
                    "binding": {
                        "content_id": record.binding.content_id,
                        "segment_id": record.binding.segment_id,
                        "input_sha256": record.binding.input_sha256,
                        "sources": [
                            [str(a), str(f)] for a, f in record.binding.sources
                        ],
                    },
                    "censor": record.censor,
                    "original": {
                        "censor": True,
                        "confidence": 0.9 if kind == "judge" else 1.1,
                        "low_confidence": False,
                    },
                    **({"judge": judge} if kind == "judge" else {}),
                    "modality": record.modality,
                    "entry_id": record.entry_id,
                    "variant_id": record.variant_id,
                    "target_start": record.target_start,
                    "target_end": record.target_end,
                }
            ],
        }
        if kind == "judge":
            path.write_text(json.dumps(value), encoding="utf-8")
            assert load_overrides(tmp_path)
            records = value["overrides"]
            assert isinstance(records, list)
            first = records[0]
            assert isinstance(first, dict)
            invalid_judge = first["judge"]
            assert isinstance(invalid_judge, dict)
            invalid_judge["decision_threshold"] = "0.5"
        text = json.dumps(value)
    path.write_text(text, encoding="utf-8")
    before = path.read_bytes()
    with pytest.raises(ContextualOverrideError):
        load_overrides(tmp_path)
    with pytest.raises(ContextualOverrideError):
        set_override(tmp_path, record)
    assert path.read_bytes() == before


def test_schema_one_is_kept_unknown_until_next_write(tmp_path: Path) -> None:
    matcher = setup_matcher()
    source = {"line": {SourceAssetId("asset"): SourceFingerprint("source")}}
    segment = native_text_segment(matcher, SegmentKey("content", "line"), "blorf")
    evaluation = evaluate_filtering(
        FakeJudgeProvider(FakeJudge(0.9)), matcher.config, "content", (segment,), source
    )
    original = contextual_override(
        evaluation.result, evaluation.result.occurrences[0], censor=False
    )
    old = {
        "binding": {
            "content_id": original.binding.content_id,
            "segment_id": original.binding.segment_id,
            "input_sha256": original.binding.input_sha256,
            "sources": [[str(a), str(f)] for a, f in original.binding.sources],
        },
        "censor": original.censor,
        "original": {
            "censor": original.original.censor,
            "confidence": original.original.confidence,
            "low_confidence": original.original.low_confidence,
        },
        "modality": original.modality,
        "entry_id": original.entry_id,
        "variant_id": original.variant_id,
        "target_start": original.target_start,
        "target_end": original.target_end,
    }
    path = tmp_path / OVERRIDES_FILENAME
    old_bytes = json.dumps({"schema_version": 1, "overrides": [old]}).encode()
    path.write_bytes(old_bytes)
    loaded = load_overrides(tmp_path)
    assert path.read_bytes() == old_bytes
    assert loaded[0].judge is None
    assert loaded[0].censor == original.censor
    assert loaded[0].original == original.original
    applied = apply_overrides(evaluation, loaded)
    assert applied.occurrences[0].override == loaded[0]
    assert applied.occurrences[0].provenance is OverrideProvenance.UNKNOWN
    assert not applied.inactive

    other = replace(original, binding=replace(original.binding, segment_id="other"))
    set_override(tmp_path, other)
    stored = json.loads(path.read_text(encoding="utf-8"))
    assert stored["schema_version"] == 2
    assert stored["overrides"][0]["judge"] is None
    records = load_overrides(tmp_path)
    assert len(records) == 2
    assert records[0].judge is None
    assert records[0].original == original.original
    assert records[1].judge == original.judge
