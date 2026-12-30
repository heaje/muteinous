import base64

import pytest

from muteinous.core.archive_key import ArchiveKey


def test_archive_key_parses_hex_and_base64_without_exposing_material() -> None:
    raw = bytes(range(32))
    key = ArchiveKey.parse("  0x" + raw.hex() + "  ")
    assert key.value == raw
    assert ArchiveKey.parse(base64.b64encode(raw).decode()).value == raw
    assert raw.hex() not in repr(key)
    assert raw.hex() not in str(key)


def test_archive_key_parse_error_does_not_echo_input() -> None:
    secret_like_input = "not-a-key-secret-value"
    with pytest.raises(ValueError) as error:
        ArchiveKey.parse(secret_like_input)
    assert secret_like_input not in str(error.value)
