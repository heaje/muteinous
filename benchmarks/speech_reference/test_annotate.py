"""Local-only annotation server contract tests."""

import http.client
import json
import tempfile
import threading
import unittest
import wave
from pathlib import Path

from annotate import REPOSITORY, create_server
from schema import load_annotation


class AnnotationServerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.clips = self.root / "clips"
        self.clips.mkdir()
        with wave.open(str(self.clips / "c0001.wav"), "wb") as output:
            output.setnchannels(1)
            output.setsampwidth(2)
            output.setframerate(8000)
            output.writeframes(b"\0\0" * 8000)
        manifest = {
            "schema": 1,
            "seed": 7,
            "created": "2026-01-01T00:00:00Z",
            "roots": {"private-root": "C:/private"},
            "clips": [
                {
                    "clip_id": "c0001",
                    "root": "private-root",
                    "source_relative_path": "secret/game.wav",
                    "source_sha256": "a" * 64,
                    "duration_seconds": 1.0,
                    "sample_rate": 8000,
                    "channels": 1,
                    "bits": 16,
                    "group": "secret-group",
                }
            ],
        }
        self.manifest = self.root / "manifest.json"
        self.manifest.write_text(json.dumps(manifest), encoding="utf-8")
        self.annotations = self.root / "private annotations"
        self.server = create_server(self.manifest, self.clips, self.annotations)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()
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

    def test_token_host_allowlisted_resources_and_private_listing(self):
        self.assertEqual(self.request("GET", "/api/clips", token=False)[0], 403)
        connection = http.client.HTTPConnection("127.0.0.1", self.server.server_port)
        connection.request(
            "GET",
            "/api/clips",
            headers={
                "Host": f"127.0.0.1:{self.server.server_port}",
                "X-Token": "é",
            },
        )
        self.assertEqual(connection.getresponse().status, 403)
        connection.close()
        connection = http.client.HTTPConnection("127.0.0.1", self.server.server_port)
        connection.request(
            "GET",
            "/api/clips",
            headers={
                "Host": f"127.0.0.1:{self.server.server_port}",
                "X-Token": "incorrect-token",
            },
        )
        self.assertEqual(connection.getresponse().status, 403)
        connection.close()
        self.assertEqual(
            self.request("GET", "/api/clips", token=True, host="attacker.test")[0], 403
        )
        status, body = self.request("GET", "/?token=" + self.server.token, token=False)
        self.assertEqual(status, 200)
        self.assertIn(f"/static/app.js?token={self.server.token}".encode(), body)
        self.assertNotIn(b"Access-Control-Allow-Origin", body)
        self.assertEqual(
            self.request(
                "GET", f"/static/app.js?token={self.server.token}", token=False
            )[0],
            200,
        )
        self.assertEqual(self.request("GET", "/static/../schema.py")[0], 404)
        self.assertEqual(self.request("GET", "/clips/../../secret.wav")[0], 404)
        self.assertEqual(self.request("GET", "/clips/c9999.wav")[0], 404)
        self.assertEqual(self.request("GET", "/clips/c0001.wav")[0], 200)
        status, listing = self.request("GET", "/api/clips")
        self.assertEqual(status, 200)
        for private in (
            b"private-root",
            b"secret-group",
            b"secret/game.wav",
            b"a" * 64,
            b"C:/private",
        ):
            self.assertNotIn(private, listing)

    def test_post_validation_roundtrip_and_body_contract(self):
        payload = {
            "schema": 1,
            "clip_id": "wrong",
            "status": "draft",
            "content": "speech",
            "language": "english",
            "non_speech_kind": None,
            "speaker_count": 1,
            "overlap": False,
            "overlap_spans": [],
            "quality_note": "",
            "words": [
                {
                    "text": "hello",
                    "start": 0.1,
                    "end": 0.5,
                    "uncertain": False,
                    "filler": False,
                    "alternatives": [],
                }
            ],
            "annotated_at": "client-value",
        }
        self.assertEqual(
            self.request(
                "PUT", "/api/annotation/c0001", body=payload, content_type="text/plain"
            )[0],
            415,
        )
        self.assertEqual(
            self.request("PUT", "/api/annotation/c0001", body=b" " * (1024 * 1024 + 1))[
                0
            ],
            413,
        )
        status, result = self.request("PUT", "/api/annotation/c0001", body=payload)
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(result), {"status": "draft"})
        saved = load_annotation(self.annotations / "c0001.json", 1.0)
        self.assertEqual(saved["clip_id"], "c0001")
        self.assertNotEqual(saved["annotated_at"], "client-value")
        self.assertEqual(self.request("GET", "/api/annotation/c0001")[0], 200)

    def test_invalid_and_incomplete_complete_annotations_do_not_write(self):
        invalid = {"status": "draft"}
        status, body = self.request("PUT", "/api/annotation/c0001", body=invalid)
        self.assertEqual(status, 400)
        self.assertIn(b"invalid annotation schema", body)
        self.assertFalse((self.annotations / "c0001.json").exists())
        valid_shape_incomplete = {
            "schema": 1,
            "status": "complete",
            "content": "speech",
            "language": None,
            "non_speech_kind": None,
            "speaker_count": 0,
            "overlap": False,
            "overlap_spans": [],
            "quality_note": "",
            "words": [],
            "annotated_at": "",
        }
        status, body = self.request(
            "PUT", "/api/annotation/c0001", body=valid_shape_incomplete
        )
        self.assertEqual(status, 400)
        self.assertIn(b"incomplete speech annotation", body)
        self.assertFalse((self.annotations / "c0001.json").exists())

    def test_invalid_existing_annotation_is_preserved_before_replacement(self):
        destination = self.annotations / "c0001.json"
        destination.write_text('{"not":"an annotation"}', encoding="utf-8")
        payload = {
            "schema": 1,
            "clip_id": "c0001",
            "status": "draft",
            "content": "speech",
            "language": "english",
            "non_speech_kind": None,
            "speaker_count": 1,
            "overlap": False,
            "overlap_spans": [],
            "quality_note": "",
            "words": [],
            "annotated_at": "client-value",
        }
        status, _ = self.request("PUT", "/api/annotation/c0001", body=payload)
        self.assertEqual(status, 200)
        self.assertTrue(destination.exists())
        archived = list(self.annotations.glob("c0001.invalid-*.json"))
        self.assertEqual(len(archived), 1)
        self.assertEqual(
            archived[0].read_text(encoding="utf-8"), '{"not":"an annotation"}'
        )

    def test_annotations_inside_repository_are_refused(self):
        with self.assertRaisesRegex(ValueError, "outside the repository"):
            create_server(
                self.manifest, self.clips, REPOSITORY / "private-annotations-test"
            )


if __name__ == "__main__":
    unittest.main()
