"""Synthetic-only vgmstream-compatible subprocess used by format tests."""

import json
import struct
import sys
import wave
from pathlib import Path


def main(args: list[str]) -> None:
    source = Path(args[-1])
    data = b""
    channels = rate = 0
    loop = None
    position = 12
    raw = source.read_bytes()
    while position + 8 <= len(raw):
        kind, size = struct.unpack_from("<4sI", raw, position)
        body = position + 8
        if kind == b"fmt ":
            _, channels, rate = struct.unpack_from("<HHI", raw, body)
        elif kind == b"data":
            data = raw[body : body + size]
        elif kind == b"smpl" and size >= 52:
            start, end = struct.unpack_from("<II", raw, body + 36)
            loop = {"start": start, "end": end + 1}
        position = body + size
    if "--rate" in args:
        rate = int(args[args.index("--rate") + 1])
    frames = len(data) // (2 * channels)
    output = Path(args[args.index("-o") + 1])
    with wave.open(str(output), "wb") as target:
        target.setnchannels(channels)
        target.setsampwidth(2)
        target.setframerate(rate)
        target.writeframes(data[: frames * channels * 2])
    print(
        json.dumps(
            {
                "sampleRate": rate,
                "channels": channels,
                "numberOfSamples": frames,
                "playSamples": frames,
                "metadataSource": (
                    "Generic synthetic format" if "--generic" in args else "Wwise"
                ),
                "loopingInfo": loop,
            }
        )
    )


if __name__ == "__main__":
    main(sys.argv[1:])
