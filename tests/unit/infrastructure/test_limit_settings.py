import json
from pathlib import Path

import pytest

from muteinous.core.audio.limits import DEFAULT_LIMITS, AudioLimits
from muteinous.infrastructure.persistence.limit_settings import (
    SETTINGS_FILENAME,
    LimitSettingsError,
    load_limits,
    save_limits,
)


def test_limit_settings_round_trip_stores_only_changes(tmp_path: Path) -> None:
    changed = AudioLimits(max_sound_bytes=DEFAULT_LIMITS.max_sound_bytes + 1)
    save_limits(tmp_path, changed)
    assert load_limits(tmp_path) == changed
    assert json.loads((tmp_path / SETTINGS_FILENAME).read_text()) == {
        "schema_version": 1,
        "limits": {"max_sound_bytes": changed.max_sound_bytes},
    }


def test_absent_limit_settings_use_defaults(tmp_path: Path) -> None:
    assert load_limits(tmp_path) == DEFAULT_LIMITS


@pytest.mark.parametrize(
    "contents",
    [
        "{",
        '{"schema_version": true, "limits": {}}',
        '{"schema_version": 2, "limits": {}}',
        '{"schema_version": 1, "limits": {"unknown": 1}}',
        '{"schema_version": 1, "limits": {"max_sound_bytes": "1"}}',
        '{"schema_version": 1, "limits": {}, "unknown": 1}',
    ],
)
def test_invalid_settings_are_rejected_and_not_overwritten(
    tmp_path: Path, contents: str
) -> None:
    path = tmp_path / SETTINGS_FILENAME
    path.write_text(contents)
    with pytest.raises(LimitSettingsError):
        load_limits(tmp_path)
    with pytest.raises(LimitSettingsError):
        save_limits(tmp_path, DEFAULT_LIMITS)
    assert path.read_text() == contents


def test_audio_limits_refuse_out_of_range_and_bool_values() -> None:
    with pytest.raises(ValueError, match="max_sound_bytes"):
        AudioLimits(max_sound_bytes=1)
    with pytest.raises(ValueError, match="decoder_timeout_seconds"):
        AudioLimits(decoder_timeout_seconds=True)
