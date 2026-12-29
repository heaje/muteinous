import pytest

from muteinous.core.scan import ScanFailureKind
from muteinous.infrastructure.sources.paths import ScanCancelled
from muteinous.models.source import SourceAssetId
from muteinous.plugins.video_games.formats.audio.base import SoundReference
from muteinous.plugins.video_games.scanning.references import resolve_references


def test_reference_requires_exact_location_and_all_same_named_candidates() -> None:
    pointer = SourceAssetId("pointer.upk")
    target = SourceAssetId("Owner.upk")
    variant = SourceAssetId("OWNER_en.upk")
    references = {
        pointer: (SoundReference("owner", "Path", 10, 20),),
    }
    locations = {target: (("path", (10, 20)),), variant: (("Path", (10, 20)),)}
    assert resolve_references((pointer, target, variant), locations, references) == {}
    duplicate = SourceAssetId("other/Owner.upk")
    assert (
        resolve_references(
            (pointer, target, duplicate),
            {target: locations[target]},
            references,
        )[SourceAssetId("pointer.upk::")].kind
        == ScanFailureKind.UNSUPPORTED
    )
    assert resolve_references(
        (pointer, target),
        {target: (("Path", (11, 20)),)},
        references,
    )[SourceAssetId("pointer.upk::")].detail.startswith("1 sounds")


def test_reference_resolution_honors_cancellation() -> None:
    asset = SourceAssetId("pointer.upk")
    with pytest.raises(ScanCancelled):
        resolve_references(
            (asset,),
            {},
            {asset: (SoundReference("owner", "Path", 10, 20),)},
            cancelled=lambda: True,
        )
