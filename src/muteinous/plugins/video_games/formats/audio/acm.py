"""Raw Interplay ACM parsing, validation, and bounded decoding."""

from __future__ import annotations

import struct
from collections.abc import Callable, Iterator
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, BinaryIO, cast

from muteinous.core.audio.limits import DEFAULT_LIMITS, AudioLimits, describe_limit
from muteinous.core.audio.pcm import BLOCK_FRAMES, PCMFormat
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
from muteinous.infrastructure.tools.vgmstream import DecodedWave, VgmstreamDecoder
from muteinous.plugins.video_games.formats.audio.base import (
    AudioFormat,
    AudioReader,
    MinimumTemporary,
)
from muteinous.plugins.video_games.formats.audio.decode import (
    create_decoder,
    decode_packet,
    interleaved,
)
from muteinous.plugins.video_games.formats.audio.decoded import DecodedPCMReader
from muteinous.plugins.video_games.formats.audio.reading import copy_exact
from muteinous.plugins.video_games.formats.audio.temporary import temporary_directory
from muteinous.plugins.video_games.formats.errors import (
    DecoderUnavailable,
    MalformedFormat,
    ReadCancelled,
    UnsupportedFormat,
)

MAX_BLOCK_VALUES = 65_536
READ_WINDOW = 64 * 1024
SIGNATURE = b"\x97\x28\x03\x01"


@dataclass(frozen=True, slots=True)
class AcmHeader:
    total: int
    channels: int
    rate: int
    level: int
    rows: int
    raw: bytes


def parse_acm_header(header: bytes) -> AcmHeader:
    if len(header) != 14:
        raise MalformedFormat("Truncated ACM header")
    signature, total, channels, rate, packed = struct.unpack("<4sIHHH", header)
    if signature != SIGNATURE:
        raise MalformedFormat("Invalid ACM signature")
    if not total:
        raise MalformedFormat("ACM sample count is zero")
    if channels not in (1, 2):
        raise UnsupportedFormat("Only mono or stereo ACM is supported")
    if not rate:
        raise MalformedFormat("ACM channels and rate must be nonzero")
    if total % channels:
        raise MalformedFormat("ACM sample count is not channel-aligned")
    level, rows = packed & 0xF, packed >> 4
    if not rows:
        raise MalformedFormat("ACM block has zero rows")
    if rows * (1 << level) > MAX_BLOCK_VALUES:
        raise UnsupportedFormat("ACM block exceeds the supported size cap")
    return AcmHeader(total, channels, rate, level, rows, header)


def check_acm_minimum_size(header: AcmHeader, size: int) -> None:
    cols = 1 << header.level
    block_values = header.rows * cols
    blocks = (header.total + block_values - 1) // block_values
    if blocks * (20 + 5 * cols) > 8 * (size - 14) + 8:
        raise MalformedFormat("ACM stream ended before its sample count")


def decode_acm(
    header_bytes: bytes,
    info: PCMFormat,
    total: int,
    block_values: int,
    chunk: int,
    remaining: int,
    read: Callable[[int], bytes],
    check: Callable[[], None],
) -> Iterator[bytes]:
    decoder = create_decoder("interplayacm", header_bytes, info.rate, info.channels)
    values = bytearray()
    padding = b"\x00" + b"\xff" * (block_values + 2 * chunk)
    produced = emitted = 0

    def packets() -> Iterator[bytes]:
        nonlocal remaining
        while remaining:
            window = read(min(READ_WINDOW, remaining))
            remaining -= len(window)
            for offset in range(0, len(window), chunk):
                yield window[offset : offset + chunk]
        for offset in range(0, len(padding), chunk):
            yield padding[offset : offset + chunk]

    block_bytes = BLOCK_FRAMES * info.frame_bytes
    expected_bytes = total * 2
    for packet in packets():
        check()
        for frame in decode_packet(decoder, packet):
            decoded = interleaved(frame)
            values.extend(decoded)
            produced += len(decoded) // 2
            while (
                len(values) >= block_bytes and emitted + block_bytes <= expected_bytes
            ):
                yield bytes(values[:block_bytes])
                del values[:block_bytes]
                emitted += block_bytes
        if produced >= total:
            break
    if produced < total:
        raise MalformedFormat("ACM stream ended before its sample count")
    required = max(0, expected_bytes - emitted)
    if len(values) < required:
        raise MalformedFormat("ACM stream ended before its sample count")
    if required:
        del values[required:]
        yield bytes(values)
    while remaining:
        count = min(READ_WINDOW, remaining)
        read(count)
        remaining -= count


def check_acm_complete(
    source: Path, header: AcmHeader, cancelled: Callable[[], bool] | None
) -> None:
    payload_size = source.stat().st_size - 14
    acc = nbits = used = 0

    def check_cancelled() -> None:
        if cancelled is not None and cancelled():
            raise ReadCancelled("ACM decoding cancelled")

    with source.open("rb") as stream:
        stream.seek(14)
        chunk = b""
        chunk_pos = 0

        def take(width: int) -> int:
            nonlocal acc, nbits, used, chunk, chunk_pos
            while nbits < width:
                word = bytearray()
                while len(word) < 8:
                    if chunk_pos == len(chunk):
                        check_cancelled()
                        chunk = stream.read(READ_WINDOW)
                        chunk_pos = 0
                        if not chunk:
                            break
                    amount = min(8 - len(word), len(chunk) - chunk_pos)
                    word.extend(chunk[chunk_pos : chunk_pos + amount])
                    chunk_pos += amount
                acc |= int.from_bytes(word, "little") << nbits
                nbits += 64
            value = acc & ((1 << width) - 1)
            acc >>= width
            nbits -= width
            used += width
            return value

        def variable(index: int) -> None:
            if index == 0:
                return
            if 3 <= index <= 16:
                take(header.rows * index)
                return
            if index in (17, 20, 23, 26):
                row = 0
                while row < header.rows:
                    if take(1) == 0:
                        row += 2
                        continue
                    if index == 17:
                        if take(1):
                            take(1)
                    elif index == 20:
                        if take(1):
                            take(2)
                    elif index == 23:
                        if take(1):
                            take(2 if take(1) else 1)
                    elif take(1):
                        take(3)
                    row += 1
                return
            if index in (18, 21, 24, 27):
                for _ in range(header.rows):
                    if take(1) == 0:
                        continue
                    if index == 18:
                        take(1)
                    elif index == 21:
                        take(2)
                    elif index == 24:
                        take(2 if take(1) else 1)
                    else:
                        take(3)
                return
            if index == 19:
                for _ in range(0, header.rows, 3):
                    if take(5) > 26:
                        raise MalformedFormat("Invalid ACM block")
                return
            if index == 22:
                for _ in range(0, header.rows, 3):
                    if take(7) > 124:
                        raise MalformedFormat("Invalid ACM block")
                return
            if index == 29:
                for _ in range(0, header.rows, 2):
                    if take(7) > 120:
                        raise MalformedFormat("Invalid ACM block")
                return
            raise MalformedFormat(f"Invalid ACM block: filler {index}")

        cols = 1 << header.level
        block = header.rows * cols
        for _ in range((header.total + block - 1) // block):
            check_cancelled()
            take(20)
            for _ in range(cols):
                variable(take(5))
            if used > payload_size * 8 + 8:
                raise MalformedFormat("ACM stream ended before its sample count")


class ACMReader:
    def __init__(
        self,
        stream: BinaryIO,
        size: int,
        *,
        observe: Callable[[bytes], None] | None = None,
        cancelled: Callable[[], bool] | None = None,
        decoder: Callable[[], VgmstreamDecoder] | None = None,
        max_bytes: int = DEFAULT_LIMITS.max_sound_bytes,
    ) -> None:
        if size > max_bytes:
            raise UnsupportedFormat(
                f"ACM media exceeds the {describe_limit(max_bytes)} limit"
            )
        if size < 14:
            raise MalformedFormat("Truncated ACM header")
        with temporary_directory() as directory:
            source = Path(directory) / "media.acm"
            require_temporary_space(size)
            with temporary_writes():
                copy_exact(
                    stream,
                    size,
                    source,
                    observe=observe,
                    check=lambda: self._check(cancelled),
                    short="Short ACM source",
                    long="Long ACM source",
                )
            with source.open("rb") as staged:
                header = parse_acm_header(staged.read(14))
            check_acm_minimum_size(header, size)
            try:
                decoded = self._decode_pyav(source, Path(directory), header, cancelled)
            except MalformedFormat:
                check_acm_complete(source, header, cancelled)
                decoded = self._decode_vgmstream(
                    source, Path(directory), header, decoder, cancelled
                )
            self._reader: AudioReader = DecodedPCMReader(decoded, "acm", cancelled)

    @staticmethod
    def _check(cancelled: Callable[[], bool] | None) -> None:
        if cancelled is not None and cancelled():
            raise ReadCancelled("ACM decoding cancelled")

    @staticmethod
    def _decode_pyav(
        source: Path,
        directory: Path,
        header: AcmHeader,
        cancelled: Callable[[], bool] | None,
    ) -> DecodedWave:
        pcm_path = directory / "pcm.raw"
        expected = header.total * 2
        require_temporary_space(expected)
        info = PCMFormat(
            header.rate, header.channels, "s16", header.total // header.channels, 0
        )
        chunk = max(1, (20 + 5 * (1 << header.level)) // 8 - 1)
        with source.open("rb") as staged:
            staged.seek(14)
            remaining = source.stat().st_size - 14
            with temporary_writes(), pcm_path.open("wb") as output:
                for block in decode_acm(
                    header.raw,
                    info,
                    header.total,
                    header.rows * (1 << header.level),
                    chunk,
                    remaining,
                    staged.read,
                    lambda: ACMReader._check(cancelled),
                ):
                    output.write(block)
        return DecodedWave(pcm_path, 0, info, None, "interplayacm", "InterPlay ACM")

    @staticmethod
    def _decode_vgmstream(
        source: Path,
        directory: Path,
        header: AcmHeader,
        decoder: Callable[[], VgmstreamDecoder] | None,
        cancelled: Callable[[], bool] | None,
    ) -> DecodedWave:
        if decoder is None:
            raise DecoderUnavailable(
                "vgmstream r2168 is not set up; it is downloaded only after approval; Windows x64 only"
            )
        try:
            tool = decoder()
        except ToolUnavailable as error:
            raise DecoderUnavailable(str(error)) from error
        try:
            decoded = tool.decode(source, directory, cancelled=cancelled)
        except ToolCancelled as error:
            raise ReadCancelled(str(error)) from error
        except ToolUnavailable as error:
            raise DecoderUnavailable(str(error)) from error
        except ToolLimitExceeded as error:
            raise UnsupportedFormat(str(error)) from error
        except ToolError as error:
            raise_if_temporary_space_exhausted()
            raise MalformedFormat(str(error)) from error
        if "InterPlay ACM" not in decoded.source_format:
            raise UnsupportedFormat("vgmstream did not identify InterPlay ACM")
        if decoded.pcm.rate != header.rate or decoded.pcm.representation != "s16":
            raise UnsupportedFormat("vgmstream ACM output differs from header")
        if decoded.pcm.frames * decoded.pcm.channels != header.total:
            raise UnsupportedFormat("Decoded ACM sample count differs from header")
        framed = PCMFormat(
            header.rate, header.channels, "s16", header.total // header.channels, 0
        )
        return replace(decoded, pcm=framed)

    @property
    def info(self) -> PCMFormat:
        return self._reader.info

    @property
    def loop(self) -> tuple[int, int] | None:
        return self._reader.loop

    @property
    def native_encoding(self) -> str:
        return self._reader.native_encoding

    def blocks(self) -> Iterator[bytes]:
        return self._reader.blocks()

    def close(self) -> None:
        self._reader.close()


def _matches(head: bytes) -> bool:
    return head.startswith(SIGNATURE)


def acm_format(
    decoder: Callable[[], VgmstreamDecoder] | None = None,
    limits: AudioLimits = DEFAULT_LIMITS,
) -> AudioFormat:
    def open_acm(
        stream: BinaryIO,
        size: int,
        *,
        observe: Callable[[bytes], None] | None = None,
        cancelled: Callable[[], bool] | None = None,
    ) -> AudioReader:
        return ACMReader(
            stream,
            size,
            observe=observe,
            cancelled=cancelled,
            decoder=decoder,
            max_bytes=limits.max_sound_bytes,
        )

    def minimum_temporary(
        _stream: BinaryIO,
        size: int,
        *,
        cancelled: Callable[[], bool] | None = None,
        volumes: Any = None,
    ) -> int:
        del cancelled, volumes
        return size if size <= limits.max_sound_bytes else 0

    return AudioFormat(
        "acm",
        frozenset({".acm"}),
        4,
        _matches,
        open_acm,
        decoder="vgmstream-r2168",
        minimum_temporary=cast(MinimumTemporary, minimum_temporary),
    )
