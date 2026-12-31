"""Contract checks for diagnostic speech-result persistence."""

import os
import re
from dataclasses import replace
from pathlib import Path

import pytest

from muteinous.cli.diagnose import main
from muteinous.core.filtering.settings import ContentSettings, GlobalSettings
from muteinous.core.speech.stages import Recognition
from muteinous.infrastructure.inference.context_judge import JudgeAdapter
from muteinous.infrastructure.inference.pipeline import SpeechPlan
from muteinous.infrastructure.persistence import contextual_overrides as override_store
from muteinous.infrastructure.persistence.censorship_settings import (
    UserConfiguration,
    save_configuration,
    set_content_settings,
)
from muteinous.infrastructure.persistence.contextual_overrides import (
    OVERRIDES_FILENAME,
    load_overrides,
)
from muteinous.infrastructure.storage.bundles import ResultStore, Selection
from muteinous.infrastructure.storage.scan_persistence import (
    ScanPersistence,
    _context,
    _key,
)
from muteinous.workflow import filtering as filtering_job
from muteinous.workflow import persistence as saved_results
from muteinous.workflow import service as workflow_service
from tests.integration.cli import test_diagnose as shared
from tests.support.context_judge import FakeJudge
from tests.support.scanning import write_wav
from tests.support.speech import FakeRecognizer, speech_pipeline

pytestmark = pytest.mark.portable

installed_fake_judge = shared.installed_fake_judge


class CountingRecognizer(FakeRecognizer):
    def __init__(self) -> None:
        super().__init__()
        self.calls = 0
        self.text = "synthetic words"

    def recognize(self, samples: object, cancelled: object) -> Recognition:
        del samples, cancelled
        self.calls += 1
        return Recognition(self.text, tuple(self.text.split()))


def _setup(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, text: str = "synthetic words"
) -> CountingRecognizer:
    recognizer = CountingRecognizer()
    recognizer.text = text
    pipeline = speech_pipeline(recognizer)
    monkeypatch.setattr(
        workflow_service,
        "plan_speech_analysis",
        lambda _store: SpeechPlan("fake", (), pipeline.signature),
    )
    monkeypatch.setattr(
        workflow_service, "build_speech_pipeline", lambda *_args, **_kwargs: pipeline
    )
    monkeypatch.setattr(workflow_service, "supports_saved_results", lambda _root: True)
    folder = tmp_path / "synthetic-installation"
    folder.mkdir()
    write_wav(folder / "synthetic.wav", data=bytes(32000))
    return recognizer


def _run(folder: Path, tmp_path: Path) -> list[str]:
    return shared._args(folder, tmp_path)


def test_second_unchanged_run_reuses_saved_speech(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    installed_fake_judge: JudgeAdapter,
) -> None:
    del installed_fake_judge
    recognizer = _setup(tmp_path, monkeypatch)
    folder = tmp_path / "synthetic-installation"

    assert main(_run(folder, tmp_path)) == 0
    first_calls = recognizer.calls
    assert first_calls > 0
    assert main(_run(folder, tmp_path)) == 0

    assert recognizer.calls == first_calls
    assert "reused transcripts 1" in capsys.readouterr().out


def test_changed_source_is_recognized_again(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    installed_fake_judge: JudgeAdapter,
) -> None:
    del installed_fake_judge
    recognizer = _setup(tmp_path, monkeypatch)
    folder = tmp_path / "synthetic-installation"
    assert main(_run(folder, tmp_path)) == 0
    first_calls = recognizer.calls
    (folder / "synthetic.wav").write_bytes(
        (folder / "synthetic.wav").read_bytes()[:-2] + b"\x01\x00"
    )

    assert main(_run(folder, tmp_path)) == 0
    assert recognizer.calls > first_calls
    capsys.readouterr()


def test_unreadable_saved_speech_is_recomputed(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    installed_fake_judge: JudgeAdapter,
) -> None:
    del installed_fake_judge
    recognizer = _setup(tmp_path, monkeypatch)
    folder = tmp_path / "synthetic-installation"
    assert main(_run(folder, tmp_path)) == 0
    first_calls = recognizer.calls
    source_id = os.path.normcase(str(folder.resolve()))
    store = ResultStore(tmp_path / "app" / "results", atomic_rename_supported=True)
    key = _key("speech", _context("video-games", source_id))
    selection = store.selection(key)
    assert isinstance(selection, Selection)
    (store.root / "bundles" / selection.bundle / "result.json").write_bytes(
        b"unreadable"
    )

    assert main(_run(folder, tmp_path)) == 0
    assert recognizer.calls > first_calls
    assert "Saved speech results unreadable; recomputing" in capsys.readouterr().out


def test_unsupported_filesystem_does_not_create_results(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    installed_fake_judge: JudgeAdapter,
) -> None:
    del installed_fake_judge
    _setup(tmp_path, monkeypatch)
    folder = tmp_path / "synthetic-installation"
    monkeypatch.setattr(workflow_service, "supports_saved_results", lambda _root: False)

    assert main(_run(folder, tmp_path)) == 0
    assert not (tmp_path / "app" / "results").exists()
    assert "Results are not saved on this system." in capsys.readouterr().out


def test_filtering_reuses_decisions_without_loading_judge_and_edit_basis_stays_unchanged(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    installed_fake_judge: JudgeAdapter,
) -> None:
    adapter = installed_fake_judge
    loads: list[object] = []

    def loader(resolved: object) -> FakeJudge:
        loads.append(resolved)
        return FakeJudge(0.9, adapter.identity)

    monkeypatch.setattr(
        workflow_service, "phi4_mini_adapter", lambda: replace(adapter, load=loader)
    )
    _setup(tmp_path, monkeypatch, "bitch")
    folder = tmp_path / "synthetic-installation"

    assert main(_run(folder, tmp_path)) == 0
    first_capture = capsys.readouterr()
    first_output = first_capture.out
    assert "Required edits: first saved" in first_output
    assert "Progress: judging matched words" in first_capture.err
    assert len(loads) == 1
    assert main(_run(folder, tmp_path)) == 0
    second_capture = capsys.readouterr()
    output = second_capture.out

    assert len(loads) == 1
    assert "reused decisions 6" in output
    assert "Required edits: unchanged" in output
    assert "Progress: judging matched words" not in second_capture.err


def test_changed_word_setting_rejudges(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    installed_fake_judge: JudgeAdapter,
) -> None:
    adapter = installed_fake_judge
    loads: list[object] = []

    def loader(resolved: object) -> FakeJudge:
        loads.append(resolved)
        return FakeJudge(0.9, adapter.identity)

    monkeypatch.setattr(
        workflow_service, "phi4_mini_adapter", lambda: replace(adapter, load=loader)
    )
    _setup(tmp_path, monkeypatch, "bitch")
    folder = tmp_path / "synthetic-installation"
    assert main(_run(folder, tmp_path)) == 0
    capsys.readouterr()
    save_configuration(
        tmp_path / "app",
        UserConfiguration(GlobalSettings(regions=frozenset({"us", "ca"}))),
    )

    assert main(_run(folder, tmp_path)) == 0
    output = capsys.readouterr().out
    assert len(loads) == 2
    assert "judged now" in output


def test_per_game_settings_are_reported_and_used(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    installed_fake_judge: JudgeAdapter,
) -> None:
    del installed_fake_judge
    _setup(tmp_path, monkeypatch, "bitch")
    folder = tmp_path / "synthetic-installation"
    service = workflow_service.WorkflowService(
        tmp_path / "app", tmp_path / "models", tmp_path / "tools"
    )
    try:
        session = service.open(folder)
        set_content_settings(
            tmp_path / "app",
            session.content_id,
            ContentSettings(audio_enabled=False),
        )
    finally:
        service.close()

    assert main(_run(folder, tmp_path)) == 0
    output = capsys.readouterr().out
    game_line = next(
        line for line in output.splitlines() if line.startswith("Per-game settings:")
    )
    assert "audio=False" in game_line
    assert output.index(game_line) < output.index("Audio censorship is disabled")


def test_unreadable_saved_filtering_bundle_is_recomputed(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    installed_fake_judge: JudgeAdapter,
) -> None:
    adapter = installed_fake_judge
    loads: list[object] = []

    def loader(resolved: object) -> FakeJudge:
        loads.append(resolved)
        return FakeJudge(0.9, adapter.identity)

    monkeypatch.setattr(
        workflow_service, "phi4_mini_adapter", lambda: replace(adapter, load=loader)
    )
    _setup(tmp_path, monkeypatch, "bitch")
    folder = tmp_path / "synthetic-installation"
    assert main(_run(folder, tmp_path)) == 0
    capsys.readouterr()
    source_id = os.path.normcase(str(folder.resolve()))
    store = ResultStore(tmp_path / "app" / "results", atomic_rename_supported=True)
    key = _key("filtering", _context("video-games", source_id))
    selection = store.selection(key)
    assert isinstance(selection, Selection)
    (store.root / "bundles" / selection.bundle / "result.json").write_bytes(
        b"unreadable"
    )

    assert main(_run(folder, tmp_path)) == 0
    output = capsys.readouterr().out
    assert len(loads) == 2
    assert "Saved filtering results unreadable; recomputing" in output


def test_judge_load_failure_keeps_matches_and_publishes_no_filtering(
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
            load=lambda _resolved: (_ for _ in ()).throw(
                RuntimeError("synthetic judge load failure")
            ),
        ),
    )
    _setup(tmp_path, monkeypatch, "bitch")
    folder = tmp_path / "synthetic-installation"

    assert main(_run(folder, tmp_path)) == 1
    output = capsys.readouterr().out
    assert "Context judge unavailable (incompatible)" in output
    assert "Match " in output and "needs context decision" in output
    assert "Saved this run: scan results, speech results." in output
    source_id = os.path.normcase(str(folder.resolve()))
    store = ResultStore(tmp_path / "app" / "results", atomic_rename_supported=True)
    filtering_key = _key("filtering", _context("video-games", source_id))
    edit_key = _key("edit-basis", _context("video-games", source_id))
    assert store.selection(filtering_key) is None
    assert store.selection(edit_key) is None


def test_filtering_job_failure_reports_state_without_claiming_judge_unavailable(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    installed_fake_judge: JudgeAdapter,
) -> None:
    del installed_fake_judge
    _setup(tmp_path, monkeypatch, "bitch")
    monkeypatch.setattr(
        filtering_job,
        "evaluate_filtering",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(
            RuntimeError("synthetic filtering failure")
        ),
    )
    folder = tmp_path / "synthetic-installation"

    assert main(_run(folder, tmp_path)) == 1
    output = capsys.readouterr().out

    assert "Filtering job failed or was cancelled: Failed:" in output
    assert "synthetic filtering failure" in output
    assert "context judge is not available" not in output
    source_id = os.path.normcase(str(folder.resolve()))
    store = ResultStore(tmp_path / "app" / "results", atomic_rename_supported=True)
    assert (
        store.selection(_key("filtering", _context("video-games", source_id))) is None
    )


def test_filtering_selection_failure_is_reported_and_not_published(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    installed_fake_judge: JudgeAdapter,
) -> None:
    del installed_fake_judge
    _setup(tmp_path, monkeypatch, "bitch")
    monkeypatch.setattr(
        ScanPersistence,
        "filtering_selection",
        lambda _self: (_ for _ in ()).throw(OSError("synthetic selection failure")),
    )
    folder = tmp_path / "synthetic-installation"

    assert main(_run(folder, tmp_path)) == 1
    output = capsys.readouterr().out

    assert "Could not save filtering results: synthetic selection failure" in output
    source_id = os.path.normcase(str(folder.resolve()))
    store = ResultStore(tmp_path / "app" / "results", atomic_rename_supported=True)
    assert (
        store.selection(_key("filtering", _context("video-games", source_id))) is None
    )


def test_edit_basis_selection_failure_is_reported_without_crashing(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    installed_fake_judge: JudgeAdapter,
) -> None:
    del installed_fake_judge
    _setup(tmp_path, monkeypatch, "bitch")
    monkeypatch.setattr(
        ScanPersistence,
        "edit_basis_selection",
        lambda _self: (_ for _ in ()).throw(OSError("synthetic basis failure")),
    )
    folder = tmp_path / "synthetic-installation"

    assert main(_run(folder, tmp_path)) == 1
    output = capsys.readouterr().out

    assert "Required edits: not saved (storage unavailable)" in output
    assert "Could not save edit basis: synthetic basis failure" in output


def test_incomplete_edit_basis_is_not_reported_as_first_saved(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    installed_fake_judge: JudgeAdapter,
) -> None:
    del installed_fake_judge
    _setup(tmp_path, monkeypatch, "bitch")
    monkeypatch.setattr(
        saved_results,
        "segments_without_complete_assessment",
        lambda *_args: ("x",),
    )
    folder = tmp_path / "synthetic-installation"

    assert main(_run(folder, tmp_path)) == 0
    output = capsys.readouterr().out

    assert "Required edits: incomplete; not saved" in output
    source_id = os.path.normcase(str(folder.resolve()))
    store = ResultStore(tmp_path / "app" / "results", atomic_rename_supported=True)
    assert (
        store.selection(_key("edit-basis", _context("video-games", source_id))) is None
    )


@pytest.mark.parametrize(
    "arguments",
    [
        ["--keep", "ABCDEF123456"],
        ["--keep", "12345678901g"],
        ["--censor", "0123456789ab", "--reset", "0123456789ab"],
    ],
)
def test_choice_id_validation_and_conflicts_are_argparse_errors(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    arguments: list[str],
) -> None:
    monkeypatch.setattr(workflow_service, "supports_saved_results", lambda _root: True)
    with pytest.raises(SystemExit) as raised:
        main([str(tmp_path / "game"), *arguments])
    assert raised.value.code == 2


def test_choice_option_requires_saved_results_before_work(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    folder = tmp_path / "game"
    folder.mkdir()
    monkeypatch.setattr(workflow_service, "supports_saved_results", lambda _root: False)

    assert main([str(folder), "--keep", "0123456789ab"]) == 2
    assert "require saved-results support" in capsys.readouterr().out


def test_keep_choice_applies_now_and_on_later_run(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    installed_fake_judge: JudgeAdapter,
) -> None:
    del installed_fake_judge
    _setup(tmp_path, monkeypatch, "bitch")
    folder = tmp_path / "synthetic-installation"
    assert main(_run(folder, tmp_path)) == 0
    first_output = capsys.readouterr().out
    identifier = re.search(r"choice=([0-9a-f]{12})", first_output)
    assert identifier is not None

    assert main([*_run(folder, tmp_path), "--keep", identifier.group(1)]) == 0
    kept_output = capsys.readouterr().out
    assert "user choice=keep" in kept_output
    assert "choices applied=" in kept_output
    assert "words kept by user choice audio" in kept_output

    assert main(_run(folder, tmp_path)) == 0
    later_output = capsys.readouterr().out
    assert "user choice=keep" in later_output
    assert "choices applied=" in later_output


def test_reset_choice_does_not_require_judge(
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
            load=lambda _resolved: (_ for _ in ()).throw(
                RuntimeError("synthetic judge unavailable")
            ),
        ),
    )
    _setup(tmp_path, monkeypatch, "bitch")
    folder = tmp_path / "synthetic-installation"
    # Seed a real choice with the working adapter before disabling the judge.
    monkeypatch.setattr(workflow_service, "phi4_mini_adapter", lambda: adapter)
    assert main(_run(folder, tmp_path)) == 0
    output = capsys.readouterr().out
    identifier = re.search(r"choice=([0-9a-f]{12})", output)
    assert identifier is not None
    assert main([*_run(folder, tmp_path), "--keep", identifier.group(1)]) == 0
    capsys.readouterr()
    monkeypatch.setattr(
        workflow_service,
        "phi4_mini_adapter",
        lambda: replace(
            adapter,
            load=lambda _resolved: (_ for _ in ()).throw(
                RuntimeError("synthetic judge unavailable")
            ),
        ),
    )

    assert main([*_run(folder, tmp_path), "--reset", identifier.group(1)]) == 0
    assert "not completed" in capsys.readouterr().out


@pytest.mark.parametrize("option", ["--censor", "--keep", "--reset"])
def test_unreadable_overrides_are_never_overwritten(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    installed_fake_judge: JudgeAdapter,
    option: str,
) -> None:
    del installed_fake_judge
    _setup(tmp_path, monkeypatch, "bitch")
    folder = tmp_path / "synthetic-installation"
    overrides_path = tmp_path / "app" / OVERRIDES_FILENAME
    overrides_path.parent.mkdir(parents=True)
    original = b"{ invalid override JSON \xff"
    overrides_path.write_bytes(original)

    assert main([*_run(folder, tmp_path), option, "0123456789ab"]) == 1
    output = capsys.readouterr().out
    assert "Contextual choices unreadable" in output
    assert "no choice was changed" in output
    assert "censor, confidence 0.900" in output
    assert "Audio plan " in output
    assert "Filtering coverage" in output
    assert (
        "Required edits: not compared because contextual choices were unavailable."
        in output
    )
    assert "Required edits: first saved" not in output
    assert overrides_path.read_bytes() == original


@pytest.mark.parametrize("option", ["--censor", "--reset"])
def test_unknown_choice_id_exits_one_without_saving_choice(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    installed_fake_judge: JudgeAdapter,
    option: str,
) -> None:
    del installed_fake_judge
    _setup(tmp_path, monkeypatch, "bitch")
    folder = tmp_path / "synthetic-installation"

    assert main([*_run(folder, tmp_path), option, "ffffffffffff"]) == 1
    assert "No " in capsys.readouterr().out
    assert not (tmp_path / "app" / OVERRIDES_FILENAME).exists()


@pytest.mark.parametrize(
    "arguments",
    [
        ["--censor", "0123456789ab", "--keep", "0123456789ab"],
        ["--keep", "bad-id"],
    ],
)
def test_invalid_choice_arguments_create_no_results_or_override_store(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    arguments: list[str],
) -> None:
    monkeypatch.setattr(workflow_service, "supports_saved_results", lambda _root: True)
    with pytest.raises(SystemExit) as raised:
        main(
            [
                str(tmp_path / "missing-game"),
                "--app-root",
                str(tmp_path / "app"),
                *arguments,
            ]
        )
    assert raised.value.code == 2
    assert not (tmp_path / "app" / "results").exists()
    assert not (tmp_path / "app" / OVERRIDES_FILENAME).exists()


@pytest.mark.parametrize("option", ["--censor", "--keep", "--reset"])
def test_unavailable_results_store_refuses_choice_changes(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    installed_fake_judge: JudgeAdapter,
    option: str,
) -> None:
    del installed_fake_judge
    _setup(tmp_path, monkeypatch, "bitch")
    folder = tmp_path / "synthetic-installation"
    results_path = tmp_path / "app" / "results"
    results_path.parent.mkdir(parents=True)
    results_path.write_text("not a result store", encoding="utf-8")

    assert main([*_run(folder, tmp_path), option, "0123456789ab"]) == 1
    output = capsys.readouterr().out
    assert (
        "Saved-results store unavailable; no contextual choice was changed." in output
    )
    assert "No contextual choice found" not in output
    assert not (tmp_path / "app" / OVERRIDES_FILENAME).exists()


def test_failed_choice_write_still_applies_previously_saved_choice(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    installed_fake_judge: JudgeAdapter,
) -> None:
    del installed_fake_judge
    _setup(tmp_path, monkeypatch, "bitch")
    folder = tmp_path / "synthetic-installation"
    assert main(_run(folder, tmp_path)) == 0
    first_output = capsys.readouterr().out
    identifiers = list(
        dict.fromkeys(re.findall(r"choice=([0-9a-f]{12})", first_output))
    )
    assert len(identifiers) > 1
    kept_id, failing_id = identifiers[:2]
    assert main([*_run(folder, tmp_path), "--keep", kept_id]) == 0
    capsys.readouterr()
    overrides_path = tmp_path / "app" / OVERRIDES_FILENAME
    before = overrides_path.read_bytes()

    def fail_write(_root: Path, _records: tuple[object, ...]) -> None:
        raise override_store.ContextualOverrideError("synthetic batch write failure")

    monkeypatch.setattr(override_store, "_write", fail_write)
    assert main([*_run(folder, tmp_path), "--censor", failing_id]) == 1
    output = capsys.readouterr().out
    assert "No censor/keep choice was saved: synthetic batch write failure" in output
    assert "user choice=keep" in output
    assert "Required edits:" in output
    assert overrides_path.read_bytes() == before


def test_changed_source_leaves_saved_keep_inactive_and_judge_censors(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    installed_fake_judge: JudgeAdapter,
) -> None:
    del installed_fake_judge
    _setup(tmp_path, monkeypatch, "bitch")
    folder = tmp_path / "synthetic-installation"
    assert main(_run(folder, tmp_path)) == 0
    first_output = capsys.readouterr().out
    found = re.search(r"choice=([0-9a-f]{12})", first_output)
    assert found is not None
    identifier = found.group(1)
    assert main([*_run(folder, tmp_path), "--keep", identifier]) == 0
    capsys.readouterr()

    source = folder / "synthetic.wav"
    source.write_bytes(source.read_bytes()[:-2] + b"\x01\x00")
    assert main(_run(folder, tmp_path)) == 0
    changed_output = capsys.readouterr().out
    assert f"Choice {identifier}" in changed_output
    assert "not applied" in changed_output
    assert "censor, confidence 0.900" in changed_output
    assert "user choice=keep" not in changed_output
    assert any(
        item.binding.input_sha256.startswith(identifier)
        for item in load_overrides(tmp_path / "app")
    )


def test_second_folder_does_not_reuse_first_folders_choice(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    installed_fake_judge: JudgeAdapter,
) -> None:
    del installed_fake_judge
    _setup(tmp_path, monkeypatch, "bitch")
    first_folder = tmp_path / "synthetic-installation"
    assert main(_run(first_folder, tmp_path)) == 0
    first_output = capsys.readouterr().out
    found = re.search(r"choice=([0-9a-f]{12})", first_output)
    assert found is not None
    identifier = found.group(1)
    assert main([*_run(first_folder, tmp_path), "--keep", identifier]) == 0
    capsys.readouterr()

    second_folder = tmp_path / "second-installation"
    second_folder.mkdir()
    (second_folder / "synthetic.wav").write_bytes(
        (first_folder / "synthetic.wav").read_bytes()
    )
    assert main(_run(second_folder, tmp_path)) == 0
    second_output = capsys.readouterr().out
    assert "judged now " in second_output
    assert "user choice=keep" not in second_output
    assert "choices applied=0; not applied=0" in second_output
    assert f"Choice {identifier}" not in second_output
