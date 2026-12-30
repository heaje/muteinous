"""User-supplied archive decryption key value."""

from __future__ import annotations

import base64
import binascii
import re


class ArchiveKey:
    """A 256-bit archive key with deliberately redacted representations."""

    __slots__ = ("_value",)

    def __init__(self, value: bytes):
        if len(value) != 32:
            raise ValueError("archive key must contain 32 bytes")
        self._value = bytes(value)

    @classmethod
    def parse(cls, text: str) -> ArchiveKey:
        candidate = text.strip()
        if candidate.startswith(("0x", "0X")):
            candidate = candidate[2:]
        try:
            if re.fullmatch(r"[0-9a-fA-F]{64}", candidate):
                return cls(bytes.fromhex(candidate))
            decoded = base64.b64decode(candidate, validate=True)
            if len(decoded) == 32:
                return cls(decoded)
        except ValueError, binascii.Error:
            pass
        raise ValueError(
            "archive key must be 64 hexadecimal characters or base64 for 32 bytes"
        )

    @property
    def value(self) -> bytes:
        return self._value

    def __repr__(self) -> str:
        return "ArchiveKey(<redacted>)"

    __str__ = __repr__
