"""Speech performance defaults, settings persistence, and resolution contracts."""

import json
from pathlib import Path

import pytest

from muteinous.infrastructure.persistence.performance_settings import (
    GIB,
    PerformanceSettings,
    PerformanceSettingsError,
    RecommendedSettings,
    audio_in_flight_limit_seconds,
    clear_overrides,
    load_or_detect,
    reassess,
    recommend_settings,
    resolve_workers,
    set_overrides,
)
from muteinous.infrastructure.platform.hardware import (
    HardwareInfo,
    _linux_physical_cpu_count,
    _parse_windows_physical_cpu_count,
    detect_hardware,
)


def test_recommended_defaults_and_missing_hardware_reasons() -> None:
    assert recommend_settings(HardwareInfo(24, 16 * GIB)).ram_worker_cap == 5
    assert recommend_settings(HardwareInfo(24, 32 * GIB)).ram_worker_cap == 11
    recommendation = recommend_settings(HardwareInfo(None, None))
    assert recommendation.workers == recommendation.ram_worker_cap == 1
    assert recommendation.reason is not None
    assert "RAM" in recommendation.reason and "CPU" in recommendation.reason


def test_audio_in_flight_limit_uses_detected_ram_or_minimum() -> None:
    assert audio_in_flight_limit_seconds(None) == 120
    assert audio_in_flight_limit_seconds(GIB) == 120
    assert audio_in_flight_limit_seconds(16 * GIB) == 240


def test_recommended_workers_use_physical_cores_and_one_thread() -> None:
    recommendation = recommend_settings(HardwareInfo(24, 32 * GIB, 8))

    assert recommendation.workers == 8
    assert recommendation.threads_per_worker == 1
    assert recommend_settings(HardwareInfo(24, 16 * GIB, 8)).workers == 5


def test_recommended_workers_fall_back_to_half_logical_cores() -> None:
    recommendation = recommend_settings(HardwareInfo(12, 32 * GIB))

    assert recommendation.workers == 6
    assert recommendation.threads_per_worker == 1
    assert recommendation.reason is not None
    assert "Physical CPU cores" in recommendation.reason


def test_windows_physical_cpu_parser_counts_core_relations_and_skips_others() -> None:
    def record(relation: int, size: int) -> bytes:
        return (
            relation.to_bytes(4, "little")
            + size.to_bytes(4, "little")
            + bytes(size - 8)
        )

    buffer = record(0, 16) + record(2, 8) + record(0, 24)

    assert _parse_windows_physical_cpu_count(buffer) == 2
    assert _parse_windows_physical_cpu_count(bytes(7)) is None
    assert _parse_windows_physical_cpu_count(record(0, 16)[:12]) is None


def _write_linux_topology(
    root: Path,
    cpu: int,
    *,
    siblings: str | None = None,
    package: str | None = None,
    core: str | None = None,
) -> None:
    topology = root / f"cpu{cpu}" / "topology"
    topology.mkdir(parents=True)
    if siblings is not None:
        (topology / "thread_siblings_list").write_text(siblings)
    if package is not None:
        (topology / "physical_package_id").write_text(package)
    if core is not None:
        (topology / "core_id").write_text(core)


def test_linux_physical_cpu_count_groups_smt_siblings_and_distinct_clusters(
    tmp_path: Path,
) -> None:
    _write_linux_topology(tmp_path, 0, siblings="0-1", package="0", core="0")
    _write_linux_topology(tmp_path, 1, siblings="0-1", package="0", core="0")
    _write_linux_topology(tmp_path, 2, siblings="2-3", package="0", core="0")
    _write_linux_topology(tmp_path, 3, siblings="2-3", package="0", core="0")

    assert _linux_physical_cpu_count(tmp_path) == 2


def test_linux_physical_cpu_count_falls_back_to_package_and_core(
    tmp_path: Path,
) -> None:
    _write_linux_topology(tmp_path, 0, package="0", core="0")
    _write_linux_topology(tmp_path, 1, package="0", core="0")
    _write_linux_topology(tmp_path, 2, package="1", core="0")

    assert _linux_physical_cpu_count(tmp_path) == 2


def test_settings_round_trip_and_first_detection_not_repeated(
    tmp_path: Path,
) -> None:
    expected = load_or_detect(tmp_path, HardwareInfo(12, 16 * GIB))
    path = tmp_path / "performance-settings.json"
    original = path.read_bytes()
    assert load_or_detect(tmp_path, HardwareInfo(3, 2 * GIB)) == expected
    assert path.read_bytes() == original
    changed = set_overrides(tmp_path, workers=8, threads_per_worker=3)
    assert load_or_detect(tmp_path) == changed
    assert clear_overrides(tmp_path).worker_override is None


def test_setting_one_override_preserves_the_other(tmp_path: Path) -> None:
    set_overrides(tmp_path, workers=4, threads_per_worker=3)
    assert set_overrides(tmp_path, workers=6).threads_override == 3
    assert set_overrides(tmp_path, threads_per_worker=5).worker_override == 6


def test_reassessment_changes_recommendations_but_preserves_overrides(
    tmp_path: Path,
) -> None:
    set_overrides(tmp_path, workers=20, threads_per_worker=4)
    updated = reassess(tmp_path, HardwareInfo(24, 32 * GIB))
    assert updated.recommended.ram_worker_cap == 11
    assert updated.worker_override == 20
    assert updated.threads_override == 4


@pytest.mark.parametrize(
    "payload",
    [
        b"{broken",
        b'{"schema_version":99}',
        json.dumps(
            {
                "schema_version": 1,
                "recommended": {
                    "workers": True,
                    "threads_per_worker": 2,
                    "ram_worker_cap": 1,
                    "reason": None,
                },
                "overrides": {"workers": None, "threads_per_worker": None},
            }
        ).encode(),
    ],
)
def test_invalid_settings_are_refused_without_modification(
    tmp_path: Path, payload: bytes
) -> None:
    path = tmp_path / "performance-settings.json"
    path.write_bytes(payload)
    with pytest.raises(PerformanceSettingsError, match="settings|schema|positive"):
        load_or_detect(tmp_path, HardwareInfo(2, GIB))
    assert path.read_bytes() == payload


@pytest.mark.parametrize("schema_version", ["true", "1.0"])
def test_non_integer_schema_versions_are_refused_without_modification(
    tmp_path: Path, schema_version: str
) -> None:
    payload = f'{{"schema_version":{schema_version}}}'.encode()
    path = tmp_path / "performance-settings.json"
    path.write_bytes(payload)
    with pytest.raises(PerformanceSettingsError, match="schema version"):
        load_or_detect(tmp_path)
    assert path.read_bytes() == payload


def test_invalid_overrides_are_refused(tmp_path: Path) -> None:
    with pytest.raises(PerformanceSettingsError):
        set_overrides(tmp_path, workers=True)
    with pytest.raises(PerformanceSettingsError):
        set_overrides(tmp_path, threads_per_worker=0)


def test_resolution_honors_override_clip_limit_and_rejects_excess_threads() -> None:
    settings = PerformanceSettings(RecommendedSettings(4, 2, 5), worker_override=8)
    resolved = resolve_workers(settings, 3, 12)
    assert resolved.usable and resolved.workers == 3
    assert len(resolved.notes) == 2
    unusable = resolve_workers(
        PerformanceSettings(RecommendedSettings(1, 2, 5), threads_override=8), 4, 4
    )
    assert not unusable.usable
    assert unusable.reason is not None


def test_worker_override_above_logical_cpus_is_unusable_even_with_fewer_clips() -> None:
    resolved = resolve_workers(
        PerformanceSettings(RecommendedSettings(1, 2, 5), worker_override=5),
        2,
        4,
    )

    assert not resolved.usable
    assert resolved.workers == 2
    assert resolved.reason is not None
    assert "worker override 5" in resolved.reason.lower()
    assert "logical cpu count of 4" in resolved.reason.lower()


def test_worker_override_cpu_check_does_not_apply_without_detection() -> None:
    resolved = resolve_workers(
        PerformanceSettings(RecommendedSettings(1, 2, 5), worker_override=8),
        4,
        None,
    )

    assert resolved.usable
    assert resolved.workers == 4


def test_worker_override_equal_to_logical_cpus_is_usable() -> None:
    resolved = resolve_workers(
        PerformanceSettings(RecommendedSettings(1, 2, 5), worker_override=4),
        4,
        4,
    )

    assert resolved.usable
    assert resolved.workers == 4


def test_worker_override_above_ram_cap_within_logical_cpus_is_usable() -> None:
    resolved = resolve_workers(
        PerformanceSettings(RecommendedSettings(1, 2, 2), worker_override=4),
        4,
        4,
    )

    assert resolved.usable
    assert resolved.workers == 4
    assert any("exceeds the RAM-derived default cap" in note for note in resolved.notes)


@pytest.mark.portable
def test_real_hardware_detection_returns_positive_values() -> None:
    detected = detect_hardware()
    assert detected.logical_cpu_count is not None and detected.logical_cpu_count > 0
    assert (
        detected.physical_memory_bytes is not None
        and detected.physical_memory_bytes > 0
    )
    assert detected.physical_cpu_count is None or (
        detected.physical_cpu_count > 0
        and detected.physical_cpu_count <= detected.logical_cpu_count
    )
