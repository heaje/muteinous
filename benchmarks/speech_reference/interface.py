"""Run the local speech-reference annotation and listening application."""

from __future__ import annotations

import argparse
import array
import json
import math
import os
import re
import socket
import sys
import threading
import wave
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Iterator
from urllib.parse import parse_qs, urlsplit

from interface_state import Conflict, Sessions, child, preflight, private_path

STATIC = Path(__file__).with_name("interface_web")
SESSION_PATH = re.compile(
    r"/api/state/([0-9a-f]{32})/session/(\d+)/(item|audio|wave|cursor)/(\d+)"
    r"(?:/(original|censored))?"
)
MAX_BODY = 1024 * 1024
ALLOWED_LOOPBACK_HOSTS = frozenset(
    {"localhost", "127.0.0.1", "openchamber-preview.localhost"}
)
PREVIEW_ORIGIN = re.compile(
    r"http://(localhost|127\.0\.0\.1|openchamber-preview\.localhost):([1-9][0-9]{0,4})"
)
LOOPBACK_AUTHORITY = re.compile(
    r"(localhost|127\.0\.0\.1|openchamber-preview\.localhost)(?::([1-9][0-9]{0,4}))?"
)


def loopback_authority(value: str) -> tuple[str, int] | None:
    """Parse an exact loopback HTTP authority; omitted HTTP port means 80."""
    match = LOOPBACK_AUTHORITY.fullmatch(value)
    if not match:
        return None
    port = int(match.group(2) or "80")
    if not 1 <= port <= 65535:
        return None
    return match.group(1), port


def loopback_origin(value: str | None) -> tuple[str, int] | None:
    if value is None or not value.startswith("http://"):
        return None
    return loopback_authority(value.removeprefix("http://"))


def preview_origin(value: str) -> str:
    """Accept one exact loopback http origin with an explicit port."""
    match = PREVIEW_ORIGIN.fullmatch(value)
    if not match or not 1 <= int(match.group(2)) <= 65535:
        raise argparse.ArgumentTypeError(
            "expected an exact http://localhost:PORT, http://127.0.0.1:PORT, "
            "or http://NAME.localhost:PORT origin"
        )
    return value


@contextmanager
def writer_lock(root: Path) -> Iterator[None]:
    """OS-held lock is released on process exit, including a crash."""
    root = private_path(str(root))
    root.mkdir(parents=True, exist_ok=True)
    with child(root, ".writer.lock").open("a+b") as lock:
        lock.seek(0)
        if os.name == "nt":
            import msvcrt

            if not lock.read(1):
                lock.write(b"\0")
                lock.flush()
            lock.seek(0)
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield


def peaks(path: Path, start: float, end: float, bins: int) -> list[list[float]]:
    """Return only original-audio extrema, with bounded working memory."""
    if not math.isfinite(start) or not math.isfinite(end) or not 0 <= start < end:
        raise ValueError("invalid waveform range")
    if not 1 <= bins <= 2000:
        raise ValueError("invalid waveform resolution")
    with wave.open(str(path), "rb") as stream:
        rate, width, frames = (
            stream.getframerate(), stream.getsampwidth(), stream.getnframes()
        )
        if width not in (1, 2, 3, 4) or stream.getcomptype() != "NONE":
            raise ValueError("unsupported waveform format")
        first = min(frames, int(start * rate))
        last = min(frames, math.ceil(end * rate))
        if last <= first:
            return []
        result = []
        scale = 2 ** (width * 8 - 1)
        stream.setpos(first)
        for i in range(bins):
            count = (last - first) * (i + 1) // bins - (last - first) * i // bins
            if not count:
                result.append([0.0, 0.0])
                continue
            low, high = scale, -scale
            while count:
                n = min(count, 8192)
                data = stream.readframes(n)
                if len(data) != n * width * stream.getnchannels():
                    raise ValueError("truncated waveform")
                if width == 1:
                    values = [value - 128 for value in data]
                elif width == 3:
                    values = [
                        int.from_bytes(data[j:j + 3], "little", signed=True)
                        for j in range(0, len(data), 3)
                    ]
                else:
                    values = array.array("h" if width == 2 else "i")
                    values.frombytes(data)
                    if sys.byteorder != "little":
                        values.byteswap()
                low, high = min(low, min(values)), max(high, max(values))
                count -= n
            result.append([low / scale, high / scale])
    return result


class Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = False

    def handle_error(self, request: Any, client_address: Any) -> None:
        print("Local request failed.", file=sys.stderr)

    def __init__(
        self, sessions: Sessions, port: int = 0, allow_origin: str | None = None
    ) -> None:
        self.sessions = sessions
        self.state_lock = threading.RLock()
        super().__init__(("127.0.0.1", port), Handler)
        self.origin = f"http://127.0.0.1:{self.server_port}"
        # The local origin always stays accepted. Preview opt-in is bound to
        # the exact approved hostname, while allowing its relay-assigned port
        # to change between server starts.
        match = PREVIEW_ORIGIN.fullmatch(allow_origin or "")
        self.preview_enabled = bool(
            match and 1 <= int(match.group(2)) <= 65535
        )

    def server_bind(self) -> None:
        # Windows defaults to SO_REUSEADDR, which can let another listener
        # claim an active endpoint. Its exclusive option is the counterpart
        # to the no-reuse bind semantics used on supported POSIX platforms.
        exclusive = getattr(socket, "SO_EXCLUSIVEADDRUSE", None)
        if exclusive is not None:
            self.socket.setsockopt(socket.SOL_SOCKET, exclusive, 1)
        super().server_bind()


class Handler(BaseHTTPRequestHandler):
    server: Server

    def log_message(self, format: str, *args: Any) -> None:
        # Neither private URLs nor exceptions belong in logs.
        return

    def security_headers(self) -> None:
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; script-src 'self'; style-src 'self'; "
            "media-src 'self'; connect-src 'self'; object-src 'none'; "
            "base-uri 'none'; frame-ancestors 'none'; form-action 'none'",
        )

    def json_response(self, value: Any, status: int = 200) -> None:
        raw = json.dumps(value, ensure_ascii=False, allow_nan=False).encode("utf-8")
        self.send_response(status)
        self.security_headers()
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(raw)

    def valid_host(self, write: bool = False) -> bool:
        local_authority = loopback_origin(self.server.origin)
        origin = self.headers.get("Origin")
        host_authority = loopback_authority(self.headers.get("Host", ""))
        origin_authority = loopback_origin(origin)
        host_allowed = bool(
            host_authority
            and (
                self.server.preview_enabled
                and host_authority[0] in ALLOWED_LOOPBACK_HOSTS
                or host_authority == local_authority
            )
        )
        origin_allowed = bool(
            origin_authority
            and (
                self.server.preview_enabled
                and origin_authority[0] in ALLOWED_LOOPBACK_HOSTS
                or origin_authority == local_authority
            )
        )
        return (
            host_allowed
            and (origin_allowed if write else origin is None or origin_allowed)
            and self.headers.get("Sec-Fetch-Site") in (None, "same-origin", "none")
        )

    def file_response(self, path: Path, mime: str, ranges: bool = False) -> None:
        with path.open("rb") as stream:
            size = os.fstat(stream.fileno()).st_size
            first, last = 0, size - 1
            requested = self.headers.get("Range") if ranges else None
            if requested:
                match = re.fullmatch(r"bytes=(\d*)-(\d*)", requested)
                if not match or not any(match.groups()):
                    self.range_error(size)
                    return
                a, b = match.groups()
                if a:
                    first = int(a)
                    last = min(last, int(b)) if b else last
                else:
                    first = max(0, size - int(b))
                if not 0 <= first <= last < size:
                    self.range_error(size)
                    return
            self.send_response(206 if requested else 200)
            self.security_headers()
            self.send_header("Content-Type", mime)
            self.send_header("Content-Length", str(max(0, last - first + 1)))
            if ranges:
                self.send_header("Accept-Ranges", "bytes")
            if requested:
                self.send_header("Content-Range", f"bytes {first}-{last}/{size}")
            self.end_headers()
            if self.command == "HEAD":
                return
            stream.seek(first)
            remaining = last - first + 1
            while remaining:
                data = stream.read(min(remaining, 65536))
                if not data:
                    break
                self.wfile.write(data)
                remaining -= len(data)

    def range_error(self, size: int) -> None:
        self.send_response(416)
        self.security_headers()
        self.send_header("Content-Range", f"bytes */{size}")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_HEAD(self) -> None:
        self.do_GET()

    def discard_rejected_body(self) -> None:
        """Consume only a small, explicitly declared request body."""
        lengths = self.headers.get_all("Content-Length", [])
        if len(lengths) != 1 or not re.fullmatch(r"[0-9]{1,7}", lengths[0]):
            return
        size = int(lengths[0])
        if 0 < size <= MAX_BODY:
            self.rfile.read(size)

    def do_GET(self) -> None:
        if not self.valid_host():
            self.json_response({"error": "Local origin required."}, 403)
            return
        try:
            url = urlsplit(self.path)
            static = {
                "/": ("index.html", "text/html; charset=utf-8"),
                "/app.js": ("app.js", "text/javascript; charset=utf-8"),
                "/player.js": ("player.js", "text/javascript; charset=utf-8"),
                "/transcript.js": ("transcript.js", "text/javascript; charset=utf-8"),
                "/style.css": ("style.css", "text/css; charset=utf-8"),
            }
            if url.path in static:
                name, mime = static[url.path]
                self.file_response(STATIC / name, mime)
                return
            if url.path == "/api/sessions":
                with self.server.state_lock:
                    self.json_response({"state_id": self.server.sessions.state_id, "sessions": [s.public() for s in self.server.sessions.sessions]})
                return
            match = SESSION_PATH.fullmatch(url.path)
            if not match:
                self.json_response({"error": "Not found."}, 404)
                return
            state_id, sid, action, number, variant = match.groups()
            if state_id != self.server.sessions.state_id:
                self.json_response({"error": "This tab belongs to another state directory. Reload the application."}, 409)
                return
            session = self.server.sessions.get(int(sid))
            index = int(number)
            if action == "item" and variant is None:
                with self.server.state_lock:
                    self.json_response(session.view(index))
            elif action == "audio" and variant is not None:
                self.file_response(session.audio(index, variant), "audio/wav", True)
            elif action == "wave" and variant is None:
                query = parse_qs(url.query)
                start = float(query.get("start", ["0"])[0])
                end = float(query.get("end", [str(session.duration(index))])[0])
                bins = int(query.get("bins", ["1000"])[0])
                self.json_response(peaks(session.audio(index, "original"), start, end, bins))
            else:
                self.json_response({"error": "Not found."}, 404)
        except (BrokenPipeError, ConnectionResetError):
            return
        except (ValueError, KeyError, TypeError, OSError, EOFError, wave.Error):
            self.json_response({"error": "Could not read this item."}, 400)

    def do_POST(self) -> None:
        if not self.valid_host(write=True) or self.headers.get_content_type() != "application/json":
            self.discard_rejected_body()
            self.close_connection = True
            self.json_response({"error": "Local JSON request required."}, 403)
            return
        try:
            size = int(self.headers.get("Content-Length", "-1"))
            if not 0 < size <= MAX_BODY:
                raise ValueError("invalid request size")
            payload = json.loads(self.rfile.read(size))
            if not isinstance(payload, dict):
                raise ValueError("invalid request")
            match = SESSION_PATH.fullmatch(self.path)
            if not match:
                raise ValueError("invalid save endpoint")
            state_id, sid, action, number, variant = match.groups()
            if state_id != self.server.sessions.state_id:
                self.json_response({"error": "This tab belongs to another state directory. Your edits are not saved."}, 409)
                return
            if variant is not None or action not in ("item", "cursor"):
                raise ValueError("invalid save endpoint")
            with self.server.state_lock:
                session = self.server.sessions.get(int(sid))
                index = int(number)
                if action == "cursor":
                    session.set_cursor(index)
                    result = {"saved": True}
                else:
                    result = session.save(index, payload)
                self.json_response(result)
        except Conflict:
            self.json_response(
                {"error": "This item changed in another tab. Your edits are not saved."},
                409,
            )
        except (BrokenPipeError, ConnectionResetError):
            return
        except (ValueError, TypeError, KeyError):
            self.json_response(
                {"error": "Save refused. Check the required answers and values."}, 400
            )
        except OSError:
            self.json_response({"error": "Save failed. Your edits are not saved."}, 500)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", required=True, type=Path)
    parser.add_argument("--state", required=True, type=Path)
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument(
        "--allow-origin", type=preview_origin, metavar="ORIGIN",
        help="opt in to exact localhost, 127.0.0.1, and preview.localhost origins",
    )
    args = parser.parse_args()
    try:
        preflight(args.config.resolve(), args.state.resolve())
        with writer_lock(args.state.resolve()):
            config = preflight(args.config.resolve(), args.state.resolve())
            sessions = Sessions(args.config.resolve(), args.state.resolve())
            with Server(sessions, args.port, args.allow_origin) as server:
                print(f"Open {server.origin}.", flush=True)
                server.serve_forever()
    except KeyboardInterrupt:
        return 0
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        print(
            "Interface could not start: check private directories, configuration, "
            "session identity, and whether another server is running.",
            file=sys.stderr,
        )
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
