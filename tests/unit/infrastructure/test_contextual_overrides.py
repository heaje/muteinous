import json
from dataclasses import replace
from pathlib import Path

import pytest

from muteinous.core.filtering.judgment import native_text_segment
from muteinous.core.filtering.overrides import ContextualOverride, contextual_override
from muteinous.core.filtering.results import evaluate_filtering
from muteinous.infrastructure.persistence.contextual_overrides import (
    OVERRIDES_FILENAME,
    ContextualOverrideError,
    load_overrides,
    reset_override,
    set_override,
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
    assert reset_override(tmp_path, inactive.binding) == ()
    assert load_overrides(tmp_path) == ()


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


@pytest.mark.parametrize("kind", ["schema", "garbage", "confidence"])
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
        value = {
            "schema_version": 1,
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
                        "confidence": 1.1,
                        "low_confidence": False,
                    },
                    "modality": record.modality,
                    "entry_id": record.entry_id,
                    "variant_id": record.variant_id,
                    "target_start": record.target_start,
                    "target_end": record.target_end,
                }
            ],
        }
        text = json.dumps(value)
    path.write_text(text, encoding="utf-8")
    before = path.read_bytes()
    with pytest.raises(ContextualOverrideError):
        load_overrides(tmp_path)
    with pytest.raises(ContextualOverrideError):
        set_override(tmp_path, record)
    assert path.read_bytes() == before
