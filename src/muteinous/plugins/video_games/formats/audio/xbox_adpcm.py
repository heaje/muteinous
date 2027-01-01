"""Xbox IMA ADPCM block-chain discovery and decoding."""

from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from typing import Any, BinaryIO, cast

import av
import numpy as np

from muteinous.core.audio.pcm import BLOCK_FRAMES, PCMFormat, checked_blocks
from muteinous.plugins.video_games.formats.audio.base import Sound
from muteinous.plugins.video_games.formats.errors import (
    DecodeFailed,
    MalformedFormat,
    ReadCancelled,
    UnsupportedFormat,
)

_INDEX = np.array([-1, -1, -1, -1, 2, 4, 6, 8] * 2, dtype=np.int16)
_NIBBLE_NEXT = np.clip(np.arange(89)[:, None] + _INDEX[None, :], 0, 88).astype(np.uint8)
_BYTE_INDEX = np.arange(89)[:, None] + _INDEX[np.arange(256) & 15][None, :]
_BYTE_INDEX = np.clip(_BYTE_INDEX, 0, 88)
_BYTE_NEXT = np.clip(_BYTE_INDEX + _INDEX[np.arange(256) >> 4][None, :], 0, 88).astype(
    np.uint8
)
_BYTE_TABLE = _BYTE_NEXT.reshape(-1)
_BLOCK = {1: 36, 2: 72}
XBOX_ADPCM_RATE = 44100  # The data stores no rate; this is assumed.
_CHUNK = 2 * 1024 * 1024
_BATCH_BLOCKS = 8192


@dataclass(frozen=True, slots=True)
class XboxAdpcmSound(Sound):
    channels: int = field(kw_only=True)


def _check(cancelled: Callable[[], bool] | None) -> None:
    if cancelled is not None and cancelled():
        raise ReadCancelled("Xbox ADPCM read cancelled")


def _carry_batch(data: np.ndarray, channels: int) -> np.ndarray:
    """Return carried indices from a two-dimensional block batch."""
    if channels == 1:
        payload = data[:, None, 4:36]
        indices = np.minimum(data[:, None, 2], 88)
    else:
        words = data[:, 8:].reshape(-1, 8, 8)
        payload = np.stack(
            (
                words[:, :, :4].reshape(-1, 32),
                words[:, :, 4:].reshape(-1, 32),
            ),
            axis=1,
        )
        indices = np.minimum(data[:, [2, 6]], 88)
        payload = payload.reshape(-1, 2, 32)
    for byte in range(31):
        indices = _BYTE_TABLE[(indices.astype(np.uint16) << 8) | payload[:, :, byte]]
    return cast(np.ndarray, _NIBBLE_NEXT[indices, payload[:, :, 31] & 15])


def _headers(data: np.ndarray, channels: int) -> np.ndarray:
    good = (data[:, 2] <= 88) & (data[:, 3] == 0)
    if channels == 2:
        good &= (data[:, 6] <= 88) & (data[:, 7] == 0)
    return cast(np.ndarray, good)


def _chain(
    stream: BinaryIO,
    start: int,
    end: int,
    channels: int,
    cancelled: Callable[[], bool] | None,
) -> tuple[int, int, int, int]:
    """Return trimmed blocks, informative count, distinct count, and chain end."""
    block_size = _BLOCK[channels]
    total = (end - start) // block_size
    blocks = 0
    informative = 0
    seen = np.zeros(89, dtype=bool)
    last_nonzero = 0
    expected: np.ndarray | None = None
    batch_size = 64
    stream.seek(start)
    while blocks < total:
        _check(cancelled)
        n = min(batch_size, total - blocks)
        raw = stream.read(n * block_size)
        n = len(raw) // block_size
        if not n:
            break
        a = np.frombuffer(raw[: n * block_size], dtype=np.uint8).reshape(n, block_size)
        idx = a[:, 2 : channels * 4 : 4]
        good = _headers(a, channels)
        carried = _carry_batch(a, channels)
        if expected is not None:
            good[0] &= bool(np.array_equal(idx[0], expected))
        if n > 1:
            good[1:] &= np.all(idx[1:] == carried[:-1], axis=1)
        valid = int(np.flatnonzero(~good)[0]) if np.any(~good) else n
        if valid:
            count_indices = idx[(0 if blocks else 1) : valid]
            informative_values = count_indices[
                (count_indices >= 1) & (count_indices <= 87)
            ]
            informative += int(informative_values.size)
            seen[informative_values] = True
            nonzero_headers = np.any(a[:valid, : 4 * channels] != 0, axis=1)
            nonzero_positions = np.flatnonzero(nonzero_headers)
            if nonzero_positions.size:
                last_nonzero = blocks + int(nonzero_positions[-1]) + 1
            blocks += valid
            expected = carried[valid - 1].copy()
        if valid < n:
            break
        batch_size = min(_BATCH_BLOCKS, batch_size * 4)
    return (
        last_nonzero,
        informative,
        int(np.count_nonzero(seen)),
        start + blocks * block_size,
    )


def find_sounds(
    stream: BinaryIO,
    start: int,
    end: int,
    *,
    alignment: int = 128,
    cancelled: Callable[[], bool] | None = None,
) -> tuple[XboxAdpcmSound, ...]:
    """Find index-continuous sounds aligned to absolute stream offsets."""
    if alignment <= 0 or start < 0 or end < start:
        raise ValueError("Invalid Xbox ADPCM search region")
    sounds: list[XboxAdpcmSound] = []
    free_at = start
    skipped_until: dict[tuple[int, int], int] = {}
    for chunk_start in range(start, end, _CHUNK):
        _check(cancelled)
        chunk_end = min(end, chunk_start + _CHUNK)
        stream.seek(chunk_start)
        read_end = min(end, chunk_end + 2 * max(_BLOCK.values()))
        raw = stream.read(read_end - chunk_start)
        if len(raw) != read_end - chunk_start:
            break
        data = np.frombuffer(raw, dtype=np.uint8)
        first = (-chunk_start) % alignment
        absolute = np.arange(first, chunk_end - chunk_start, alignment, dtype=np.int64)
        local = absolute[
            (absolute + chunk_start >= free_at)
            & (absolute + 2 * max(_BLOCK.values()) <= len(data))
        ]
        if not local.size:
            continue
        candidate_channels: dict[int, np.ndarray] = {}
        for channels in (1, 2):
            block_size = _BLOCK[channels]
            block_offsets = np.arange(block_size, dtype=np.int32)
            first_blocks = data[local[:, None] + block_offsets[None, :]]
            first_good = _headers(first_blocks, channels)
            candidates = np.flatnonzero(first_good)
            accepted = np.zeros(local.size, dtype=bool)
            if candidates.size:
                starts = local[candidates]
                second = starts + block_size
                second_blocks = data[second[:, None] + block_offsets[None, :]]
                second_good = _headers(second_blocks, channels)
                carried = _carry_batch(first_blocks[candidates], channels)
                second_indices = second_blocks[:, 2 : channels * 4 : 4]
                accepted[candidates] = second_good & np.all(
                    second_indices == carried, axis=1
                )
            candidate_channels[channels] = accepted
        passing = candidate_channels[1] | candidate_channels[2]
        candidate_indices = np.flatnonzero(passing)
        candidate_positions = local[candidate_indices] + chunk_start
        candidate_cursor = 0
        while True:
            candidate_cursor = max(
                candidate_cursor,
                int(np.searchsorted(candidate_positions, free_at, side="left")),
            )
            if candidate_cursor >= candidate_indices.size:
                break
            i = candidate_indices[candidate_cursor]
            pos = candidate_positions[candidate_cursor]
            candidate_cursor += 1
            evaluated: list[tuple[int, int, int]] = []
            for channels in (2, 1):
                if not candidate_channels[channels][i]:
                    continue
                block_size = _BLOCK[channels]
                period = int(np.lcm(alignment, block_size))
                skip_key = channels, int(pos % period)
                if int(pos) < skipped_until.get(skip_key, -1):
                    continue
                blocks, informative, distinct, chain_end = _chain(
                    stream, int(pos), end, channels, cancelled
                )
                if blocks >= 32 and informative >= 8 and distinct >= 4:
                    evaluated.append((informative, channels, blocks))
                else:
                    skipped_until[skip_key] = max(
                        skipped_until.get(skip_key, -1), chain_end
                    )
            if evaluated:
                _, channels, blocks = max(evaluated)
                size = blocks * _BLOCK[channels]
                sounds.append(
                    XboxAdpcmSound(str(int(pos)), int(pos), size, channels=channels)
                )
                free_at = ((int(pos) + size + alignment - 1) // alignment) * alignment
    return tuple(sounds)


class XboxAdpcmReader:
    def __init__(
        self,
        stream: BinaryIO,
        size: int,
        channels: int,
        rate: int,
        *,
        cancelled: Callable[[], bool] | None = None,
    ) -> None:
        block_size = _BLOCK.get(channels)
        if size <= 0 or block_size is None or size % block_size:
            raise MalformedFormat("Invalid Xbox ADPCM size")
        self.stream, self.size, self.channels, self.rate = stream, size, channels, rate
        self.cancelled = cancelled
        self.count = size // block_size
        self.info = PCMFormat(rate, channels, "s16", self.count * 64)
        stream.seek(0)
        chunk_blocks = max(1, _CHUNK // block_size)
        for offset in range(0, self.count, chunk_blocks):
            _check(cancelled)
            amount = min(chunk_blocks, self.count - offset) * block_size
            raw = stream.read(amount)
            if len(raw) != amount:
                raise MalformedFormat("Truncated Xbox ADPCM data")
            data = np.frombuffer(raw, dtype=np.uint8).reshape(-1, block_size)
            valid = np.all(_headers(data, channels))
            if not valid:
                raise MalformedFormat("Invalid Xbox ADPCM block header")

    @property
    def loop(self) -> None:
        return None

    @property
    def native_encoding(self) -> str:
        return "xbox-adpcm"

    def blocks(self) -> Iterator[bytes]:
        def decoded() -> Iterator[bytes]:
            decoder = av.CodecContext.create("adpcm_ima_xbox", "r")
            setattr(decoder, "sample_rate", self.rate)
            setattr(decoder, "layout", "mono" if self.channels == 1 else "stereo")
            decoder.options = {
                "bits_per_coded_sample": "4",
                "block_align": str(_BLOCK[self.channels]),
            }
            frames = 0
            pending = bytearray()
            packet_blocks = max(1, (BLOCK_FRAMES + 63) // 64)
            for offset in range(0, self.size, _BLOCK[self.channels] * packet_blocks):
                _check(self.cancelled)
                amount = min(_BLOCK[self.channels] * packet_blocks, self.size - offset)
                self.stream.seek(offset)
                raw = self.stream.read(amount)
                for frame in cast(list[Any], decoder.decode(av.Packet(raw))):
                    arr = frame.to_ndarray().T.reshape(-1).astype("<i2", copy=False)
                    pending.extend(cast(bytes, arr.tobytes()))
                    frames += frame.samples
                    take = BLOCK_FRAMES * self.info.frame_bytes
                    while len(pending) >= take:
                        yield bytes(pending[:take])
                        del pending[:take]
            for frame in cast(list[Any], decoder.decode(None)):
                arr = frame.to_ndarray().T.reshape(-1).astype("<i2", copy=False)
                pending.extend(cast(bytes, arr.tobytes()))
                frames += frame.samples
            if frames != self.info.frames:
                raise DecodeFailed("Decoded Xbox ADPCM frame count differs")
            if pending:
                yield bytes(pending)

        try:
            yield from checked_blocks(self.info, decoded())
        except MalformedFormat, UnsupportedFormat:
            raise
        except av.error.FFmpegError as error:
            raise DecodeFailed(
                "Audio decoder could not decode Xbox ADPCM data"
            ) from error
        except ValueError as error:
            raise DecodeFailed(
                "Audio decoder output was rejected as Xbox ADPCM PCM"
            ) from error

    def close(self) -> None:
        """The caller owns the stream."""
