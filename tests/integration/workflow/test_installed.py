from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from typing import cast
from zipfile import ZipFile

import pytest

from muteinous.core.filtering.settings import (
    AudioOverrides,
    ContentSettings,
    CustomEntry,
    GlobalSettings,
)
from muteinous.infrastructure.installation import ConfirmationKind
from muteinous.infrastructure.installation.manifest import ManifestFile, load_manifest
from muteinous.infrastructure.installation.survey import GameSurvey
from muteinous.infrastructure.persistence.censorship_settings import (
    set_content_settings,
    set_global_settings,
)
from muteinous.infrastructure.sources.fingerprints import fingerprint_file
from muteinous.workflow import service as workflow_service
from muteinous.workflow.prepare import PrepareRefusal, RefusalKind
from muteinous.workflow.selection import select_lines
from muteinous.workflow.service import InstalledUnknown, Review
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
        "survey_game",
        lambda _folder: GameSurvey((), (), ("blocked-folder",)),
    )
    try:
        refusal = session.prepare(review)
        assert isinstance(refusal, PrepareRefusal)
        assert refusal.kind is RefusalKind.FOLDER_UNREADABLE
        assert refusal.paths == ("blocked-folder",)
    finally:
        service.close()


def test_scope_and_prepare_refuse_added_speech_file_since_scan(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    service, session, review = prepare_helpers._review(tmp_path, monkeypatch)
    added = session.folder / "new-voice.wav"
    added.write_bytes((session.folder / "synthetic.wav").read_bytes())
    try:
        scope = session.scope(review)
        assert isinstance(scope, PrepareRefusal)
        assert scope.kind is RefusalKind.GAME_CHANGED
        assert scope.paths == (added.name,)
        prepared = session.prepare(review)
        assert isinstance(prepared, PrepareRefusal)
        assert prepared.kind is RefusalKind.GAME_CHANGED
        assert prepared.paths == (added.name,)
    finally:
        service.close()


def test_check_prepared_refuses_added_speech_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    service, session, review = prepare_helpers._review(tmp_path, monkeypatch)
    prepared = session.prepare(review)
    assert not isinstance(prepared, PrepareRefusal)
    added = session.folder / "new-voice.wav"
    try:
        added.write_bytes((session.folder / "synthetic.wav").read_bytes())
        refusal = session.check_prepared(prepared)
        assert isinstance(refusal, PrepareRefusal)
        assert refusal.kind is RefusalKind.GAME_CHANGED
        assert refusal.paths == (added.name,)
    finally:
        prepared.close()
        service.close()


def test_changed_scanned_source_refuses_scope_and_prepare(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    service, session, review = prepare_helpers._review(tmp_path, monkeypatch)
    source = session.folder / "synthetic.wav"
    source.write_bytes(source.read_bytes() + b"changed")
    try:
        scope = session.scope(review)
        assert isinstance(scope, PrepareRefusal)
        assert scope.kind is RefusalKind.GAME_CHANGED
        assert source.name in scope.paths
        refusal = session.prepare(review)
        assert isinstance(refusal, PrepareRefusal)
        assert refusal.kind is RefusalKind.GAME_CHANGED
        assert source.name in refusal.paths
    finally:
        service.close()


def test_scan_without_file_inventory_requires_rescan(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    service, session, review = prepare_helpers._review(tmp_path, monkeypatch)
    assert review.stamp is not None
    old_record = replace(review, stamp=replace(review.stamp, files=None))
    try:
        refusal = session.scope(old_record)
        assert isinstance(refusal, PrepareRefusal)
        assert refusal.kind is RefusalKind.NEEDS_RESCAN
    finally:
        service.close()


def test_non_speech_additions_do_not_refuse_scope(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    service, session, review = prepare_helpers._review(tmp_path, monkeypatch)
    (session.folder / "save.dat").write_bytes(b"save")
    (session.folder / "settings.ini").write_text("setting", encoding="utf-8")
    (session.folder / "session.log").write_text("log", encoding="utf-8")
    with ZipFile(session.folder / "soundless.zip", "w") as archive:
        archive.writestr("note.txt", "not audio")
    try:
        assert not isinstance(session.scope(review), PrepareRefusal)
    finally:
        service.close()


def test_restore_then_rescan_allows_scope_and_prepare(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    service, session, review = prepare_helpers._review(
        tmp_path, monkeypatch, program=True
    )
    prepared = session.prepare(review)
    assert not isinstance(prepared, PrepareRefusal)
    try:
        installer = make_installer(service.app_root)
        installer.apply(
            session.folder,
            prepared.plan,
            confirmed=(ConfirmationKind.UNPROVEN_LOADING,),
        )
        installer.restore(session.folder)
        rescanned = session.scan()
        scope = session.scope(rescanned)
        assert not isinstance(scope, PrepareRefusal)
        next_prepared = session.prepare(rescanned)
        assert not isinstance(next_prepared, PrepareRefusal)
        next_prepared.close()
    finally:
        prepared.close()
        service.close()


def test_installed_outdated_recalculates_saved_censorship_and_scope(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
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
        status = make_installer(service.app_root).verify(session.folder)
        assert status.manifest is not None
        active_scope = session.scope(review)
        assert not isinstance(active_scope, PrepareRefusal)
        check = session.installed_outdated(status)
        assert check.current
        rescan = session.scan()
        assert session.installed_outdated(
            make_installer(service.app_root).verify(session.folder)
        ).current
        assert rescan.stamp is not None and rescan.stamp.files is not None

        added = session.folder / "app-added.wav"
        added.write_bytes((session.folder / "other.wav").read_bytes())
        add_record = ManifestFile(
            "app-added.wav",
            "add",
            None,
            None,
            fingerprint_file(added),
            added.stat().st_size,
        )
        added_status = replace(
            status,
            manifest=replace(
                status.manifest, files=(*status.manifest.files, add_record)
            ),
        )
        assert session.installed_outdated(added_status).current
        assert "app-added.wav" in session.installed_outdated(status).changed

        zip_with_audio = session.folder / "new-audio.zip"
        with ZipFile(zip_with_audio, "w") as archive:
            archive.writestr("voice.wav", (session.folder / "other.wav").read_bytes())
        assert zip_with_audio.name in session.installed_outdated(status).changed

        voice = session.folder / "new-voice.wav"
        voice.write_bytes((session.folder / "other.wav").read_bytes())
        changed_voice = session.installed_outdated(
            make_installer(service.app_root).verify(session.folder)
        )
        assert str(voice.name) in changed_voice.changed
        voice.unlink()
        (session.folder / "new.log").write_text("log", encoding="utf-8")
        (session.folder / "save.dat").write_bytes(b"save")
        (session.folder / "settings.ini").write_text("setting", encoding="utf-8")
        with ZipFile(session.folder / "empty.zip", "w"):
            pass
        added.unlink()
        zip_with_audio.unlink()
        assert session.installed_outdated(
            make_installer(service.app_root).verify(session.folder)
        ).current

        managed_paths = {item.destination.casefold() for item in status.manifest.files}
        source_record = next(
            item
            for item in review.stamp.sources
            if item.path.casefold() not in managed_paths
        )
        source = session.folder / source_record.path
        source.write_bytes(source.read_bytes() + b"updated")
        changed_source = session.installed_outdated(
            make_installer(service.app_root).verify(session.folder)
        )
        assert source.name in changed_source.changed

        old_scan = replace(review, stamp=replace(review.stamp, files=None))
        review_locked = session._review_locked
        monkeypatch.setattr(session, "_review_locked", lambda _observer: old_scan)
        old_source = session.installed_outdated(status)
        assert source.name in old_source.changed
        assert InstalledUnknown.FILE_RECORD in old_source.unknown
        monkeypatch.setattr(session, "_review_locked", review_locked)

        managed_path = session.folder / manifest.files[0].destination
        managed_path.write_bytes(managed_path.read_bytes() + b"updated")
        managed_status = make_installer(service.app_root).verify(session.folder)
        assert (
            InstalledUnknown.MANAGED_FILES
            in session.installed_outdated(managed_status).unknown
        )

        set_content_settings(
            service.app_root,
            review.content_id,
            ContentSettings(audio=AudioOverrides(before_ms=100)),
        )
        stale_audio = session.installed_outdated(
            make_installer(service.app_root).verify(session.folder)
        )
        from muteinous.core.filtering.reevaluation import StaleReason

        assert StaleReason.AUDIO_SETTINGS in stale_audio.stale

        set_global_settings(
            service.app_root,
            GlobalSettings(custom_entries=(CustomEntry("custom.foobar", "bitch"),)),
        )
        stale_words = session.installed_outdated(
            make_installer(service.app_root).verify(session.folder)
        )
        assert stale_words.stale

        session.persistence = None
        assert (
            InstalledUnknown.RESULTS
            in session.installed_outdated(
                make_installer(service.app_root).verify(session.folder)
            ).unknown
        )
    finally:
        prepared.close()
        service.close()
