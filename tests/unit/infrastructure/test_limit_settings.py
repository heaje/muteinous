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
        '{"schema_version": 1, "limits": {"max_speech_clip_seconds": 7201}}',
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


def test_speech_clip_limit_range_and_round_trip(tmp_path: Path) -> None:
    for value in (1799, 7201):
        with pytest.raises(ValueError):
            AudioLimits(max_speech_clip_seconds=value)
    with pytest.raises(ValueError):
        AudioLimits(max_speech_clip_seconds=True)
    assert AudioLimits(max_speech_clip_seconds=1800).max_speech_clip_seconds == 1800
    assert AudioLimits(max_speech_clip_seconds=7200).max_speech_clip_seconds == 7200
    raised = AudioLimits(max_speech_clip_seconds=3600)
    save_limits(tmp_path, raised)
    assert load_limits(tmp_path) == raised
    path = tmp_path / SETTINGS_FILENAME
    data = json.loads(path.read_text())
    data["limits"]["max_speech_clip_seconds"] = 7201
    path.write_text(json.dumps(data))
    with pytest.raises(LimitSettingsError):
        load_limits(tmp_path)
