import io
import wave
from dataclasses import replace

import pytest

from muteinous.core.audio.limits import DEFAULT_LIMITS
from muteinous.plugins.video_games.formats.audio.p3a import p3a_format
from muteinous.plugins.video_games.formats.audio.supported import audio_formats
from muteinous.plugins.video_games.formats.errors import MalformedFormat
from tests.support.p3a import build_p3a


def test_p3a_content_recognition_and_non_audio_filtering() -> None:
    output = io.BytesIO()
    with wave.open(output, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(8000)
        wav.writeframes(b"\0\0" * 20)
    archive = build_p3a(
        [("extensionless", output.getvalue(), 0), ("ignored.bin", b"other", 0)]
    )
    fmt = p3a_format(audio_formats())
    assert fmt.matches_head(archive[:8])
    assert fmt.sounds is not None
    listing = fmt.sounds(io.BytesIO(archive), len(archive))
    assert [item.key for item in listing.sounds] == ["extensionless"]


def test_p3a_nested_archive_and_per_sound_limit(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    nested = build_p3a([("nested.zip", b"PK\x03\x04" + b"payload", 0)])
    fmt = p3a_format(audio_formats())
    assert fmt.sounds is not None
    listing = fmt.sounds(io.BytesIO(nested), len(nested))
    assert not listing.sounds
    assert listing.problems
    output = io.BytesIO()
    with wave.open(output, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(8000)
        wav.writeframes(b"\0\0" * 20)
    from muteinous.core.audio.limits import LIMIT_RANGES

    monkeypatch.setitem(LIMIT_RANGES, "max_sound_bytes", (1, 2**31))
    limited = p3a_format(audio_formats(), replace(DEFAULT_LIMITS, max_sound_bytes=1))
    audio = build_p3a([("voice.wav", output.getvalue(), 0)])
    assert limited.sounds is not None
    limited_listing = limited.sounds(io.BytesIO(audio), len(audio))
    assert not limited_listing.sounds and limited_listing.problems


def test_corrupt_p3a_audio_entry_does_not_prevent_good_entry_open() -> None:
    output = io.BytesIO()
    with wave.open(output, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(8000)
        wav.writeframes(b"\0\0" * 30)
    good = output.getvalue()
    archive = bytearray(build_p3a([("bad.wav", good, 0), ("good.wav", good, 0)]))
    # First record's data starts immediately after both records.
    archive[-len(good) * 2] ^= 0x40
    fmt = p3a_format(audio_formats())
    assert fmt.sounds is not None and fmt.open_sound is not None
    listing = fmt.sounds(io.BytesIO(archive), len(archive))
    sounds = {sound.key: sound for sound in listing.sounds}
    with pytest.raises(MalformedFormat):
        with fmt.open_sound(io.BytesIO(archive), sounds["bad.wav"]):
            pass
    with fmt.open_sound(io.BytesIO(archive), sounds["good.wav"]) as reader:
        assert reader.info.frames == 30


def test_corrupt_unclaimed_entry_is_summarized() -> None:
    archive = bytearray(build_p3a([("ignored", b"not audio", 1)]))
    archive[48 + 304] ^= 0xFF
    fmt = p3a_format(audio_formats())
    assert fmt.sounds is not None
    listing = fmt.sounds(io.BytesIO(archive), len(archive))
    assert len(listing.problems) == 1
    assert listing.problems[0].key == ""
