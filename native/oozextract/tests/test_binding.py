import pytest
from muteinous_oozextract import OodleError, decompress
from oodle_streams import mermaid_periodic

BLOCK_SIZE = 0x40000
BLOCK_HEADER = b"\x4c\x06"
STORED_BLOCK = BLOCK_HEADER + b"\xab" * BLOCK_SIZE


def test_decompresses_synthetic_stored_blocks() -> None:
    data = STORED_BLOCK + BLOCK_HEADER + b"\xcd" * BLOCK_SIZE

    assert decompress(data, 2 * BLOCK_SIZE) == (
        b"\xab" * BLOCK_SIZE + b"\xcd" * BLOCK_SIZE
    )


@pytest.mark.parametrize(
    "data",
    [
        b"",
        BLOCK_HEADER,
        b"\x00\x00",
    ],
)
def test_invalid_or_truncated_data_raises_oodle_error(data: bytes) -> None:
    with pytest.raises(OodleError):
        decompress(data, BLOCK_SIZE)


def test_short_decoded_output_raises_oodle_error() -> None:
    with pytest.raises(OodleError):
        decompress(STORED_BLOCK, BLOCK_SIZE + 1)


def test_decoder_panic_becomes_oodle_error() -> None:
    data = bytes.fromhex(
        "0c 0c 00 00 2b 10 ba 1c 00 13 43 dd 6d 86 c2 2b c5 2d f4 ff "
        "00 60 c4 6e a5 98 18 5c 94 d5 96 2f 28 52 75 21 fb 7f 8b 16 "
        "d8 94 e0 a0 ab c3 ec 78 a2"
    )

    with pytest.raises(OodleError, match="panicked"):
        decompress(data, BLOCK_SIZE)


def test_decompresses_authored_mermaid_stream_including_strong_compression() -> None:
    data = bytes(index % 16 for index in range(8192))
    stream = mermaid_periodic(data, 16)

    assert len(stream) < len(data) // 32
    assert decompress(stream, len(data)) == data


@pytest.mark.parametrize("output_size", [1 << 62, 1 << 63])
def test_unallocatable_output_size_raises_memory_error(output_size: int) -> None:
    with pytest.raises(MemoryError):
        decompress(b"", output_size)
