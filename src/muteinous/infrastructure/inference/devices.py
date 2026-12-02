"""Device selections and deterministic CPU/GPU engine resolution."""

from __future__ import annotations

from dataclasses import dataclass


class DeviceUnavailable(RuntimeError):
    """An explicitly selected inference device cannot be honored."""


@dataclass(frozen=True, slots=True)
class Automatic:
    """Prefer a usable validated GPU, otherwise use CPU."""


@dataclass(frozen=True, slots=True)
class CPU:
    """Explicit CPU selection."""


@dataclass(frozen=True, slots=True)
class GPU:
    """Explicit selection of a particular GPU identity."""

    device_id: str

    def __post_init__(self) -> None:
        if not self.device_id:
            raise ValueError("GPU identity must be nonempty")


DeviceSelection = Automatic | CPU | GPU


@dataclass(frozen=True, slots=True)
class EngineSelection:
    engine: str
    device_id: str | None


def resolve_engine(
    selection: DeviceSelection,
    *,
    validated_gpu_devices: tuple[str, ...] | None,
    cpu_engine: str,
    gpu_engine: str,
) -> EngineSelection:
    """Resolve only caller-established GPU capability; perform no probing."""
    if not cpu_engine or not gpu_engine:
        raise ValueError("CPU and GPU engines must be named")
    usable = validated_gpu_devices or ()
    if isinstance(selection, CPU):
        return EngineSelection(cpu_engine, None)
    if isinstance(selection, Automatic):
        if usable:
            return EngineSelection(gpu_engine, usable[0])
        return EngineSelection(cpu_engine, None)
    if isinstance(selection, GPU):
        if selection.device_id not in usable:
            raise DeviceUnavailable(
                f"Explicit GPU {selection.device_id!r} is unavailable"
            )
        return EngineSelection(gpu_engine, selection.device_id)
    raise TypeError("Unsupported device selection")
