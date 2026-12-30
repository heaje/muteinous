import io

import numpy as np
import pytest

from muteinous.plugins.video_games.formats.audio.opus_packets import (
    OPUS_PACKETS_FORMAT,
)
from muteinous.plugins.video_games.formats.audio.xbox_adpcm import (
    XboxAdpcmReader,
    find_sounds,
)
from muteinous.plugins.video_games.formats.errors import ReadCancelled
from tests.support.opus_packets import aligned_file, clip, opus_packets
from tests.support.xbox_adpcm import (
    encode_xbox_samples,
    xbox_sound,
    xbox_sound_with_zero_fill_tail,
)


@pytest.mark.parametrize("channels", [1, 2])
def test_finds_and_decodes_aligned_sound(channels: int) -> None:
    raw = bytes(128) + xbox_sound(channels)
    found = find_sounds(io.BytesIO(raw), 0, len(raw), alignment=128)
    sound = found[0]
    assert (sound.offset, sound.size, sound.channels) == (128, len(raw) - 128, channels)
    reader = XboxAdpcmReader(io.BytesIO(raw[128:]), sound.size, channels, 44100)
    blocks = list(reader.blocks())
    assert reader.native_encoding == "xbox-adpcm"
    assert reader.info.frames == 40 * 64
    assert sum(map(len, blocks)) == reader.info.frames * reader.info.frame_bytes


def test_finder_ignores_zero_random_and_constant_data() -> None:
    random_bytes = (
        np.random.default_rng(385).integers(0, 256, size=4096, dtype=np.uint8).tobytes()
    )
    raw = bytes(4096) + b"\x83" * 4096 + bytes(range(256)) * 16 + random_bytes
    assert not find_sounds(io.BytesIO(raw), 0, len(raw))


def test_finder_skips_large_zero_region() -> None:
    prefix = bytes(1024 * 1024)
    sound = xbox_sound()
    raw = prefix + sound
    found = find_sounds(io.BytesIO(raw), 0, len(raw))
    assert [(item.offset, item.size, item.channels) for item in found] == [
        (len(prefix), len(sound), 1)
    ]


def test_finder_trims_all_zero_blocks_after_indexed_chain() -> None:
    sound = xbox_sound_with_zero_fill_tail()
    found = find_sounds(io.BytesIO(sound), 0, len(sound))
    assert [(item.offset, item.size, item.channels) for item in found] == [
        (0, len(sound) - 20 * 36, 1)
    ]


def test_finder_alignment_is_absolute_to_stream() -> None:
    raw = bytes(128) + xbox_sound()
    found = find_sounds(io.BytesIO(raw), 37, len(raw), alignment=128)
    assert [(sound.offset, sound.size) for sound in found] == [(128, len(raw) - 128)]


def test_stereo_reader_preserves_encoded_channel_sources() -> None:
    rate = 44100
    time = np.arange(256) / rate
    source = np.column_stack(
        (
            12000 * np.sin(2 * np.pi * 440 * time),
            9000 * np.sin(2 * np.pi * 1100 * time),
        )
    ).astype(np.int16)
    raw = encode_xbox_samples(source)
    reader = XboxAdpcmReader(io.BytesIO(raw), len(raw), 2, rate)
    decoded = np.frombuffer(b"".join(reader.blocks()), dtype="<i2").reshape(-1, 2)
    assert decoded.shape == source.shape
    assert np.corrcoef(decoded[:, 0], source[:, 0])[0, 1] > 0.9
    assert np.corrcoef(decoded[:, 1], source[:, 1])[0, 1] > 0.9


def test_finder_cancellation() -> None:
    with pytest.raises(ReadCancelled):
        find_sounds(io.BytesIO(bytes(512)), 0, 512, cancelled=lambda: True)


def test_adjacent_sounds_remain_separate() -> None:
    first = xbox_sound(1, first_index=12)
    second_offset = (len(first) + 127) // 128 * 128
    second = xbox_sound(1, first_index=50, leading_silence_blocks=64)
    raw = first + bytes(second_offset - len(first)) + second
    sounds = find_sounds(io.BytesIO(raw), 0, len(raw))
    assert [(sound.offset, sound.size) for sound in sounds] == [
        (0, len(first)),
        (second_offset, len(second)),
    ]


def test_listing_counts_adpcm_toward_read_coverage() -> None:
    opus = aligned_file(clip(opus_packets()))
    adpcm = xbox_sound(1, blocks=512)
    raw = opus + bytes((-len(opus)) % 128) + adpcm
    listing = OPUS_PACKETS_FORMAT.sounds
    assert listing is not None
    result = listing(io.BytesIO(raw), len(raw))
    assert [type(item).__name__ for item in result.sounds] == [
        "Sound",
        "XboxAdpcmSound",
    ]
    assert result.sounds[0].key == "0"
    assert result.sounds[1].offset == (len(opus) + 127) // 128 * 128
    assert not result.problems
