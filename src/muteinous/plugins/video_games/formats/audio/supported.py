"""Explicit built-in list (no dynamic registration); earlier formats win."""

from collections.abc import Callable
from typing import TYPE_CHECKING

from muteinous.core.audio.limits import DEFAULT_LIMITS, AudioLimits
from muteinous.infrastructure.tools.vgmstream import (
    VgmstreamDecoder,
    with_time_limit,
)
from muteinous.plugins.video_games.formats.audio.acm import acm_format
from muteinous.plugins.video_games.formats.audio.archives import zip_format
from muteinous.plugins.video_games.formats.audio.ast import AST_FORMAT
from muteinous.plugins.video_games.formats.audio.base import AudioFormat
from muteinous.plugins.video_games.formats.audio.bif import bif_format
from muteinous.plugins.video_games.formats.audio.containers import (
    bank_format,
    package_format,
)
from muteinous.plugins.video_games.formats.audio.craf import craf_format
from muteinous.plugins.video_games.formats.audio.fbq import fbq_format
from muteinous.plugins.video_games.formats.audio.fsb import (
    fmod_format,
    fsb_format,
)
from muteinous.plugins.video_games.formats.audio.iostore import iostore_format
from muteinous.plugins.video_games.formats.audio.isb import isb_format
from muteinous.plugins.video_games.formats.audio.mp3 import MP3_FORMAT
from muteinous.plugins.video_games.formats.audio.ogg import OGG_FORMAT
from muteinous.plugins.video_games.formats.audio.opus_packets import OPUS_PACKETS_FORMAT
from muteinous.plugins.video_games.formats.audio.p3a import p3a_format
from muteinous.plugins.video_games.formats.audio.pak import pak_format
from muteinous.plugins.video_games.formats.audio.sead import sead_format
from muteinous.plugins.video_games.formats.audio.unity import unity_format
from muteinous.plugins.video_games.formats.audio.upk import upk_format
from muteinous.plugins.video_games.formats.audio.vpk import vpk_format
from muteinous.plugins.video_games.formats.audio.wav import WAV_FORMAT
from muteinous.plugins.video_games.formats.audio.wavc import WAVC_FORMAT
from muteinous.plugins.video_games.formats.audio.wem import wem_format
from muteinous.plugins.video_games.formats.audio.wwise_chain import wwise_chain_format
from muteinous.plugins.video_games.formats.audio.xwb import xwb_format

if TYPE_CHECKING:
    from muteinous.core.archive_key import ArchiveKey


def audio_formats(
    decoder: Callable[[], VgmstreamDecoder] | None = None,
    limits: AudioLimits = DEFAULT_LIMITS,
    archive_key: ArchiveKey | None = None,
) -> tuple[AudioFormat, ...]:
    """Build the supported format list with an optional Wwise decoder."""
    if decoder is not None:
        decoder = with_time_limit(decoder, float(limits.decoder_timeout_seconds))
    sead = sead_format(decoder, limits)
    bank = bank_format(decoder, limits)
    isb = isb_format(decoder, limits)
    # Earlier formats win when more than one format recognizes a candidate.
    inner = (
        AST_FORMAT,
        wem_format(decoder, limits),
        bank,
        package_format(decoder, limits),
        fsb_format(decoder, limits),
        unity_format(decoder, limits),
        fmod_format(decoder, limits),
        isb,
        sead,
        WAV_FORMAT,
        WAVC_FORMAT,
        acm_format(decoder, limits),
        OGG_FORMAT,
        MP3_FORMAT,
        xwb_format(limits),
    )
    zipped = zip_format(inner, limits)
    return (
        *inner,
        wwise_chain_format(decoder, limits),
        zipped,
        vpk_format((*inner, zipped), limits),
        bif_format(inner, limits),
        p3a_format(inner, limits),
        fbq_format(inner, limits),
        pak_format((*inner, zipped), limits, archive_key=archive_key),
        iostore_format((*inner, zipped), limits, archive_key=archive_key),
        craf_format(sead, limits),
        upk_format(bank, isb, limits),
        OPUS_PACKETS_FORMAT,
    )


# Raise this when reading an unchanged file could give a different result: sounds
# added or dropped, segment IDs, audio metadata, failures, skipped notes or decoded
# samples, including through a decoder or library upgrade. Comments, refactors and
# code that only writes files do not count. Saved scans and speech from another
# revision are not reused. Nothing checks this automatically.
READER_REVISION = 10

AUDIO_FORMATS: tuple[AudioFormat, ...] = audio_formats()
