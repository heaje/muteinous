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
        "Decoders:\n"
        " A..... = Audio\n"
        " ------\n"
        " A....D aac                  AAC (Advanced Audio Coding)\n",
        Path("ffmpeg.exe"),
        "ab" * 32,
    )
    assert result.version_banner == "ffmpeg version 9.1-full_build"
    assert result.flags == frozenset({"gpl", "version3"})
    assert result.aac_decoder


@pytest.mark.parametrize(
    ("listing", "capable"),
    [
        (
            "Decoders:\n A..... = Audio\n ------\n"
            " A....D aac                  AAC (Advanced Audio Coding)\n",
            True,
        ),
        (
            "Decoders:\n A..... = Audio\n ------\n"
            " A....D aac                  AAC (Advanced Audio Coding)\n"
            " A....D aac_fixed            AAC (Advanced Audio Coding) (codec aac)\n"
            " A....D aac_latm             AAC LATM (Advanced Audio Coding LATM syntax)\n",
            True,
        ),
        (
            "Decoders:\n A..... = Audio\n ------\n"
            " A....D aac_latm             AAC LATM (Advanced Audio Coding LATM syntax)\n",
            False,
        ),
        (
            "Decoders:\n A..... = Audio\n ------\n"
            " A....D aac_fixed            AAC (Advanced Audio Coding) (codec aac)\n",
            False,
        ),
        (
            "Decoders:\n V..... = Video\n ------\n"
            " V....D 012v                 Uncompressed 4:2:2 10-bit AAC\n",
            False,
        ),
    ],
    ids=("aac", "aac-family-with-aac", "latm-only", "fixed-only", "non-audio"),
)
def test_parse_aac_capability_uses_audio_decoder_name(
    listing: str, capable: bool
) -> None:
    result = parse_tool_identity(
        "ffmpeg version 9.1\n", listing, Path("ffmpeg"), "ab" * 32
    )

    assert result.aac_decoder is capable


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
            _outcome(b"Decoders:\n A..... = Audio\n ------\n A....D aac AAC decoder\n"),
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
            _outcome(
                b"Decoders:\n V..... = Video\n ------\n V....D h264 H.264 decoder\n"
            ),
        ]
    )
    monkeypatch.setattr(tools, "run_process", lambda *args, **kwargs: next(outcomes))
    with pytest.raises(ToolUnavailable, match="no AAC decoder"):
        identify_tool(executable)


def test_identify_tool_refuses_aac_latm_without_native_aac(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    executable = tmp_path / "ffmpeg"
    executable.write_bytes(b"tool")
    outcomes = iter(
        [
            _outcome(b"ffmpeg version test\n"),
            _outcome(
                b"Decoders:\n A..... = Audio\n ------\n"
                b" A....D aac_latm AAC LATM (Advanced Audio Coding LATM syntax)\n"
            ),
        ]
    )
    monkeypatch.setattr(tools, "run_process", lambda *args, **kwargs: next(outcomes))

    with pytest.raises(ToolUnavailable, match="no AAC decoder"):
        identify_tool(executable)
