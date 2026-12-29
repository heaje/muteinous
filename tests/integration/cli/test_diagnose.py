"""Contract checks for the developer diagnostic command."""

from collections.abc import Callable
from pathlib import Path
from typing import cast

import pytest

from muteinous.cli import diagnose
from muteinous.cli.diagnose import main
from muteinous.core.audio.limits import DEFAULT_LIMITS, AudioLimits
from muteinous.core.filtering.settings import CustomEntry, GlobalSettings
from muteinous.infrastructure.inference.pipeline import SpeechPlan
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

    def formats_spy(decoder: object, selected_limits: AudioLimits) -> object:
        seen["formats_limits"] = selected_limits
        return actual_audio_formats(decoder, selected_limits)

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
    assert "Sounds:" not in output
