"""Tiny protocol worker for deterministic timeout and client contract tests."""

import json
import os
import struct
import sys
import threading

REQUEST = struct.Struct("<Qq")
RESPONSE = struct.Struct("<cQd")


def exact(stream, size):
    result = bytearray()
    while len(result) < size:
        chunk = stream.read(size - len(result))
        if not chunk:
            raise EOFError("short request")
        result.extend(chunk)
    return bytes(result)


def serve(mode):
    source = sys.stdin.buffer
    target = sys.stdout.buffer
    hello = json.dumps({"pid": os.getpid()}, separators=(",", ":")).encode()
    target.write(b"H" + struct.pack("<I", len(hello)) + hello)
    target.flush()

    while True:
        request = source.read(REQUEST.size)
        if not request:
            return
        if len(request) != REQUEST.size:
            request += exact(source, REQUEST.size - len(request))
        input_size, output_size = REQUEST.unpack(request)
        compressed = exact(source, input_size)
        if mode == "stall":
            threading.Event().wait()
            return
        output = compressed[:output_size]
        target.write(RESPONSE.pack(b"O", len(output), 0.0) + output)
        target.flush()


if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in {"stall", "respond"}:
        raise SystemExit("usage: timeout_child.py <stall|respond>")
    serve(sys.argv[1])
