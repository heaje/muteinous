"""Private bank staging and vgmstream-backed subsong access."""

from __future__ import annotations

import tempfile
from collections.abc import Callable
from pathlib import Path
from typing import BinaryIO

from muteinous.core.audio.limits import DEFAULT_LIMITS, describe_limit
from muteinous.core.temporary_space import (
    raise_if_temporary_space_exhausted,
    require_temporary_space,
    temporary_writes,
)
from muteinous.infrastructure.tools import (
    ToolCancelled,
    ToolError,
    ToolLimitExceeded,
    ToolUnavailable,
)
from muteinous.infrastructure.tools.vgmstream import VgmstreamDecoder
from muteinous.plugins.video_games.formats.audio.base import (
    AudioReader,
    StageBank,
    StagedBank,
)
from muteinous.plugins.video_games.formats.audio.decoded import DecodedPCMReader
from muteinous.plugins.video_games.formats.audio.reading import (
    SeekableSource,
    copy_exact,
)
from muteinous.plugins.video_games.formats.audio.temporary import (
    create_directory,
    remove_directory,
    temporary_directory,
)
from muteinous.plugins.video_games.formats.errors import (
    DecoderUnavailable,
    MalformedFormat,
    ReadCancelled,
    UnsupportedFormat,
)

MAX_BANK_SOUNDS = 200_000


def encoding_slug(value: str) -> str:
    parts: list[str] = []
    separator = True
    for character in value.lower():
        if character.isalnum():
            parts.append(character)
            separator = False
        elif not separator:
            parts.append("-")
            separator = True
    return "".join(parts).rstrip("-")


def decoder_instance(
    factory: Callable[[], VgmstreamDecoder] | None,
) -> VgmstreamDecoder:
    if factory is None:
        raise DecoderUnavailable("vgmstream r2168 is unavailable")
    try:
        return factory()
    except ToolUnavailable as error:
        raise DecoderUnavailable(str(error)) from error


class StagedVgmstreamBank(StagedBank):
    """A staged, exact bank copy that can be queried concurrently."""

    def __init__(
        self,
        stream: SeekableSource,
        size: int,
        extension: str,
        format_id: str,
        decoder: Callable[[], VgmstreamDecoder] | None,
        observe: Callable[[bytes], None] | None,
        cancelled: Callable[[], bool] | None,
        *,
        max_bytes: int,
        before_open: (
            Callable[[Path, int, Callable[[], bool] | None], None] | None
        ) = None,
    ) -> None:
        if size > max_bytes:
            raise UnsupportedFormat(
                f"bank exceeds the {describe_limit(max_bytes)} limit"
            )
        self._tool = decoder_instance(decoder)
        self._directory: tempfile.TemporaryDirectory[str] | None = create_directory()
        self.path = Path(self._directory.name) / f"media{extension}"
        self.format_id = format_id
        self._before_open = before_open
        try:

            def check() -> None:
                if cancelled is not None and cancelled():
                    raise ReadCancelled("bank staging cancelled")

            require_temporary_space(size)
            with temporary_writes():
                copy_exact(
                    stream,
                    size,
                    self.path,
                    observe=observe,
                    check=check,
                    short="short bank source",
                    long="long bank source",
                )
        except BaseException:
            self.close()
            raise

    def count(self, *, cancelled: Callable[[], bool] | None = None) -> int:
        with temporary_directory() as directory:
            try:
                count = self._tool.subsong_count(
                    self.path, Path(directory), cancelled=cancelled
                )
            except ToolCancelled as error:
                raise ReadCancelled(str(error)) from error
            except ToolUnavailable as error:
                raise DecoderUnavailable(str(error)) from error
            except ToolLimitExceeded as error:
                raise UnsupportedFormat(str(error)) from error
            except ToolError as error:
                raise_if_temporary_space_exhausted()
                raise MalformedFormat(str(error)) from error
        if count > MAX_BANK_SOUNDS:
            raise UnsupportedFormat("subsong count exceeds supported limit")
        return count

    def open(
        self, index: int, *, cancelled: Callable[[], bool] | None = None
    ) -> AudioReader:
        if isinstance(index, bool) or not 1 <= index <= MAX_BANK_SOUNDS:
            raise UnsupportedFormat("invalid subsong index")
        if cancelled is not None and cancelled():
            raise ReadCancelled("bank decoding cancelled")
        if self._before_open is not None:
            self._before_open(self.path, index, cancelled)
        with temporary_directory() as directory:
            try:
                decoded = self._tool.decode(
                    self.path, Path(directory), subsong=index, cancelled=cancelled
                )
                return DecodedPCMReader(
                    decoded,
                    f"{self.format_id}-{encoding_slug(decoded.encoding)}",
                    cancelled,
                )
            except ToolCancelled as error:
                raise ReadCancelled(str(error)) from error
            except ToolUnavailable as error:
                raise DecoderUnavailable(str(error)) from error
            except ToolLimitExceeded as error:
                raise UnsupportedFormat(str(error)) from error
            except ToolError as error:
                raise_if_temporary_space_exhausted()
                raise MalformedFormat(str(error)) from error

    def close(self) -> None:
        if self._directory is not None:
            remove_directory(self._directory)
            self._directory = None


def bank_stage(
    extension: str,
    format_id: str,
    decoder: Callable[[], VgmstreamDecoder] | None,
    max_bytes: int = DEFAULT_LIMITS.max_bank_bytes,
) -> StageBank:
    """Build staging for banks that need no check before staging."""

    def stage(
        stream: BinaryIO,
        size: int,
        *,
        cancelled: Callable[[], bool] | None = None,
    ) -> StagedVgmstreamBank:
        return StagedVgmstreamBank(
            stream,
            size,
            extension,
            format_id,
            decoder,
            None,
            cancelled,
            max_bytes=max_bytes,
        )

    return stage


def refuse_whole_bank_reader(
    stream: BinaryIO,
    size: int,
    *,
    observe: Callable[[bytes], None] | None = None,
    cancelled: Callable[[], bool] | None = None,
) -> AudioReader:
    """Reject whole-file reads for bank formats."""
    raise UnsupportedFormat("bank formats do not have a whole-file reader")
