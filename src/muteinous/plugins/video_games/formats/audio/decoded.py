"""Readers that retain validated decoder PCM without its output directory."""

from __future__ import annotations

import os
import tempfile
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import BinaryIO, cast

from muteinous.core.audio.pcm import BLOCK_FRAMES, PCMFormat, checked_blocks
from muteinous.core.temporary_space import require_temporary_space, temporary_writes
from muteinous.infrastructure.tools.vgmstream import DecodedWave
from muteinous.plugins.video_games.formats.errors import MalformedFormat, ReadCancelled

_VGMSTREAM_NATIVE_PREFIXES = (
    "wwise-",
    "fsb-",
    "fmod-",
    "unity-",
    "isb-",
    "sead-",
)


def is_vgmstream_native_encoding(encoding: str) -> bool:
    """Recognize encodings assigned by the vgmstream-backed audio readers."""
    return encoding.startswith(_VGMSTREAM_NATIVE_PREFIXES)


class DecodedPCMReader:
    """Copy decoded PCM to a private file, then expose bounded blocks."""

    def __init__(
        self,
        decoded: DecodedWave,
        native_encoding: str,
        cancelled: Callable[[], bool] | None = None,
    ) -> None:
        self._info = decoded.pcm
        self._loop = decoded.loop
        self._encoding = native_encoding
        self._cancelled = cancelled
        size = self._info.frames * self._info.frame_bytes
        require_temporary_space(size)
        self._pcm: BinaryIO | None = None
        try:
            self._pcm = self._take_output(decoded.path, decoded.data_offset)
            if self._pcm is None:
                with temporary_writes():
                    self._pcm = cast(BinaryIO, tempfile.TemporaryFile())
                with temporary_writes():
                    with decoded.path.open("rb") as source:
                        source.seek(decoded.data_offset)
                        remaining = size
                        while remaining:
                            if cancelled is not None and cancelled():
                                raise ReadCancelled("decoded PCM read cancelled")
                            block = source.read(min(64 * 1024, remaining))
                            if not block:
                                raise MalformedFormat("truncated decoded PCM")
                            assert self._pcm is not None
                            self._pcm.write(block)
                            remaining -= len(block)
                assert self._pcm is not None
                self._pcm.seek(0)
            else:
                self._pcm.seek(0, os.SEEK_END)
                if self._pcm.tell() < size:
                    raise MalformedFormat("truncated decoded PCM")
                self._pcm.seek(0)
                self._pcm.seek(decoded.data_offset)
        except BaseException:
            if self._pcm is not None:
                with temporary_writes():
                    self._pcm.close()
            raise

    @staticmethod
    def _take_output(path: Path, offset: int) -> BinaryIO | None:
        if not hasattr(tempfile, "mkstemp"):
            return None
        name = None
        try:
            fd, name = tempfile.mkstemp(prefix="muteinous-pcm-")
            os.close(fd)
            os.replace(path, name)
            if os.name == "nt":
                fd = os.open(name, os.O_RDWR | os.O_TEMPORARY | os.O_BINARY)
                stream = os.fdopen(fd, "r+b")
                stream.seek(offset)
                return stream
            stream = open(name, "r+b")
            os.unlink(name)
            stream.seek(offset)
            return stream
        except OSError:
            if name is not None:
                try:
                    os.unlink(name)
                except OSError:
                    pass
            return None

    @property
    def info(self) -> PCMFormat:
        return self._info

    @property
    def loop(self) -> tuple[int, int] | None:
        return self._loop

    @property
    def native_encoding(self) -> str:
        return self._encoding

    def blocks(self) -> Iterator[bytes]:
        assert self._pcm is not None
        pcm = self._pcm

        def read_blocks() -> Iterator[bytes]:
            remaining = self._info.frames
            while remaining:
                if self._cancelled is not None and self._cancelled():
                    raise ReadCancelled("decoded PCM read cancelled")
                count = min(BLOCK_FRAMES, remaining) * self._info.frame_bytes
                block = pcm.read(count)
                if len(block) != count:
                    raise MalformedFormat("truncated decoded PCM")
                remaining -= count // self._info.frame_bytes
                yield block

        return checked_blocks(self._info, read_blocks())

    def close(self) -> None:
        if self._pcm is not None:
            with temporary_writes():
                self._pcm.close()
