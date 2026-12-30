"""Readers that retain validated decoder PCM without its output directory."""

from __future__ import annotations

import os
import sys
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
        self._pcm: BinaryIO | None = None
        try:
            self._pcm, source_path, moved_path = self._take_output(decoded.path)
            if self._pcm is None:
                try:
                    require_temporary_space(size)
                    with temporary_writes():
                        self._pcm = cast(BinaryIO, tempfile.TemporaryFile())
                    with temporary_writes():
                        with source_path.open("rb") as source:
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
                finally:
                    if moved_path is not None:
                        try:
                            moved_path.unlink()
                        except OSError:
                            pass
                assert self._pcm is not None
                self._pcm.seek(0)
            else:
                if os.fstat(self._pcm.fileno()).st_size < decoded.data_offset + size:
                    raise MalformedFormat("truncated decoded PCM")
                self._pcm.seek(decoded.data_offset)
        except BaseException:
            if self._pcm is not None:
                with temporary_writes():
                    self._pcm.close()
            raise

    @staticmethod
    def _take_output(path: Path) -> tuple[BinaryIO | None, Path, Path | None]:
        name: str | None = None
        current_path = path
        moved_path: Path | None = None
        stream: BinaryIO | None = None
        try:
            fd, name = tempfile.mkstemp(prefix="muteinous-pcm-")
            os.close(fd)
            try:
                os.replace(path, name)
            except OSError:
                os.unlink(name)
                return None, path, None
            current_path = Path(name)
            moved_path = current_path
            if sys.platform == "win32":
                fd = os.open(
                    str(current_path), os.O_RDONLY | os.O_TEMPORARY | os.O_BINARY
                )
                return os.fdopen(fd, "rb"), current_path, moved_path
            stream = open(current_path, "rb")
            current_path.unlink()
            return stream, current_path, None
        except OSError:
            if stream is not None:
                stream.close()
            if name is not None and moved_path is None:
                try:
                    os.unlink(name)
                except OSError:
                    pass
            return None, current_path, moved_path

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
