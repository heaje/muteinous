"""Explicitly selected multimedia-tool identity and capability inspection."""

from __future__ import annotations

import hashlib
import re
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from muteinous.infrastructure.inference.execution import run_process


class ToolUnavailable(RuntimeError):
    """A selected external tool cannot provide the required decode capability."""


@dataclass(frozen=True, slots=True)
class ToolIdentity:
    path: Path
    sha256: str
    version_banner: str
    configuration_line: str
    flags: frozenset[str]
    aac_decoder: bool


def parse_tool_identity(
    version_text: str, decoders_text: str, path: Path, sha256: str
) -> ToolIdentity:
    """Extract stable identity evidence from captured FFmpeg command output."""
    lines = version_text.splitlines()
    version = next((line.strip() for line in lines if line.strip()), "")
    config = next(
        (line.strip() for line in lines if line.lstrip().startswith("configuration:")),
        "",
    )
    flags = frozenset(
        flag
        for option in re.findall(r"--enable-([A-Za-z0-9_-]+)", config)
        for flag in (option.casefold(),)
        if flag in {"gpl", "version3", "nonfree"}
    )
    aac = any(
        (match := re.match(r"^\s*(\S{6})\s+(\S+)\s+", line))
        and match.group(1)[0].casefold() == "a"
        and match.group(2) == "aac"
        for line in decoders_text.splitlines()
    )
    return ToolIdentity(path, sha256, version, config, flags, aac)


def identify_tool(
    path: Path, *, cancelled: Callable[[], bool] = lambda: False
) -> ToolIdentity:
    """Hash and query an explicitly selected executable; never search PATH."""
    if not path.is_absolute() or not path.is_file():
        raise ToolUnavailable("Selected tool must be an absolute existing file")
    try:
        digest = hashlib.sha256()
        with path.open("rb") as stream:
            while block := stream.read(256 * 1024):
                digest.update(block)
    except OSError as error:
        raise ToolUnavailable(str(error)) from error

    outputs: list[str] = []
    for args in (("-version",), ("-hide_banner", "-decoders")):
        outcome = run_process(
            [str(path), *args], cwd=path.parent, cancelled=cancelled, timeout=30
        )
        if (
            outcome.launch_error
            or outcome.exit_code != 0
            or outcome.cancelled
            or outcome.timed_out
        ):
            raise ToolUnavailable(
                outcome.launch_error or "Tool capability query failed"
            )
        outputs.append((outcome.stdout + outcome.stderr).decode("utf-8", "replace"))
    identity = parse_tool_identity(outputs[0], outputs[1], path, digest.hexdigest())
    if not identity.aac_decoder:
        raise ToolUnavailable("Selected tool has no AAC decoder")
    return identity
