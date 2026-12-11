"""Run the private, localhost-only cut-usability judgment tool."""

from __future__ import annotations

import argparse
import json
import math
import re
import secrets
import sys
import webbrowser
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

from schema import validate_mark

MAX_BODY = 1024 * 1024
ITEM_ID = re.compile(r"i\d{4,}\Z")
RESIDUES = {"none", "start", "end", "both", "most"}
DAMAGE = {"no", "before", "after", "both"}
STATIC = {"judge.html", "judge.js", "judge.css"}
REPOSITORY = Path(__file__).resolve().parents[2]


def inside(path: Path, parent: Path) -> bool:
    try:
        path.relative_to(parent)
        return True
    except ValueError:
        return False


def load_items(directory: Path) -> tuple[dict, dict[str, dict]]:
    try:
        data = json.loads((directory / "items.json").read_text(encoding="utf-8"))
        if (
            not isinstance(data, dict)
            or type(data.get("schema")) is not int
            or data.get("schema") != 1
        ):
            raise ValueError
        items = data["items"]
        if not isinstance(items, list):
            raise ValueError
        indexed = {}
        for item in items:
            if not isinstance(item, dict):
                raise ValueError
            item_id = item.get("item_id")
            if not isinstance(item_id, str) or not ITEM_ID.fullmatch(item_id):
                raise ValueError
            if item_id in indexed:
                raise ValueError
            indexed[item_id] = item
        if data.get("mode") not in ("asr", "reference-aligned"):
            raise ValueError
        if type(data.get("head_ms")) is not int or type(data.get("tail_ms")) is not int:
            raise ValueError
        return data, indexed
    except (OSError, UnicodeError, json.JSONDecodeError, KeyError, ValueError) as error:
        raise ValueError("invalid items file") from error


def create_server(items_dir: Path, port: int = 0) -> ThreadingHTTPServer:
    directory = items_dir.resolve()
    if inside(directory, REPOSITORY):
        raise ValueError("items directory must be outside the repository")
    metadata, items = load_items(directory)
    judgments = directory / "judgments"
    judgments.mkdir(parents=True, exist_ok=True)
    marks = directory / "marks"
    marks.mkdir(parents=True, exist_ok=True)
    token = secrets.token_urlsafe(32)

    def judgment(item_id: str) -> dict | None:
        try:
            value = json.loads(
                (judgments / f"{item_id}.json").read_text(encoding="utf-8")
            )
            if (
                isinstance(value, dict)
                and type(value.get("schema")) is int
                and value.get("schema") == 1
                and value.get("item_id") == item_id
                and isinstance(value.get("residue"), str)
                and value.get("residue") in RESIDUES
                and isinstance(value.get("neighbor_damage"), str)
                and value.get("neighbor_damage") in DAMAGE
                and isinstance(value.get("note"), str)
                and len(value["note"]) <= 300
            ):
                return value
        except OSError, UnicodeError, json.JSONDecodeError:
            pass
        return None

    def mark(item_id: str) -> dict | None:
        try:
            value = json.loads((marks / f"{item_id}.json").read_text(encoding="utf-8"))
            return validate_mark(
                value,
                item_id,
                metadata.get("run_id"),
                items[item_id].get("clip_duration"),
            )
        except (
            OSError,
            UnicodeError,
            json.JSONDecodeError,
            AttributeError,
            ValueError,
            RecursionError,
            OverflowError,
        ):
            pass
        return None

    class Handler(BaseHTTPRequestHandler):
        server_version = "SpeechJudge"
        sys_version = ""

        def log_message(self, format: str, *args: object) -> None:
            pass

        def authorized(self, query_token: bool = False) -> bool:
            parsed = urlsplit(self.path)
            port = self.server.server_port
            if self.headers.get("Host", "") not in (
                f"127.0.0.1:{port}",
                f"localhost:{port}",
            ):
                self.send_error(403)
                return False
            supplied = (
                parse_qs(parsed.query).get("token", [""])[0]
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
            static = parsed.path.startswith("/static/")
            if not self.authorized(query_token=parsed.path == "/" or static):
                return
            if parsed.path == "/":
                page = (Path(__file__).parent / "static" / "judge.html").read_text(
                    encoding="utf-8"
                )
                page = page.replace(
                    'href="/static/judge.css"',
                    f'href="/static/judge.css?token={token}"',
                )
                page = page.replace(
                    'src="/static/judge.js"', f'src="/static/judge.js?token={token}"'
                )
                self.reply(200, page.encode(), "text/html; charset=utf-8")
            elif static:
                name = unquote(parsed.path[len("/static/") :])
                if name not in STATIC:
                    self.send_error(404)
                    return
                types = {
                    "judge.html": "text/html; charset=utf-8",
                    "judge.js": "text/javascript; charset=utf-8",
                    "judge.css": "text/css; charset=utf-8",
                }
                self.reply(
                    200,
                    (Path(__file__).parent / "static" / name).read_bytes(),
                    types[name],
                )
            elif parsed.path == "/api/items":
                self.json_reply(
                    200,
                    [
                        {
                            "item_id": item_id,
                            "index": index,
                            "judged": judgment(item_id) is not None,
                        }
                        for index, item_id in enumerate(items, 1)
                    ],
                )
            elif parsed.path.startswith("/api/item/"):
                item_id = parsed.path[len("/api/item/") :]
                item = items.get(item_id) if ITEM_ID.fullmatch(item_id) else None
                if item is None:
                    self.send_error(404)
                    return
                result = {
                    key: item[key]
                    for key in (
                        "item_id",
                        "word",
                        "context",
                        "occurrence",
                        "clip_duration",
                    )
                    if key in item
                }
                saved_mark = mark(item_id)
                if saved_mark is not None:
                    result.update(
                        {
                            key: item[key]
                            for key in ("start", "end", "cut_start", "cut_end")
                            if key in item
                        }
                    )
                result.update(
                    {
                        "index": list(items).index(item_id) + 1,
                        "mode": metadata["mode"],
                        "head_ms": metadata["head_ms"],
                        "tail_ms": metadata["tail_ms"],
                        "judgment": judgment(item_id),
                        "mark": saved_mark,
                    }
                )
                self.json_reply(200, result)
            elif parsed.path.startswith("/audio/"):
                match = re.fullmatch(r"/audio/(i\d{4,})_(cut|orig)\.wav", parsed.path)
                item_id = match.group(1) if match else ""
                if not match or item_id not in items:
                    self.send_error(404)
                    return
                if match.group(2) == "cut" and mark(item_id) is None:
                    self.send_error(403)
                    return
                try:
                    data = (
                        directory / "audio" / f"{item_id}_{match.group(2)}.wav"
                    ).read_bytes()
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
            is_mark = parsed.path.startswith("/api/mark/")
            prefix = "/api/mark/" if is_mark else "/api/judgment/"
            item_id = (
                parsed.path[len(prefix) :] if parsed.path.startswith(prefix) else ""
            )
            if not ITEM_ID.fullmatch(item_id) or item_id not in items:
                self.send_error(404)
                return
            if not is_mark and mark(item_id) is None:
                self.send_error(409)
                return
            try:
                value = json.loads(self.rfile.read(length))
                if is_mark:
                    if (
                        not isinstance(value, dict)
                        or type(value.get("schema")) is not int
                        or value.get("schema") != 1
                    ):
                        raise ValueError
                    if not isinstance(value.get("skipped"), bool):
                        raise ValueError
                    skipped = value["skipped"]
                    start, end = value.get("start"), value.get("end")
                    duration = items[item_id].get("clip_duration")
                    if skipped:
                        if "start" in value or "end" in value:
                            raise ValueError
                    elif (
                        not isinstance(start, (int, float))
                        or isinstance(start, bool)
                        or not isinstance(end, (int, float))
                        or isinstance(end, bool)
                        or not math.isfinite(start)
                        or not math.isfinite(end)
                        or not isinstance(duration, (int, float))
                        or not 0 <= start < end <= duration
                    ):
                        raise ValueError
                    saved = {"schema": 1, "item_id": item_id, "skipped": skipped}
                    if not skipped:
                        saved.update({"start": start, "end": end})
                    saved["saved_at"] = datetime.now(timezone.utc).isoformat()
                    saved["run_id"] = metadata.get("run_id")
                    validate_mark(
                        saved,
                        item_id,
                        metadata.get("run_id"),
                        duration,
                    )
                    destination = marks / f"{item_id}.json"
                    temporary = marks / f".{item_id}.{secrets.token_hex(8)}.tmp"
                    try:
                        temporary.write_text(json.dumps(saved), encoding="utf-8")
                        temporary.replace(destination)
                    finally:
                        temporary.unlink(missing_ok=True)
                    self.json_reply(200, saved)
                    return
                if (
                    not isinstance(value, dict)
                    or type(value.get("schema")) is not int
                    or value.get("schema") != 1
                    or not isinstance(value.get("residue"), str)
                    or value.get("residue") not in RESIDUES
                    or not isinstance(value.get("neighbor_damage"), str)
                    or value.get("neighbor_damage") not in DAMAGE
                    or not isinstance(value.get("note"), str)
                    or len(value["note"]) > 300
                ):
                    raise ValueError
                saved = {
                    "schema": 1,
                    "item_id": item_id,
                    "residue": value["residue"],
                    "neighbor_damage": value["neighbor_damage"],
                    "note": value["note"],
                    "judged_at": datetime.now(timezone.utc).isoformat(),
                }
                if "run_id" in metadata:
                    saved["run_id"] = metadata["run_id"]
                temporary = judgments / f".{item_id}.{secrets.token_hex(8)}.tmp"
                try:
                    temporary.write_text(
                        json.dumps(saved, ensure_ascii=False), encoding="utf-8"
                    )
                    temporary.replace(judgments / f"{item_id}.json")
                finally:
                    temporary.unlink(missing_ok=True)
            except (
                ValueError,
                UnicodeError,
                json.JSONDecodeError,
                OSError,
                RecursionError,
                OverflowError,
            ):
                self.send_error(400)
                return
            self.json_reply(200, saved)

        def do_POST(self) -> None:
            if self.authorized():
                self.send_error(404)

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
    parser.add_argument("--items-dir", required=True, type=Path)
    parser.add_argument("--port", type=int, default=0)
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args()
    server = create_server(args.items_dir, args.port)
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
