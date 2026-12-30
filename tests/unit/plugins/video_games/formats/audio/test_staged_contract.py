from __future__ import annotations

import io
import struct
import wave
from pathlib import Path
from typing import Callable, cast

import pytest

from muteinous.core.audio.pcm import PCMFormat
from muteinous.infrastructure.tools import ToolCancelled, ToolFailure, ToolLimitExceeded
from muteinous.infrastructure.tools.vgmstream import DecodedWave, VgmstreamDecoder
from muteinous.plugins.video_games.formats.audio.staged import StagedVgmstreamBank
from muteinous.plugins.video_games.formats.errors import MalformedFormat, ReadCancelled


def _decoded(directory: Path, index: int, total: int, *, fail: set[int]) -> DecodedWave:
    if index in fail:
        raise ToolFailure(f"synthetic failure at {index}")
    path = directory / f"sound-{index}.wav"
    payload = struct.pack("<hh", index, -index)
    with wave.open(str(path), "wb") as output:
        output.setnchannels(1)
        output.setsampwidth(2)
        output.setframerate(8000 + index)
        output.writeframes(payload)
    return DecodedWave(
        path,
        44,
        PCMFormat(8000 + index, 1, "s16", 2, 0),
        None,
        f"metadata-{index}",
        f"encoding-{index}",
        total,
    )


class _Decoder:
    def __init__(
        self,
        total: int,
        *,
        fail: set[int] | None = None,
        range_error: BaseException | None = None,
    ) -> None:
        self.total = total
        self.fail = fail or set()
        self.range_error = range_error
        self.starts: list[tuple[str, int, int]] = []
        self.directories: list[Path] = []

    def decode(
        self, _source: Path, directory: Path, *, subsong: int, **_kwargs: object
    ) -> DecodedWave:
        self.starts.append(("single", subsong, subsong))
        self.directories.append(directory)
        return _decoded(directory, subsong, self.total, fail=self.fail)

    def decode_range(
        self,
        _source: Path,
        directory: Path,
        first: int,
        last: int,
        **_kwargs: object,
    ) -> dict[int, DecodedWave]:
        self.starts.append(("range", first, last))
        self.directories.append(directory)
        if self.range_error is not None:
            raise self.range_error
        result = {}
        for index in range(first, last + 1):
            try:
                result[index] = _decoded(directory, index, self.total, fail=self.fail)
            except ToolFailure:
                pass
        return result

    def subsong_count(self, _source: Path, _directory: Path, **_kwargs: object) -> int:
        self.starts.append(("count", 0, 0))
        return self.total


def _bank(
    tmp_path: Path, decoder: _Decoder, before_open: Callable[..., None] | None = None
) -> StagedVgmstreamBank:
    return StagedVgmstreamBank(
        io.BytesIO(b"synthetic bank"),
        len(b"synthetic bank"),
        ".bank",
        "test",
        lambda: cast(VgmstreamDecoder, decoder),
        None,
        None,
        max_bytes=1024,
        before_open=before_open,
    )


def _blocks(reader: object) -> tuple[bytes, ...]:
    result = tuple(reader.blocks())  # type: ignore[attr-defined]
    reader.close()  # type: ignore[attr-defined]
    return result


def test_single_sound_has_one_decoder_start_and_cleans_directory(
    tmp_path: Path,
) -> None:
    decoder = _Decoder(1)
    bank = _bank(tmp_path, decoder)
    assert bank.count(first_needed=True) == 1
    reader = bank.open(1)
    assert _blocks(reader) == (struct.pack("<hh", 1, -1),)
    bank.close()
    assert decoder.starts == [("single", 1, 1)]
    assert all(not path.exists() for path in decoder.directories)
    assert not bank.path.parent.exists()


def test_count_only_probe_uses_metadata_and_not_a_range(tmp_path: Path) -> None:
    decoder = _Decoder(12)
    bank = _bank(tmp_path, decoder)
    assert bank.count(first_needed=False) == 12
    _blocks(bank.open(1))
    bank.close()
    assert decoder.starts == [("count", 0, 0), ("single", 1, 1)]
    assert not bank.path.parent.exists()


def test_40_sounds_decode_each_range_once_and_preserve_pcm(tmp_path: Path) -> None:
    decoder = _Decoder(40)
    bank = _bank(tmp_path, decoder)
    assert bank.count(first_needed=True) == 40
    first = bank.open(1)
    assert first.info.rate == 8001
    assert first.native_encoding == "test-encoding-1"
    first.close()
    for index in range(1, 41):
        if index == 1:
            continue
        assert _blocks(bank.open(index)) == (struct.pack("<hh", index, -index),)
    bank.close()
    assert decoder.starts == [
        ("single", 1, 1),
        ("range", 2, 33),
        ("range", 34, 40),
    ]
    assert all(not path.exists() for path in decoder.directories)
    assert not bank.path.parent.exists()


@pytest.mark.parametrize("failure", [17, 33])
def test_range_failures_fall_back_once_without_repeating_ranges(
    tmp_path: Path, failure: int
) -> None:
    batch_decoder = _Decoder(40, fail={failure})
    batch_bank = _bank(tmp_path, batch_decoder)
    baseline_decoder = _Decoder(40, fail={failure})
    baseline_bank = _bank(tmp_path, baseline_decoder)
    baseline_bank._batch_disabled = True
    assert batch_bank.count(first_needed=True) == 40
    assert baseline_bank.count(first_needed=True) == 40
    batch_values: list[tuple[object, ...]] = []
    baseline_values: list[tuple[object, ...]] = []
    for bank, values in (
        (batch_bank, batch_values),
        (baseline_bank, baseline_values),
    ):
        for index in range(1, 41):
            try:
                reader = bank.open(index)
                values.append(
                    (
                        index,
                        reader.info,
                        reader.loop,
                        reader.native_encoding,
                        _blocks(reader),
                    )
                )
            except MalformedFormat as error:
                values.append((index, type(error), str(error)))
        bank.close()
    assert batch_values == baseline_values
    assert (
        batch_values.count(
            (failure, MalformedFormat, f"synthetic failure at {failure}")
        )
        == 1
    )
    assert batch_decoder.starts.count(("range", 2, 33)) == 1
    assert batch_decoder.starts.count(("range", 34, 40)) == 1
    assert batch_decoder.starts.count(("single", failure, failure)) == 1
    assert all(not path.exists() for path in batch_decoder.directories)
    assert not batch_bank.path.parent.exists()
    assert not baseline_bank.path.parent.exists()


def test_range_rejection_uses_single_path_without_starting_another_range(
    tmp_path: Path,
) -> None:
    def reject(_path: Path, index: int, _cancelled: object) -> None:
        if index == 4:
            raise MalformedFormat("synthetic protected sound")

    decoder = _Decoder(40)
    bank = _bank(tmp_path, decoder, reject)
    assert bank.count(first_needed=True) == 40
    for index in range(1, 10):
        if index == 4:
            with pytest.raises(MalformedFormat, match="synthetic protected sound"):
                bank.open(index)
        else:
            _blocks(bank.open(index))
    bank.close()
    assert decoder.starts.count(("range", 2, 33)) == 1
    assert not any(
        kind == "range" and first > 2 for kind, first, _last in decoder.starts
    )
    assert not bank.path.parent.exists()


@pytest.mark.parametrize(
    "error",
    [ToolFailure("range failed"), ToolLimitExceeded("range timed out")],
)
def test_failed_range_disables_more_ranges_and_falls_back(
    tmp_path: Path, error: BaseException
) -> None:
    decoder = _Decoder(8, range_error=error)
    bank = _bank(tmp_path, decoder)
    assert bank.count(first_needed=True) == 8
    for index in range(1, 9):
        assert _blocks(bank.open(index)) == (struct.pack("<hh", index, -index),)
    bank.close()
    assert decoder.starts == [
        ("single", 1, 1),
        ("range", 2, 8),
        *[("single", index, index) for index in range(2, 9)],
    ]
    assert all(not path.exists() for path in decoder.directories)
    assert not bank.path.parent.exists()


def test_cancelled_range_cleans_its_directory(tmp_path: Path) -> None:
    decoder = _Decoder(8, range_error=ToolCancelled("synthetic cancellation"))
    bank = _bank(tmp_path, decoder)
    assert bank.count(first_needed=True) == 8
    _blocks(bank.open(1))
    with pytest.raises(ReadCancelled, match="synthetic cancellation"):
        bank.open(2)
    bank.close()
    assert decoder.starts == [("single", 1, 1), ("range", 2, 8)]
    assert all(not path.exists() for path in decoder.directories)
    assert not bank.path.parent.exists()
