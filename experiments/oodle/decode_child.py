"""Length-prefixed pyooz worker with bounded requests."""

import json
import os
import struct
import sys
import time

MAX_INPUT = 32 * 1024 * 1024
MAX_OUTPUT = 128 * 1024 * 1024
REQUEST = struct.Struct("<Qq")
RESPONSE = struct.Struct("<cQd")


def read_exact(stream, size):
    result = bytearray()
    while len(result) < size:
        chunk = stream.read(size - len(result))
        if not chunk:
            return None
        result.extend(chunk)
    return bytes(result)


def send(target, status, output=b"", seconds=0.0):
    target.write(RESPONSE.pack(status, len(output), seconds))
    if output:
        target.write(output)
    target.flush()


def serve():
    import ooz

    source = sys.stdin.buffer
    target = sys.stdout.buffer
    hello = json.dumps(
        {"pid": os.getpid(), "python": sys.version.split()[0]}, separators=(",", ":")
    ).encode()
    target.write(b"H" + struct.pack("<I", len(hello)) + hello)
    target.flush()
    while True:
        header = read_exact(source, REQUEST.size)
        if header is None:
            return
        input_size, output_size = REQUEST.unpack(header)
        if input_size > MAX_INPUT:
            send(target, b"R")
            return
        compressed = read_exact(source, input_size)
        if compressed is None:
            return
        if output_size <= 0 or output_size > MAX_OUTPUT:
            send(target, b"R")
            continue
        try:
            start = time.perf_counter()
            output = ooz.decompress(compressed, output_size)
            elapsed = time.perf_counter() - start
            if not isinstance(output, bytes):
                output = bytes(output)
        except Exception:
            send(target, b"E")
            continue
        send(target, b"O", output, elapsed)


if __name__ == "__main__":
    serve()
