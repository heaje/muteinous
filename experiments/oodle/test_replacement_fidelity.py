import pytest
from replacement_fidelity import read_pak, write_pak, zstd


@pytest.mark.parametrize("method", ["none", "zlib", "zstd"])
def test_version_8b_replacement_round_trip(method: str) -> None:
    if method == "zstd" and zstd is None:
        pytest.skip("Python 3.14 compression.zstd is required")
    files = {
        "empty.bin": b"",
        "small.txt": b"synthetic pack fixture\x00" * 7,
        "multi-block.bin": bytes(range(251)) * 1400,
    }

    archive = write_pak(files, method)

    assert read_pak(archive) == files


def test_replacement_rejects_unsupported_method() -> None:
    with pytest.raises(ValueError, match="method must be"):
        write_pak({"x": b"x"}, "oodle")
