from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from typing import cast

import pytest

from muteinous.core.filtering.settings import (
    AudioOverrides,
    ContentSettings,
    CustomEntry,
    GlobalSettings,
)
from muteinous.infrastructure.installation import (
    Block,
    BlockKind,
    ConfirmationKind,
    GuardReport,
    InstallBlocked,
)
from muteinous.infrastructure.installation.manifest import load_manifest
from muteinous.infrastructure.installation.survey import GameSurvey
from muteinous.infrastructure.persistence.censorship_settings import (
    set_content_settings,
    set_global_settings,
)
from muteinous.workflow import service as workflow_service
from muteinous.workflow.prepare import PrepareRefusal, RefusalKind
from muteinous.workflow.selection import select_lines
from muteinous.workflow.service import Review
from tests.integration.installation.helpers import make_installer
from tests.integration.workflow import test_prepare as prepare_helpers

pytestmark = pytest.mark.portable


def test_select_lines_resolves_ids_paths_and_unknowns() -> None:
    review = cast(
        Review,
        SimpleNamespace(
            scan=SimpleNamespace(
                segments=(
                    SimpleNamespace(id="one"),
                    SimpleNamespace(id="two"),
                    SimpleNamespace(id="three"),
                ),
                dependencies={
                    "one": frozenset({"Audio/First.wav"}),
                    "two": frozenset({"audio/first.wav", "Audio/Second.wav"}),
                    "three": frozenset({"third.wav"}),
                },
            )
        ),
    )
    assert select_lines(review, leave_out=("two",)).exclude == frozenset({"two"})
    assert select_lines(review, leave_out=(r"AUDIO\FIRST.WAV",)).exclude == frozenset(
        {"one", "two"}
    )
    only = select_lines(review, only=("one", r"AUDIO\SECOND.WAV"))
    assert only.chosen == frozenset({"one", "two"})
    assert only.exclude == frozenset({"three"})
    combined = select_lines(
        review, only=("one", "three"), leave_out=("three", "missing.wav")
    )
    assert combined.exclude == frozenset({"two", "three"})
    assert combined.unknown == ("missing.wav",)
    assert select_lines(review, leave_out=("missing.wav",)).unknown == ("missing.wav",)


def test_unreadable_folder_without_stamp_refuses_scope_and_prepare(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    service, session, review = prepare_helpers._review(tmp_path, monkeypatch)
    monkeypatch.setattr(
        workflow_service,
        "survey_game",
        lambda _folder: GameSurvey((), (), ("blocked-folder",)),
    )
    unstamped = replace(review, stamp=None)
    try:
        scope = session.scope(unstamped)
        assert isinstance(scope, PrepareRefusal)
        assert scope.kind is RefusalKind.FOLDER_UNREADABLE
        assert scope.paths == ("blocked-folder",)
        prepared = session.prepare(unstamped)
        assert isinstance(prepared, PrepareRefusal)
        assert prepared.kind is RefusalKind.FOLDER_UNREADABLE
        assert prepared.paths == ("blocked-folder",)
    finally:
        service.close()


def test_folder_becoming_unreadable_after_scan_refuses_prepare(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    service, session, review = prepare_helpers._review(tmp_path, monkeypatch)
    monkeypatch.setattr(
        workflow_service,
        "stamp_game",
        lambda *_args: (_ for _ in ()).throw(
            InstallBlocked(
                GuardReport(
                    blocks=(
                        Block(
                            BlockKind.FOLDER_UNREADABLE,
                            "Unreadable folder",
                            ("blocked-folder",),
                        ),
                    )
                )
            )
        ),
    )
    try:
        refusal = session.prepare(review)
        assert isinstance(refusal, PrepareRefusal)
        assert refusal.kind is RefusalKind.FOLDER_UNREADABLE
        assert refusal.paths == ("blocked-folder",)
    finally:
        service.close()


def test_installed_outdated_recalculates_saved_censorship_and_scope(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(workflow_service, "supports_saved_results", lambda _root: True)
    service, session, review = prepare_helpers._review(
        tmp_path, monkeypatch, extra=("other.wav",), program=True
    )
    assert review.stamp is not None and review.speech is not None
    assert session.persistence is not None
    excluded = review.scan.segments[-1].id
    prepared = session.prepare(review, exclude=frozenset({excluded}))
    assert not isinstance(prepared, PrepareRefusal)
    try:
        make_installer(service.app_root).apply(
            session.folder,
            prepared.plan,
            confirmed=(ConfirmationKind.UNPROVEN_LOADING,),
        )
        manifest_path = make_installer(service.app_root)._manifest_path(
            service.app_root, session.folder
        )
        manifest = load_manifest(manifest_path)
        assert manifest is not None
        assert manifest.scope == prepared.plan.scope
        assert manifest.scope.partial is True
        assert session.installed_outdated(manifest) == ()

        set_content_settings(
            service.app_root,
            review.content_id,
            ContentSettings(audio=AudioOverrides(before_ms=100)),
        )
        stale_audio = session.installed_outdated(manifest)
        assert stale_audio is not None
        from muteinous.core.filtering.reevaluation import StaleReason

        assert StaleReason.AUDIO_SETTINGS in stale_audio

        set_global_settings(
            service.app_root,
            GlobalSettings(custom_entries=(CustomEntry("custom.foobar", "bitch"),)),
        )
        stale_words = session.installed_outdated(manifest)
        assert stale_words is not None and stale_words

        session.persistence = None
        assert session.installed_outdated(manifest) is None
    finally:
        prepared.close()
        service.close()
