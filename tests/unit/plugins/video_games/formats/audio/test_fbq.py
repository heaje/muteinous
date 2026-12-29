import io
import wave
from dataclasses import replace

import pytest

from muteinous.core.audio.limits import DEFAULT_LIMITS
from muteinous.plugins.video_games.formats.audio.fbq import fbq_format
from muteinous.plugins.video_games.formats.audio.supported import audio_formats
from muteinous.plugins.video_games.formats.errors import MalformedFormat, ReadCancelled
from tests.support.fbq import build_fbq
from tests.support.wwise import build_wem
from tests.support.wwise_banks import build_bank


def wav_bytes() -> bytes:
    output = io.BytesIO()
    with wave.open(output, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(8000)
        wav.writeframes(b"\0\0" * 20)
    return output.getvalue()


def test_fbq_audio_content_first_and_nested_refusal() -> None:
    data = wav_bytes()
    archive = build_fbq(
        [("unusual", data, 1), ("ignored.bin", b"opaque", 1), ("nested.fbq", b"x", 1)]
    )
    fmt = fbq_format(audio_formats())
    assert fmt.matches_head(archive[: fmt.head_size])
    assert fmt.sounds is not None
    listing = fmt.sounds(io.BytesIO(archive), len(archive))
    assert [sound.key for sound in listing.sounds] == ["unusual"]
    assert any(problem.key == "nested.fbq" for problem in listing.problems)


def test_fbq_corrupt_compressed_audio_fails_independently() -> None:
    data = wav_bytes()
    archive = bytearray(build_fbq([("bad.wav", data, 2), ("good.wav", data, 2)]))
    index_size = int.from_bytes(archive[8:12], "little")
    archive[12 + index_size] ^= 0x80
    fmt = fbq_format(audio_formats())
    assert fmt.sounds is not None and fmt.open_sound is not None
    listing = fmt.sounds(io.BytesIO(archive), len(archive))
    sounds = {sound.key: sound for sound in listing.sounds}
    assert "bad.wav" not in sounds
    assert any(problem.key == "bad.wav" for problem in listing.problems)
    with fmt.open_sound(io.BytesIO(archive), sounds["good.wav"]) as reader:
        assert reader.info.frames == 20


def test_fbq_bank_and_sound_limit(monkeypatch: pytest.MonkeyPatch) -> None:
    bank = build_bank([(17, build_wem())])
    fmt = fbq_format(audio_formats())
    archive = build_fbq([("bank.bnk", bank, 1)])
    assert fmt.sounds is not None
    listing = fmt.sounds(io.BytesIO(archive), len(archive))
    assert [sound.key for sound in listing.sounds] == ["bank.bnk::17"]
    from muteinous.core.audio.limits import LIMIT_RANGES

    monkeypatch.setitem(LIMIT_RANGES, "max_sound_bytes", (1, 2**31))
    limited = fbq_format(audio_formats(), replace(DEFAULT_LIMITS, max_sound_bytes=1))
    audio = build_fbq([("voice.wav", wav_bytes(), 1)])
    assert limited.sounds is not None
    assert not limited.sounds(io.BytesIO(audio), len(audio)).sounds


def test_fbq_entry_name_limit_is_scoped_to_one_entry() -> None:
    bank = build_bank([(17, build_wem())])
    exact_name = "a" * 1020 + ".bnk"
    long_name = "b" * 1021 + ".bnk"
    archive = build_fbq(
        [(exact_name, bank, 1), (long_name, bank, 1), ("good.wav", wav_bytes(), 1)]
    )
    fmt = fbq_format(audio_formats())
    assert fmt.sounds is not None
    listing = fmt.sounds(io.BytesIO(archive), len(archive))
    keys = {sound.key for sound in listing.sounds}
    assert f"{exact_name}::17" in keys
    assert "good.wav" in keys
    refusals = [problem for problem in listing.problems if problem.key == long_name]
    assert len(refusals) == 1
    assert isinstance(refusals[0].error, MalformedFormat)
    assert "1024-character limit" in str(refusals[0].error)


def test_fbq_listing_cancellation() -> None:
    archive = build_fbq([("audio.wav", wav_bytes(), 1)])
    fmt = fbq_format(audio_formats())
    assert fmt.sounds is not None
    calls = 0

    def cancelled() -> bool:
        nonlocal calls
        calls += 1
        return calls > 1

    with pytest.raises(ReadCancelled):
        fmt.sounds(io.BytesIO(archive), len(archive), cancelled=cancelled)
