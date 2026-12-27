"""Recommended speech worker limits and their user overrides."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from muteinous.infrastructure.persistence.atomic_write import write_text_atomically
from muteinous.infrastructure.platform.hardware import HardwareInfo, detect_hardware

SETTINGS_FILENAME = "performance-settings.json"
SCHEMA_VERSION = 1
GIB = 1024**3
WORKER_MEMORY_BYTES = 2 * GIB
# Retain a 120-second minimum even though clips may now be analyzed in pieces.
MIN_AUDIO_IN_FLIGHT_SECONDS = 120
AUDIO_SECONDS_PER_GIB = 15
WORKER_RAM_SHARE_NUMERATOR = 7
WORKER_RAM_SHARE_DENOMINATOR = 10
LOGICAL_CPUS_PER_CORE_ESTIMATE = 2
DEFAULT_THREADS_PER_WORKER = 1


class PerformanceSettingsError(ValueError):
    """Settings could not be read or written without risking silent data loss."""


@dataclass(frozen=True, slots=True)
class RecommendedSettings:
    workers: int
    threads_per_worker: int
    ram_worker_cap: int
    reason: str | None = None


@dataclass(frozen=True, slots=True)
class PerformanceSettings:
    recommended: RecommendedSettings
    worker_override: int | None = None
    threads_override: int | None = None


@dataclass(frozen=True, slots=True)
class ResolvedWorkers:
    workers: int
    threads_per_worker: int
    usable: bool
    reason: str | None = None
    notes: tuple[str, ...] = ()


def audio_in_flight_limit_seconds(physical_memory_bytes: int | None) -> int:
    """Return the maximum decoded audio seconds admitted at once by one speech job.

    The limit is derived from detected RAM, is 120 seconds when RAM is unknown,
    and is not persisted.
    """
    if physical_memory_bytes is None:
        return MIN_AUDIO_IN_FLIGHT_SECONDS
    return max(
        MIN_AUDIO_IN_FLIGHT_SECONDS,
        AUDIO_SECONDS_PER_GIB * physical_memory_bytes // GIB,
    )


def recommend_settings(hardware: HardwareInfo) -> RecommendedSettings:
    cap = (
        max(
            1,
            (
                WORKER_RAM_SHARE_NUMERATOR
                * hardware.physical_memory_bytes
                // WORKER_RAM_SHARE_DENOMINATOR
            )
            // WORKER_MEMORY_BYTES,
        )
        if hardware.physical_memory_bytes is not None
        else 1
    )
    reasons: list[str] = []
    if hardware.physical_memory_bytes is None:
        reasons.append(
            "Physical RAM could not be detected; using the one-worker RAM cap."
        )
    if hardware.physical_cpu_count is not None:
        cores = hardware.physical_cpu_count
    elif hardware.logical_cpu_count is not None:
        cores = max(1, hardware.logical_cpu_count // LOGICAL_CPUS_PER_CORE_ESTIMATE)
        reasons.append(
            "Physical CPU cores could not be detected; estimating from logical CPUs."
        )
    else:
        cores = 1
        reasons.append("Logical CPU count could not be detected; assuming one worker.")
    workers = max(
        1,
        min(
            cores,
            cap,
            hardware.logical_cpu_count
            if hardware.logical_cpu_count is not None
            else cores,
        ),
    )
    return RecommendedSettings(
        workers, DEFAULT_THREADS_PER_WORKER, cap, " ".join(reasons) or None
    )


def resolve_workers(
    settings: PerformanceSettings,
    clip_count: int,
    logical_cpu_count: int | None,
) -> ResolvedWorkers:
    configured = settings.worker_override or settings.recommended.workers
    workers = max(1, min(configured, clip_count))
    threads = settings.threads_override or settings.recommended.threads_per_worker
    notes: list[str] = []
    if workers < configured:
        notes.append(
            f"Worker count reduced from {configured} to {workers} for the available clips."
        )
    if (
        settings.worker_override is not None
        and settings.worker_override > settings.recommended.ram_worker_cap
    ):
        notes.append(
            f"Worker override {settings.worker_override} exceeds the RAM-derived default cap "
            f"of {settings.recommended.ram_worker_cap}."
        )
    reasons: list[str] = []
    if (
        settings.worker_override is not None
        and logical_cpu_count is not None
        and settings.worker_override > logical_cpu_count
    ):
        reasons.append(
            f"Worker override {settings.worker_override} exceeds the detected logical CPU "
            f"count of {logical_cpu_count}."
        )
    if logical_cpu_count is not None and threads > logical_cpu_count:
        reasons.append(
            f"{threads} threads per worker exceeds the detected logical CPU count of "
            f"{logical_cpu_count}."
        )
    if reasons:
        return ResolvedWorkers(
            workers,
            threads,
            False,
            " ".join(reasons),
            tuple(notes),
        )
    return ResolvedWorkers(workers, threads, True, notes=tuple(notes))


def _positive_int(value: object, name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise PerformanceSettingsError(f"{name} must be a positive integer.")
    return value


def _validate(settings: PerformanceSettings) -> None:
    _positive_int(settings.recommended.workers, "recommended.workers")
    _positive_int(
        settings.recommended.threads_per_worker, "recommended.threads_per_worker"
    )
    _positive_int(settings.recommended.ram_worker_cap, "recommended.ram_worker_cap")
    for name, value in (
        ("worker_override", settings.worker_override),
        ("threads_override", settings.threads_override),
    ):
        if value is not None:
            _positive_int(value, name)
    if settings.recommended.reason is not None and not isinstance(
        settings.recommended.reason, str
    ):
        raise PerformanceSettingsError("recommended.reason must be a string or null.")


def _decode(path: Path) -> PerformanceSettings:
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise PerformanceSettingsError(
            f"Cannot read performance settings: {exc}"
        ) from exc
    schema_version = raw.get("schema_version") if isinstance(raw, dict) else None
    if (
        isinstance(schema_version, bool)
        or not isinstance(schema_version, int)
        or schema_version != SCHEMA_VERSION
    ):
        raise PerformanceSettingsError(
            "Performance settings have an invalid or unknown schema version."
        )
    recommended = raw.get("recommended")
    overrides = raw.get("overrides")
    if not isinstance(recommended, dict) or not isinstance(overrides, dict):
        raise PerformanceSettingsError("Performance settings have invalid field types.")
    try:
        result = PerformanceSettings(
            RecommendedSettings(
                _positive_int(recommended.get("workers"), "recommended.workers"),
                _positive_int(
                    recommended.get("threads_per_worker"),
                    "recommended.threads_per_worker",
                ),
                _positive_int(
                    recommended.get("ram_worker_cap"), "recommended.ram_worker_cap"
                ),
                recommended.get("reason"),
            ),
            overrides.get("workers"),
            overrides.get("threads_per_worker"),
        )
        _validate(result)
        return result
    except PerformanceSettingsError:
        raise


def _write(path: Path, settings: PerformanceSettings) -> None:
    _validate(settings)
    data = {
        "schema_version": SCHEMA_VERSION,
        "recommended": {
            "workers": settings.recommended.workers,
            "threads_per_worker": settings.recommended.threads_per_worker,
            "ram_worker_cap": settings.recommended.ram_worker_cap,
            "reason": settings.recommended.reason,
        },
        "overrides": {
            "workers": settings.worker_override,
            "threads_per_worker": settings.threads_override,
        },
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    write_text_atomically(
        path,
        json.dumps(data, sort_keys=True),
        write_error=lambda exc: PerformanceSettingsError(
            f"Cannot write performance settings: {exc}"
        ),
    )


def load_or_detect(
    root: Path, hardware: HardwareInfo | None = None
) -> PerformanceSettings:
    """Load stored values; detect and persist recommendations only when absent."""
    path = Path(root) / SETTINGS_FILENAME
    if path.exists():
        return _decode(path)
    result = PerformanceSettings(recommend_settings(hardware or detect_hardware()))
    _write(path, result)
    return result


def set_overrides(
    root: Path, *, workers: int | None = None, threads_per_worker: int | None = None
) -> PerformanceSettings:
    current = load_or_detect(root)
    result = PerformanceSettings(
        current.recommended,
        current.worker_override if workers is None else workers,
        current.threads_override if threads_per_worker is None else threads_per_worker,
    )
    _validate(result)
    _write(Path(root) / SETTINGS_FILENAME, result)
    return result


def clear_overrides(root: Path) -> PerformanceSettings:
    current = load_or_detect(root)
    result = PerformanceSettings(current.recommended)
    _write(Path(root) / SETTINGS_FILENAME, result)
    return result


def reassess(root: Path, hardware: HardwareInfo | None = None) -> PerformanceSettings:
    """Refresh recommended values while preserving user overrides."""
    current = load_or_detect(root)
    result = PerformanceSettings(
        recommend_settings(hardware or detect_hardware()),
        current.worker_override,
        current.threads_override,
    )
    _write(Path(root) / SETTINGS_FILENAME, result)
    return result
