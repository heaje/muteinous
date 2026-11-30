"""Explicit built-in list (no dynamic registration); earlier formats win."""

from muteinous.plugins.video_games.formats.audio.ast import AST_FORMAT
from muteinous.plugins.video_games.formats.audio.base import AudioFormat

# Earlier formats win when more than one format recognizes a candidate.
AUDIO_FORMATS: tuple[AudioFormat, ...] = (AST_FORMAT,)
