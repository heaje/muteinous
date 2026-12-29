import io
import wave

import pytest

from muteinous.plugins.video_games.formats.audio.bif import bif_format
from muteinous.plugins.video_games.formats.audio.supported import audio_formats
from muteinous.plugins.video_games.formats.errors import UnsupportedFormat
from tests.support.bif import build_bif


def _wav() -> bytes:
    stream = io.BytesIO()
    with wave.open(stream, "wb") as output:
        output.setnchannels(1)
        output.setsampwidth(2)
        output.setframerate(8000)
        output.writeframes(b"\0\0" * 20)
    return stream.getvalue()


def test_lists_and_opens_audio_by_content_and_reports_only_wav_type() -> None:
    wav = _wav()
    archive = build_bif([(12, wav, 99), (4, b"not wav", 4), (5, b"ignored", 3)])
    fmt = bif_format(audio_formats())
    assert fmt.sounds is not None
    listing = fmt.sounds(io.BytesIO(archive), len(archive))
    assert [sound.key for sound in listing.sounds] == ["12"]
    assert [problem.key for problem in listing.problems] == ["4"]
    assert fmt.open_sound is not None
    with fmt.open_sound(io.BytesIO(wav), listing.sounds[0]) as reader:
        assert reader.info.frames == 20


def test_compressed_variant_is_claimed_then_refused() -> None:
    fmt = bif_format(audio_formats())
    assert fmt.matches_head(b"BIF V1.0")
    assert fmt.sounds is not None
    with pytest.raises(UnsupportedFormat):
        fmt.sounds(io.BytesIO(b"BIF V1.0" + b"\0" * 12), 20)
