"""Bounded block decompression shared by Unreal container readers."""

from __future__ import annotations

import importlib
import zlib

from muteinous.plugins.video_games.formats.containers.lzo import (
    decompress as lzo_decompress,
)
from muteinous.plugins.video_games.formats.errors import (
    MalformedFormat,
    UnsupportedFormat,
)


def decode_block(
    method: str, data: bytes, expected: int, prefix: int | None = None
) -> bytes:
    """Decode one complete block, or return a requested decoded prefix."""
    if prefix is not None and prefix <= 0:
        return b""
    try:
        if method in ("Zlib", "Gzip"):
            decoder = zlib.decompressobj(
                zlib.MAX_WBITS if method == "Zlib" else zlib.MAX_WBITS | 16
            )
            if prefix is None:
                result = decoder.decompress(data, expected + 1)
                if (
                    len(result) > expected
                    or not decoder.eof
                    or decoder.unused_data
                    or decoder.unconsumed_tail
                ):
                    raise MalformedFormat("invalid compressed block")
                return result
            result = decoder.decompress(data, prefix)
            if len(result) < prefix:
                raise MalformedFormat("decoded block shorter than requested")
            return result
        if method == "LZO":
            result = lzo_decompress(data, expected)
            return result if prefix is None else result[:prefix]
        if method == "LZ4":
            import lz4.block  # type: ignore[import-untyped]

            result = bytes(lz4.block.decompress(data, uncompressed_size=expected))
        elif method == "Zstd":
            import compression.zstd

            zstd_decoder = compression.zstd.ZstdDecompressor(
                options={compression.zstd.DecompressionParameter.window_log_max: 24}
            )
            result = (
                zstd_decoder.decompress(data, prefix)
                if prefix is not None
                else zstd_decoder.decompress(data, expected + 1)
            )
            if prefix is None and (not zstd_decoder.eof or zstd_decoder.unused_data):
                raise MalformedFormat("invalid Zstandard block")
        elif method == "Oodle":
            try:
                module = importlib.import_module("muteinous_oozextract")
            except ImportError as error:
                raise UnsupportedFormat(
                    "Oodle compression requires the optional muteinous-oozextract package"
                ) from error
            try:
                result = module.decompress(data, expected)
            except ValueError as error:
                raise MalformedFormat("invalid Oodle block") from error
        else:
            raise UnsupportedFormat("unsupported compression method")
        if prefix is not None:
            return result[:prefix]
        if len(result) != expected:
            raise MalformedFormat("decoded block length mismatch")
        return result
    except MalformedFormat, UnsupportedFormat:
        raise
    except Exception as error:
        raise MalformedFormat("invalid compressed block") from error
