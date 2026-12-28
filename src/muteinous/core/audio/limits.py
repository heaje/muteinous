"""User-configurable limits for audio inspection, decoding, and speech analysis."""

from dataclasses import dataclass

LIMIT_RANGES: dict[str, tuple[int, int]] = {
    "max_sound_bytes": (512 * 1024**2, 2 * 1024**3),
    "max_bank_bytes": (2 * 1024**3, 4 * 1024**3),
    "max_bundle_bytes": (8 * 1024**3, 32 * 1024**3),
    "max_archive_audio_bytes": (32 * 1024**3, 256 * 1024**3),
    "decoder_timeout_seconds": (300, 3600),
    "max_speech_clip_seconds": (1800, 7200),
}


@dataclass(frozen=True, slots=True)
class AudioLimits:
    max_sound_bytes: int = 512 * 1024**2
    max_bank_bytes: int = 2 * 1024**3
    max_bundle_bytes: int = 8 * 1024**3
    max_archive_audio_bytes: int = 32 * 1024**3
    decoder_timeout_seconds: int = 300
    max_speech_clip_seconds: int = 30 * 60

    def __post_init__(self) -> None:
        for name, (minimum, maximum) in LIMIT_RANGES.items():
            value = getattr(self, name)
            if (
                isinstance(value, bool)
                or not isinstance(value, int)
                or not minimum <= value <= maximum
            ):
                raise ValueError(f"{name} must be between {minimum} and {maximum}.")


DEFAULT_LIMITS = AudioLimits()


def describe_limit(value: int) -> str:
    for unit, label in ((1 << 30, "GiB"), (1 << 20, "MiB"), (1 << 10, "KiB")):
        if value >= unit and value % unit == 0:
            return f"{value // unit} {label}"
    return f"{value} bytes"
