"""Synthetic headerless Opus packet fixtures."""

import struct

import av
import numpy as np


def opus_packets(*, channels: int = 1, count: int = 8) -> list[bytes]:
    encoder = av.CodecContext.create("libopus", "w")
    encoder.sample_rate = 48000
    encoder.layout = "mono" if channels == 1 else "stereo"
    encoder.format = "s16"
    encoder.bit_rate = 64000
    encoder.options = {"application": "lowdelay", "frame_duration": "20"}
    encoder.open()
    samples = np.full((960, channels), 1200, dtype=np.int16)
    packets: list[bytes] = []
    for _ in range(count):
        frame = av.AudioFrame.from_ndarray(
            samples.reshape(1, -1), format="s16", layout=encoder.layout.name
        )
        frame.sample_rate = 48000
        packets.extend(bytes(packet) for packet in encoder.encode(frame))
    packets.extend(bytes(packet) for packet in encoder.encode(None))
    assert len(packets) >= count
    packets = packets[:count]
    assert all(packet[0] & 3 == 0 for packet in packets)
    assert len({packet[0] for packet in packets}) == 1
    return packets


def clip(packets: list[bytes], *, terminated: bool = True) -> bytes:
    output = bytearray()
    for index, packet in enumerate(packets):
        length = len(packet) * (-1 if terminated and index == len(packets) - 1 else 1)
        output.extend(struct.pack("<h", length))
        output.extend(packet)
    return bytes(output)


def aligned_file(*clips: bytes, gap: bytes = b"") -> bytes:
    output = bytearray()
    for index, data in enumerate(clips):
        if index:
            output.extend(gap)
        output.extend(bytes((-len(output)) % 128))
        output.extend(data)
        if index + 1 < len(clips):
            output.extend(bytes((-len(output)) % 128))
    return bytes(output)
