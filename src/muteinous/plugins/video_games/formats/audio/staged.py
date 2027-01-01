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
    temporary_space_shortfall,
    temporary_writes,
)
from muteinous.infrastructure.tools import (
    ToolCancelled,
    ToolError,
    ToolLimitExceeded,
    ToolUnavailable,
)
from muteinous.infrastructure.tools.vgmstream import (
    BATCH_OUTPUT_BUDGET,
    DecodedWave,
    VgmstreamDecoder,
)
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
    DecodeFailed,
    DecoderUnavailable,
    MalformedFormat,
    ReadCancelled,
    SkippedContent,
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
    """A staged bank queried by one scan thread after count()."""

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
        known_count: Callable[[Path, Callable[[], bool] | None], int | None]
        | None = None,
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
        self._known_count = known_count
        self._first: (
            tuple[tempfile.TemporaryDirectory[str] | None, DecodedWave | ToolError]
            | None
        ) = None
        self._batch: tempfile.TemporaryDirectory[str] | None = None
        self._batch_results: dict[int, DecodedWave] = {}
        self._batch_range: tuple[int, int] | None = None
        self._batch_disabled = False
        self._last_open: int | None = None
        self._total: int | None = None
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

    def count(
        self, *, cancelled: Callable[[], bool] | None = None, first_needed: bool = False
    ) -> int:
        if self._known_count is not None:
            try:
                count = self._known_count(self.path, cancelled)
            except MalformedFormat, UnsupportedFormat, OSError:
                count = None
            if count is not None:
                if count > MAX_BANK_SOUNDS:
                    raise UnsupportedFormat("subsong count exceeds supported limit")
                self._total = count
                return count
        first_error: ToolError | None = None
        if first_needed:
            try:
                if self._before_open is not None:
                    self._before_open(self.path, 1, cancelled)
            except MalformedFormat, UnsupportedFormat, SkippedContent, OSError:
                first_needed = False
            if first_needed:
                directory = create_directory()
                keep = False
                try:
                    try:
                        decoded = self._tool.decode(
                            self.path,
                            Path(directory.name),
                            subsong=1,
                            cancelled=cancelled,
                        )
                    except ToolCancelled as error:
                        raise ReadCancelled(str(error)) from error
                    except ToolUnavailable as error:
                        raise DecoderUnavailable(str(error)) from error
                    except ToolLimitExceeded as error:
                        first_error = error
                    except ToolError as error:
                        raise_if_temporary_space_exhausted()
                        first_error = error
                    else:
                        if decoded.subsong_total is not None:
                            count = decoded.subsong_total
                            if count > MAX_BANK_SOUNDS:
                                raise UnsupportedFormat(
                                    "subsong count exceeds supported limit"
                                )
                            self._first = (directory, decoded)
                            keep = True
                            self._total = count
                            return count
                finally:
                    if not keep:
                        remove_directory(directory)
        with temporary_directory() as count_directory:
            try:
                count = self._tool.subsong_count(
                    self.path, Path(count_directory), cancelled=cancelled
                )
            except ToolCancelled as error:
                raise ReadCancelled(str(error)) from error
            except ToolUnavailable as error:
                raise DecoderUnavailable(str(error)) from error
            except ToolLimitExceeded as error:
                raise UnsupportedFormat(str(error)) from error
            except ToolError as error:
                raise_if_temporary_space_exhausted()
                raise DecodeFailed(str(error)) from error
        if count > MAX_BANK_SOUNDS:
            raise UnsupportedFormat("subsong count exceeds supported limit")
        self._total = count
        if first_error is not None:
            self._first = (None, first_error)
        return count

    def open(
        self, index: int, *, cancelled: Callable[[], bool] | None = None
    ) -> AudioReader:
        if isinstance(index, bool) or not 1 <= index <= MAX_BANK_SOUNDS:
            raise UnsupportedFormat("invalid subsong index")
        if cancelled is not None and cancelled():
            raise ReadCancelled("bank decoding cancelled")
        sequential = self._last_open == index - 1
        self._last_open = index
        if self._before_open is not None:
            self._before_open(self.path, index, cancelled)
        first = self._first if index == 1 else None
        if first is not None:
            self._first = None
            directory, value = first
            if directory is None:
                assert isinstance(value, ToolError)
                error = value
                if isinstance(error, ToolLimitExceeded):
                    raise UnsupportedFormat(str(error)) from error
                raise_if_temporary_space_exhausted()
                raise DecodeFailed(str(error)) from error
            else:
                assert isinstance(value, DecodedWave)
                try:
                    return DecodedPCMReader(
                        value,
                        f"{self.format_id}-{encoding_slug(value.encoding)}",
                        cancelled,
                    )
                finally:
                    remove_directory(directory)
        in_attempted_range = (
            self._batch_range is not None
            and self._batch_range[0] <= index <= self._batch_range[1]
        )
        if (
            self._total is not None
            and sequential
            and index < self._total
            and not self._batch_disabled
            and not in_attempted_range
            and temporary_space_shortfall(BATCH_OUTPUT_BUDGET) is None
        ):
            if self._batch is not None:
                remove_directory(self._batch)
                self._batch = None
                self._batch_results.clear()
            last = min(index + 31, self._total)
            self._batch_range = (index, last)
            directory = create_directory()
            try:
                results = self._tool.decode_range(
                    self.path,
                    Path(directory.name),
                    index,
                    last,
                    cancelled=cancelled,
                )
            except ToolCancelled as error:
                remove_directory(directory)
                raise ReadCancelled(str(error)) from error
            except ToolUnavailable as error:
                remove_directory(directory)
                raise DecoderUnavailable(str(error)) from error
            except OSError, ToolError:
                remove_directory(directory)
                self._batch_disabled = True
            else:
                if not results:
                    remove_directory(directory)
                    self._batch_disabled = True
                else:
                    self._batch = directory
                    self._batch_results = results
        batch_value = self._batch_results.pop(index, None)
        if batch_value is not None and self._batch is not None:
            directory = self._batch
            try:
                reader = DecodedPCMReader(
                    batch_value,
                    f"{self.format_id}-{encoding_slug(batch_value.encoding)}",
                    cancelled,
                )
            finally:
                try:
                    batch_value.path.unlink()
                except OSError:
                    pass
            if not self._batch_results:
                remove_directory(directory)
                self._batch = None
            return reader
        with temporary_directory() as decode_directory:
            try:
                decoded = self._tool.decode(
                    self.path,
                    Path(decode_directory),
                    subsong=index,
                    cancelled=cancelled,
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
                raise DecodeFailed(str(error)) from error

    def close(self) -> None:
        if self._first is not None and self._first[0] is not None:
            remove_directory(self._first[0])
        self._first = None
        if self._batch is not None:
            remove_directory(self._batch)
            self._batch = None
        self._batch_range = None
        self._batch_results.clear()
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
