"""Small synthetic Xbox ADPCM block-chain fixtures."""

import struct

import numpy as np

_CHANGE = [-1, -1, -1, -1, 2, 4, 6, 8] * 2
_STEP = np.array(
    [
        7,
        8,
        9,
        10,
        11,
        12,
        13,
        14,
        16,
        17,
        19,
        21,
        23,
        25,
        28,
        31,
        34,
        37,
        41,
        45,
        50,
        55,
        60,
        66,
        73,
        80,
        88,
        97,
        107,
        118,
        130,
        143,
        157,
        173,
        190,
        209,
        230,
        253,
        279,
        307,
        337,
        371,
        408,
        449,
        494,
        544,
        598,
        658,
        724,
        796,
        876,
        963,
        1060,
        1166,
        1282,
        1411,
        1552,
        1707,
        1878,
        2066,
        2272,
        2499,
        2749,
        3024,
        3327,
        3660,
        4026,
        4428,
        4871,
        5358,
        5894,
        6484,
        7132,
        7845,
        8630,
        9493,
        10442,
        11487,
        12635,
        13899,
        15289,
        16818,
        18500,
        20350,
        22385,
        24623,
        27086,
        29794,
        32767,
    ],
    dtype=np.int32,
)
_INDEX_CHANGE = np.array(_CHANGE, dtype=np.int32)


def _advance(index: int, values: list[int]) -> int:
    for value in values[:63]:
        index = max(0, min(88, index + _CHANGE[value]))
    return index


def xbox_sound(
    channels: int = 1,
    blocks: int = 40,
    seed: int = 7,
    first_index: int = 12,
    leading_silence_blocks: int = 0,
) -> bytes:
    rng = np.random.default_rng(seed)
    indices = [first_index + 8 * channel for channel in range(channels)]
    output = bytearray()
    for _ in range(leading_silence_blocks):
        output.extend(bytes(36 * channels))
    if leading_silence_blocks:
        indices = [0] * channels
    for block in range(blocks):
        headers = bytearray()
        values = [rng.integers(0, 16, 64).tolist() for _ in range(channels)]
        for channel in range(channels):
            headers.extend(struct.pack("<hBB", 0, indices[channel], 0))
        if channels == 1:
            output.extend(headers)
            output.extend(
                bytes(
                    values[0][index] | (values[0][index + 1] << 4)
                    for index in range(0, 64, 2)
                )
            )
        else:
            output.extend(headers)
            for word in range(8):
                for channel in range(2):
                    subset = values[channel][word * 8 : word * 8 + 8]
                    output.extend(
                        bytes(subset[i] | (subset[i + 1] << 4) for i in (0, 2, 4, 6))
                    )
        indices = [
            _advance(indices[channel], values[channel]) for channel in range(channels)
        ]
    return bytes(output)


def xbox_sound_with_zero_fill_tail(zero_blocks: int = 20) -> bytes:
    """Return an informative chain followed by an indexed drain and zero fill."""
    sound = xbox_sound()
    index = 12
    for offset in range(0, len(sound), 36):
        payload = sound[offset + 4 : offset + 36]
        values = [nibble for byte in payload for nibble in (byte & 15, byte >> 4)]
        index = _advance(index, values)
    draining_blocks = bytearray()
    while index:
        draining_blocks.extend(struct.pack("<hBB", 1, index, 0) + bytes(32))
        index = max(0, index - 63)
    if not draining_blocks:
        draining_blocks.extend(struct.pack("<hBB", 1, 0, 0) + bytes(32))
    return sound + bytes(draining_blocks) + bytes(36 * zero_blocks)


def aligned_sound(data: bytes) -> bytes:
    return bytes((-len(data)) % 128) + data


def encode_xbox_samples(samples: np.ndarray, initial_index: int = 0) -> bytes:
    """Encode 64-frame mono/stereo sample blocks for reader tests."""
    pcm = np.asarray(samples, dtype=np.int16)
    if pcm.ndim != 2 or pcm.shape[1] not in (1, 2) or pcm.shape[0] % 64:
        raise ValueError("samples must be 64-frame mono or stereo blocks")
    channels = pcm.shape[1]
    indices = [initial_index] * channels
    encoded = bytearray()
    for offset in range(0, len(pcm), 64):
        payloads: list[bytes] = []
        headers = bytearray()
        for channel in range(channels):
            predictor = int(pcm[offset, channel])
            index = indices[channel]
            headers.extend(struct.pack("<hBB", predictor, index, 0))
            nibbles: list[int] = []
            for target in pcm[offset + 1 : offset + 64, channel]:
                step = int(_STEP[index])
                difference = int(target) - predictor
                nibble = 8 if difference < 0 else 0
                magnitude = abs(difference)
                delta = step >> 3
                for bit, threshold in ((4, step), (2, step >> 1), (1, step >> 2)):
                    if magnitude >= threshold:
                        nibble |= bit
                        delta += threshold
                        magnitude -= threshold
                predictor += -delta if nibble & 8 else delta
                predictor = max(-32768, min(32767, predictor))
                index = max(0, min(88, index + int(_INDEX_CHANGE[nibble])))
                nibbles.append(nibble)
            packed = bytearray(32)
            for number, nibble in enumerate(nibbles):
                packed[number // 2] |= nibble << (4 * (number & 1))
            payloads.append(bytes(packed))
            indices[channel] = index
        encoded.extend(headers)
        if channels == 1:
            encoded.extend(payloads[0])
        else:
            for word in range(8):
                encoded.extend(payloads[0][word * 4 : word * 4 + 4])
                encoded.extend(payloads[1][word * 4 : word * 4 + 4])
    return bytes(encoded)
