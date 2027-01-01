from __future__ import annotations

import io
import json
import struct
from collections.abc import Callable
from pathlib import Path
from typing import cast

import pytest

from muteinous.core.archive_key import ArchiveKey
from muteinous.infrastructure.inference.context_judge import JudgeAdapter
from muteinous.infrastructure.inference.pipeline import SpeechPlan
from muteinous.infrastructure.installation import ConfirmationKind
from muteinous.infrastructure.persistence.archive_keys import save_archive_key
from muteinous.plugins.video_games.formats.audio.supported import audio_formats
from muteinous.plugins.video_games.formats.containers.pak import (
    copy_entry,
    read_directory,
)
from muteinous.workflow import service as workflow_service
from muteinous.workflow.prepare import (
    LineBlock,
    PreparedInstall,
    PrepareRefusal,
)
from muteinous.workflow.prepare_pak import pak_parts
from muteinous.workflow.service import GameSession, WorkflowService
from tests.integration.cli import test_diagnose as shared
from tests.integration.installation.helpers import make_installer
from tests.integration.workflow import test_prepare as prepare_helpers
from tests.integration.workflow import test_service as service_helpers
from tests.support.audio_banks import sead_hca_bank
from tests.support.pak import PakFixtureEntry, build_pak
from tests.support.speech import speech_pipeline
from tests.support.vorbis import synthetic_vorbis
from tests.support.wwise import stand_in_provider


def _marked_bank(materials: int = 1) -> bytes:
    data = bytearray(
        sead_hca_bank(frames_per_material=128, versions=[0x0200] * materials)
    )
    samples = struct.pack("<131072h", *([1200] * 131072))
    marker = json.dumps(
        {
            "channels": 1,
            "rate": 48000,
            "sounds": [samples.hex()] * materials,
            "encoding": "Synthetic HCA",
        }
    ).encode()
    data.extend(b"STANDIN1" + struct.pack("<I", len(marker)) + marker)
    struct.pack_into("<I", data, 0x0C, len(data))
    return bytes(data)


def _open_pak_session(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    entries: tuple[PakFixtureEntry, ...],
    *,
    key: ArchiveKey | None = None,
) -> tuple[WorkflowService, GameSession, Path]:
    pipe = speech_pipeline(
        prepare_helpers._LongBitchRecognizer(), prepare_helpers._FixedRangeAligner()
    )
    monkeypatch.setattr(
        workflow_service,
        "plan_speech_analysis",
        lambda _store: SpeechPlan("fake", (), pipe.signature),
    )
    monkeypatch.setattr(
        workflow_service, "build_speech_pipeline", lambda *_args, **_kwargs: pipe
    )
    monkeypatch.setattr(
        workflow_service,
        "speech_analysis_signature",
        lambda *_args, **_kwargs: pipe.signature,
    )
    monkeypatch.setattr(
        workflow_service,
        "audio_formats",
        lambda *args, **kwargs: audio_formats(
            stand_in_provider(),
            archive_key=(args[2] if len(args) > 2 else kwargs.get("archive_key")),
        ),
    )
    folder = tmp_path / "synthetic-installation"
    folder.mkdir()
    (folder / "synthetic.exe").write_bytes(b"synthetic program")
    source = folder / "synthetic.pak"
    source.write_bytes(
        build_pak(
            entries, encrypted_index=key is not None, key=key.value if key else None
        )
    )
    factory = cast(
        Callable[[Path, pytest.MonkeyPatch], JudgeAdapter],
        getattr(shared.installed_fake_judge, "__wrapped__"),
    )
    adapter = factory(tmp_path, monkeypatch)
    monkeypatch.setattr(workflow_service, "phi4_mini_adapter", lambda: adapter)
    service, session = service_helpers._open(tmp_path)
    return service, session, source


def _entry_bytes(path: Path, name: str) -> bytes:
    archive = path.read_bytes()
    directory = read_directory(io.BytesIO(archive), len(archive))
    entry = next(item for item in directory.entries if item.path == name)
    extracted = io.BytesIO()
    copy_entry(io.BytesIO(archive), directory, entry, extracted.write)
    return extracted.getvalue()


def _cook(bank: bytes) -> bytes:
    return b"synthetic properties" + bank + struct.pack("<I", 0x9E2A83C1)


def test_pak_parts_accepts_sead_material_keys() -> None:
    assert pak_parts("pak:content/audio.pak::Audio/bank.sab::0/2", "sead-hca") == (
        "content/audio.pak",
        "Audio/bank.sab::0/2",
    )


def test_pak_parts_preserves_ogg_keys() -> None:
    assert pak_parts("pak:content/audio.pak::Audio/voice.ogg", "vorbis") == (
        "content/audio.pak",
        "Audio/voice.ogg",
    )


def test_pak_parts_rejects_invalid_sead_material_keys() -> None:
    assert pak_parts("pak:content/audio.pak::Audio/bank.sab", "sead-hca") is None
    assert pak_parts("pak:content/audio.pak::Audio/bank.sab::0/0", "sead-hca") is None


def test_cooked_sead_materials_apply_as_mod_pak_and_restore(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    bank = _marked_bank(2)
    cooked = _cook(bank)
    entries = (
        PakFixtureEntry("Audio/voice.uasset", b"synthetic asset"),
        PakFixtureEntry("Audio/voice.uexp", cooked),
    )
    service, session, source = _open_pak_session(tmp_path, monkeypatch, entries)
    mod = source.with_name("synthetic_muteinous_999_P.pak")
    original = source.read_bytes()
    try:
        review = session.scan()
        ids = sorted(sid for sid in review.scan.audio if sid.startswith("pak:"))
        assert len(ids) == 2
        prepared = session.prepare(review)
        assert isinstance(prepared, PreparedInstall)
        try:
            installer = make_installer(service.app_root)
            installer.apply(
                session.folder,
                prepared.plan,
                confirmed=(ConfirmationKind.UNPROVEN_LOADING,),
            )
            assert source.read_bytes() == original
            assert mod.is_file()
            directory = read_directory(io.BytesIO(mod.read_bytes()), mod.stat().st_size)
            assert {entry.path for entry in directory.entries} == {
                "Audio/voice.uasset",
                "Audio/voice.uexp",
            }
            mod_audio = _entry_bytes(mod, "Audio/voice.uexp")
            assert mod_audio != cooked
            changed = {
                i
                for i, (left, right) in enumerate(zip(cooked, mod_audio, strict=True))
                if left != right
            }
            extents = []
            for marker_at in (
                i for i in range(len(cooked)) if cooked.startswith(b"HCA\x00", i)
            ):
                header_size = int.from_bytes(
                    cooked[marker_at + 6 : marker_at + 8], "big"
                )
                extents.append(
                    (marker_at + header_size, marker_at + header_size + 128 * 128)
                )
            assert len(extents) == 2
            assert changed
            assert all(
                any(start <= index < end for start, end in extents) for index in changed
            )
            assert installer.restore(session.folder).complete
            assert not mod.exists()
        finally:
            prepared.close()
    finally:
        service.close()


def test_direct_sab_pak_entry_is_prepared(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    service, session, source = _open_pak_session(
        tmp_path,
        monkeypatch,
        (PakFixtureEntry("Audio/voice.sab", _marked_bank()),),
    )
    original = source.read_bytes()
    mod = source.with_name("synthetic_muteinous_999_P.pak")
    try:
        review = session.scan()
        assert any(sid.endswith("Audio/voice.sab::0/1") for sid in review.scan.audio)
        prepared = session.prepare(review)
        assert isinstance(prepared, PreparedInstall)
        try:
            make_installer(service.app_root).apply(
                session.folder,
                prepared.plan,
                confirmed=(ConfirmationKind.UNPROVEN_LOADING,),
            )
            assert source.read_bytes() == original
            assert mod.is_file()
            assert _entry_bytes(mod, "Audio/voice.sab") != _entry_bytes(
                source, "Audio/voice.sab"
            )
        finally:
            prepared.close()
    finally:
        service.close()


def test_unselected_identical_stream_blocks_sead_line(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    content = _marked_bank()
    service, session, _source = _open_pak_session(
        tmp_path, monkeypatch, (PakFixtureEntry("Audio/voice.sab", content),)
    )
    (session.folder / "second.pak").write_bytes(
        build_pak((PakFixtureEntry("Audio/copy.sab", content),))
    )
    try:
        review = session.scan()
        ids = [sid for sid in review.scan.audio if sid.startswith("pak:")]
        assert len(ids) == 2
        refusal = session.prepare(review, exclude=frozenset({ids[1]}))
        assert isinstance(refusal, PrepareRefusal)
        assert any(
            line.segment_id == ids[0] and line.reasons == (LineBlock.OTHER_COPY,)
            for line in refusal.lines
        )
        assert not list(session.folder.glob("*_muteinous_999_P.pak"))
    finally:
        service.close()


def test_unparsable_pak_sead_entry_refuses_lines(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    service, session, _source = _open_pak_session(
        tmp_path,
        monkeypatch,
        (
            PakFixtureEntry("Audio/voice.sab", _marked_bank()),
            PakFixtureEntry("Audio/broken.sab", b"sabf" + bytes(20)),
        ),
    )
    try:
        review = session.scan()
        prepared = session.prepare(review)
        assert isinstance(prepared, PrepareRefusal)
        assert prepared.lines
        assert all(
            LineBlock.UNCHECKED_COPIES in line.reasons for line in prepared.lines
        )
        assert not list(session.folder.glob("*_muteinous_999_P.pak"))
    finally:
        service.close()


def test_encrypted_index_key_accepts_sead_but_not_ogg(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    key = ArchiveKey(bytes(range(32)))
    service, session, _source = _open_pak_session(
        tmp_path,
        monkeypatch,
        (
            PakFixtureEntry("Audio/voice.sab", _marked_bank()),
            PakFixtureEntry("Audio/voice.ogg", synthetic_vorbis()),
        ),
        key=key,
    )
    save_archive_key(service.app_root, session.folder, key)
    service.close()
    service, session = service_helpers._open(tmp_path)
    try:
        assert session.archive_key is not None
        assert session.archive_key.value == key.value
        review = session.scan()
        sead_id = next(sid for sid in review.scan.audio if sid.endswith(".sab::0/1"))
        ogg_id = next(sid for sid in review.scan.audio if sid.endswith(".ogg"))
        scope = session.scope(review)
        assert not isinstance(scope, PrepareRefusal)
        assert ogg_id in {line.segment_id for line in scope.blocked}
        assert any(
            line.segment_id == ogg_id and line.reasons == (LineBlock.ENCRYPTED_PAK,)
            for line in scope.blocked
        )
        assert sead_id in scope.changing
        prepared = session.prepare(review, exclude=frozenset({ogg_id}))
        assert isinstance(prepared, PreparedInstall)
        assert {line.segment_id for line in prepared.lines} == {sead_id}
        prepared.close()
    finally:
        service.close()


def test_ogg_and_sead_changes_share_one_mod_pak(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    service, session, source = _open_pak_session(
        tmp_path,
        monkeypatch,
        (
            PakFixtureEntry("Audio/voice.sab", _marked_bank()),
            PakFixtureEntry("Audio/other.ogg", synthetic_vorbis()),
        ),
    )
    mod = source.with_name("synthetic_muteinous_999_P.pak")
    try:
        review = session.scan()
        prepared = session.prepare(review)
        assert isinstance(prepared, PreparedInstall)
        try:
            installer = make_installer(service.app_root)
            installer.apply(
                session.folder,
                prepared.plan,
                confirmed=(ConfirmationKind.UNPROVEN_LOADING,),
            )
            assert mod.is_file()
            directory = read_directory(io.BytesIO(mod.read_bytes()), mod.stat().st_size)
            assert {item.path for item in directory.entries} == {
                "Audio/voice.sab",
                "Audio/other.ogg",
            }
        finally:
            prepared.close()
    finally:
        service.close()
