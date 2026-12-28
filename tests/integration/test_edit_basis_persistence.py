from dataclasses import replace
from pathlib import Path

import pytest

from muteinous.core.filtering.effective import resolve
from muteinous.core.filtering.judgment import native_text_segment
from muteinous.core.filtering.language import assess_language
from muteinous.core.filtering.matching import Matcher
from muteinous.core.filtering.reevaluation import EditBasis, edit_basis
from muteinous.core.filtering.results import evaluate_filtering
from muteinous.core.filtering.settings import GlobalSettings, TextStyle
from muteinous.core.filtering.text_edits import plan_text_edits
from muteinous.core.scan import ScanResult
from muteinous.infrastructure.storage._filesystem import StorageError
from muteinous.infrastructure.storage.bundles import ResultStore
from muteinous.infrastructure.storage.scan_persistence import ScanPersistence
from muteinous.models.segment import Segment, SegmentKey
from muteinous.models.source import SourceAssetId, SourceFingerprint
from tests.support.context_judge import FakeJudge, FakeJudgeProvider
from tests.unit.core.filtering.test_matching import make_catalog

pytestmark = pytest.mark.portable


def test_edit_basis_publishes_and_reloads_without_changing_filtering(
    tmp_path: Path,
) -> None:
    def make() -> ScanPersistence:
        (tmp_path / "store").mkdir(exist_ok=True)
        return ScanPersistence(
            ResultStore(tmp_path / "store", atomic_rename_supported=True),
            "provider",
            "original",
            "content",
        )

    catalog = make_catalog({"entry": [("variant", "blorf", "whole", None, None)]})
    config = resolve(catalog.as_catalog(), GlobalSettings())
    matcher = Matcher(catalog, config)
    segment = native_text_segment(matcher, SegmentKey("content", "line"), "blorf")
    evaluated = evaluate_filtering(
        FakeJudgeProvider(FakeJudge(0.9)),
        config,
        "content",
        (segment,),
        {"line": {SourceAssetId("asset"): SourceFingerprint("synthetic:v1")}},
    )
    scan = ScanResult(
        "content", "original", (Segment("line"),), {}, {"line": frozenset()}, {}, {}, {}
    )
    assessment = assess_language(
        scan, segment_hints={"line": "en"}, source_texts={"line": "blorf"}
    )
    plan = plan_text_edits(
        SegmentKey("content", "line"),
        "blorf",
        evaluated.classification.occurrences,
        assessment.outcome("line"),
        enabled=True,
        style=TextStyle.ASTERISKS,
    )
    basis = edit_basis(
        config,
        assessment,
        {SourceAssetId("asset"): SourceFingerprint("synthetic:v1")},
        text=(plan,),
    )
    persistence = make()
    before = persistence.filtering_selection()
    expected = persistence.edit_basis_selection()
    persistence.publish_edit_basis(basis, expected=expected, is_current=lambda: True)
    assert persistence.filtering_selection() == before
    payloads = list((tmp_path / "store").rglob("result.json"))
    raw_payload = next(
        path.read_bytes() for path in payloads if b'"synthetic:v1"' in path.read_bytes()
    )
    assert b"blorf" not in raw_payload
    assert make().load_edit_basis() == basis

    disabled_basis = edit_basis(
        replace(config, audio_enabled=False),
        assessment,
        {SourceAssetId("asset"): SourceFingerprint("synthetic:v1")},
        text=(plan,),
    )
    disabled_selection = persistence.edit_basis_selection()
    persistence.publish_edit_basis(
        disabled_basis, expected=disabled_selection, is_current=lambda: True
    )
    assert make().load_edit_basis() == disabled_basis
    payloads = list((tmp_path / "store").rglob("result.json"))
    disabled_payload = next(
        path.read_bytes()
        for path in payloads
        if b'"audio_settings":null' in path.read_bytes()
    )
    assert b'"audio_settings":null' in disabled_payload

    selection = persistence.edit_basis_selection()
    with pytest.raises(StorageError):
        persistence.publish_edit_basis(
            EditBasis("content", "a" * 64, "b" * 64, "c" * 64, None, {}),
            expected=selection,
            is_current=lambda: True,
        )
    with pytest.raises(StorageError):
        persistence.publish_edit_basis(
            basis, expected=selection, is_current=lambda: False
        )
    assert persistence.edit_basis_selection() == selection
