"""Explicit built-in list (no dynamic registration); earlier formats win."""

from collections.abc import Callable

from muteinous.infrastructure.tools.vgmstream import VgmstreamDecoder
from muteinous.plugins.video_games.formats.audio.archives import zip_format
from muteinous.plugins.video_games.formats.audio.ast import AST_FORMAT
from muteinous.plugins.video_games.formats.audio.base import AudioFormat
from muteinous.plugins.video_games.formats.audio.containers import (
    bank_format,
    package_format,
)
from muteinous.plugins.video_games.formats.audio.fsb import (
    fmod_format,
    fsb_format,
)
from muteinous.plugins.video_games.formats.audio.isb import isb_format
from muteinous.plugins.video_games.formats.audio.mp3 import MP3_FORMAT
from muteinous.plugins.video_games.formats.audio.ogg import OGG_FORMAT
from muteinous.plugins.video_games.formats.audio.sead import sead_format
from muteinous.plugins.video_games.formats.audio.unity import unity_format
from muteinous.plugins.video_games.formats.audio.vpk import vpk_format
from muteinous.plugins.video_games.formats.audio.wav import WAV_FORMAT
from muteinous.plugins.video_games.formats.audio.wavc import WAVC_FORMAT
from muteinous.plugins.video_games.formats.audio.wem import wem_format


def audio_formats(
    decoder: Callable[[], VgmstreamDecoder] | None = None,
) -> tuple[AudioFormat, ...]:
    """Build the supported format list with an optional Wwise decoder."""
    # Earlier formats win when more than one format recognizes a candidate.
    inner = (
        AST_FORMAT,
        wem_format(decoder),
        bank_format(decoder),
        package_format(decoder),
        fsb_format(decoder),
        unity_format(decoder),
        fmod_format(decoder),
        isb_format(decoder),
        sead_format(decoder),
        WAV_FORMAT,
        WAVC_FORMAT,
        OGG_FORMAT,
        MP3_FORMAT,
    )
    zipped = zip_format(inner)
    return (*inner, zipped, vpk_format((*inner, zipped)))


AUDIO_FORMATS: tuple[AudioFormat, ...] = audio_formats()
