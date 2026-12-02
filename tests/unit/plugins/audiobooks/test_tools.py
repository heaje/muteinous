from pathlib import Path

from muteinous.plugins.audiobooks.tools import parse_tool_identity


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
