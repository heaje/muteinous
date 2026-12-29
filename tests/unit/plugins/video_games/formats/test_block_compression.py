from __future__ import annotations

import sys
from types import ModuleType

import pytest

from muteinous.plugins.video_games.formats.containers.compression import decode_block
from muteinous.plugins.video_games.formats.errors import (
    MalformedFormat,
    UnsupportedFormat,
)


def test_oodle_uses_optional_module_lazily(monkeypatch: pytest.MonkeyPatch) -> None:
    payload = b"decoded block"
    module = ModuleType("muteinous_oozextract")
    setattr(module, "decompress", lambda data, output_size: payload)
    monkeypatch.setitem(sys.modules, module.__name__, module)

    assert decode_block("Oodle", b"encoded", len(payload)) == payload
    assert decode_block("Oodle", b"encoded", len(payload), 4) == payload[:4]


def test_nonpositive_prefix_does_not_invoke_decompressor() -> None:
    assert decode_block("Zlib", b"not compressed", 10, 0) == b""
    assert decode_block("Oodle", b"not compressed", 10, -1) == b""


def test_oodle_missing_is_an_unsupported_format(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delitem(sys.modules, "muteinous_oozextract", raising=False)
    monkeypatch.setattr(
        "muteinous.plugins.video_games.formats.containers.compression.importlib.import_module",
        lambda _name: (_ for _ in ()).throw(ImportError("not installed")),
    )

    with pytest.raises(UnsupportedFormat, match="muteinous-oozextract"):
        decode_block("Oodle", b"encoded", 3)


def test_oodle_value_error_is_malformed() -> None:
    module = ModuleType("muteinous_oozextract")
    setattr(
        module,
        "decompress",
        lambda _data, _size: (_ for _ in ()).throw(ValueError("bad")),
    )
    sys.modules[module.__name__] = module
    try:
        with pytest.raises(MalformedFormat):
            decode_block("Oodle", b"encoded", 3)
    finally:
        del sys.modules[module.__name__]
