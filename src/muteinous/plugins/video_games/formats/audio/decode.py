"""Small PyAV codec-context adapter for native audio readers."""

from typing import Any, cast

import av

from muteinous.plugins.video_games.formats.errors import DecodeFailed


def create_decoder(name: str, extradata: bytes, rate: int, channels: int) -> Any:
    """Create an audio decoder for an already-framed native codec stream."""
    try:
        decoder = av.CodecContext.create(name, "r")
        decoder.extradata = extradata
        setattr(decoder, "sample_rate", rate)
        setattr(decoder, "layout", "mono" if channels == 1 else "stereo")
        return decoder
    except av.error.FFmpegError as error:
        raise DecodeFailed("Audio decoder refused the stream setup") from error


def decode_packet(decoder: Any, data: bytes | None) -> list[Any]:
    """Decode one packet, or flush when data is None."""
    try:
        return cast(
            list[Any], decoder.decode(None if data is None else av.Packet(data))
        )
    except av.error.FFmpegError as error:
        raise DecodeFailed("Audio decoder could not decode a packet") from error


def interleaved(frame: Any) -> bytes:
    """Return little-endian interleaved PCM from a PyAV audio frame."""
    import numpy as np

    samples = frame.to_ndarray()
    if frame.format.name in ("s16", "s16p"):
        dtype: Any = np.dtype("<i2")
    elif frame.format.name in ("flt", "fltp"):
        dtype = np.dtype("<f4")
    else:
        raise DecodeFailed("Audio decoder returned an unsupported sample format")
    if frame.format.is_planar:
        samples = samples.T.reshape(-1)
    else:
        samples = samples.reshape(-1)
    return cast(bytes, samples.astype(dtype, copy=False).tobytes())
