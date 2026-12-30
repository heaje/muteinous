"""Bounded, validated wrapper for the managed vgmstream CLI."""

import json
import struct
import subprocess
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from uuid import uuid4

from muteinous.core.audio.limits import DEFAULT_LIMITS, describe_limit
from muteinous.core.audio.pcm import PCMFormat
from muteinous.infrastructure.tools import (
    ToolCancelled,
    ToolError,
    ToolFailure,
    ToolLimitExceeded,
    ToolUnavailable,
)


@dataclass(frozen=True, slots=True)
class DecodeLimits:
    timeout_seconds: float = float(DEFAULT_LIMITS.decoder_timeout_seconds)
    max_output_bytes: int = 1 << 31
    max_report_bytes: int = 64 * 1024


@dataclass(frozen=True, slots=True)
class DecodedWave:
    path: Path
    data_offset: int
    pcm: PCMFormat
    loop: tuple[int, int] | None
    source_format: str
    encoding: str
    subsong_total: int | None = None


def _stop_child(child: subprocess.Popen[bytes]) -> None:
    child.kill()
    # Windows refuses to kill a child that is already exiting; kill() then records
    # its exit code, so wait() would return while the child still holds its output files.
    child.returncode = None
    child.wait()


def _sizes(wave: Path | None, stdout: Path, stderr: Path, limits: DecodeLimits) -> None:
    try:
        try:
            output_size = wave.stat().st_size if wave is not None else 0
        except FileNotFoundError:
            output_size = 0
        if output_size > limits.max_output_bytes:
            raise ToolLimitExceeded(
                "vgmstream decoded audio exceeded "
                f"the {describe_limit(limits.max_output_bytes)} output limit"
            )
        if (
            stdout.stat().st_size > limits.max_report_bytes
            or stderr.stat().st_size > limits.max_report_bytes
        ):
            raise ToolFailure("vgmstream output exceeded its size limit")
    except OSError as exc:
        raise ToolFailure("vgmstream output is unavailable") from exc


def _validated_result(wave: Path, stdout: Path) -> DecodedWave:
    try:
        report = json.loads(stdout.read_text(encoding="utf-8", errors="replace"))
        if not isinstance(report, dict):
            raise ValueError

        def positive_int(key: str) -> int:
            value = report[key]
            if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
                raise ValueError
            return value

        rate = positive_int("sampleRate")
        channels = positive_int("channels")
        frames = positive_int("numberOfSamples")
        play_samples = positive_int("playSamples")
        if play_samples != frames or channels > 32:
            raise ValueError
        metadata = report["metadataSource"]
        if not isinstance(metadata, str) or not metadata:
            raise ValueError
        encoding = report["encoding"]
        if not isinstance(encoding, str) or not encoding:
            raise ValueError

        loop_value = report["loopingInfo"]
        loop = None
        if loop_value is not None:
            if not isinstance(loop_value, dict):
                raise ValueError
            start, end = loop_value["start"], loop_value["end"]
            if (
                isinstance(start, bool)
                or not isinstance(start, int)
                or isinstance(end, bool)
                or not isinstance(end, int)
                or not 0 <= start < end <= frames
            ):
                raise ValueError
            loop = (start, end)

        with wave.open("rb") as stream:
            header = stream.read(44)
            size = wave.stat().st_size
        if len(header) != 44 or size < 44:
            raise ValueError
        (
            riff,
            riff_size,
            form,
            fmt,
            fmt_size,
            tag,
            count,
            wave_rate,
            byte_rate,
            align,
            bits,
            data,
            data_size,
        ) = struct.unpack("<4sI4s4sIHHIIHH4sI", header)
        if (
            riff != b"RIFF"
            or form != b"WAVE"
            or fmt != b"fmt "
            or fmt_size != 16
            or data != b"data"
            or tag not in (1, 3)
            or count != channels
            or wave_rate != rate
            or channels > 32
            or (tag, bits) not in ((1, 16), (1, 24), (1, 32), (3, 32))
        ):
            raise ValueError
        representation = {
            (1, 16): "s16",
            (1, 24): "s24",
            (1, 32): "s32",
            (3, 32): "f32",
        }[(tag, bits)]
        frame_bytes = channels * bits // 8
        if (
            align != frame_bytes
            or byte_rate != rate * frame_bytes
            or data_size != frames * frame_bytes
            or riff_size != 36 + data_size
            or size != 44 + data_size
        ):
            raise ValueError
        pcm = PCMFormat(rate, channels, representation, frames, 0)  # type: ignore[arg-type]
        total = None
        stream_info = report.get("streamInfo")
        if isinstance(stream_info, dict):
            value = stream_info.get("total")
            if (
                not isinstance(value, bool)
                and isinstance(value, int)
                and 0 <= value <= 1_000_000
            ):
                total = value or 1
        return DecodedWave(wave, 44, pcm, loop, metadata, encoding, total)
    except ToolError:
        raise
    except (
        OSError,
        ValueError,
        KeyError,
        TypeError,
        UnicodeError,
        json.JSONDecodeError,
        struct.error,
    ) as exc:
        raise ToolFailure("vgmstream returned an invalid decode result") from exc


def _write_report(directory: Path, line: str) -> Path:
    path = directory / f"report-{uuid4().hex}.json"
    path.write_text(line, encoding="utf-8")
    return path


class VgmstreamDecoder:
    def __init__(
        self, command: Sequence[str], *, limits: DecodeLimits = DecodeLimits()
    ) -> None:
        self.command = tuple(command)
        self.limits = limits

    def decode(
        self,
        source: Path,
        directory: Path,
        *,
        subsong: int | None = None,
        cancelled: Callable[[], bool] | None = None,
    ) -> DecodedWave:
        wave = directory / "decoded.wav"
        stdout = directory / "vgmstream.stdout"
        stderr = directory / "vgmstream.stderr"
        argv = [*self.command, "-I", "-i"]
        if subsong is not None:
            argv.extend(("-s", str(subsong)))
        argv.extend(("-w", "-o", str(wave), str(source)))
        self._run(argv, wave, directory, stdout, stderr, cancelled)
        return _validated_result(wave, stdout)

    def decode_range(
        self,
        source: Path,
        directory: Path,
        first: int,
        last: int,
        *,
        cancelled: Callable[[], bool] | None = None,
    ) -> dict[int, DecodedWave]:
        if first < 1 or last < first:
            raise ValueError("invalid subsong range")
        stdout = directory / "vgmstream.stdout"
        stderr = directory / "vgmstream.stderr"
        prefix = directory / "range"
        waves = [directory / f"range_{index}.wav" for index in range(first, last + 1)]
        limits = replace(
            self.limits,
            max_report_bytes=self.limits.max_report_bytes * (last - first + 1),
        )
        self._run(
            [
                *self.command,
                "-I",
                "-i",
                "-s",
                str(first),
                "-S",
                str(last),
                "-w",
                "-o",
                str(prefix) + "_?s.wav",
                str(source),
            ],
            waves,
            directory,
            stdout,
            stderr,
            cancelled,
            limits=limits,
            batch_budget=256 * 1024 * 1024,
        )
        results: dict[int, DecodedWave] = {}
        try:
            lines = stdout.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            return results
        for line in lines:
            try:
                report = json.loads(line)
                index = report["streamInfo"]["index"]
                if (
                    isinstance(index, bool)
                    or not isinstance(index, int)
                    or not first <= index <= last
                    or index in results
                ):
                    continue
                wave = directory / f"range_{index}.wav"
                result = _validated_result(wave, _write_report(directory, line))
                results[index] = result
            except ToolError, OSError, ValueError, KeyError, TypeError:
                continue
        return results

    def _run(
        self,
        argv: list[str],
        wave: Path | list[Path] | None,
        directory: Path,
        stdout: Path,
        stderr: Path,
        cancelled: Callable[[], bool] | None,
        *,
        limits: DecodeLimits | None = None,
        batch_budget: int | None = None,
    ) -> None:
        limits = self.limits if limits is None else limits
        if cancelled is not None and cancelled():
            raise ToolCancelled("vgmstream operation cancelled")
        child: subprocess.Popen[bytes] | None = None
        try:
            with stdout.open("wb") as out, stderr.open("wb") as err:
                try:
                    child = subprocess.Popen(
                        argv,
                        cwd=directory,
                        stdin=subprocess.DEVNULL,
                        stdout=out,
                        stderr=err,
                        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                    )
                except OSError as exc:
                    raise ToolUnavailable("vgmstream could not be started") from exc
                started = time.monotonic()
                while child.poll() is None:
                    if cancelled is not None and cancelled():
                        _stop_child(child)
                        raise ToolCancelled("vgmstream operation cancelled")
                    if isinstance(wave, list):
                        total = 0
                        for output in wave:
                            _sizes(output, stdout, stderr, limits)
                            try:
                                total += output.stat().st_size
                            except FileNotFoundError:
                                pass
                        if batch_budget is not None and total > batch_budget:
                            raise ToolLimitExceeded(
                                "vgmstream decoded batch exceeded its size limit"
                            )
                    else:
                        _sizes(wave, stdout, stderr, limits)
                    if time.monotonic() - started >= limits.timeout_seconds:
                        _stop_child(child)
                        raise ToolLimitExceeded(
                            "vgmstream exceeded the "
                            f"{limits.timeout_seconds:g}-second time limit"
                        )
                    time.sleep(0.01)
                if isinstance(wave, list):
                    total = 0
                    for output in wave:
                        _sizes(output, stdout, stderr, limits)
                        try:
                            total += output.stat().st_size
                        except FileNotFoundError:
                            pass
                    if batch_budget is not None and total > batch_budget:
                        raise ToolLimitExceeded(
                            "vgmstream decoded batch exceeded its size limit"
                        )
                else:
                    _sizes(wave, stdout, stderr, limits)
                if child.returncode == 0xC0000135 or child.returncode == -1073741515:
                    raise ToolUnavailable("vgmstream dependency is unavailable")
                if child.returncode != 0:
                    raise ToolFailure("vgmstream exited unsuccessfully")
        except OSError as exc:
            raise ToolFailure("vgmstream output could not be accessed") from exc
        finally:
            if child is not None and child.poll() is None:
                _stop_child(child)

    def subsong_count(
        self,
        source: Path,
        directory: Path,
        *,
        cancelled: Callable[[], bool] | None = None,
    ) -> int:
        stdout = directory / "vgmstream.stdout"
        stderr = directory / "vgmstream.stderr"
        self._run(
            [*self.command, "-I", "-i", "-m", str(source)],
            None,
            directory,
            stdout,
            stderr,
            cancelled,
        )
        try:
            report = json.loads(stdout.read_text(encoding="utf-8", errors="replace"))
            value = report["streamInfo"]["total"]
            if (
                isinstance(value, bool)
                or not isinstance(value, int)
                or not 0 <= value <= 1_000_000
            ):
                raise ValueError
            return value or 1
        except (OSError, ValueError, KeyError, TypeError, json.JSONDecodeError) as exc:
            raise ToolFailure("vgmstream returned invalid subsong metadata") from exc


def managed_decoder(resolve: Callable[[], Path]) -> Callable[[], VgmstreamDecoder]:
    def create() -> VgmstreamDecoder:
        return VgmstreamDecoder((str(resolve()),))

    return create


def with_time_limit(
    create: Callable[[], VgmstreamDecoder], seconds: float
) -> Callable[[], VgmstreamDecoder]:
    def limited() -> VgmstreamDecoder:
        tool = create()
        return VgmstreamDecoder(
            tool.command,
            limits=replace(tool.limits, timeout_seconds=seconds),
        )

    return limited
