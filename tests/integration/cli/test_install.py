"""Synthetic end-to-end checks for the install command."""

import os
import sys
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Callable, cast

import pytest

from muteinous.cli import install as cli
from muteinous.core.filtering.settings import CustomEntry, GlobalSettings
from muteinous.core.speech.stages import Cancelled, Recognition, Samples
from muteinous.infrastructure.inference.pipeline import SpeechPlan
from muteinous.infrastructure.installation import (
    FileState,
    Installer,
)
from muteinous.infrastructure.installation.guards import GameSystem, WindowsGameSystem
from muteinous.infrastructure.persistence.censorship_settings import (
    UserConfiguration,
    save_configuration,
)
from muteinous.infrastructure.platform import durable_files
from muteinous.workflow import service as workflow_service
from muteinous.workflow.prepare import BlockedLine, LineBlock, PrepareScope
from muteinous.workflow.service import GameSession
from tests.integration.cli import test_diagnose as diagnose_helpers
from tests.integration.installation.helpers import FakeSystem, snapshot
from tests.support.scanning import write_wav
from tests.support.speech import FakeAligner, FakeRecognizer, speech_pipeline

pytestmark = pytest.mark.portable


@pytest.mark.parametrize(
    "option",
    ("--experimental-wwise-vorbis", "--ignore-unsearched-archives"),
)
@pytest.mark.parametrize("action", ("verify", "restore"))
def test_wwise_options_are_plan_apply_only(
    tmp_path: Path, option: str, action: str
) -> None:
    with pytest.raises(SystemExit) as error:
        cli.main([action, str(tmp_path), option])
    assert error.value.code == 2


class ByLevelRecognizer(FakeRecognizer):
    def recognize(self, samples: Samples, cancelled: Cancelled) -> Recognition:
        del cancelled
        if float(samples.mean()) > 0.25:
            return Recognition("hello", ("hello",))
        return Recognition("ordinary words", ("ordinary", "words"))


def _system() -> GameSystem:
    return WindowsGameSystem() if os.name == "nt" else FakeSystem()


def _args(
    action: str, folder: Path, root: Path, *, explicit_app: bool = True
) -> list[str]:
    args = [action, str(folder)]
    if explicit_app:
        args += ["--app-root", str(root / "app")]
    return args + [
        "--models-root",
        str(root / "models"),
        "--tools-root",
        str(root / "tools"),
    ]


def _setup(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    *,
    system: GameSystem | None = None,
) -> tuple[Path, tuple[str, ...], dict[str, bytes]]:
    folder = tmp_path / "g"
    folder.mkdir()
    (folder / "muteinous-synthetic-test.exe").write_bytes(b"synthetic program")
    originals: dict[str, bytes] = {}
    for name, data in (
        ("one.wav", bytes([255]) * 32000),
        ("two.wav", bytes([255]) * 32000),
        ("plain.wav", bytes([128]) * 32000),
    ):
        originals[name] = write_wav(folder / name, data=data)
    pipe = speech_pipeline(ByLevelRecognizer(), FakeAligner())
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
    factory = cast(
        Callable[[Path, pytest.MonkeyPatch], object],
        getattr(diagnose_helpers.installed_fake_judge, "__wrapped__"),
    )
    adapter = factory(tmp_path, monkeypatch)
    monkeypatch.setattr(workflow_service, "phi4_mini_adapter", lambda: adapter)
    save_configuration(
        tmp_path / "app",
        UserConfiguration(
            GlobalSettings(custom_entries=(CustomEntry("custom.hello", "hello"),))
        ),
    )
    service = workflow_service.WorkflowService(
        tmp_path / "app", tmp_path / "models", tmp_path / "tools"
    )
    session = service.open(folder)
    review = session.scan()
    service.close()
    chosen = tuple(
        sorted(
            item.id
            for item in review.scan.segments
            if item.id.endswith(("one.wav", "two.wav"))
        )
    )
    monkeypatch.setattr(
        cli,
        "Installer",
        lambda app: Installer(
            app,
            system=system if system is not None else FakeSystem(),
            recheck_seconds=0,
        ),
    )
    monkeypatch.setattr(sys, "stdin", SimpleNamespace(isatty=lambda: True))
    return folder, chosen, originals


def _answer(monkeypatch: pytest.MonkeyPatch, *answers: str) -> None:
    iterator = iter(answers)
    monkeypatch.setattr("builtins.input", lambda _prompt="": next(iterator))


def test_end_to_end_apply_verify_rescan_restore(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    folder, chosen, originals = _setup(tmp_path, monkeypatch, system=_system())
    before = snapshot(folder)
    assert cli.main(_args("plan", folder, tmp_path) + ["--only", chosen[0]]) == 0
    plan_output = capsys.readouterr().out
    assert chosen[0] in plan_output and "PARTIAL censorship" in plan_output
    _answer(monkeypatch, "apply", "accept")
    assert cli.main(_args("apply", folder, tmp_path) + ["--only", chosen[0]]) == 0
    apply_output = capsys.readouterr().out
    assert "Type apply" in apply_output and "Type accept" in apply_output
    assert (
        apply_output.index("Prepared files")
        < apply_output.index("Type apply")
        < apply_output.index("Experimental: game acceptance")
    )
    assert "To undo, run python -m muteinous.cli.install restore '" in apply_output
    status = Installer(tmp_path / "app", system=cast(Any, _system())).verify(folder)
    changed = {
        item.destination for item in status.files if item.state is FileState.INSTALLED
    }
    assert changed == {chosen[0].removeprefix("wav:")}
    assert all(
        item.original_available
        for item in status.files
        if item.state is FileState.INSTALLED
    )
    verify_code = cli.main(_args("verify", folder, tmp_path))
    verify_output = capsys.readouterr().out
    assert verify_code == 0
    assert "State: INSTALLED" in verify_output
    assert (
        "Matches current settings and word lists for the chosen lines; no change "
        "found in files that could hold speech since the saved scan."
    ) in verify_output
    update_voice = folder / "new-voice.wav"
    update_voice.write_bytes((folder / chosen[0].removeprefix("wav:")).read_bytes())
    assert cli.main(_args("verify", folder, tmp_path)) == 1
    changed_output = capsys.readouterr().out
    assert "files that could hold speech changed since the saved scan" in changed_output
    assert update_voice.name in changed_output
    update_voice.unlink()
    service = workflow_service.WorkflowService(
        tmp_path / "app", tmp_path / "models", tmp_path / "tools"
    )
    session = service.open(folder)
    session.scan()
    service.close()
    assert cli.main(_args("verify", folder, tmp_path)) == 0
    capsys.readouterr()
    _answer(monkeypatch, "restore")
    assert cli.main(_args("restore", folder, tmp_path)) == 0
    restore_output = capsys.readouterr().out
    assert "Original contents are back" in restore_output
    assert snapshot(folder) == before
    assert all(
        path.read_bytes() == data
        for name, data in originals.items()
        for path in (folder / name,)
    )


def test_plan_and_apply_refuse_added_speech_file_after_scan(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    folder, _chosen, _originals = _setup(tmp_path, monkeypatch)
    added = folder / "new-voice.wav"
    added.write_bytes((folder / "one.wav").read_bytes())
    for action in ("plan", "apply"):
        assert cli.main(_args(action, folder, tmp_path)) == 1
        output = capsys.readouterr().out
        assert "Files that could hold speech were added, changed or removed" in output
        assert added.name in output
        assert "Run diagnose again before planning or applying." in output


def test_apply_and_restore_require_terminal(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    folder, _, _ = _setup(tmp_path, monkeypatch)
    monkeypatch.setattr(sys, "stdin", SimpleNamespace(isatty=lambda: False))
    assert cli.main(_args("apply", folder, tmp_path)) == 2
    assert "interactive terminal" in capsys.readouterr().out
    assert cli.main(_args("restore", folder, tmp_path)) == 2
    assert "interactive terminal" in capsys.readouterr().out


def test_plan_and_apply_explain_unsupported_saved_results(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    folder = tmp_path / "g"
    folder.mkdir()
    monkeypatch.setattr(
        workflow_service, "saved_results_problem", lambda _root: "test volume refused."
    )
    monkeypatch.setattr(sys, "stdin", SimpleNamespace(isatty=lambda: True))
    expected = "This system does not save results, so plan and apply cannot work here."
    assert cli.main(_args("plan", folder, tmp_path)) == 1
    output = capsys.readouterr().out
    assert expected in output
    assert "test volume refused." in output
    assert cli.main(_args("apply", folder, tmp_path)) == 1
    output = capsys.readouterr().out
    assert expected in output
    assert "test volume refused." in output
    assert "Windows with a local NTFS app folder" in output


def test_plan_and_verify_interruption_are_plain_and_exit_130(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    folder, _, _ = _setup(tmp_path, monkeypatch)

    def interrupted_review(_session: GameSession) -> None:
        raise KeyboardInterrupt

    monkeypatch.setattr(GameSession, "review", interrupted_review)
    assert cli.main(_args("plan", folder, tmp_path)) == 130
    assert capsys.readouterr().out.strip() == "Interrupted."

    monkeypatch.setattr(
        cli,
        "Installer",
        lambda _app: SimpleNamespace(
            verify=lambda _folder: (_ for _ in ()).throw(KeyboardInterrupt)
        ),
    )
    assert cli.main(_args("verify", folder, tmp_path)) == 130
    assert capsys.readouterr().out.strip() == "Interrupted."


def test_declining_apply_does_not_change_game(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    folder, chosen, _ = _setup(tmp_path, monkeypatch)
    before = snapshot(folder)
    _answer(monkeypatch, "no")
    assert cli.main(_args("apply", folder, tmp_path) + ["--only", chosen[0]]) == 1
    assert "declined" in capsys.readouterr().out
    assert snapshot(folder) == before


def test_declining_confirmation_does_not_change_game(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    folder, chosen, _ = _setup(tmp_path, monkeypatch)
    before = snapshot(folder)
    _answer(monkeypatch, "apply", "no")
    assert cli.main(_args("apply", folder, tmp_path) + ["--only", chosen[0]]) == 1
    output = capsys.readouterr().out
    assert "Experimental: game acceptance and playback are unverified" in output
    assert snapshot(folder) == before


def test_only_no_edit_is_reported_and_unknown_selector_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    folder, chosen, _ = _setup(tmp_path, monkeypatch)
    plain = next(item for item in ("wav:plain.wav",) if item)
    assert cli.main(_args("plan", folder, tmp_path) + ["--only", plain]) == 1
    assert "Chosen lines with nothing to censor" in capsys.readouterr().out
    assert cli.main(_args("plan", folder, tmp_path) + ["--only", "missing.wav"]) == 2
    assert "Unknown selector" in capsys.readouterr().out
    assert chosen


def test_left_out_censorable_is_listed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    folder, chosen, _ = _setup(tmp_path, monkeypatch)
    assert cli.main(_args("plan", folder, tmp_path) + ["--leave-out", chosen[0]]) == 0
    output = capsys.readouterr().out
    assert f"{chosen[0]}: would otherwise be censored" in output


def test_blocked_line_and_leave_out_blocked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    folder, chosen, _ = _setup(tmp_path, monkeypatch)
    real_scope = GameSession.scope
    blocked_id = chosen[0]

    def blocked_scope(
        session: GameSession, review: object, exclude: frozenset[str] = frozenset()
    ) -> object:
        result = real_scope(session, cast(Any, review), exclude)
        if exclude:
            return result
        assert isinstance(result, PrepareScope)
        return PrepareScope(
            tuple(item for item in result.changing if item != blocked_id),
            (BlockedLine(blocked_id, (LineBlock.UNALIGNED,)),),
            result.excluded,
            result.warnings,
        )

    monkeypatch.setattr(GameSession, "scope", blocked_scope)
    assert cli.main(_args("plan", folder, tmp_path)) == 1
    output = capsys.readouterr().out
    assert "Blocking lines:" in output and "word timing is not aligned" in output
    assert "--leave-out-blocked" in output
    _answer(monkeypatch, "apply", "accept")
    assert cli.main(_args("apply", folder, tmp_path) + ["--leave-out-blocked"]) == 0
    output = capsys.readouterr().out
    assert "PARTIAL censorship" in output
    assert "Installed successfully" in output


def test_word_list_change_reports_out_of_date(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    folder, chosen, _ = _setup(tmp_path, monkeypatch)
    _answer(monkeypatch, "apply", "accept")
    assert cli.main(_args("apply", folder, tmp_path) + ["--only", chosen[0]]) == 0
    capsys.readouterr()
    save_configuration(
        tmp_path / "app",
        UserConfiguration(
            GlobalSettings(custom_entries=(CustomEntry("custom.hello", "ordinary"),))
        ),
    )
    assert cli.main(_args("verify", folder, tmp_path)) == 1
    assert "OUT OF DATE" in capsys.readouterr().out


def test_interrupted_apply_and_restore_recover(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    folder, chosen, _ = _setup(tmp_path, monkeypatch)
    before = snapshot(folder)
    replace = durable_files.replace
    interrupted = False

    def break_after_game_replace(source: Path, destination: Path) -> None:
        nonlocal interrupted
        replace(source, destination)
        if (
            destination.parent == folder
            and destination.suffix == ".wav"
            and not interrupted
        ):
            interrupted = True
            raise KeyboardInterrupt

    monkeypatch.setattr(durable_files, "replace", break_after_game_replace)
    _answer(monkeypatch, "apply", "accept")
    assert cli.main(_args("apply", folder, tmp_path) + ["--only", chosen[0]]) == 130
    assert interrupted
    assert "incomplete; run restore" in capsys.readouterr().out
    assert cli.main(_args("verify", folder, tmp_path)) == 1
    assert "State: INCOMPLETE" in capsys.readouterr().out
    assert cli.main(_args("apply", folder, tmp_path) + ["--only", chosen[0]]) == 1
    assert "restore first" in capsys.readouterr().out.lower()
    monkeypatch.setattr(durable_files, "replace", replace)
    _answer(monkeypatch, "restore")
    assert cli.main(_args("restore", folder, tmp_path)) == 0
    capsys.readouterr()
    assert snapshot(folder) == before


def test_interrupted_restore_can_be_retried(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    folder, chosen, _ = _setup(tmp_path, monkeypatch)
    _answer(monkeypatch, "apply", "accept")
    assert cli.main(_args("apply", folder, tmp_path) + ["--only", chosen[0]]) == 0
    capsys.readouterr()
    replace = durable_files.replace
    interrupted = False

    def break_restore(source: Path, destination: Path) -> None:
        nonlocal interrupted
        replace(source, destination)
        if (
            destination.parent == folder
            and destination.suffix == ".wav"
            and not interrupted
        ):
            interrupted = True
            raise KeyboardInterrupt

    monkeypatch.setattr(durable_files, "replace", break_restore)
    _answer(monkeypatch, "restore")
    assert cli.main(_args("restore", folder, tmp_path)) == 130
    assert "Restore interrupted" in capsys.readouterr().out
    monkeypatch.setattr(durable_files, "replace", replace)
    _answer(monkeypatch, "restore")
    assert cli.main(_args("restore", folder, tmp_path)) == 0
    assert "Original contents are back" in capsys.readouterr().out
