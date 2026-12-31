from __future__ import annotations

from pathlib import Path

import pytest

from muteinous.core.filtering.reevaluation import EditBasis
from muteinous.core.filtering.settings import AudioSettings
from muteinous.infrastructure.installation.errors import InstallationError
from muteinous.infrastructure.installation.plan import (
    AddFile,
    InstallPlan,
    ReplaceFile,
    validate_plan,
)
from muteinous.infrastructure.installation.scope import InstallScope
from muteinous.infrastructure.installation.survey import GameStamp
from muteinous.models.source import SourceAssetId, SourceFingerprint

pytestmark = pytest.mark.portable

FP = SourceFingerprint("blake3:" + "a" * 64)
SHA = "b" * 64
SCOPE = InstallScope((), 0, 0, 0, (), 0, 0, 0)


def basis(*, edits: str | None = SHA) -> EditBasis:
    return EditBasis(
        "content",
        SHA,
        SHA,
        SHA,
        edits,
        {SourceAssetId("asset"): FP},
    )


def test_plan_accepts_valid_add_and_replace(tmp_path: Path) -> None:
    staged = tmp_path / "staged"
    plan = InstallPlan(
        basis(),
        AudioSettings(),
        (
            AddFile("mods/new.bin", staged, FP),
            ReplaceFile(
                "audio/original.bin",
                staged,
                SourceFingerprint("blake3:" + "c" * 64),
                FP,
            ),
        ),
        experimental=False,
        scanned=GameStamp(()),
        scope=SCOPE,
    )

    validate_plan(plan)


def test_plan_refuses_incomplete_basis_and_unapproved_experiment(
    tmp_path: Path,
) -> None:
    staged = tmp_path / "staged"
    operation = AddFile("mods/new.bin", staged, FP)
    incomplete = InstallPlan(
        basis(edits=None), AudioSettings(), (operation,), False, GameStamp(()), SCOPE
    )
    with pytest.raises(InstallationError):
        validate_plan(incomplete)

    experimental = InstallPlan(
        basis(), AudioSettings(), (operation,), True, GameStamp(()), SCOPE
    )
    validate_plan(experimental)


def test_plan_refuses_replacement_identical_to_original(tmp_path: Path) -> None:
    staged = tmp_path / "staged"
    plan = InstallPlan(
        basis(),
        AudioSettings(),
        (ReplaceFile("audio/file.bin", staged, FP, FP),),
        experimental=False,
        scanned=GameStamp(()),
        scope=SCOPE,
    )
    with pytest.raises(InstallationError):
        validate_plan(plan)
