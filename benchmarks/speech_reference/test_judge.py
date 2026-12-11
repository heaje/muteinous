"""Security and persistence contracts for the cut-usability judgment server."""

import http.client
import json
import tempfile
import threading
import unittest
from datetime import datetime, timezone
from pathlib import Path

from judge import REPOSITORY, create_server


class JudgmentServerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.audio = self.root / "audio"
        self.audio.mkdir()
        (self.audio / "i0001_cut.wav").write_bytes(b"cut audio")
        (self.audio / "i0001_orig.wav").write_bytes(b"original audio")
        (self.root / "items.json").write_text(
            json.dumps(
                {
                    "schema": 1,
                    "run_id": "run-123",
                    "mode": "asr",
                    "head_ms": 0,
                    "tail_ms": 0,
                    "seed": 7,
                    "min_letters": 2,
                    "items": [
                        {
                            "item_id": "i0001",
                            "clip_id": "secret-clip",
                            "word_index": 0,
                            "word": "hello",
                            "start": 0.1,
                            "end": 0.5,
                            "cut_start": 0.1,
                            "cut_end": 0.5,
                            "clip_duration": 1.0,
                            "context": "hello world",
                            "occurrence": None,
                        }
                    ],
                }
            ),
            encoding="utf-8",
        )
        self.start_server()

    def start_server(self):
        self.server = create_server(self.root)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def stop_server(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()

    def tearDown(self):
        self.stop_server()
        self.temp.cleanup()

    def request(
        self,
        method,
        path,
        *,
        token=True,
        host=None,
        body=None,
        content_type="application/json",
    ):
        connection = http.client.HTTPConnection("127.0.0.1", self.server.server_port)
        headers = {"Host": host or f"127.0.0.1:{self.server.server_port}"}
        if token:
            headers["X-Token"] = self.server.token
        if content_type:
            headers["Content-Type"] = content_type
        if body is not None:
            body = body if isinstance(body, bytes) else json.dumps(body)
        connection.request(method, path, body=body, headers=headers)
        response = connection.getresponse()
        result = response.status, response.read()
        connection.close()
        return result

    def payload(self):
        return {
            "schema": 1,
            "residue": "start",
            "neighbor_damage": "no",
            "note": "heard a trace",
        }

    def save_mark(self, *, skipped=False):
        payload = (
            {"schema": 1, "skipped": True}
            if skipped
            else {"schema": 1, "skipped": False, "start": 0.2, "end": 0.4}
        )
        return self.request("PUT", "/api/mark/i0001", body=payload)

    def test_token_host_allowlist_audio_ids_and_private_listing(self):
        self.assertEqual(self.request("GET", "/api/items", token=False)[0], 403)
        connection = http.client.HTTPConnection("127.0.0.1", self.server.server_port)
        connection.request(
            "GET",
            "/api/items",
            headers={
                "Host": f"127.0.0.1:{self.server.server_port}",
                "X-Token": "é",
            },
        )
        self.assertEqual(connection.getresponse().status, 403)
        connection.close()
        self.assertEqual(
            self.request("GET", "/api/items", host="attacker.test")[0], 403
        )
        self.assertEqual(
            self.request(
                "GET", "/api/items", host=f"localhost:{self.server.server_port}"
            )[0],
            200,
        )
        status, page = self.request("GET", "/?token=" + self.server.token, token=False)
        self.assertEqual(status, 200)
        self.assertIn(f"judge.js?token={self.server.token}".encode(), page)
        self.assertEqual(self.request("GET", "/static/../judge.py")[0], 404)
        self.assertEqual(self.request("GET", "/api/item/i9999")[0], 404)
        self.assertEqual(self.request("GET", "/api/item/../../etc")[0], 404)
        self.assertEqual(self.request("GET", "/audio/i9999_cut.wav")[0], 404)
        self.assertEqual(self.request("GET", "/audio/i0001_cut.wav")[0], 403)
        self.assertEqual(self.request("GET", "/audio/../items.json")[0], 404)
        self.assertEqual(self.request("GET", "/audio/i0001_orig.wav")[0], 200)
        status, listing = self.request("GET", "/api/items")
        self.assertEqual(status, 200)
        status, details = self.request("GET", "/api/item/i0001")
        self.assertEqual(status, 200)
        self.assertIsNone(json.loads(details)["judgment"])
        before = json.loads(details)
        for key in ("start", "end", "cut_start", "cut_end"):
            self.assertNotIn(key, before)
        self.assertEqual(
            self.request("GET", "/audio/i0001_orig.wav")[1], b"original audio"
        )
        for output in (listing, details):
            self.assertNotIn(b"secret-clip", output)
            self.assertNotIn(str(self.root).encode(), output)
        self.assertEqual(
            json.loads(listing), [{"item_id": "i0001", "index": 1, "judged": False}]
        )
        self.assertEqual(self.save_mark()[0], 200)
        self.assertEqual(self.request("GET", "/audio/i0001_cut.wav")[0], 200)
        revealed = json.loads(self.request("GET", "/api/item/i0001")[1])
        for key in ("start", "end", "cut_start", "cut_end"):
            self.assertIn(key, revealed)

    def test_judgment_round_trip_validation_and_body_contract(self):
        self.assertEqual(
            self.request("PUT", "/api/judgment/i0001", body=self.payload())[0], 409
        )
        self.assertEqual(self.save_mark()[0], 200)
        invalid = self.payload() | {"residue": "invalid"}
        self.assertEqual(
            self.request("PUT", "/api/judgment/i0001", body=invalid)[0], 400
        )
        self.assertFalse((self.root / "judgments" / "i0001.json").exists())
        self.assertEqual(
            self.request(
                "PUT",
                "/api/judgment/i0001",
                body=self.payload() | {"note": "x" * 301},
            )[0],
            400,
        )
        self.assertEqual(
            self.request(
                "PUT",
                "/api/mark/i9999",
                body={"schema": 1, "skipped": True},
            )[0],
            404,
        )
        self.assertEqual(
            self.request(
                "PUT",
                "/api/mark/../../outside",
                body={"schema": 1, "skipped": True},
            )[0],
            404,
        )
        self.assertEqual(self.request("PUT", "/api/mark/i0001", body=b"{")[0], 400)
        self.assertEqual(
            self.request("PUT", "/api/mark/i0001", body=b" " * (1024 * 1024 + 1))[0],
            413,
        )
        self.assertEqual(
            self.request(
                "PUT",
                "/api/mark/i0001",
                body={"schema": 1, "skipped": True, "start": 0.2},
            )[0],
            400,
        )
        self.assertEqual(
            self.request(
                "PUT",
                "/api/mark/i0001",
                body={"schema": 1, "start": 0.4, "end": 0.4, "skipped": False},
            )[0],
            400,
        )
        self.assertEqual(
            self.request("PUT", "/api/judgment/i9999", body=self.payload())[0], 404
        )
        self.assertEqual(
            self.request("PUT", "/api/judgment/../../outside", body=self.payload())[0],
            404,
        )
        self.assertEqual(
            self.request(
                "PUT",
                "/api/judgment/i0001",
                body=self.payload(),
                content_type="text/plain",
            )[0],
            415,
        )
        self.assertEqual(
            self.request("PUT", "/api/judgment/i0001", body=b" " * (1024 * 1024 + 1))[
                0
            ],
            413,
        )
        status, body = self.request(
            "PUT",
            "/api/judgment/i0001",
            body=self.payload() | {"run_id": "client-run"},
        )
        self.assertEqual(status, 200)
        saved = json.loads(body)
        self.assertEqual(saved["residue"], "start")
        self.assertEqual(saved["item_id"], "i0001")
        self.assertEqual(saved["run_id"], "run-123")
        judged_at = datetime.fromisoformat(saved["judged_at"].replace("Z", "+00:00"))
        self.assertIsNotNone(judged_at.tzinfo)
        self.assertEqual(judged_at.utcoffset(), timezone.utc.utcoffset(judged_at))
        status, detail = self.request("GET", "/api/item/i0001")
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(detail)["judgment"], saved)
        status, listing = self.request("GET", "/api/items")
        self.assertEqual(json.loads(listing)[0]["judged"], True)
        status, body = self.request(
            "PUT",
            "/api/mark/i0001",
            body={"schema": 1, "start": 0.2, "end": 0.4, "skipped": False},
        )
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)["run_id"], "run-123")
        self.assertEqual((self.root / "marks" / "i0001.json").exists(), True)
        details = json.loads(self.request("GET", "/api/item/i0001")[1])
        for key in ("start", "end", "cut_start", "cut_end"):
            self.assertIn(key, details)
        self.assertEqual(
            self.request(
                "PUT",
                "/api/mark/i0001",
                body={"schema": 1, "start": 0.8, "end": 0.4, "skipped": False},
            )[0],
            400,
        )
        self.assertEqual(
            self.request("PUT", "/api/mark/i0001", body={"schema": 1, "skipped": True})[
                0
            ],
            200,
        )
        self.assertEqual(
            self.request(
                "PUT", "/api/judgment/i0001", body=self.payload() | {"residue": "none"}
            )[0],
            200,
        )

    def test_run_id_is_omitted_when_items_file_has_no_run_id(self):
        items_path = self.root / "items.json"
        metadata = json.loads(items_path.read_text(encoding="utf-8"))
        del metadata["run_id"]
        items_path.write_text(json.dumps(metadata), encoding="utf-8")
        self.stop_server()
        self.start_server()
        self.assertEqual(self.save_mark()[0], 200)
        status, body = self.request(
            "PUT", "/api/judgment/i0001", body=self.payload() | {"run_id": "client-run"}
        )
        self.assertEqual(status, 200)
        self.assertNotIn("run_id", json.loads(body))

    def test_resume_existing_judgment_on_new_server_instance(self):
        self.assertEqual(self.save_mark(skipped=True)[0], 200)
        self.request("PUT", "/api/judgment/i0001", body=self.payload())
        self.stop_server()
        self.start_server()
        self.assertEqual(
            json.loads(self.request("GET", "/api/items")[1])[0]["judged"], True
        )

    def test_mark_with_mismatched_run_id_is_ignored(self):
        marks = self.root / "marks"
        (marks / "i0001.json").write_text(
            json.dumps(
                {
                    "schema": 1,
                    "item_id": "i0001",
                    "run_id": "other-run",
                    "saved_at": "now",
                    "skipped": False,
                    "start": 0.2,
                    "end": 0.4,
                }
            ),
            encoding="utf-8",
        )
        response = json.loads(self.request("GET", "/api/item/i0001")[1])
        self.assertNotIn("start", response)
        self.assertEqual(self.request("GET", "/audio/i0001_cut.wav")[0], 403)

    def test_cut_audio_stays_locked_for_tampered_or_mismatched_marks(self):
        marks = self.root / "marks"
        marks.mkdir(exist_ok=True)
        cases = (
            b"{",
            json.dumps(
                {
                    "schema": 1,
                    "item_id": "i0001",
                    "run_id": "wrong-run",
                    "saved_at": "now",
                    "skipped": False,
                    "start": 0.2,
                    "end": 0.4,
                }
            ).encode(),
            json.dumps(
                {
                    "schema": 1,
                    "item_id": "i0001",
                    "run_id": "run-123",
                    "saved_at": "now",
                    "skipped": True,
                    "start": 0.2,
                    "end": 0.4,
                }
            ).encode(),
        )
        for raw in cases:
            with self.subTest(mark=raw):
                (marks / "i0001.json").write_bytes(raw)
                self.assertEqual(self.request("GET", "/audio/i0001_cut.wav")[0], 403)
                self.assertEqual(self.request("GET", "/audio/i0001_orig.wav")[0], 200)

    def test_items_directory_inside_repository_is_refused(self):
        with self.assertRaisesRegex(ValueError, "outside the repository"):
            create_server(REPOSITORY / "private-judge-test")


if __name__ == "__main__":
    unittest.main()
