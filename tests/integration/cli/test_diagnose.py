"""Contract checks for the developer diagnostic command."""

import getpass
import hashlib
import shutil
import sys
import wave
import weakref
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from typing import BinaryIO, cast

import pytest

from muteinous.cli import diagnose as diagnose_cli
from muteinous.cli.diagnose import main
from muteinous.core.archive_key import ArchiveKey
from muteinous.core.audio.limits import DEFAULT_LIMITS, AudioLimits
from muteinous.core.audio.wav import WaveStorage
from muteinous.core.filtering.judgment import JudgeInferenceError
from muteinous.core.filtering.language import assess_language as assess_language_service
from muteinous.core.filtering.language.evidence import LanguagePortion
from muteinous.core.filtering.settings import AudioSettings, CustomEntry, GlobalSettings
from muteinous.core.speech.analysis import SpeechPipeline
from muteinous.core.speech.stages import Recognition
from muteinous.infrastructure.inference.context_judge import JudgeAdapter
from muteinous.infrastructure.inference.manifest import (
    ModelFile,
    ModelManifest,
    ModelSettings,
)
from muteinous.infrastructure.inference.models import (
    ActivationApproval,
    DownloadApproval,
    ModelStore,
)
from muteinous.infrastructure.inference.phi4_mini import phi4_mini_adapter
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
from muteinous.models.speech import WordTiming
from muteinous.workflow import service as workflow_service
from tests.support.context_judge import FakeJudge
from tests.support.iostore import IoStoreFixtureEntry, build_iostore
from tests.support.pak import PakFixtureEntry, build_pak
from tests.support.scanning import write_wav
from tests.support.speech import FakeAligner, FakeRecognizer, speech_pipeline

pytestmark = pytest.mark.portable


@pytest.fixture(autouse=True)
def installed_fake_judge(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> JudgeAdapter:
    data = b"synthetic diagnostic judge"
    manifest = ModelManifest(
        "synthetic-diagnostic-judge",
        "context-judge",
        "fake",
        "synthetic/judge",
        "r1",
        (
            ModelFile(
                "model.bin", "model.bin", len(data), hashlib.sha256(data).hexdigest()
            ),
        ),
        "MIT",
        ModelSettings("fp32"),
    )
    adapter = replace(
        phi4_mini_adapter(),
        manifest=manifest,
        load=lambda _resolved: FakeJudge(0.9, phi4_mini_adapter().identity),
    )
    monkeypatch.setattr(workflow_service, "phi4_mini_adapter", lambda: adapter)

    def fetch(
        _url: str,
        output: BinaryIO,
        _cancelled: Callable[[], bool],
        _progress: Callable[[int, int], None] | None,
    ) -> None:
        output.write(data)

    store = ModelStore(tmp_path / "models", fetch)
    store.download(manifest, DownloadApproval(store.request(manifest).artifact_key))
    store.activate(manifest, ActivationApproval(manifest.model_id, manifest.revision))
    return adapter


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


class _TranscriptRecognizer(FakeRecognizer):
    def __init__(self, text: str) -> None:
        super().__init__()
        self.text = text

    def recognize(self, samples: object, cancelled: object) -> Recognition:
        del samples, cancelled
        return Recognition(self.text, tuple(self.text.split()))


def _speech_setup(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    text: str,
    *,
    aligner: FakeAligner | None = None,
    audio_data: bytes = bytes(32000),
) -> None:
    pipe = speech_pipeline(_TranscriptRecognizer(text), aligner or FakeAligner())
    monkeypatch.setattr(
        workflow_service,
        "plan_speech_analysis",
        lambda _store: SpeechPlan("fake", (), pipe.signature),
    )
    monkeypatch.setattr(
        workflow_service, "build_speech_pipeline", lambda *_args, **_kwargs: pipe
    )
    folder = tmp_path / "game"
    folder.mkdir(exist_ok=True)
    write_wav(folder / "sample.wav", data=audio_data)


def _set_custom_entry(tmp_path: Path) -> None:
    save_configuration(
        tmp_path / "app",
        UserConfiguration(
            GlobalSettings(custom_entries=(CustomEntry("custom.hello", "hello"),))
        ),
    )


def test_empty_folder_requires_context_judge_even_without_sounds(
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


def test_diagnose_saves_only_verified_iostore_key_and_rescans(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    folder = tmp_path / "game"
    folder.mkdir()
    source = tmp_path / "sample.wav"
    write_wav(source, data=bytes(8000))
    key = bytes(range(32))
    toc, volumes = build_iostore(
        (IoStoreFixtureEntry("sample.wav", source.read_bytes()),),
        encrypted=True,
        archive_key=ArchiveKey(key),
    )
    (folder / "encrypted.utoc").write_bytes(toc)
    (folder / "encrypted.ucas").write_bytes(volumes[0])
    _enable_key_prompt(monkeypatch)
    monkeypatch.setattr(getpass, "getpass", lambda _prompt: key.hex())

    assert main(_args(folder, tmp_path)) == 1
    output = capsys.readouterr().out
    assert "Sounds: 1" in output
    assert key.hex() not in output
    saved = load_archive_key(tmp_path / "app", folder)
    assert saved is not None and saved.value == key


def test_diagnose_does_not_save_unverifiable_iostore_key(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    folder = tmp_path / "game"
    folder.mkdir()
    key = bytes(range(32))
    toc, volumes = build_iostore(
        (IoStoreFixtureEntry("small.bin", b"tiny"),),
        encrypted=True,
        archive_key=ArchiveKey(key),
    )
    (folder / "encrypted.utoc").write_bytes(toc)
    (folder / "encrypted.ucas").write_bytes(volumes[0])
    _enable_key_prompt(monkeypatch)
    monkeypatch.setattr(getpass, "getpass", lambda _prompt: key.hex())

    assert main(_args(folder, tmp_path)) == 0
    output = capsys.readouterr().out
    assert "decrypted none of the archives" in output
    assert key.hex() not in output
    assert load_archive_key(tmp_path / "app", folder) is None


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
    installed_fake_judge: JudgeAdapter,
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
    loader_calls: list[object] = []

    def loader(resolved: object) -> FakeJudge:
        loader_calls.append(resolved)
        return FakeJudge(0.9, installed_fake_judge.identity)

    monkeypatch.setattr(
        workflow_service,
        "phi4_mini_adapter",
        lambda: replace(installed_fake_judge, load=loader),
    )
    _speech_setup(tmp_path, monkeypatch, "hello")
    assert main(_args(folder, tmp_path)) == 0
    output = capsys.readouterr().out
    assert "custom.hello" in output
    assert "custom.hello; 'hello'; none; censor without the judge" in output
    assert loader_calls == []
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
        workflow_service,
        "plan_speech_analysis",
        lambda _store: SpeechPlan("fake", (), pipe.signature),
    )
    monkeypatch.setattr(
        workflow_service, "build_speech_pipeline", lambda *_args, **_kwargs: pipe
    )
    actual_audio_formats = cast(
        Callable[..., object], getattr(workflow_service, "audio_formats")
    )
    actual_submit_scan = cast(
        Callable[..., str], getattr(workflow_service, "submit_scan")
    )
    actual_submit_speech = cast(
        Callable[..., str], getattr(workflow_service, "submit_speech_analysis")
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

    monkeypatch.setattr(workflow_service, "audio_formats", formats_spy)
    monkeypatch.setattr(workflow_service, "submit_scan", scan_spy)
    monkeypatch.setattr(workflow_service, "submit_speech_analysis", speech_spy)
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
        workflow_service,
        "plan_speech_analysis",
        lambda _store: SpeechPlan("fake", (), pipe.signature),
    )
    seen: list[int | None] = []

    def factory(plan: SpeechPlan, *_args: object, **_kwargs: object) -> object:
        seen.append(plan.threads)
        return pipe

    monkeypatch.setattr(workflow_service, "build_speech_pipeline", factory)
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
        workflow_service, "detect_hardware", lambda: HardwareInfo(3, 8 * 1024**3, 3)
    )
    pipe = speech_pipeline()
    monkeypatch.setattr(
        workflow_service,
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
        workflow_service, "detect_hardware", lambda: HardwareInfo(8, 8 * 1024**3, 4)
    )
    pipe = speech_pipeline()
    monkeypatch.setattr(
        workflow_service,
        "plan_speech_analysis",
        lambda _store: SpeechPlan("fake", (), pipe.signature),
    )
    monkeypatch.setattr(
        workflow_service, "build_speech_pipeline", lambda *_args, **_kwargs: pipe
    )
    assert main(_args(folder, tmp_path)) == 0
    output = capsys.readouterr().out
    assert (
        "Worker note: Worker count reduced from 4 to 1 for the available clips."
        in output
    )


@pytest.mark.parametrize(
    ("probability", "answer"),
    [
        (0.9, "censor, confidence 0.900"),
        (0.05, "keep, confidence 0.950"),
        (0.3, "censor, confidence 0.300, low confidence"),
    ],
)
def test_contextual_match_prints_real_judge_answer(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    installed_fake_judge: JudgeAdapter,
    probability: float,
    answer: str,
) -> None:
    adapter = installed_fake_judge
    monkeypatch.setattr(
        workflow_service,
        "phi4_mini_adapter",
        lambda: replace(
            adapter, load=lambda _resolved: FakeJudge(probability, adapter.identity)
        ),
    )
    folder = tmp_path / "game"
    _speech_setup(tmp_path, monkeypatch, "bitch")
    code = main(_args(folder, tmp_path))
    output = capsys.readouterr().out
    assert code == 0
    assert "Match " in output and answer in output
    assert "Judge summary:" in output
    assert "low-confidence limit=0.50" in output


def test_previews_are_opt_in_and_do_not_change_installation(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    installed_fake_judge: JudgeAdapter,
) -> None:
    folder = tmp_path / "game"
    _speech_setup(tmp_path, monkeypatch, "bitch")
    before = {
        path.relative_to(tmp_path): path.read_bytes()
        for path in tmp_path.rglob("*")
        if path.is_file() and tmp_path / "app" not in path.parents
    }
    assert main(_args(folder, tmp_path)) == 0
    after = {
        path.relative_to(tmp_path): path.read_bytes()
        for path in tmp_path.rglob("*")
        if path.is_file() and tmp_path / "app" not in path.parents
    }
    assert after == before


def test_keyboard_interrupt_while_writing_previews_returns_130(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    installed_fake_judge: JudgeAdapter,
) -> None:
    folder = tmp_path / "game"
    _speech_setup(tmp_path, monkeypatch, "bitch")

    def interrupt(*_args: object, **_kwargs: object) -> bool:
        raise KeyboardInterrupt

    monkeypatch.setattr(diagnose_cli, "write_previews", interrupt)
    assert (
        main(_args(folder, tmp_path) + ["--previews", str(tmp_path / "previews")])
        == 130
    )


def test_judged_censor_preview_is_opt_in_and_keeps_installation_unchanged(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    installed_fake_judge: JudgeAdapter,
) -> None:
    class PartialAligner(FakeAligner):
        def align(
            self, samples: object, words: tuple[str, ...], cancelled: object
        ) -> tuple[WordTiming, ...]:
            del samples, cancelled
            return tuple(WordTiming(word, 0.2, 0.4) for word in words)

    folder = tmp_path / "game"
    _speech_setup(
        tmp_path,
        monkeypatch,
        "bitch",
        aligner=PartialAligner(),
    )
    with wave.open(str(folder / "sample.wav"), "wb") as source:
        source.setnchannels(1)
        source.setsampwidth(2)
        source.setframerate(16000)
        source.writeframes(b"\x64\x00" * 64000)
    save_configuration(
        tmp_path / "app",
        UserConfiguration(GlobalSettings(audio=AudioSettings(fade_ms=0))),
    )
    before = {
        path.relative_to(folder): path.read_bytes()
        for path in folder.rglob("*")
        if path.is_file()
    }
    destination = tmp_path / "outside-previews"

    assert main(_args(folder, tmp_path) + ["--previews", str(destination)]) == 0

    after = {
        path.relative_to(folder): path.read_bytes()
        for path in folder.rglob("*")
        if path.is_file()
    }
    assert after == before
    original = destination / "preview-01-original.wav"
    censored = destination / "preview-01-censored.wav"
    storage = WaveStorage()
    with (
        storage.open(original) as original_reader,
        storage.open(censored) as censored_reader,
    ):
        original_pcm = b"".join(original_reader.blocks())
        censored_pcm = b"".join(censored_reader.blocks())
    changed = [
        index
        for index, (left, right) in enumerate(zip(original_pcm, censored_pcm))
        if left != right
    ]
    assert changed
    assert len(censored_pcm) == len(original_pcm)
    assert all(censored_pcm[index] == 0 for index in changed), [
        (index, original_pcm[index], censored_pcm[index])
        for index in changed
        if censored_pcm[index] != 0
    ][:10]
    assert any(
        original_pcm[index] == censored_pcm[index] != 0
        for index in range(len(original_pcm))
    )


@pytest.mark.parametrize("destination_kind", ["inside", "equal"])
def test_preview_destination_in_scanned_folder_is_refused_before_settings(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    destination_kind: str,
) -> None:
    folder = tmp_path / "game"
    folder.mkdir()
    marker = folder / "untouched.bin"
    marker.write_bytes(b"untouched")
    destination = folder / "previews" if destination_kind == "inside" else folder

    assert main(_args(folder, tmp_path) + ["--previews", str(destination)]) == 2
    assert marker.read_bytes() == b"untouched"
    assert not (tmp_path / "app").exists()
    assert not (folder / "previews").exists()
    assert "Preview destination must be outside" in capsys.readouterr().out


def test_unavailable_judge_with_previews_creates_no_folder(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    installed_fake_judge: JudgeAdapter,
) -> None:
    shutil.rmtree(
        tmp_path / "models" / "models" / installed_fake_judge.manifest.model_id
    )
    folder = tmp_path / "game"
    _speech_setup(tmp_path, monkeypatch, "bitch")
    destination = tmp_path / "no-previews"

    assert main(_args(folder, tmp_path) + ["--previews", str(destination)]) == 1
    output = capsys.readouterr().out
    assert "No previews were written because edits are planned only" in output
    assert not destination.exists()


def test_unresolved_judge_answer_writes_original_only(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    installed_fake_judge: JudgeAdapter,
) -> None:
    adapter = installed_fake_judge
    monkeypatch.setattr(
        workflow_service,
        "phi4_mini_adapter",
        lambda: replace(
            adapter,
            load=lambda _resolved: FakeJudge(
                lambda _request: (_ for _ in ()).throw(
                    JudgeInferenceError("synthetic unresolved answer")
                ),
                adapter.identity,
            ),
        ),
    )
    folder = tmp_path / "game"
    _speech_setup(tmp_path, monkeypatch, "bitch")
    destination = tmp_path / "unresolved-previews"

    assert main(_args(folder, tmp_path) + ["--previews", str(destination)]) == 0
    assert "unresolved: synthetic unresolved answer" in capsys.readouterr().out
    assert (destination / "preview-01-original.wav").is_file()
    assert not (destination / "preview-01-censored.wav").exists()


def test_unconditional_and_inference_failure_are_distinct(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    installed_fake_judge: JudgeAdapter,
) -> None:
    adapter = installed_fake_judge
    monkeypatch.setattr(
        workflow_service,
        "phi4_mini_adapter",
        lambda: replace(
            adapter,
            load=lambda _resolved: FakeJudge(
                lambda _request: (_ for _ in ()).throw(
                    JudgeInferenceError("synthetic inference failure")
                ),
                adapter.identity,
            ),
        ),
    )
    _set_custom_entry(tmp_path)
    folder = tmp_path / "game"
    _speech_setup(tmp_path, monkeypatch, "hello bitch")
    assert main(_args(folder, tmp_path)) == 0
    output = capsys.readouterr().out
    assert "custom.hello; 'hello'; none; censor without the judge" in output
    assert "unresolved: synthetic inference failure" in output
    assert "Judge summary:" in output, output


@pytest.mark.parametrize("state", ["missing", "corrupt", "incompatible", "load"])
def test_unavailable_judge_keeps_matches_and_returns_one(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    installed_fake_judge: JudgeAdapter,
    state: str,
) -> None:
    adapter = installed_fake_judge
    model_root = tmp_path / "models" / "models" / adapter.manifest.model_id
    if state == "missing":
        shutil.rmtree(model_root)
    elif state == "corrupt":
        (model_root / adapter.manifest.revision / "model.bin").write_bytes(b"wrong")
    elif state == "incompatible":
        wrong_manifest = replace(
            adapter.manifest,
            revision="different-revision",
        )
        monkeypatch.setattr(
            workflow_service,
            "phi4_mini_adapter",
            lambda: replace(adapter, manifest=wrong_manifest),
        )
    elif state == "load":
        monkeypatch.setattr(
            workflow_service,
            "phi4_mini_adapter",
            lambda: replace(
                adapter,
                load=lambda _resolved: (_ for _ in ()).throw(
                    RuntimeError("synthetic incompatible graph")
                ),
            ),
        )
    folder = tmp_path / "game"
    _speech_setup(tmp_path, monkeypatch, "bitch")
    assert main(_args(folder, tmp_path)) == 1
    output = capsys.readouterr().out
    assert "Match " in output and "needs context decision" in output
    assert f"({state if state != 'load' else 'incompatible'})" in output
    assert "Filtering was not completed: the context judge is not available" in output


def test_judge_is_required_with_no_matches_and_empty_folder(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    installed_fake_judge: JudgeAdapter,
) -> None:
    adapter = installed_fake_judge
    shutil.rmtree(tmp_path / "models" / "models" / adapter.manifest.model_id)
    folder = tmp_path / "game"
    folder.mkdir()
    assert main(_args(folder, tmp_path)) == 1
    output = capsys.readouterr().out
    assert "Sounds: 0" in output
    assert "Context judge unavailable (missing)" in output


def test_speech_pipeline_objects_are_dead_before_judge_loader(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    installed_fake_judge: JudgeAdapter,
) -> None:
    adapter = installed_fake_judge
    refs: list[weakref.ReferenceType[object]] = []
    checks: list[bool] = []
    signature = speech_pipeline().signature

    monkeypatch.setattr(
        workflow_service,
        "plan_speech_analysis",
        lambda _store: SpeechPlan("fake", (), signature),
    )

    def load(_resolved: object) -> FakeJudge:
        checks.append(all(reference() is None for reference in refs))
        return FakeJudge(0.9, adapter.identity)

    monkeypatch.setattr(
        workflow_service,
        "phi4_mini_adapter",
        lambda: replace(adapter, load=load),
    )
    folder = tmp_path / "game"
    folder.mkdir()
    write_wav(folder / "sample.wav", data=bytes(32000))
    app = tmp_path / "app"
    save_configuration(
        app,
        UserConfiguration(
            GlobalSettings(custom_entries=(CustomEntry("custom.hello", "hello"),))
        ),
    )

    def contextual_factory(*_args: object, **_kwargs: object) -> SpeechPipeline:
        recognizer = _TranscriptRecognizer("bitch")
        aligner = FakeAligner()
        refs.extend((weakref.ref(recognizer), weakref.ref(aligner)))
        return speech_pipeline(recognizer, aligner)

    monkeypatch.setattr(workflow_service, "build_speech_pipeline", contextual_factory)
    assert main(_args(folder, tmp_path)) == 0
    assert checks == [True]
    assert refs
    assert all(reference() is None for reference in refs)


def test_language_excluded_match_is_not_judged(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    installed_fake_judge: JudgeAdapter,
) -> None:
    adapter = installed_fake_judge
    judges: list[FakeJudge] = []

    def loader(_resolved: object) -> FakeJudge:
        judge = FakeJudge(0.9, adapter.identity)
        judges.append(judge)
        return judge

    monkeypatch.setattr(
        workflow_service,
        "phi4_mini_adapter",
        lambda: replace(adapter, load=loader),
    )
    folder = tmp_path / "game"
    folder.mkdir()
    write_wav(folder / "sample.wav", data=bytes(32000))

    class TimedAligner(FakeAligner):
        max_clip_seconds = 10.0

        def align(
            self, samples: object, words: tuple[str, ...], cancelled: object
        ) -> tuple[WordTiming, ...]:
            del samples, cancelled, words
            return (
                WordTiming("bitch", 0.1, 0.3),
                WordTiming("bitch", 0.6, 0.8),
            )

    pipe = speech_pipeline(_TranscriptRecognizer("bitch bitch"), TimedAligner())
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
        "assess_language",
        lambda scan: assess_language_service(
            scan,
            portions={
                segment.id: (
                    LanguagePortion("en", audio=(0.0, 0.5)),
                    LanguagePortion("fr", audio=(0.5, 1.0)),
                )
                for segment in scan.segments
            },
        ),
    )
    assert main(_args(folder, tmp_path)) == 0
    output = capsys.readouterr().out
    assert "not judged (excluded by language)" in output, output
    assert "censor, confidence 0.900" in output, output
    assert len(judges) == 1
    assert judges[0].requests
    assert all(request.occurrence.start is not None for request in judges[0].requests)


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
