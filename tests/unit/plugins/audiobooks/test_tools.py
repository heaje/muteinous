import hashlib
from pathlib import Path

import pytest

from muteinous.infrastructure.inference.execution import ExecutionOutcome
from muteinous.plugins.audiobooks import tools
from muteinous.plugins.audiobooks.tools import (
    ToolUnavailable,
    identify_tool,
    parse_tool_identity,
)


def test_parse_ffmpeg_build_identity_and_aac_capability() -> None:
    result = parse_tool_identity(
        "ffmpeg version 9.1-full_build\nconfiguration: --enable-gpl --enable-version3 --enable-libx\n",
        " A..... aac                  AAC (Advanced Audio Coding)\n",
        Path("ffmpeg.exe"),
        "ab" * 32,
    )
    assert result.version_banner == "ffmpeg version 9.1-full_build"
    assert result.flags == frozenset({"gpl", "version3"})
    assert result.aac_decoder


def test_parse_minimal_lgpl_build_without_aac() -> None:
    result = parse_tool_identity(
        "ffmpeg version 7.1\nconfiguration: --enable-shared\n",
        " V..... h264\n",
        Path("ffmpeg"),
        "cd" * 32,
    )
    assert result.flags == frozenset()
    assert not result.aac_decoder


def _outcome(stdout: bytes = b"", exit_code: int = 0) -> ExecutionOutcome:
    return ExecutionOutcome(exit_code, False, False, None, stdout, b"", False, False)


def test_identify_tool_refuses_relative_path_without_process(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        tools, "run_process", lambda *args, **kwargs: pytest.fail("process invoked")
    )
    with pytest.raises(ToolUnavailable, match="absolute existing file"):
        identify_tool(Path("ffmpeg"))


def test_identify_tool_hashes_selected_file_and_queries_without_path_search(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    executable = tmp_path / "selected-ffmpeg"
    contents = b"explicit executable bytes"
    executable.write_bytes(contents)
    calls: list[list[str]] = []
    outcomes = iter(
        [
            _outcome(b"ffmpeg version test\nconfiguration: --enable-shared\n"),
            _outcome(b" A..... aac AAC decoder\n"),
        ]
    )

    def run(argv: list[str], **kwargs: object) -> ExecutionOutcome:
        calls.append(argv)
        return next(outcomes)

    monkeypatch.setattr(tools, "run_process", run)
    identity = identify_tool(executable)
    assert identity.sha256 == hashlib.sha256(contents).hexdigest()
    assert identity.aac_decoder
    assert calls == [
        [str(executable), "-version"],
        [str(executable), "-hide_banner", "-decoders"],
    ]


@pytest.mark.parametrize(
    "outcome",
    [
        ExecutionOutcome(1, False, False, None, b"", b"failure", False, False),
        ExecutionOutcome(None, False, False, "not launched", b"", b"", False, False),
    ],
)
def test_identify_tool_refuses_failed_process(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    outcome: ExecutionOutcome,
) -> None:
    executable = tmp_path / "ffmpeg"
    executable.write_bytes(b"tool")
    monkeypatch.setattr(tools, "run_process", lambda *args, **kwargs: outcome)
    with pytest.raises(
        ToolUnavailable, match="Tool capability query failed|not launched"
    ):
        identify_tool(executable)


def test_identify_tool_refuses_missing_aac_decoder(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    executable = tmp_path / "ffmpeg"
    executable.write_bytes(b"tool")
    outcomes = iter(
        [
            _outcome(b"ffmpeg version test\n"),
            _outcome(b" V..... h264 H.264 decoder\n"),
        ]
    )
    monkeypatch.setattr(tools, "run_process", lambda *args, **kwargs: next(outcomes))
    with pytest.raises(ToolUnavailable, match="no AAC decoder"):
        identify_tool(executable)
