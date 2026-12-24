"""Explicit built-in list (no dynamic registration); earlier formats win."""

from muteinous.plugins.video_games.formats.audio.ast import AST_FORMAT
from muteinous.plugins.video_games.formats.audio.base import AudioFormat
from muteinous.plugins.video_games.formats.audio.ogg import OGG_FORMAT
from muteinous.plugins.video_games.formats.audio.wav import WAV_FORMAT
from muteinous.plugins.video_games.formats.audio.wavc import WAVC_FORMAT

# Earlier formats win when more than one format recognizes a candidate.
AUDIO_FORMATS: tuple[AudioFormat, ...] = (
    AST_FORMAT,
    WAV_FORMAT,
    WAVC_FORMAT,
    OGG_FORMAT,
)
