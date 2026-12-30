"""Contract checks for the developer diagnostic command."""

import getpass
import sys
from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace
from typing import cast

import pytest

from muteinous.cli import diagnose
from muteinous.cli.diagnose import main
from muteinous.core.archive_key import ArchiveKey
from muteinous.core.audio.limits import DEFAULT_LIMITS, AudioLimits
from muteinous.core.filtering.settings import CustomEntry, GlobalSettings
from muteinous.infrastructure.inference.pipeline import SpeechPlan
from muteinous.infrastructure.persistence.archive_keys import (
    load_archive_key,
    save_archive_key,
)
from muteinous.infrastructure.persistence.censorship_settings import (
    UserConfiguration,
    save_configuration,
)
from muteinous.infrastructure.persistence.limit_settings import save_limits
from muteinous.infrastructure.persistence.performance_settings import (
    load_or_detect,
    set_overrides,
)
from muteinous.infrastructure.platform.hardware import HardwareInfo
from tests.support.pak import PakFixtureEntry, build_pak
from tests.support.scanning import write_wav
from tests.support.speech import speech_pipeline

pytestmark = pytest.mark.portable


def _args(folder: Path, tmp_path: Path) -> list[str]:
    return [
        str(folder),
        "--app-root",
        str(tmp_path / "app"),
        "--models-root",
        str(tmp_path / "models"),
        "--tools-root",
        str(tmp_path / "tools"),
    ]


def test_empty_folder_runs_scan_without_models_and_reports_context_gap(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    folder = tmp_path / "game"
    folder.mkdir()
    assert main(_args(folder, tmp_path)) == 0
    output = capsys.readouterr().out
    assert "Sounds: 0" in output
    assert "speech analysis skipped" in output
    assert "Filtering was not completed" in output


def test_non_unreal_pak_is_printed_as_a_skipped_note(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    folder = tmp_path / "game"
    folder.mkdir()
    (folder / "foreign.pak").write_bytes(b"MZ" + b"\xff" * 64)
    assert main(_args(folder, tmp_path)) == 0
    output = capsys.readouterr().out
    assert "Skipped (not a failure) foreign.pak: not an Unreal pak archive" in output


def test_encrypted_pak_without_tty_key_requests_interactive_run(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    folder = tmp_path / "game"
    folder.mkdir()
    source = tmp_path / "sample.wav"
    write_wav(source, data=bytes(8000))
    key = bytes(range(32))
    (folder / "encrypted.pak").write_bytes(
        build_pak(
            (PakFixtureEntry("sample.wav", source.read_bytes(), encrypted=True),),
            encrypted_index=True,
            key=key,
        )
    )
    assert main(_args(folder, tmp_path)) == 0
    output = capsys.readouterr().out
    assert "run diagnose interactively" in output
    assert key.hex() not in output


def _encrypted_wav_pak(
    folder: Path, tmp_path: Path, key: bytes, *, encrypted_index: bool = True
) -> None:
    source = tmp_path / "sample.wav"
    write_wav(source, data=bytes(8000))
    (folder / "encrypted.pak").write_bytes(
        build_pak(
            (PakFixtureEntry("sample.wav", source.read_bytes(), encrypted=True),),
            encrypted_index=encrypted_index,
            key=key,
        )
    )


def _enable_key_prompt(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "stdin", SimpleNamespace(isatty=lambda: True))


@pytest.mark.parametrize("encrypted_index", [True, False])
def test_diagnose_saves_verified_key_and_rescans_encrypted_sound(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    encrypted_index: bool,
) -> None:
    folder = tmp_path / "game"
    folder.mkdir()
    key = bytes(range(32))
    _encrypted_wav_pak(folder, tmp_path, key, encrypted_index=encrypted_index)
    _enable_key_prompt(monkeypatch)
    monkeypatch.setattr(getpass, "getpass", lambda _prompt: key.hex())

    assert main(_args(folder, tmp_path)) == 1
    output = capsys.readouterr().out
    assert "Sounds: 1" in output
    assert key.hex() not in output
    saved = load_archive_key(tmp_path / "app", folder)
    assert saved is not None and saved.value == key


def test_diagnose_rejects_wrong_key_without_saving_or_echoing(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    folder = tmp_path / "game"
    folder.mkdir()
    right_key = bytes(range(32))
    wrong_key = bytes(reversed(range(32)))
    _encrypted_wav_pak(folder, tmp_path, right_key)
    _enable_key_prompt(monkeypatch)
    monkeypatch.setattr(getpass, "getpass", lambda _prompt: wrong_key.hex())

    assert main(_args(folder, tmp_path)) == 0
    output = capsys.readouterr().out
    assert "decrypted none of the archives" in output
    assert wrong_key.hex() not in output
    assert load_archive_key(tmp_path / "app", folder) is None


def test_diagnose_uses_stored_key_without_prompting_again(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    folder = tmp_path / "game"
    folder.mkdir()
    key = bytes(range(32))
    _encrypted_wav_pak(folder, tmp_path, key)
    save_archive_key(tmp_path / "app", folder, ArchiveKey(key))
    monkeypatch.setattr(
        getpass,
        "getpass",
        lambda _prompt: pytest.fail("stored key should not prompt"),
    )

    assert main(_args(folder, tmp_path)) == 1
    output = capsys.readouterr().out
    assert "Sounds: 1" in output
    assert key.hex() not in output


def test_refuses_settings_root_inside_installation_without_writing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    folder = tmp_path / "game"
    folder.mkdir()
    app = folder / "settings"
    assert (
        main(
            [
                str(folder),
                "--app-root",
                str(app),
                "--models-root",
                str(tmp_path / "models"),
            ]
        )
        == 2
    )
    assert not app.exists()
    assert "Refusing" in capsys.readouterr().out


def test_refuses_models_root_inside_installation_without_writing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    folder = tmp_path / "game"
    folder.mkdir()
    models = folder / "models"
    assert (
        main(
            [
                str(folder),
                "--app-root",
                str(tmp_path / "app"),
                "--models-root",
                str(models),
            ]
        )
        == 2
    )
    assert not models.exists()
    assert "Refusing" in capsys.readouterr().out


def test_scan_is_reported_when_models_are_missing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    folder = tmp_path / "game"
    folder.mkdir()
    write_wav(folder / "sample.wav", data=bytes(8000))
    code = main(_args(folder, tmp_path))
    output = capsys.readouterr().out
    assert code == 1
    assert "Sounds: 1" in output
    assert "speech analysis not run" in output
    assert "Filtering was not completed" in output


def test_saved_global_censorship_settings_drive_real_speech_matching(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    folder = tmp_path / "game"
    folder.mkdir()
    write_wav(folder / "sample.wav", data=bytes(32000))
    app_root = tmp_path / "app"
    save_configuration(
        app_root,
        UserConfiguration(
            GlobalSettings(custom_entries=(CustomEntry("custom.hello", "hello"),))
        ),
    )
    pipe = speech_pipeline()
    monkeypatch.setattr(
        diagnose,
        "plan_speech_analysis",
        lambda _store: SpeechPlan("fake", (), pipe.signature),
    )
    monkeypatch.setattr(
        diagnose, "build_speech_pipeline", lambda *_args, **_kwargs: pipe
    )
    assert main(_args(folder, tmp_path)) == 0
    output = capsys.readouterr().out
    assert "custom.hello" in output
    assert "custom.hello; 'hello'; none; no context decision needed" in output
    assert "Sounds: 1" in output
    assert "Speech coverage" in output
    assert "Filtering was not completed" in output


def test_saved_limits_reach_scan_and_speech_submissions(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    folder = tmp_path / "game"
    folder.mkdir()
    write_wav(folder / "sample.wav", data=bytes(32000))
    app = tmp_path / "app"
    limits = AudioLimits(
        max_bank_bytes=DEFAULT_LIMITS.max_bank_bytes + 1,
        decoder_timeout_seconds=DEFAULT_LIMITS.decoder_timeout_seconds + 1,
        max_speech_clip_seconds=DEFAULT_LIMITS.max_speech_clip_seconds + 60,
    )
    save_limits(app, limits)
    pipe = speech_pipeline()
    monkeypatch.setattr(
        diagnose,
        "plan_speech_analysis",
        lambda _store: SpeechPlan("fake", (), pipe.signature),
    )
    monkeypatch.setattr(
        diagnose, "build_speech_pipeline", lambda *_args, **_kwargs: pipe
    )
    actual_audio_formats = cast(
        Callable[..., object], getattr(diagnose, "audio_formats")
    )
    actual_submit_scan = cast(Callable[..., str], getattr(diagnose, "submit_scan"))
    actual_submit_speech = cast(
        Callable[..., str], getattr(diagnose, "submit_speech_analysis")
    )
    seen: dict[str, object] = {}

    def formats_spy(
        decoder: object, selected_limits: AudioLimits, archive_key: object = None
    ) -> object:
        seen["formats_limits"] = selected_limits
        seen["formats_key"] = archive_key
        return actual_audio_formats(decoder, selected_limits, archive_key)

    def scan_spy(*args: object, **kwargs: object) -> str:
        seen["scan_formats"] = kwargs["formats"]
        return actual_submit_scan(*args, **kwargs)

    def speech_spy(*args: object, **kwargs: object) -> str:
        seen["speech_limits"] = kwargs["limits"]
        seen["speech_formats"] = kwargs["formats"]
        return actual_submit_speech(*args, **kwargs)

    monkeypatch.setattr(diagnose, "audio_formats", formats_spy)
    monkeypatch.setattr(diagnose, "submit_scan", scan_spy)
    monkeypatch.setattr(diagnose, "submit_speech_analysis", speech_spy)
    assert main(_args(folder, tmp_path)) == 0
    capsys.readouterr()
    assert seen["formats_limits"] == limits
    assert seen["speech_limits"] == limits
    assert seen["scan_formats"] is seen["speech_formats"]


def test_saved_threads_override_reaches_factory_and_is_preserved(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    folder = tmp_path / "game"
    folder.mkdir()
    write_wav(folder / "sample.wav", data=bytes(32000))
    app = tmp_path / "app"
    set_overrides(app, threads_per_worker=2)
    pipe = speech_pipeline()
    monkeypatch.setattr(
        diagnose,
        "plan_speech_analysis",
        lambda _store: SpeechPlan("fake", (), pipe.signature),
    )
    seen: list[int | None] = []

    def factory(plan: SpeechPlan, *_args: object, **_kwargs: object) -> object:
        seen.append(plan.threads)
        return pipe

    monkeypatch.setattr(diagnose, "build_speech_pipeline", factory)
    assert main(_args(folder, tmp_path)) == 0
    capsys.readouterr()
    assert seen == [2]
    assert load_or_detect(app).threads_override == 2


def test_unusable_worker_override_reports_attention_and_keeps_scan(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    folder = tmp_path / "game"
    folder.mkdir()
    write_wav(folder / "sample.wav", data=bytes(32000))
    app = tmp_path / "app"
    set_overrides(app, workers=4)
    monkeypatch.setattr(
        diagnose, "detect_hardware", lambda: HardwareInfo(3, 8 * 1024**3, 3)
    )
    pipe = speech_pipeline()
    monkeypatch.setattr(
        diagnose,
        "plan_speech_analysis",
        lambda _store: SpeechPlan("fake", (), pipe.signature),
    )
    assert main(_args(folder, tmp_path)) == 1
    output = capsys.readouterr().out
    assert "Sounds: 1" in output
    assert "Worker override 4 exceeds the detected logical CPU count of 3" in output


def test_worker_resolution_notes_are_reported(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    folder = tmp_path / "game"
    folder.mkdir()
    write_wav(folder / "sample.wav", data=bytes(32000))
    app = tmp_path / "app"
    set_overrides(app, workers=4)
    monkeypatch.setattr(
        diagnose, "detect_hardware", lambda: HardwareInfo(8, 8 * 1024**3, 4)
    )
    pipe = speech_pipeline()
    monkeypatch.setattr(
        diagnose,
        "plan_speech_analysis",
        lambda _store: SpeechPlan("fake", (), pipe.signature),
    )
    monkeypatch.setattr(
        diagnose, "build_speech_pipeline", lambda *_args, **_kwargs: pipe
    )
    assert main(_args(folder, tmp_path)) == 0
    output = capsys.readouterr().out
    assert (
        "Worker note: Worker count reduced from 4 to 1 for the available clips."
        in output
    )


@pytest.mark.parametrize(
    ("filename", "contents"),
    [
        ("limit-settings.json", b"invalid"),
        ("censorship-settings.json", b"invalid"),
        ("performance-settings.json", b"invalid"),
        ("archive-keys.json", b"DO-NOT-PRINT-THIS-KEY"),
    ],
)
def test_refused_settings_file_is_preserved_and_stops_jobs(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    filename: str,
    contents: bytes,
) -> None:
    folder = tmp_path / "game"
    folder.mkdir()
    write_wav(folder / "sample.wav", data=bytes(32000))
    app = tmp_path / "app"
    app.mkdir()
    path = app / filename
    path.write_bytes(contents)
    assert main(_args(folder, tmp_path)) == 2
    assert path.read_bytes() == contents
    output = capsys.readouterr().out
    assert filename in output
    assert b"DO-NOT-PRINT-THIS-KEY" not in output.encode()
    assert "Sounds:" not in output
