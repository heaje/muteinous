"""Run a private, localhost-only speech annotation tool."""

from __future__ import annotations

import argparse
import json
import re
import secrets
import sys
import webbrowser
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

from schema import (
    load_annotation,
    load_manifest,
    validate_annotation,
    write_annotation_atomic,
)

MAX_BODY = 1024 * 1024
CLIP_ID = re.compile(r"c\d{4,}\Z")
STATIC = {"index.html", "app.js", "app.css"}
REPOSITORY = Path(__file__).resolve().parents[2]


def blank_annotation(clip_id: str) -> dict:
    return {
        "schema": 1,
        "clip_id": clip_id,
        "status": "draft",
        "content": "speech",
        "language": "english",
        "non_speech_kind": None,
        "speaker_count": 1,
        "overlap": False,
        "overlap_spans": [],
        "quality_note": "",
        "words": [],
        "annotated_at": datetime.now(timezone.utc).isoformat(),
    }


def inside(path: Path, parent: Path) -> bool:
    try:
        path.relative_to(parent)
        return True
    except ValueError:
        return False


def create_server(
    manifest_path: Path, clips_dir: Path, annotations: Path, port: int = 0
) -> ThreadingHTTPServer:
    destination = annotations.resolve()
    if inside(destination, REPOSITORY):
        raise ValueError("annotations directory must be outside the repository")
    manifest = load_manifest(manifest_path)
    clips = {item["clip_id"]: item for item in manifest["clips"]}
    clips_dir = clips_dir.resolve()
    destination.mkdir(parents=True, exist_ok=True)
    token = secrets.token_urlsafe(32)

    class Handler(BaseHTTPRequestHandler):
        server_version = "SpeechAnnotator"
        sys_version = ""

        def log_message(self, format: str, *args: object) -> None:
            pass

        def authorized(self, query_token: bool = False) -> bool:
            parsed = urlsplit(self.path)
            expected = f"127.0.0.1:{self.server.server_port}"
            host = self.headers.get("Host", "")
            if host not in (expected, f"localhost:{self.server.server_port}"):
                self.send_error(403)
                return False
            supplied = (
                parse_qs(urlsplit(self.path).query).get("token", [""])[0]
                if query_token
                else self.headers.get("X-Token", "")
            )
            if query_token and parsed.path != "/" and not supplied:
                supplied = self.headers.get("X-Token", "")
            if not secrets.compare_digest(supplied.encode(), token.encode()):
                self.send_error(403)
                return False
            return True

        def reply(
            self,
            status: int,
            body: bytes,
            content_type: str = "application/json; charset=utf-8",
        ) -> None:
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def json_reply(self, status: int, value: object) -> None:
            self.reply(status, json.dumps(value, ensure_ascii=False).encode("utf-8"))

        def do_GET(self) -> None:
            parsed = urlsplit(self.path)
            static_request = parsed.path.startswith("/static/")
            if not self.authorized(query_token=parsed.path == "/" or static_request):
                return
            if parsed.path == "/":
                html = (Path(__file__).parent / "static" / "index.html").read_text(
                    encoding="utf-8"
                )
                html = html.replace(
                    'href="/static/app.css"',
                    f'href="/static/app.css?token={token}"',
                ).replace(
                    'src="/static/app.js"',
                    f'src="/static/app.js?token={token}"',
                )
                self.reply(200, html.encode("utf-8"), "text/html; charset=utf-8")
            elif parsed.path.startswith("/static/"):
                name = unquote(parsed.path[len("/static/") :])
                if name not in STATIC:
                    self.send_error(404)
                    return
                types = {
                    "index.html": "text/html; charset=utf-8",
                    "app.js": "text/javascript; charset=utf-8",
                    "app.css": "text/css; charset=utf-8",
                }
                self.reply(
                    200,
                    (Path(__file__).parent / "static" / name).read_bytes(),
                    types[name],
                )
            elif parsed.path == "/api/clips":
                results = []
                for index, item in enumerate(manifest["clips"], 1):
                    path = destination / f"{item['clip_id']}.json"
                    status = "none"
                    if path.exists():
                        try:
                            status = load_annotation(path, item["duration_seconds"])[
                                "status"
                            ]
                        except ValueError:
                            status = "draft"
                    results.append(
                        {
                            "clip_id": item["clip_id"],
                            "index": index,
                            "status": status,
                            "duration_seconds": item["duration_seconds"],
                        }
                    )
                self.json_reply(200, results)
            elif parsed.path.startswith("/api/annotation/"):
                clip_id = parsed.path[len("/api/annotation/") :]
                item = clips.get(clip_id) if CLIP_ID.fullmatch(clip_id) else None
                if item is None:
                    self.send_error(404)
                    return
                path = destination / f"{clip_id}.json"
                try:
                    result = (
                        load_annotation(path, item["duration_seconds"])
                        if path.exists()
                        else blank_annotation(clip_id)
                    )
                except ValueError:
                    result = blank_annotation(clip_id)
                self.json_reply(200, result)
            elif parsed.path.startswith("/clips/") and parsed.path.endswith(".wav"):
                clip_id = parsed.path[len("/clips/") : -4]
                item = clips.get(clip_id) if CLIP_ID.fullmatch(clip_id) else None
                if item is None:
                    self.send_error(404)
                    return
                try:
                    data = (clips_dir / f"{clip_id}.wav").read_bytes()
                except OSError:
                    self.send_error(404)
                    return
                self.reply(200, data, "audio/wav")
            else:
                self.send_error(404)

        def do_PUT(self) -> None:
            if not self.authorized():
                return
            if self.headers.get_content_type() != "application/json":
                self.send_error(415)
                return
            try:
                length = int(self.headers.get("Content-Length", ""))
            except ValueError:
                self.send_error(400)
                return
            if length < 0 or length > MAX_BODY:
                self.send_error(413)
                return
            parsed = urlsplit(self.path)
            prefix = "/api/annotation/"
            clip_id = (
                parsed.path[len(prefix) :] if parsed.path.startswith(prefix) else ""
            )
            item = clips.get(clip_id) if CLIP_ID.fullmatch(clip_id) else None
            if item is None:
                self.send_error(404)
                return
            try:
                obj = json.loads(self.rfile.read(length))
                if not isinstance(obj, dict):
                    raise ValueError("annotation must be an object")
                obj["clip_id"] = clip_id
                obj["annotated_at"] = datetime.now(timezone.utc).isoformat()
                status = obj.get("status")
                validate_annotation(
                    obj, item["duration_seconds"], require_complete=status == "complete"
                )
                existing = destination / f"{clip_id}.json"
                if existing.exists():
                    try:
                        load_annotation(existing, item["duration_seconds"])
                    except ValueError:
                        timestamp = datetime.now(timezone.utc).strftime(
                            "%Y%m%dT%H%M%S%fZ"
                        )
                        existing.rename(
                            destination / f"{clip_id}.invalid-{timestamp}.json"
                        )
                write_annotation_atomic(destination, obj)
            except (ValueError, UnicodeError, json.JSONDecodeError) as error:
                self.json_reply(400, {"error": str(error)})
                return
            self.json_reply(200, {"status": status})

        def do_POST(self) -> None:
            if not self.authorized():
                return
            if self.headers.get_content_type() != "application/json":
                self.send_error(415)
                return
            try:
                length = int(self.headers.get("Content-Length", ""))
            except ValueError:
                self.send_error(400)
                return
            self.send_error(413 if length < 0 or length > MAX_BODY else 404)

        def do_DELETE(self) -> None:
            if self.authorized():
                self.send_error(404)

        def do_OPTIONS(self) -> None:
            if self.authorized():
                self.send_error(404)

    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    server.token = token  # type: ignore[attr-defined]
    return server


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", required=True, type=Path)
    parser.add_argument("--clips-dir", required=True, type=Path)
    parser.add_argument("--annotations", required=True, type=Path)
    parser.add_argument("--port", type=int, default=0)
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args()
    server = create_server(args.manifest, args.clips_dir, args.annotations, args.port)
    url = f"http://127.0.0.1:{server.server_port}/?token={server.token}"
    print(url, flush=True)
    if not args.no_browser:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.shutdown()
        server.server_close()
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError) as error:
        print(type(error).__name__, file=sys.stderr)
        sys.exit(2)
